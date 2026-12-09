"""Blob store for uploaded documents.

Keys are generated here and are never derived from a file name. Each firm's blobs live
under their own prefix (`f<firm id hex>/docs/...`), so a firm's files can be listed,
exported or deleted as a unit. Blobs are not served from a public directory; the API
streams them after the tenant check. An S3 store with a per-firm KMS key can replace the
local store behind the same interface.
"""

import re
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.config import get_settings

_KEY = re.compile(r"^[a-z0-9]+(?:/[a-z0-9]+)*/[0-9a-f]{32}$")


class BlobStore(Protocol):
    def put(self, data: bytes, *, prefix: str) -> str:
        """Store data and return its key."""

    def get(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


class LocalBlobStore:
    """A directory on local disk. An S3-compatible store can replace it behind BlobStore."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _path(self, key: str) -> Path:
        if not _KEY.match(key):
            raise ValueError("Invalid blob key.")
        return self._root / key

    def put(self, data: bytes, *, prefix: str) -> str:
        key = f"{prefix}/{uuid.uuid4().hex}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return key

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


def firm_prefix(firm_id: object, kind: str = "docs") -> str:
    hex_id = getattr(firm_id, "hex", str(firm_id).replace("-", ""))
    return f"f{hex_id}/{kind}"


@lru_cache
def get_blob_store() -> BlobStore:
    return LocalBlobStore(get_settings().blob_dir)
