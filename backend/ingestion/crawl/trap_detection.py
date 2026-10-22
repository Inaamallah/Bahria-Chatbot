"""Crawler traps: endless URL families that are not real pages (guide §6.4 limits).

A URL is a trap when:
- it is longer than MAX_URL_LENGTH, or
- one path segment repeats MAX_REPEATED_PATH_SEGMENTS times (/a/b/a/b/a/b...), or
- its pattern has already produced MAX_URLS_PER_PATTERN different URLs in this run.

The pattern keeps what names a page and wildcards the rest: digits in the path become '#',
values of page-ID parameters (pageContentId, roadmapId, ...) are kept, every other parameter
value becomes '*'. So ten thousand real pageContentId pages are ten thousand patterns, while
endless ?page=N / ?date=... / ?sort=... variations of one page are one pattern.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Iterable, Optional
from urllib.parse import parse_qsl, urlsplit

from ingestion import settings


def url_pattern(normalised_url: str) -> str:
    parts = urlsplit(normalised_url)
    path = re.sub(r"\d+", "#", parts.path)
    params = []
    for name, value in sorted(parse_qsl(parts.query, keep_blank_values=True)):
        params.append(f"{name}={value}" if settings.PAGE_ID_PARAM_RE.search(name) else f"{name}=*")
    return f"{parts.hostname}{path}" + ("?" + "&".join(dict.fromkeys(params)) if params else "")


def repeated_segment(normalised_url: str) -> Optional[str]:
    segments = [s for s in urlsplit(normalised_url).path.split("/") if s]
    if not segments:
        return None
    seg, n = Counter(segments).most_common(1)[0]
    return seg if n >= settings.MAX_REPEATED_PATH_SEGMENTS else None


class TrapDetector:
    """Counts new URLs per pattern for one run. `restore` rebuilds the counts on --resume."""

    def __init__(self, max_per_pattern: int = settings.MAX_URLS_PER_PATTERN):
        self.max_per_pattern = max_per_pattern
        self.counts: Counter[str] = Counter()
        self.stopped_patterns: dict[str, int] = {}     # pattern -> URLs refused after the limit

    def restore(self, normalised_urls: Iterable[str]) -> None:
        for u in normalised_urls:
            self.counts[url_pattern(u)] += 1

    def check(self, normalised_url: str) -> Optional[str]:
        """None if the URL may be queued (and count it); otherwise why it is a trap."""
        if len(normalised_url) > settings.MAX_URL_LENGTH:
            return "url_too_long"
        seg = repeated_segment(normalised_url)
        if seg:
            return f"repeating_path:{seg}"
        pattern = url_pattern(normalised_url)
        if self.counts[pattern] >= self.max_per_pattern:
            self.stopped_patterns[pattern] = self.stopped_patterns.get(pattern, 0) + 1
            return f"pattern_over_limit:{pattern}"
        self.counts[pattern] += 1
        return None

    def newly_stopped(self, pattern: str) -> bool:
        """True the first time a pattern hits the limit (raise one alert per pattern)."""
        return self.stopped_patterns.get(pattern) == 1
