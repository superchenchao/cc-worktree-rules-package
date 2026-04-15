#!/usr/bin/env python
import json
import re
import shutil
import sys
from pathlib import Path

BASE_DIR = Path.home() / ".claude" / "worktrees"
METADATA_DIR = ".claude"
METADATA_FILE = "hook_worktree_metadata.json"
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


def sanitize_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    return cleaned or "worktree"


def choose_source_dir(payload: dict) -> Path:
    for key in ("cwd", "source_path", "sourcePath", "original_cwd", "originalCwd", "working_directory", "workingDirectory"):
        candidate = payload.get(key)
        if isinstance(candidate, str) and candidate.strip():
            return Path(candidate).resolve()
    return Path.cwd().resolve()


def ensure_allowed_source(source: Path) -> None:
    home = Path.home().resolve()
    if source == home:
        raise SystemExit(
            f"Refusing to create a worktree from your home directory: {source}. "
            "Please enter a specific project folder first."
        )
    if source == BASE_DIR or BASE_DIR in source.parents:
        raise SystemExit(f"Refusing to create a nested worktree from: {source}")


def ignore_factory(source: Path, destination: Path):
    source = source.resolve()
    destination = destination.resolve()
    worktrees_root = BASE_DIR.resolve()

    def _ignore(current_dir: str, names: list[str]) -> set[str]:
        current = Path(current_dir).resolve()
        ignored: set[str] = set()
        for name in names:
            child = (current / name).resolve()
            if name in SKIP_DIR_NAMES and child.is_dir():
                ignored.add(name)
                continue
            try:
                child.relative_to(worktrees_root)
                ignored.add(name)
                continue
            except ValueError:
                pass
            if child == destination:
                ignored.add(name)
        return ignored

    return _ignore


def write_metadata(destination: Path, source: Path) -> None:
    metadata_dir = destination / METADATA_DIR
    metadata_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = metadata_dir / METADATA_FILE
    metadata_path.write_text(
        json.dumps({"source_path": str(source.resolve())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> int:
    payload = load_input()
    requested_name = payload.get("name")
    if not isinstance(requested_name, str) or not requested_name.strip():
        requested_name = "worktree"

    source = choose_source_dir(payload)
    if not source.exists() or not source.is_dir():
        raise SystemExit(f"Source directory does not exist: {source}")
    ensure_allowed_source(source)

    BASE_DIR.mkdir(parents=True, exist_ok=True)
    base_name = sanitize_name(requested_name)
    destination = BASE_DIR / base_name
    counter = 2
    while destination.exists():
        destination = BASE_DIR / f"{base_name}-{counter}"
        counter += 1

    try:
        shutil.copytree(source, destination, ignore=ignore_factory(source, destination), symlinks=True)
        write_metadata(destination, source)
    except Exception as exc:
        if destination.exists():
            shutil.rmtree(destination, ignore_errors=True)
        raise SystemExit(f"Failed to create worktree copy: {exc}")

    print(str(destination.resolve()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
