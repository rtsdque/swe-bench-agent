"""Wraps the official SWE-bench evaluation harness for grading.

Why this runs in its own container: `swebench.harness` unconditionally imports the
POSIX-only `resource` module at import time, which breaks on native Windows (see
pyproject.toml). Rather than reimplement grading logic, we run the official CLI
(`python -m swebench.harness.run_evaluation`) inside a small Linux image
(harness/runner_image/) that talks back to the *same* Docker daemon as the host via
a mounted socket (Docker-outside-of-Docker) to pull official per-instance images and
grade patches in fresh containers.

This is deliberately never the container the agent worked in during rollout (see
sandbox/manager.py) -- grading always happens in a clean container the agent never
touched, so its own test runs during self-verification can't contaminate the score.
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import docker
import docker.errors

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNNER_IMAGE_TAG = "swe-agent-harness-runner:latest"
RUNNER_DOCKERFILE_DIR = REPO_ROOT / "harness" / "runner_image"
DOCKER_SOCK = "/var/run/docker.sock"
DEFAULT_DATASET_NAME = "SWE-bench/SWE-bench_Lite"
DEFAULT_SPLIT = "test"
MODEL_NAME = "swe-bench-agent"


def ensure_runner_image_built(client: docker.DockerClient | None = None, force: bool = False) -> str:
    client = client or docker.from_env()
    if not force:
        try:
            client.images.get(RUNNER_IMAGE_TAG)
            return RUNNER_IMAGE_TAG
        except docker.errors.ImageNotFound:
            pass
    client.images.build(path=str(RUNNER_DOCKERFILE_DIR), tag=RUNNER_IMAGE_TAG, rm=True)
    return RUNNER_IMAGE_TAG


def _write_predictions_file(patches: dict, path: Path, model_name: str = MODEL_NAME) -> None:
    predictions = [
        {"instance_id": instance_id, "model_name_or_path": model_name, "model_patch": patch or ""}
        for instance_id, patch in patches.items()
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(predictions), encoding="utf-8")


def grade(
    patches: dict,
    run_id: str | None = None,
    results_dir: Path | None = None,
    dataset_name: str = DEFAULT_DATASET_NAME,
    split: str = DEFAULT_SPLIT,
    timeout: int = 1800,
    max_workers: int = 1,
) -> dict:
    """Grade a batch of {instance_id: patch_text} via the official harness.

    Returns {instance_id: {"resolved": bool, "report": dict | None}}. Tasks with an
    empty/None patch are still submitted (they'll simply fail FAIL_TO_PASS, same as
    the official leaderboard treats a non-submission).
    """
    run_id = run_id or f"run_{uuid.uuid4().hex[:8]}"
    results_dir = results_dir or (REPO_ROOT / "data" / "results" / run_id)
    results_dir.mkdir(parents=True, exist_ok=True)

    predictions_path = results_dir / "predictions.json"
    _write_predictions_file(patches, predictions_path)

    client = docker.from_env()
    ensure_runner_image_built(client)

    container_results_dir = "/results"
    command = [
        "--dataset_name", dataset_name,
        "--split", split,
        "--predictions_path", f"{container_results_dir}/predictions.json",
        "--run_id", run_id,
        "--report_dir", container_results_dir,
        "--max_workers", str(max_workers),
        "--timeout", str(timeout),
        "--instance_ids", *patches.keys(),
    ]

    container = client.containers.run(
        RUNNER_IMAGE_TAG,
        command=command,
        volumes={
            DOCKER_SOCK: {"bind": DOCKER_SOCK, "mode": "rw"},
            str(results_dir.resolve()): {"bind": container_results_dir, "mode": "rw"},
        },
        # swebench.harness.reporting.make_run_report ignores --report_dir entirely and
        # always writes "<model>.<run_id>.json" relative to the process's cwd (confirmed
        # by reading swebench/harness/reporting.py:152-156 -- report_dir is accepted as a
        # CLI arg but never threaded into that path). Setting cwd to the mounted results
        # dir is what actually gets the report back onto the host.
        working_dir=container_results_dir,
        detach=True,
    )
    try:
        exit_status = container.wait()
        logs = container.logs().decode("utf-8", errors="replace")
    finally:
        container.remove(force=True)

    (results_dir / "harness_stdout.log").write_text(logs, encoding="utf-8")

    if exit_status.get("StatusCode", 1) != 0:
        raise RuntimeError(
            f"swebench harness exited {exit_status.get('StatusCode')}; see "
            f"{results_dir / 'harness_stdout.log'} for details"
        )

    report_path = _find_report_file(results_dir, run_id)
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path else {}
    resolved_ids = set(report.get("resolved_ids", []))

    return {
        instance_id: {"resolved": instance_id in resolved_ids, "report": report}
        for instance_id in patches.keys()
    }


def _find_report_file(results_dir: Path, run_id: str) -> Path | None:
    matches = list(results_dir.glob(f"*{run_id}*.json"))
    matches = [p for p in matches if p.name != "predictions.json"]
    return matches[0] if matches else None
