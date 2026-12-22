import shutil
import sys
from pathlib import Path

from app.core.config import REPO_ROOT, get_settings

E2E_DATA_DIR = REPO_ROOT / "data" / "e2e"


class UnsafeResetTarget(RuntimeError):
    pass


def checked_target(data_dir: Path, allowed: Path = E2E_DATA_DIR) -> Path:
    resolved = data_dir.resolve()
    if resolved != allowed.resolve():
        raise UnsafeResetTarget(f"Refusing to clear {resolved}: only {allowed.resolve()} may be cleared")
    return resolved


def remove_entry(entry: Path) -> None:
    if entry.is_symlink() or entry.is_file():
        entry.unlink()
        return
    shutil.rmtree(entry)


def clear_directory(target: Path) -> int:
    if not target.exists():
        return 0
    entries = list(target.iterdir())
    for entry in entries:
        remove_entry(entry)
    return len(entries)


def main() -> int:
    settings = get_settings()
    if not settings.e2e_fake_llm:
        print("Refusing to clear data: E2E_FAKE_LLM is not true, so this is not an end-to-end test run.")
        return 2
    try:
        target = checked_target(settings.data_dir)
    except UnsafeResetTarget as error:
        print(error)
        return 2
    removed = clear_directory(target)
    print(f"Cleared {removed} entries from {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
