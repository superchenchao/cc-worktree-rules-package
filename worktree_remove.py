#!/usr/bin/env python
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

BASE_DIR = (Path.home() / ".claude" / "worktrees").resolve()
METADATA_PATH = Path(".claude") / "hook_worktree_metadata.json"
SKIP_DIR_NAMES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".cache",
    "node_modules",
    ".venv",
    "venv",
    ".idea",
    ".vscode",
}


def handle_remove_readonly(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        raise exc_info[1]


def load_input() -> dict:
    raw = sys.stdin.read().strip()
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON input: {exc}")
    if not isinstance(value, dict):
        raise SystemExit("Expected JSON object input")
    return value


def is_git_worktree_clean(target: Path) -> bool | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(target), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except Exception:
        return None
    if result.returncode != 0:
        return None
    return not result.stdout.strip()


def load_source_path(target: Path) -> Path | None:
    metadata_file = target / METADATA_PATH
    if not metadata_file.exists():
        return None
    try:
        value = json.loads(metadata_file.read_text(encoding="utf-8"))
    except Exception:
        return None
    source_path = value.get("source_path")
    if not isinstance(source_path, str) or not source_path.strip():
        return None
    source = Path(source_path).resolve()
    if not source.exists() or not source.is_dir():
        return None
    return source


def should_skip(rel_path: Path) -> bool:
    if rel_path == Path('.'):
        return False
    parts = rel_path.parts
    return any(part in SKIP_DIR_NAMES for part in parts)


def collect_entries(root: Path, ignore_metadata: bool) -> dict[str, tuple]:
    entries: dict[str, tuple] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        rel_dir = current.relative_to(root)
        if should_skip(rel_dir):
            dirnames[:] = []
            continue

        kept_dirnames = []
        for name in dirnames:
            rel = rel_dir / name
            if ignore_metadata and rel == Path(".claude"):
                continue
            if should_skip(rel):
                continue
            kept_dirnames.append(name)
            entries.setdefault(rel.as_posix() + "/", ("d",))
        dirnames[:] = kept_dirnames

        for name in filenames:
            rel = rel_dir / name
            if ignore_metadata and rel == METADATA_PATH:
                continue
            if should_skip(rel):
                continue
            path = current / name
            try:
                stat_result = path.stat()
            except Exception:
                return {}
            entries[rel.as_posix()] = ("f", stat_result.st_size, int(stat_result.st_mtime))
    return entries


def is_non_git_worktree_clean(target: Path) -> bool | None:
    source = load_source_path(target)
    if source is None:
        return None
    source_entries = collect_entries(source, ignore_metadata=True)
    target_entries = collect_entries(target, ignore_metadata=True)
    if not source_entries or not target_entries:
        return None
    return source_entries == target_entries


def is_safe_to_remove(target: Path) -> bool:
    git_clean = is_git_worktree_clean(target)
    if git_clean is not None:
        return git_clean

    non_git_clean = is_non_git_worktree_clean(target)
    if non_git_clean is not None:
        return non_git_clean

    raise SystemExit(
        "Refusing to auto-delete this worktree because it has local changes or its state could not be verified."
    )


def main() -> int:
    payload = load_input()
    raw_path = payload.get("worktree_path") or payload.get("worktreePath")
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise SystemExit("Missing worktree_path")

    target = Path(raw_path).resolve()
    try:
        target.relative_to(BASE_DIR)
    except ValueError:
        raise SystemExit(f"Refusing to remove path outside {BASE_DIR}: {target}")

    if not target.exists():
        return 0
    if not target.is_dir():
        raise SystemExit(f"Worktree path is not a directory: {target}")

    if not is_safe_to_remove(target):
        raise SystemExit("Refusing to auto-delete this worktree because it has local changes.")

    shutil.rmtree(target, onerror=handle_remove_readonly)
    return 0


if __name__ == "__main__":
    sys.exit(main())
