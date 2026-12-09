"""Shared public rows: firms may add them but not change them. The SQL lives next to
this file."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SCHEMA_SQL = Path(__file__).with_suffix(".sql")


def upgrade() -> None:
    # Through the driver cursor with no parameters, so "%I" in format() is not a placeholder.
    connection = op.get_bind().connection.dbapi_connection
    assert connection is not None
    with connection.cursor() as cursor:
        cursor.execute(SCHEMA_SQL.read_text(encoding="utf-8"))


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
