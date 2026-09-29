"""Crawler traps: endless URL families are stopped, real page-ID families are not."""
from __future__ import annotations

from data_collection.crawling.trap_detection import TrapDetector, url_pattern

B = "https://www.bahria.edu.pk"


def test_endless_parameter_family_stops_at_the_limit():
    t = TrapDetector(max_per_pattern=5)
    results = [t.check(f"{B}/events?date=2026-{m:02d}-01&page={p}") for m in range(1, 4) for p in range(1, 4)]
    assert results[:5] == [None] * 5
    assert all(r and r.startswith("pattern_over_limit") for r in results[5:])
    assert t.newly_stopped(url_pattern(f"{B}/events?date=x&page=1")) is False     # already counted more than once


def test_real_page_ids_are_separate_patterns():
    t = TrapDetector(max_per_pattern=5)
    assert all(t.check(f"{B}/page/pagetemplate4?pagecontentid={i}") is None for i in range(1, 200))
    assert all(t.check(f"{B}/home/academicroadmapdetails?roadmapid={i}") is None for i in range(1, 50))


def test_page_number_variations_of_one_page_are_one_pattern():
    t = TrapDetector(max_per_pattern=3)
    got = [t.check(f"{B}/page/pagetemplate4?page={n}&pagecontentid=10") for n in range(1, 6)]
    assert got[:3] == [None] * 3 and all(g for g in got[3:])
    assert t.check(f"{B}/page/pagetemplate4?page=1&pagecontentid=11") is None         # a different page


def test_repeating_path_and_long_url():
    t = TrapDetector()
    assert t.check(f"{B}/a/b/a/b/a/b").startswith("repeating_path")
    assert t.check(f"{B}/x?q=" + "a" * 600) == "url_too_long"


def test_restore_counts_after_resume():
    t = TrapDetector(max_per_pattern=3)
    t.restore([f"{B}/news?page={n}" for n in range(3)])
    assert t.check(f"{B}/news?page=99").startswith("pattern_over_limit")


def test_pattern_shape():
    assert url_pattern(f"{B}/content/downloads/123.pdf") == "www.bahria.edu.pk/content/downloads/#.pdf"
    assert url_pattern(f"{B}/home/academicroadmap?programtype=Graduate") == \
        "www.bahria.edu.pk/home/academicroadmap?programtype=Graduate"
