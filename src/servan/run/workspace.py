"""A scratch worktree, so that a failed attempt never touches the user's checkout."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path, PurePosixPath
from types import TracebackType

from ..abstractions import ProcessRunner
from ..errors import ConfigError, ProcessError
from ..files import is_test_path, read_source, write_text

PROTECTED_BRANCHES = ("main", "master")


class Workspace:
    """Commits land on the user's branch with `land`; everything else is thrown away.

    Confidential files are absent unless a cleared role is at work. Then they are copied from the
    user's checkout, where they may well be ignored by git. They are never committed.
    """

    def __init__(self, root: Path, runner: ProcessRunner,
                 confidential: tuple[str, ...] = ()) -> None:
        self._confidential = confidential
        self._revealed = False
        self._root = root.resolve()
        self._runner = runner
        self._folder: Path | None = None

    @property
    def path(self) -> Path:
        if self._folder is None:
            raise RuntimeError("the workspace is not open; use it in a `with` block")
        return self._folder / self._root.name

    def __enter__(self) -> Workspace:
        branch = self._git_root("rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch in PROTECTED_BRANCHES:
            raise ConfigError(f"refusing to commit to {branch}; switch to a feature branch first")
        if self._git_root("rev-parse", "--show-prefix").strip():
            raise ConfigError(f"{self._root} is a folder inside a repository, and servan works on "
                              "whole repositories; run it at the top, or give the folder a "
                              "repository of its own")
        self._folder = Path(tempfile.mkdtemp(prefix="servan-run-"))
        try:
            self._git_root("worktree", "add", "--detach", str(self.path), "HEAD")
            self.reveal(False)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
                 trace: TracebackType | None) -> None:
        if self._folder is None:
            return
        shutil.rmtree(self._folder, ignore_errors=True)
        self._folder = None
        self._git_root("worktree", "prune", "--expire", "now")

    def reveal(self, confidential: bool) -> tuple[str, ...]:
        """Put the confidential files in place or take them away. Returns the visible ones."""
        self._revealed = confidential
        for rel in self._confidential:
            path = self.path / rel
            path.unlink(missing_ok=True)
            if confidential:
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self._root / rel, path)
        return self._confidential if confidential else ()

    def git(self, *args: str) -> str:
        return self._runner.run("git", *args, cwd=self.path)

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def reset(self, commit: str) -> None:
        """Back to a commit. Ignored files stay, so dependencies are installed only once."""
        self.git("reset", "--hard", commit)
        self.git("clean", "-fd")
        self.reveal(self._revealed)

    def changed_files(self) -> list[str]:
        self._stage()
        return _split(self.git("diff", "--cached", "--name-only", "--no-renames", "-z"))

    def _stage(self) -> None:
        """Everything except the confidential files, whose absence must not look like a deletion."""
        # Git rejects an exclusion for a path it ignores anyway, so only name the others.
        visible = (_split(self.git("ls-files", "-z", "-co", "--exclude-standard"))
                   if self._confidential else [])
        paths = [".", *(f":(exclude,literal){rel}" for rel in self._confidential
                        if rel in visible)]
        self._runner.run("git", "add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul",
                         cwd=self.path, stdin="\0".join(paths))

    def test_files(self) -> list[str]:
        return [rel for rel in _split(self.git("ls-files", "-z")) if is_test_path(rel)]

    def restore(self, files: list[str]) -> None:
        """Undo changes to these files since the last commit."""
        self.git("reset", "--quiet")
        for rel in files:
            try:
                self.git("checkout", "--", rel)
            except ProcessError:  # new since the last commit
                (self.path / PurePosixPath(rel)).unlink(missing_ok=True)

    def commit(self, message: str) -> None:
        self._stage()
        # The project's hooks expect the ledger, which a worktree does not have.
        self.git("commit", "--no-verify", "-m", message)

    def amend_since(self, commit: str, message: str) -> None:
        """Turn everything since `commit` into one commit."""
        self.git("reset", "--soft", commit)
        self.commit(message)

    def changed_since(self, commit: str) -> list[str]:
        self._stage()
        return _split(self.git("diff", "--cached", "--name-only", "--no-renames", "-z", commit))

    def keep(self, branch: str, commit: str) -> None:
        """Leave unfinished work on a branch of its own."""
        self.git("branch", "--force", branch, commit)

    def read(self, rel: str) -> str | None:
        return read_source(self.path / rel)

    def read_at(self, commit: str, rel: str) -> str | None:
        try:
            return self.git("show", f"{commit}:{rel}")
        except ProcessError:
            return None

    def write(self, rel: str, text: str) -> None:
        write_text(self.path / rel, text)

    def delete(self, rel: str) -> None:
        (self.path / rel).unlink(missing_ok=True)

    def land(self) -> None:
        self._git_root("merge", "--ff-only", self.head())

    def _git_root(self, *args: str) -> str:
        return self._runner.run("git", *args, cwd=self._root)


def _split(output: str) -> list[str]:
    return [name for name in output.split("\0") if name]
