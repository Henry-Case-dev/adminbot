"""Filesystem guards shared by the Telethon session and the browser profile.

Both executables keep durable credentials, so both must refuse to store them
inside any Adminbot checkout or git worktree — not only the checkout the
harness happens to run from.  A single helper is used so the rule cannot
diverge between the two transports.

A path is "inside a repository" when either:

* it is inside one of the known project roots (the package repository root,
  the current git top-level, or the main worktree derived from a linked
  worktree's ``.git`` file), or
* any of its ancestors (including itself) contains a ``.git`` entry, which
  also covers nested repositories and other worktrees.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

GIT_MARKER = ".git"


def repo_root() -> Path:
    """Repository root containing this package (``tools/telegram_e2e``)."""
    return Path(__file__).resolve().parents[2]


def is_inside(path: Path, root: Path) -> bool:
    try:
        common = os.path.commonpath([
            os.path.normcase(str(path.resolve())),
            os.path.normcase(str(root.resolve())),
        ])
    except ValueError:
        return False
    return common == os.path.normcase(str(root.resolve()))


def _nearest_git_root(path: Path) -> Path | None:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    for candidate in (resolved, *resolved.parents):
        try:
            if (candidate / GIT_MARKER).exists():
                return candidate
        except OSError:
            continue
    return None


def _main_root_from_worktree(root: Path) -> Path | None:
    """Derive the main checkout root from a linked worktree's ``.git`` file."""
    marker = root / GIT_MARKER
    if marker.is_dir():
        return root
    if not marker.is_file():
        return None
    try:
        text = marker.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if not line.lower().startswith("gitdir:"):
            continue
        raw = line.split(":", 1)[1].strip()
        if not raw:
            return None
        gitdir = Path(raw)
        if not gitdir.is_absolute():
            gitdir = root / gitdir
        try:
            parts = gitdir.resolve().parts
        except OSError:
            return None
        for index in range(len(parts) - 1, -1, -1):
            if parts[index] == GIT_MARKER:
                return Path(*parts[:index])
    return None


def repository_roots() -> tuple[Path, ...]:
    """Known project roots: package repo, current top-level, main checkout."""
    roots: list[Path] = []

    def add(candidate: Path | None) -> None:
        if candidate is None:
            return
        try:
            resolved = candidate.resolve()
        except OSError:
            return
        if any(os.path.normcase(str(existing)) == os.path.normcase(str(resolved))
               for existing in roots):
            return
        roots.append(resolved)

    add(repo_root())
    add(_nearest_git_root(Path.cwd()))
    for known in list(roots):
        add(_main_root_from_worktree(known))
    return tuple(roots)


def is_inside_repository(path: Path | str) -> bool:
    """True when ``path`` belongs to any checkout/worktree or nested repo."""
    candidate = Path(path)
    try:
        resolved = candidate.resolve()
    except OSError:
        resolved = candidate
    for root in repository_roots():
        if is_inside(resolved, root):
            return True
    return _nearest_git_root(resolved) is not None


def temp_roots() -> tuple[Path, ...]:
    roots = [Path(tempfile.gettempdir())]
    for name in ("TEMP", "TMP", "TMPDIR"):
        value = os.getenv(name)
        if value:
            roots.append(Path(value))
    if os.name == "nt":
        system_root = os.getenv("SystemRoot") or r"C:\Windows"
        roots.extend([Path(system_root) / "Temp", Path(r"C:\Windows\Temp")])
    if os.name == "posix":
        roots.extend([Path("/tmp"), Path("/var/tmp")])
    unique: list[Path] = []
    for root in roots:
        try:
            resolved = root.resolve()
        except OSError:
            continue
        if resolved not in unique:
            unique.append(resolved)
    return tuple(unique)


def is_inside_temp(path: Path | str) -> bool:
    for root in temp_roots():
        if is_inside(Path(path), root):
            return True
    return False
