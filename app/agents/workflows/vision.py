"""Build the multimodal user message for the central tool-calling model."""
from typing import Any

from langchain_core.messages import HumanMessage

from app.config import get_settings


def build_image_message(query: str, images: list[str]) -> HumanMessage:
    """Normalize raw base64 images while preserving supplied data URIs and HTTP URLs."""
    max_images = get_settings().max_images_per_message
    user_content: list[str | dict[Any, Any]] = []
    text_prompt = query.strip() or "Please describe and analyze the provided image(s) in detail."
    user_content.append({"type": "text", "text": text_prompt})

    for img in images[:max_images]:
        if isinstance(img, str) and img.strip():
            url_val = img.strip()
            if not url_val.startswith(("data:", "http")):
                url_val = f"data:image/png;base64,{url_val}"
            user_content.append({
                "type": "image_url",
                "image_url": {"url": url_val},
            })

    return HumanMessage(content=user_content)
