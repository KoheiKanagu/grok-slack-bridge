from __future__ import annotations


def chunk_text(text: str, size: int) -> list[str]:
    """Split text into Slack-safe chunks, preferring paragraph / line breaks."""
    if size < 32:
        raise ValueError("chunk size too small")
    if not text:
        return [""]
    if len(text) <= size:
        return [text]

    chunks: list[str] = []
    rest = text
    while rest:
        if len(rest) <= size:
            chunks.append(rest)
            break
        window = rest[:size]
        split_at = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(" "))
        if split_at < size // 4:
            split_at = size
        piece = rest[:split_at].rstrip()
        chunks.append(piece if piece else rest[:size])
        rest = rest[split_at:].lstrip("\n") if split_at < len(rest) else ""
        if not piece and rest:
            # Avoid infinite loop on pathological input
            chunks.append(rest[:size])
            rest = rest[size:]
    return chunks
