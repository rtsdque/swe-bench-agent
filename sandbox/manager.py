"""Docker lifecycle for one SWE-bench task's worker container.

Reuses the official SWE-bench prebuilt per-instance images (published to Docker Hub
under the `swebench/` namespace) rather than a custom base image, so the agent
edits/tests against the exact environment the official harness grades against.
Image naming and repo path (`/testbed`) mirror `swebench.harness.test_spec.TestSpec`
(see .venv/Lib/site-packages/swebench/harness/test_spec/test_spec.py on this
machine — inspected directly since the package can't be *imported* on Windows).

The container's `.bashrc` activates the `testbed` conda env, but that only fires for
interactive shells. `docker exec` is non-interactive, so every exec() here explicitly
sources the conda profile and activates `testbed` itself rather than relying on shell
interactivity — more robust than `bash -i`, which can also emit spurious tty warnings.
"""
from __future__ import annotations

import io
import posixpath
import shlex
import tarfile
import uuid

import docker
import docker.errors

from agent.tools.base import ExecResult

REPO_PATH = "/testbed"
CONDA_ACTIVATE = "source /opt/miniconda3/etc/profile.d/conda.sh && conda activate testbed 2>/dev/null"


def instance_image_name(instance_id: str, arch: str = "x86_64", namespace: str = "swebench") -> str:
    key = f"sweb.eval.{arch}.{instance_id.lower()}:latest".replace("__", "_1776_")
    return f"{namespace}/{key}"


def resolve_path(path: str, repo_path: str) -> str:
    """Relative paths (e.g. what the localizer reports, like 'django/forms/fields.py')
    resolve against repo_path. Needed because get_archive/put_archive (unlike
    exec(), which respects workdir) don't have any notion of a working directory --
    a relative path passed to them resolves against the container's filesystem root,
    not repo_path, causing spurious "does not exist" errors. Confirmed live: the
    agent burned several iterations rediscovering absolute paths via `find /` before
    this fix (see the django__django-10924 pilot trajectory)."""
    return path if path.startswith("/") else posixpath.join(repo_path, path)


class DockerSandbox:
    """Implements agent.tools.base.SandboxProtocol."""

    def __init__(self, instance_id: str, arch: str = "x86_64", exec_timeout: int = 300):
        self.instance_id = instance_id
        self.image = instance_image_name(instance_id, arch=arch)
        self.repo_path = REPO_PATH
        self.exec_timeout = exec_timeout
        self._client = docker.from_env()
        self._container = None
        self._container_name = f"swe-agent.{instance_id.lower().replace('__', '_1776_')}.{uuid.uuid4().hex[:8]}"

    def start(self) -> None:
        self._ensure_image_pulled()
        self._remove_stale_container_if_any()
        self._container = self._client.containers.run(
            self.image,
            name=self._container_name,
            command="tail -f /dev/null",
            detach=True,
            working_dir=self.repo_path,
        )
        self._sanitize_git_history()

    def _sanitize_git_history(self) -> None:
        """Collapse git history to a single history-less snapshot commit and prune
        every other ref/object.

        Official SWE-bench images are full clones checked out to base_commit --
        `git checkout` moves HEAD, it does not truncate history. The actual future
        fix commit (and everything else) is still present and inspectable via
        `git log --all` / `git show <sha>`. Confirmed live: during pilot validation,
        the agent used exactly this to find and copy the real upstream fix instead of
        deriving it (see django__django-11019 and django__django-10924 trajectories).
        A system-prompt rule against this is a soft constraint the model can still
        violate; this makes the exploit physically impossible regardless of prompt
        compliance, which matters far more for measurement integrity than convenience.

        After this, `git diff` (used by submit.py) is unaffected -- it compares the
        working tree against the index, which matches this snapshot commit until the
        agent's own edits change it.
        """
        cmd = (
            "git checkout --orphan __swebench_base__ -q && "
            "git add -A && "
            "git -c user.email=agent@localhost -c user.name=agent commit -q -m snapshot --no-verify && "
            "for ref in $(git for-each-ref --format='%(refname)' | grep -v refs/heads/__swebench_base__); "
            "do git update-ref -d \"$ref\"; done && "
            "(git remote | xargs -r -n1 git remote remove) && "
            "git reflog expire --expire=now --all && "
            "git gc --prune=now -q"
        )
        result = self.exec(cmd, timeout=120)
        if result.exit_code != 0:
            raise RuntimeError(f"failed to sanitize git history in {self._container_name}: {result.stderr or result.stdout}")

    def stop(self) -> None:
        if self._container is not None:
            try:
                self._container.remove(force=True)
            except docker.errors.NotFound:
                pass
            self._container = None

    def __enter__(self) -> "DockerSandbox":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def _ensure_image_pulled(self) -> None:
        try:
            self._client.images.get(self.image)
        except docker.errors.ImageNotFound:
            self._client.images.pull(self.image)

    def _remove_stale_container_if_any(self) -> None:
        try:
            stale = self._client.containers.get(self._container_name)
            stale.remove(force=True)
        except docker.errors.NotFound:
            pass

    def exec(self, command: str, timeout: int | None = None) -> ExecResult:
        if self._container is None:
            raise RuntimeError("sandbox not started — call start() or use as a context manager")
        timeout = timeout or self.exec_timeout
        inner = f"{CONDA_ACTIVATE}; {command}"
        wrapped = ["bash", "-c", f"timeout {timeout} bash -c {shlex.quote(inner)}"]
        result = self._container.exec_run(wrapped, demux=True, workdir=self.repo_path)
        stdout, stderr = result.output if isinstance(result.output, tuple) else (result.output, b"")
        exit_code = result.exit_code if result.exit_code is not None else -1
        return ExecResult(
            stdout=(stdout or b"").decode("utf-8", errors="replace"),
            stderr=(stderr or b"").decode("utf-8", errors="replace"),
            exit_code=exit_code,
        )

    def read_file_bytes(self, path: str) -> bytes:
        if self._container is None:
            raise RuntimeError("sandbox not started")
        path = resolve_path(path, self.repo_path)
        try:
            stream, stat = self._container.get_archive(path)
        except docker.errors.NotFound:
            raise FileNotFoundError(path)
        buf = io.BytesIO()
        for chunk in stream:
            buf.write(chunk)
        buf.seek(0)
        with tarfile.open(fileobj=buf) as tar:
            member = tar.getmembers()[0]
            if member.isdir():
                raise IsADirectoryError(path)
            extracted = tar.extractfile(member)
            if extracted is None:
                raise OSError(f"could not extract {path} from container archive")
            return extracted.read()

    def write_file_bytes(self, path: str, content: bytes) -> None:
        if self._container is None:
            raise RuntimeError("sandbox not started")
        path = resolve_path(path, self.repo_path)
        directory = posixpath.dirname(path) or "/"
        filename = posixpath.basename(path)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            info = tarfile.TarInfo(name=filename)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        buf.seek(0)
        self._container.put_archive(directory, buf.getvalue())
