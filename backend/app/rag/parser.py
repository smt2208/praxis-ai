import asyncio
import io
from pathlib import Path
from zipfile import ZipFile

import pymupdf
from docx import Document
from fastapi import HTTPException
from pptx import Presentation


def extract(data, ext):
    if ext in {".txt", ".md"}:
        text = data.decode("utf-8-sig")
        if "\x00" in text:
            raise ValueError("Binary file")
        return [text]
    if ext == ".pdf":
        if b"%PDF-" not in data[:1024]:
            raise ValueError("Not a PDF")
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            return [page.get_text() for page in pdf]
    # DOCX and PPTX are ZIP archives. Limit their expanded size before opening the contents.
    with ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
            raise ValueError("Archive too large")
    if ext == ".docx":
        doc = Document(io.BytesIO(data))
        lines = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            lines.extend(
                " | ".join(cell.text for cell in row.cells) for row in table.rows
            )
        return ["\n".join(lines)]
    slides = Presentation(io.BytesIO(data)).slides
    return [
        "\n".join(
            shape.text
            for shape in slide.shapes
            if shape.has_text_frame and shape.text.strip()
        )
        for slide in slides
    ]


async def cloud_extract(state, filename, data):
    base = "https://api.cloud.llamaindex.ai/api/parsing"
    headers = {"Authorization": f"Bearer {state.settings.llama_cloud_api_key}"}
    job = await state.http.post(
        f"{base}/upload", headers=headers, files={"file": (filename, data)}
    )
    job.raise_for_status()
    path = f"{base}/job/{job.json()['id']}"
    for _ in range(30):
        await asyncio.sleep(2)
        status = await state.http.get(path, headers=headers)
        status.raise_for_status()
        result = status.json()["status"]
        if result == "SUCCESS":
            parsed = await state.http.get(f"{path}/result/json", headers=headers)
            parsed.raise_for_status()
            return [p.get("md") or p.get("text", "") for p in parsed.json()["pages"]]
        if result in ("ERROR", "CANCELLED"):
            break
    raise HTTPException(422, "Cloud parsing did not complete.")


async def parse(state, filename, data):
    ext = Path(filename).suffix.lower()
    if ext not in {".pdf", ".docx", ".pptx", ".txt", ".md"}:
        raise HTTPException(415, "Choose a PDF, DOCX, PPTX, TXT or Markdown file.")
    try:
        pages = await asyncio.to_thread(extract, data, ext)
    except Exception:
        raise HTTPException(
            422, "Invalid, encrypted or unsupported document."
        ) from None
    # Only send the file to LlamaParse if local extraction succeeded but yielded no text.
    if not any(p.strip() for p in pages) and state.settings.llama_cloud_api_key:
        pages = await cloud_extract(state, filename, data)
    if not any(p.strip() for p in pages):
        raise HTTPException(422, "No readable text. Scanned files require LlamaParse.")
    if sum(map(len, pages)) > 2_000_000:
        raise HTTPException(413, "Extracted text exceeds the indexing limit.")
    return pages
