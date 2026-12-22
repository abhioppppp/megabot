from pathlib import Path

import pytest

from app.core.config import REPO_ROOT, get_settings
from app.scripts.reset_e2e_data import (
    E2E_DATA_DIR,
    UnsafeResetTarget,
    checked_target,
    clear_directory,
    main,
)


def test_only_the_e2e_data_folder_is_accepted() -> None:
    assert checked_target(REPO_ROOT / "data" / "e2e") == E2E_DATA_DIR.resolve()
    assert checked_target(REPO_ROOT / "data" / "e2e" / "uploads" / "..") == E2E_DATA_DIR.resolve()


@pytest.mark.parametrize(
    "candidate",
    [
        REPO_ROOT / "data",
        REPO_ROOT / "data" / "e2e" / "..",
        REPO_ROOT / "data" / "e2e2",
        REPO_ROOT / "data" / "e2e" / "uploads",
        REPO_ROOT,
        Path("data/e2e"),
    ],
)
def test_any_other_folder_is_refused(candidate: Path) -> None:
    with pytest.raises(UnsafeResetTarget):
        checked_target(candidate)


def test_a_symlink_into_the_e2e_folder_is_judged_by_where_it_points(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks need extra rights on this Windows account")

    assert checked_target(link, allowed=real) == real.resolve()
    with pytest.raises(UnsafeResetTarget):
        checked_target(link, allowed=tmp_path / "elsewhere")


def test_clearing_removes_the_contents_and_keeps_the_folder(tmp_path: Path) -> None:
    target = tmp_path / "e2e"
    (target / "uploads" / "user").mkdir(parents=True)
    (target / "uploads" / "user" / "file.md").write_text("x", encoding="utf-8")
    (target / "app.db").write_text("db", encoding="utf-8")
    outside = tmp_path / "keep.txt"
    outside.write_text("keep", encoding="utf-8")

    removed = clear_directory(checked_target(target, allowed=target))

    assert removed == 2
    assert target.is_dir()
    assert list(target.iterdir()) == []
    assert outside.read_text(encoding="utf-8") == "keep"


def test_a_missing_folder_is_fine(tmp_path: Path) -> None:
    assert clear_directory(tmp_path / "missing") == 0


def test_the_script_refuses_outside_an_e2e_run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("E2E_FAKE_LLM", "false")
    monkeypatch.setenv("DATA_DIR", str(E2E_DATA_DIR))
    get_settings.cache_clear()
    try:
        assert main() == 2
    finally:
        get_settings.cache_clear()
    assert "E2E_FAKE_LLM is not true" in capsys.readouterr().out


def test_the_script_refuses_the_real_data_folder(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("E2E_FAKE_LLM", "true")
    monkeypatch.setenv("DATA_DIR", str(REPO_ROOT / "data"))
    get_settings.cache_clear()
    try:
        assert main() == 2
    finally:
        get_settings.cache_clear()
    assert "Refusing to clear" in capsys.readouterr().out
