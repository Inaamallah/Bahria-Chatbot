"""robots.txt and sitemap.xml: checked at the start of every run, never depended on (guide §6.4).

BU has neither today. Many servers answer an unknown path with an HTML page and status 200,
so a file only counts when it really looks like one: robots.txt must be plain text with
robots rules, and a sitemap must be XML with <urlset> or <sitemapindex>.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional
from urllib.robotparser import RobotFileParser

from ingestion import settings
from ingestion.crawl.polite_fetcher import Fetcher

ROBOTS_RULE_RE = re.compile(r"^\s*(user-agent|disallow|allow|sitemap|crawl-delay)\s*:", re.I | re.M)
MAX_SITEMAP_FILES = 20        # a sitemap index may point to more sitemaps; follow at most this many


@dataclass
class SiteRules:
    host: str
    robots_found: bool = False
    robots_text: Optional[str] = None
    robots: Optional[RobotFileParser] = None
    sitemap_found: bool = False
    sitemap_files: list[str] = field(default_factory=list)
    sitemap_urls: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def allows(self, url: str, user_agent: str) -> bool:
        return self.robots is None or self.robots.can_fetch(user_agent, url)


def looks_like_robots(content_type: Optional[str], body: bytes) -> bool:
    text = body[:20000].decode("utf-8", "replace")
    if "<html" in text.lower():
        return False
    return bool(ROBOTS_RULE_RE.search(text))


def sitemap_locations(body: bytes) -> tuple[str, list[str]]:
    """('urlset' | 'sitemapindex' | '', [loc, ...])."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return "", []
    kind = root.tag.rsplit("}", 1)[-1].lower()
    if kind not in ("urlset", "sitemapindex"):
        return "", []
    locs = [el.text.strip() for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "loc" and el.text]
    return kind, locs


async def check_site_rules(fetcher: Fetcher, host: str) -> SiteRules:
    rules = SiteRules(host)
    base = f"https://{host}"
    r = await fetcher.fetch(f"{base}/robots.txt")
    sitemap_candidates = [f"{base}/sitemap.xml"]
    if r.ok and r.status == 200 and looks_like_robots(r.content_type, r.body or b""):
        rules.robots_found = True
        rules.robots_text = (r.body or b"").decode("utf-8", "replace")[:20000]
        parser = RobotFileParser()
        parser.parse(rules.robots_text.splitlines())
        rules.robots = parser
        sitemap_candidates += [s for s in (parser.site_maps() or []) if s not in sitemap_candidates]
    else:
        rules.notes.append(f"robots.txt: {r.status or r.error or r.skipped} (not a robots file)")
    seen: set[str] = set()
    while sitemap_candidates and len(seen) < MAX_SITEMAP_FILES:
        url = sitemap_candidates.pop(0)
        if url in seen:
            continue
        seen.add(url)
        s = await fetcher.fetch(url)
        if not (s.ok and s.status == 200):
            rules.notes.append(f"{url}: {s.status or s.error or s.skipped}")
            continue
        kind, locs = sitemap_locations(s.body or b"")
        if not kind:
            rules.notes.append(f"{url}: status 200 but not a sitemap")
            continue
        rules.sitemap_found = True
        rules.sitemap_files.append(url)
        if kind == "sitemapindex":
            sitemap_candidates += locs
        else:
            rules.sitemap_urls += locs
    return rules


async def check_all_sites(fetcher: Fetcher) -> dict[str, SiteRules]:
    return {host: await check_site_rules(fetcher, host) for host in sorted(settings.ALLOWED_HOSTS)}
