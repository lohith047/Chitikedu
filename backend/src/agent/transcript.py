"""Convert an Amazon Transcribe output JSON into timestamped segments."""

from __future__ import annotations

SENTENCE_END = {".", "?", "!", "।"}
MAX_SEGMENT_SECONDS = 12.0


def segments_from_transcribe(doc: dict) -> list[dict]:
    """Group Transcribe word items into short sentence-like segments.

    Returns [{"start": float, "end": float, "text": str}]. Segments break at
    sentence punctuation, at pauses over 1.2 s, or after MAX_SEGMENT_SECONDS,
    so every line the agent sees has a usable timestamp.
    """
    items = doc.get("results", {}).get("items", [])
    segments: list[dict] = []
    words: list[str] = []
    start = end = None

    def flush():
        nonlocal words, start, end
        if words:
            segments.append({"start": start, "end": end, "text": " ".join(words)})
        words, start, end = [], None, None

    for item in items:
        content = item["alternatives"][0]["content"]
        if item["type"] == "punctuation":
            if words:
                words[-1] += content
            if content in SENTENCE_END:
                flush()
            continue
        t0, t1 = float(item["start_time"]), float(item["end_time"])
        if end is not None and (t0 - end > 1.2 or t1 - start > MAX_SEGMENT_SECONDS):
            flush()
        if start is None:
            start = t0
        end = t1
        words.append(content)
    flush()
    return segments


def detected_languages(doc: dict) -> list[str]:
    results = doc.get("results", {})
    langs = [l.get("language_code") for l in results.get("language_identification", [])]
    if not langs and results.get("language_code"):
        langs = [results["language_code"]]
    return [l for l in langs if l]
