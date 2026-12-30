"""Send one saved MP4 to a public HTTPS upload endpoint."""

import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
from functools import partial
from itertools import chain
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit
from urllib.request import getproxies, proxy_bypass
from uuid import uuid4

ENDPOINT = "https://api.atomforce.ggff.net/api/private-workflows/runninghub/video-staging-upload"
KEY_ENV = "ATOMFORCE_VIDEO_UPLOAD_KEY"
KEY_FILE = Path(__file__).with_name("atomforce-upload-key.local")
DEFAULT_UPLOAD_TIMEOUT = 360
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
            raise RuntimeError("Could not read the AtomForce upload key.") from None

    if not key:
        raise RuntimeError("Enter upload_url or configure ATOMFORCE_VIDEO_UPLOAD_KEY in the runtime environment.")
    return key


def resolve_upload_url(value):
    if not isinstance(value, str):
        raise ValueError("The upload URL must be a string.")
    value = value.strip()
    if not value:
        value = f"{ENDPOINT}?{urlencode({'uploadKey': get_upload_key()})}"
    elif re.fullmatch(r"[A-Za-z0-9_-]+", value) and not value.startswith("af_stage_read_"):
        value = f"{ENDPOINT}?{urlencode({'uploadKey': value})}"
    try:
        endpoint = urlsplit(value)
        port = endpoint.port
    except ValueError:
        raise ValueError("Enter a valid HTTPS upload URL.") from None
    if (
        endpoint.scheme != "https"
        or not endpoint.hostname
        or "@" in endpoint.netloc
        or "#" in value
        or "\\" in value
        or port == 0
        or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in value)
    ):
        raise ValueError("Enter a valid HTTPS upload URL.")
    return endpoint


def _public_address(host):
    ip = ipaddress.ip_address(host)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or getattr(ip, "is_site_local", False))


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        addresses = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        addresses = [info for info in addresses if _public_address(info[4][0])]
        if not addresses:
            raise RuntimeError("The upload host must resolve to a public IP address.")
        context = ssl.create_default_context()
        last_error = None
        for family, kind, protocol, _, address in addresses:
            raw = socket.socket(family, kind, protocol)
            try:
                raw.settimeout(self.timeout)
                raw.connect(address)
                # Use the checked address for TCP and validate TLS against the original host.
                self.sock = context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError as err:
                raw.close()
                last_error = err
        raise last_error


def _upload_connection(endpoint, timeout):
    # Some Windows proxy clients return synthetic 198.18/15 addresses.
    # Only the built-in staging endpoint may use the system's local CONNECT proxy.
    default = urlsplit(ENDPOINT)
    if (os.name == "nt" and endpoint.scheme == "https"
            and endpoint.hostname == default.hostname and endpoint.port in (None, 443)
            and endpoint.path == default.path):
        try:
            proxy = urlsplit(getproxies().get("https", ""))
            use_local = (
                proxy.scheme == "http" and proxy.hostname in ("127.0.0.1", "::1")
                and proxy.port and proxy.username is None and proxy.password is None
                and proxy.path in ("", "/") and not proxy.query and not proxy.fragment
                and not proxy_bypass(default.hostname)
            )
        except (ValueError, OSError):
            use_local = False
        if use_local:
            answers = socket.getaddrinfo(default.hostname, 443, type=socket.SOCK_STREAM)
            synthetic = ipaddress.ip_network("198.18.0.0/15")
            if answers and all(ipaddress.ip_address(a[4][0]) in synthetic for a in answers):
                conn = http.client.HTTPSConnection(
                    proxy.hostname, proxy.port, timeout=timeout, context=ssl.create_default_context()
                )
                conn.set_tunnel(default.hostname, 443)
                return conn
    return _PublicHTTPSConnection(endpoint.hostname, endpoint.port, timeout=timeout)


def _video_url(payload, endpoint):
    if not isinstance(payload, dict):
        return None

    credential_words = ("token", "key", "signature", "credential", "secret", "auth", "password")
    credentials = [
        value for name, value in parse_qsl(endpoint.query)
        if value and any(word in name.casefold() for word in credential_words)
    ]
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
                and address != endpoint
                and all(name.casefold() != "uploadkey" for name, _ in query)
                and all(secret not in unquote(value) for secret in credentials if len(secret) >= 8)
                and all(arg not in credentials for _, arg in query)
            ):
                return value
    return None


def upload_video(path, endpoint, *, timeout=DEFAULT_UPLOAD_TIMEOUT):
    # The earlier node schema passes an AtomForce key as a string.
    if isinstance(endpoint, str):
        endpoint = urlsplit(f"{ENDPOINT}?{urlencode({'uploadKey': endpoint})}")
    target = endpoint.path or "/"
    if endpoint.query:
        target += f"?{endpoint.query}"
    boundary = f"at-video-{uuid4().hex}"
    filename = re.sub(r"[^a-zA-Z0-9._-]", "_", path.name)
    start = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: video/mp4\r\n\r\n"
    ).encode("ascii")
    end = f"\r\n--{boundary}--\r\n".encode("ascii")

    connection = None
    try:
        connection = _upload_connection(endpoint, timeout)
        with path.open("rb") as source:
            length = len(start) + os.fstat(source.fileno()).st_size + len(end)
            body = chain((start,), iter(partial(source.read, CHUNK_SIZE), b""), (end,))
            connection.request(
                "POST",
                target,
                body=body,
                headers={
                    "Host": endpoint.netloc,
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "Content-Length": str(length),
                    "Accept": "application/json",
                },
            )
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"Video upload failed (HTTP {response.status}).")
                raw = response.read(RESPONSE_LIMIT + 1)
    except TimeoutError:
        raise RuntimeError("The connection or video upload timed out.") from None
    except (OSError, http.client.HTTPException):
        raise RuntimeError("Could not connect to the upload server or send the video.") from None
    finally:
        if connection is not None:
            connection.close()

    if len(raw) > RESPONSE_LIMIT:
        raise RuntimeError("The upload response exceeds the size limit.")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError):
        raise RuntimeError("The upload server did not return valid JSON.") from None
    url = _video_url(payload, endpoint)
    if url is None:
        raise RuntimeError("The upload response contains no valid video URL.")
    return url
