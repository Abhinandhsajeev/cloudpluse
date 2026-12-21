"""Deterministic document/job analysis engine.

Shared conceptually between the local fallback worker and the AWS Lambda worker.
Zero external AI API cost while producing meaningful analytics reports stored in S3.
"""
from __future__ import annotations

import hashlib
import re
import time
from collections import Counter
from datetime import datetime, timezone

POSITIVE_WORDS = {
    "good", "great", "excellent", "fast", "reliable", "secure", "scalable",
    "happy", "success", "stable", "efficient", "clean", "best", "improved",
    "growth", "win", "awesome", "love", "positive", "resilient", "healthy",
}
NEGATIVE_WORDS = {
    "bad", "slow", "error", "fail", "failed", "down", "broken", "risk",
    "critical", "crash", "outage", "bug", "latency", "issue", "problem",
    "warning", "poor", "negative", "overload", "timeout", "breach",
}
STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "can", "will", "into", "our", "your",
    "you", "all", "its", "they", "them", "been", "more", "than", "then",
}


def analyze_payload(job_id: str, title: str, payload: str, work_ms: int = 0) -> dict:
    """Analyze text payload and return a structured JSON report."""
    start = time.perf_counter()

    # Optional synthetic CPU/IO work delay for demonstrating queue scaling
    if work_ms > 0:
        capped_ms = min(work_ms, 5000)
        time.sleep(capped_ms / 1000.0)

    tokens = re.findall(r"[A-Za-z0-9]+", payload.lower())
    word_count = len(tokens)
    char_count = len(payload)
    unique_words = len(set(tokens))

    pos_hits = sum(1 for t in tokens if t in POSITIVE_WORDS)
    neg_hits = sum(1 for t in tokens if t in NEGATIVE_WORDS)
    score = pos_hits - neg_hits
    if score > 0:
        sentiment = "POSITIVE"
    elif score < 0:
        sentiment = "NEGATIVE"
    else:
        sentiment = "NEUTRAL"

    keywords = [
        word
        for word, _ in Counter(
            t for t in tokens if len(t) > 3 and t not in STOP_WORDS
        ).most_common(5)
    ]

    checksum = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

    summary = (
        f"{word_count} words ({unique_words} unique), sentiment={sentiment} "
        f"(+{pos_hits}/-{neg_hits}), top keywords: {', '.join(keywords) or 'none'}"
    )

    return {
        "job_id": job_id,
        "title": title,
        "word_count": word_count,
        "char_count": char_count,
        "unique_words": unique_words,
        "sentiment": sentiment,
        "sentiment_score": score,
        "positive_hits": pos_hits,
        "negative_hits": neg_hits,
        "top_keywords": keywords,
        "sha256_checksum": checksum,
        "summary": summary,
        "processing_ms": elapsed_ms,
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
    }
