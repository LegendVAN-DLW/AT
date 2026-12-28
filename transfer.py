"""Send one saved MP4 to the configured AtomForce staging endpoint."""

import http.client
import json
import os
import re
from functools import partial
from itertools import chain
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import uuid4

ENDPOINT = "https://api.atomforce.ggff.net/api/private-workflows/runninghub/video-staging-upload"
KEY_ENV = "ATOMFORCE_VIDEO_UPLOAD_KEY"
KEY_FILE = Path(__file__).with_name("atomforce-upload-key.local")
CHUNK_SIZE = 512 * 1024
RESPONSE_LIMIT = 1024 * 1024
URL_FIELDS = ("url", "fileUrl", "file_url", "asset_url", "download_url", "downloadUrl", "video_url", "videoUrl")


def get_upload_key():
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        try:
            key = KEY_FILE.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError):
            raise RuntimeError("无法读取 AtomForce 上传凭证。") from None

    if not key:
        raise RuntimeError("请在运行环境配置 AtomForce 上传凭证 ATOMFORCE_VIDEO_UPLOAD_KEY。")
    return key


def _video_url(payload, upload_key):
    if not isinstance(payload, dict):
        return None

    data = payload.get("data")
    for fields in (data, payload):
        if not isinstance(fields, dict):
            continue
        for field in URL_FIELDS:
            value = fields.get(field)
            if not isinstance(value, str):
                continue
            value = value.strip()
            if not value or any(character.isspace() for character in value):
                continue
            try:
                address = urlsplit(value)
                query = parse_qsl(address.query)
            except ValueError:
                continue
            if (
                address.scheme in ("https", "http")
                and address.hostname
                and not address.username
                and not address.password
                and upload_key not in value
                and all(name.casefold() != "uploadkey" and upload_key not in argument for name, argument in query)
            ):
                return value
    return None


def upload_video(path, upload_key):
    endpoint = urlsplit(ENDPOINT)
    target = f"{endpoint.path}?{urlencode({'uploadKey': upload_key})}"
    boundary = f"atomforce-{uuid4().hex}"
    filename = re.sub(r"[^a-zA-Z0-9._-]", "_", path.name)
    start = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("ascii")
    end = f"\r\n--{boundary}--\r\n".encode("ascii")

    connection = http.client.HTTPSConnection(endpoint.hostname, endpoint.port, timeout=360)
    try:
        with path.open("rb") as source:
            length = len(start) + os.fstat(source.fileno()).st_size + len(end)
            body = chain((start,), iter(partial(source.read, CHUNK_SIZE), b""), (end,))
            connection.request(
                "POST",
                target,
                body=body,
                headers={
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "Content-Length": str(length),
                    "Accept": "application/json",
                },
            )
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"AtomForce 上传失败（HTTP {response.status}）。")
                raw = response.read(RESPONSE_LIMIT + 1)
    except TimeoutError:
        raise RuntimeError("连接 AtomForce 或上传视频超时。") from None
    except (OSError, http.client.HTTPException):
        raise RuntimeError("连接 AtomForce 或发送视频失败。") from None
    finally:
        connection.close()

    if len(raw) > RESPONSE_LIMIT:
        raise RuntimeError("AtomForce 上传响应超过允许的大小。")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError):
        raise RuntimeError("AtomForce 上传响应无法解析为 JSON。") from None
    url = _video_url(payload, upload_key)
    if url is None:
        raise RuntimeError("AtomForce 响应中没有有效的视频 URL。")
    return url
