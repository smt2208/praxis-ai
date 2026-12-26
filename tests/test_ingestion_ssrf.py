"""Unit tests for SSRF URL validation in document ingestion."""
from unittest.mock import patch

import pytest

from app.services.ingestion.sources import validate_safe_url


def _fake_addrinfo(ip: str):
    return [(2, 1, 6, "", (ip, 0))]


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/file.pdf",
        "http:///no-host",
    ],
)
def test_validate_safe_url_rejects_bad_scheme_or_host(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_safe_url(bad_url)


@pytest.mark.parametrize(
    "blocked_ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.10",
        "169.254.169.254",
    ],
)
def test_validate_safe_url_blocks_private_loopback_and_metadata_ips(blocked_ip: str) -> None:
    with (
        patch("app.services.ingestion.sources.socket.getaddrinfo", return_value=_fake_addrinfo(blocked_ip)),
        pytest.raises(ValueError, match="forbidden"),
    ):
        validate_safe_url("https://internal.example.com/secret.pdf")


def test_validate_safe_url_allows_public_ip() -> None:
    with patch("app.services.ingestion.sources.socket.getaddrinfo", return_value=_fake_addrinfo("93.184.216.34")):
        validate_safe_url("https://example.com/paper.pdf")
