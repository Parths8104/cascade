"""Shared pytest fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _safe_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests never accidentally hit the real OpenAI API."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-do-not-use")
    from cascade import config

    config.get_settings.cache_clear()


@pytest.fixture()
def workspace(tmp_path: Path) -> Iterator[Path]:
    """A temporary workspace with a small sample tree."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.py").write_text(
        '"""Auth module."""\n\ndef login(username: str) -> bool:\n    return username == "admin"\n'
    )
    (tmp_path / "src" / "db.py").write_text(
        '"""Database module."""\n\nDB_URL = "postgres://localhost/app"\n'
    )
    (tmp_path / "README.md").write_text("# Sample Project\n\nA test workspace.\n")
    yield tmp_path
