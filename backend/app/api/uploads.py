"""Reading uploaded files with a size limit."""

from fastapi import Request, UploadFile

from app.errors import ApiError

READ_CHUNK = 1024 * 1024


async def read_limited(request: Request, file: UploadFile, limit: int) -> bytes:
    """Read an upload, refusing anything over the size limit without buffering all of it."""
    declared = request.headers.get("content-length")
    # The body also carries multipart framing, so allow a little over the file limit here.
    if declared and declared.isdigit() and int(declared) > limit + READ_CHUNK:
        raise ApiError(413, f"The file is larger than {limit // (1024 * 1024)} MB.")
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(READ_CHUNK):
        size += len(chunk)
        if size > limit:
            raise ApiError(413, f"The file is larger than {limit // (1024 * 1024)} MB.")
        chunks.append(chunk)
    return b"".join(chunks)
