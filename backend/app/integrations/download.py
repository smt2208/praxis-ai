import asyncio
import ipaddress
import socket
from pathlib import PurePosixPath
from urllib.parse import unquote

import httpx
from fastapi import HTTPException


async def download(source_url):
    url = httpx.URL(str(source_url))
    if url.username or url.password or url.port is not None:
        raise HTTPException(400, "Use a public HTTP or HTTPS document URL.")
    port = 443 if url.scheme == "https" else 80
    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(
            url.host, port, type=socket.SOCK_STREAM
        )
    except OSError:
        raise HTTPException(400, "Cannot resolve the document host.") from None
    ips = [ipaddress.ip_address(info[4][0]) for info in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise HTTPException(400, "Only public hosts are allowed.")
    # Connect to the validated IP. Keep the original TLS name and never follow redirects.
    target = url.copy_with(host=str(ips[0]))
    headers = {"Host": url.raw_host.decode(), "Accept-Encoding": "identity"}
    async with (
        httpx.AsyncClient(timeout=15, trust_env=False) as client,
        client.stream(
            "GET", target, headers=headers, extensions={"sni_hostname": url.host}
        ) as response,
    ):
        if (
            response.status_code != 200
            or response.headers.get("content-encoding", "identity") != "identity"
        ):
            raise HTTPException(400, "Use a direct link to a document.")
        data = bytearray()
        async for part in response.aiter_raw():
            data.extend(part)
            if len(data) > 50 * 1024 * 1024:
                raise HTTPException(413, "Downloads are limited to 50 MB.")
    return PurePosixPath(unquote(url.path)).name, bytes(data)
