"""Prepare temporary files from trusted upload readers or validated remote URLs."""
import asyncio
import ipaddress
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlparse

import httpx

from app.config import get_settings


class UploadTooLargeError(Exception):
    """The multipart file exceeds the configured upload limit."""


def validate_safe_url(url: str) -> None:
    """
    Validate that a URL is safe for remote ingestion.
    Prevents SSRF attacks against loopback, private subnets, and cloud metadata (169.254.169.254).
    """
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS URLs are supported.")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("Invalid URL: missing hostname.")

    try:
        addr_info = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve host '{hostname}': {exc}") from exc

    for _, _, _, _, sockaddr in addr_info:
        ip_str = sockaddr[0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue

        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or str(ip) == "169.254.169.254"
        ):
            raise ValueError(f"Access to private or local network address ({ip_str}) is forbidden.")


async def _download(url: str, path: Path) -> None:
    limit = get_settings().max_download_bytes
    async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
        for _ in range(3):
            # Every redirect target must pass the same checks as the original URL.
            await asyncio.to_thread(validate_safe_url, url)
            async with client.stream("GET", url) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Redirect received without Location header.")
                    url = urljoin(url, location)
                    continue

                response.raise_for_status()
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if content_type.startswith(("text/html", "application/xhtml+xml")):
                    raise ValueError(f"Unsupported content type: {content_type}")

                downloaded = 0
                with path.open("wb") as output:
                    async for chunk in response.aiter_bytes():
                        downloaded += len(chunk)
                        if downloaded > limit:
                            raise ValueError("Remote file is too large to ingest safely.")
                        output.write(chunk)
                return
    raise ValueError("Too many redirects while fetching document.")


@asynccontextmanager
async def remote_document(url: str) -> AsyncIterator[Path]:
    suffix = Path(url.split("?")[0]).suffix or ".pdf"
    with TemporaryDirectory() as directory:
        path = Path(directory) / f"document{suffix}"
        await _download(url, path)
        yield path


@asynccontextmanager
async def uploaded_document(read: Callable[[int], Awaitable[bytes]], extension: str) -> AsyncIterator[Path]:
    limit = get_settings().max_upload_bytes
    contents = await read(limit + 1)
    if len(contents) > limit:
        raise UploadTooLargeError(f"File too large. Maximum upload size is {limit // (1024 * 1024)} MB.")

    with TemporaryDirectory() as directory:
        path = Path(directory) / f"document{extension}"
        await asyncio.to_thread(path.write_bytes, contents)
        del contents
        yield path
