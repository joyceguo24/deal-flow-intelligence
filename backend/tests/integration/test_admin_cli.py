from app.admin_cli import main
from app.config import get_settings


def test_create_firm_then_sign_in(monkeypatch, capsys, anon_client):
    monkeypatch.setenv("ADMIN_PASSWORD", "a-long-password-1")
    assert main(["create-firm", "Example Ventures", "--admin-email", "Ops@Example.test"]) == 0
    out = capsys.readouterr().out
    assert "Intake address: deals+" in out
    assert main(["create-firm", "Again", "--admin-email", "ops@example.test"]) == 0
    assert "already exists" in capsys.readouterr().out
    response = anon_client.post(
        "/api/v1/auth/login", json={"email": "ops@example.test", "password": "a-long-password-1"}
    )
    assert response.status_code == 200
    assert main(["list-firms"]) == 0
    assert "Example Ventures" in capsys.readouterr().out


def test_create_firm_needs_a_password(monkeypatch, capsys):
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    assert main(["create-firm", "X", "--admin-email", "x@example.test"]) == 1


def test_seed_without_settings_does_nothing(capsys):
    assert get_settings().seed_admin_email is None
    assert main(["seed"]) == 0
    assert "nothing to seed" in capsys.readouterr().out
