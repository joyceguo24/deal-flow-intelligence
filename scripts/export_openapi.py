#!/usr/bin/env python3
"""Write the API's OpenAPI schema to a file. The frontend's types are generated from it.

python scripts/export_openapi.py backend/openapi.json
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))

from fastapi.openapi.utils import get_openapi  # noqa: E402

from app.main import create_app  # noqa: E402


def main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else REPO / "backend" / "openapi.json"
    # Built from the routes directly: the app does not serve its schema unless
    # API_DOCS_ENABLED is set, and FastAPI builds none when the schema URL is off.
    app = create_app()
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(f"Wrote {target} ({len(schema['paths'])} paths).\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
