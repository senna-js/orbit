"""Single byte-range responses for authenticated downloads."""
import re


def apply_range(response, value):
    size = len(response.body)
    response.headers["Accept-Ranges"] = "bytes"
    if not value:
        return
    match = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", value.strip(), re.I)
    if not match or not any(match.groups()):
        # Ignore unknown units, invalid syntax and multipart requests.
        return
    left, right = match.groups()
    if left:
        start = int(left)
        end = min(int(right), size - 1) if right else size - 1
    else:
        start = max(0, size - int(right))
        end = size - 1
    if start > end:
        response.status_code = 416
        response.headers["Content-Range"] = f"bytes */{size}"
        response.body = b""
    else:
        response.status_code = 206
        response.headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        response.body = response.body[start:end + 1]
    response.headers["Content-Length"] = str(len(response.body))
