"""Every test gets its own empty monitoring database, so no test can read or write the real log."""
import pytest

import monitoring


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(monitoring, "DB_PATH", tmp_path / "monitoring.db")
