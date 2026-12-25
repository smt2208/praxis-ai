from pathlib import Path

import httpx
from fastapi import HTTPException


async def send_link(state, email, purpose, token):
    settings = state.settings
    if not settings.resend_api_key or not settings.resend_from_email:
        raise HTTPException(503, "Email delivery requires Resend configuration.")
    verify = purpose == "verify"
    # These paths open the React pages that submit the one-time token to the API.
    page = "verify-email" if verify else "reset-password"
    template = (
        Path(__file__).resolve().parents[1]
        / "templates"
        / (page.replace("-", "_") + ".html")
    )
    url = f"{settings.app_url.rstrip('/')}/{page}?token={token}"
    try:
        response = await state.http.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {settings.resend_api_key}"},
            json={
                "from": settings.resend_from_email,
                "to": [email],
                "subject": "Verify your Praxis email"
                if verify
                else "Reset your Praxis password",
                "html": template.read_text().format(url=url),
            },
            timeout=8,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Email delivery failed. Try again later.") from None
