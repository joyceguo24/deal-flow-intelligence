"""Shared test setup.

Integration tests need Postgres: `docker compose -f docker-compose.dev.yml up -d`
(localhost:5436, database vci_test) or set TEST_DATABASE_URL.
Environment variables are set here, before any `app` module is imported.
"""

import os
import tempfile
from pathlib import Path

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://vci:vci@localhost:5436/vci_test"
)
_BLOB_DIR = tempfile.mkdtemp(prefix="vci-test-blobs-")

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["BLOB_DIR"] = _BLOB_DIR
os.environ["LLM_MODE"] = "fake"
os.environ["COOKIE_SECURE"] = "false"
os.environ["INBOUND_EMAIL_SECRET"] = "test-inbound-secret"
os.environ["RESEARCH_WEB_ENABLED"] = "false"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("LLM_SCRIPT_DIR", None)

import pytest  # noqa: E402

REPO_DIR = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_DIR / "fixtures"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "/integration/" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
