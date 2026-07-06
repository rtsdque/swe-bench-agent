# Runs the official swebench grading harness. Kept as a separate Linux image because
# swebench.harness unconditionally imports the POSIX-only `resource` module at import
# time, which breaks on native Windows -- see pyproject.toml and
# harness/swebench_integration.py for the full rationale. This container talks back
# to the *same* Docker daemon as the host (Docker-outside-of-Docker, via a mounted
# socket) to pull official per-instance images and grade patches in fresh containers.
FROM python:3.11-slim

RUN pip install --no-cache-dir "swebench>=3.0.0,<4.0.0"

WORKDIR /work
ENTRYPOINT ["python", "-m", "swebench.harness.run_evaluation"]
