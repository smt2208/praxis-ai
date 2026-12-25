def chunks(pages):
    # Keep chunks within one page so each excerpt has a source location.
    for number, page in enumerate(pages, start=1):
        text = page.strip()
        start = 0
        while start < len(text):
            end = start + 1200
            if end < len(text):
                boundary = text.rfind(" ", start + 800, end)
                if boundary != -1:
                    end = boundary
            yield {"page": number, "offset": start, "text": text[start:end]}
            if end >= len(text):
                break
            # Overlap the next chunk to preserve context across a split sentence.
            start = end - 120
