"""The admin code check: a wrong code of any kind is a clean 401, never a server error."""
import dataclasses

import pytest
from fastapi import HTTPException

import app


@pytest.fixture(autouse=True)
def admin_code(monkeypatch):
    monkeypatch.setattr(app, "settings", dataclasses.replace(app.settings, admin_code="secret-123"))


def test_right_code_passes():
    app._check_admin("secret-123")


@pytest.mark.parametrize("code", ["wrong", "", "קוד-שגוי", "\xe9t\xe9"])
def test_wrong_code_is_401(code):
    with pytest.raises(HTTPException) as exc:
        app._check_admin(code)
    assert exc.value.status_code == 401
