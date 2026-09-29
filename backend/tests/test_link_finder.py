"""Link collection from every source the crawl uses (whole page, not just the main content)."""
from __future__ import annotations

import pytest

from data_collection.crawling.link_finder import FoundLink, decide, links_in_html, links_in_pdf

BASE = "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=1&websiteId=1"
PAGE = """<html><head><meta http-equiv="refresh" content="30; url=/page/PageTemplate4?pageContentId=90">
<script>function go(){ window.location.href = '/page/PageTemplate4?pageContentId=91'; }</script></head><body>
<div class="contentpage"><a href="/home/index">Home</a><a href="/Home/Faculty">Faculty</a></div>
<div class="container-fluid"><h1>Title</h1>
  <a href="/page/PageTemplate4?pageContentId=10&amp;websiteId=1#part">Ten</a>
  <map><area href="/page/PageTemplate4?pageContentId=11" alt="Eleven"></map>
  <iframe src="/Home/Embedded" title="frame"></iframe>
  <embed src="/content/Downloads/guide.pdf"><object data="/content/Downloads/other.pdf"></object>
  <select><option value="">Choose</option><option value="/home/campus?campus=lahore">Lahore</option>
          <option value="2026">2026</option></select>
  <div onclick="location.href='/Home/AcademicRoadmapDetails?roadmapId=41'">BS CS</div>
  <button onclick="window.open('/content/Downloads/prospectus.pdf', '_blank')">Prospectus</button>
  <a href="javascript:window.open('/page/PageTemplate4?pageContentId=12')">Twelve</a>
  <a href="javascript:void(0)">nothing</a>
  <a href="mailto:admissions@bahria.edu.pk">Email us</a><a href="tel:111111028">Call</a>
  <a href="#top">top</a>
</div>
<div class="content_container"><a href="https://www.facebook.com/officialbu">fb</a>
  <a href="https://lms.bahria.edu.pk/">LMS</a><a href="https://example.org/">other site</a>
  <a href="/content/video.mp4">video</a><a href="https://cms.bahria.edu.pk/Logins/Student">Students</a>
  <a href="/page/PageTemplate4?pageContentId=13">Login</a></div>
</body></html>"""


@pytest.fixture(scope="module")
def links():
    return {(l.source_tag, l.normalised or l.url): l for l in links_in_html(PAGE, BASE)}


@pytest.mark.parametrize("source,url,location", [
    ("a", "https://www.bahria.edu.pk/home/index", "header"),
    ("a", "https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=10", "main"),
    ("area", "https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=11", "main"),
    ("iframe", "https://www.bahria.edu.pk/home/embedded", "main"),
    ("embed", "https://www.bahria.edu.pk/content/downloads/guide.pdf", "main"),
    ("object", "https://www.bahria.edu.pk/content/downloads/other.pdf", "main"),
    ("option", "https://www.bahria.edu.pk/home/campus?campus=lahore", "main"),
    ("onclick", "https://www.bahria.edu.pk/home/academicroadmapdetails?roadmapid=41", "main"),
    ("onclick", "https://www.bahria.edu.pk/content/downloads/prospectus.pdf", "main"),
    ("onclick", "https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=12", "main"),
    ("meta_refresh", "https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=90", "header"),
    ("script", "https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=91", "script"),
    ("a", "https://www.facebook.com/officialbu", "footer"),
])
def test_every_link_source_and_location(links, source, url, location):
    assert (source, url) in links, sorted(links)
    assert links[(source, url)].location == location


def test_option_values_that_are_not_urls_are_ignored(links):
    assert not any(k[0] == "option" and k[1].endswith("2026") for k in links)


def test_fragment_only_links_are_ignored(links):
    assert not any("#top" in k[1] for k in links)


@pytest.mark.parametrize("url,decision", [
    ("mailto:admissions@bahria.edu.pk", "blocked_scheme"),
    ("tel:111111028", "blocked_scheme"),
    ("javascript:void(0)", "blocked_scheme"),
    ("https://www.facebook.com/officialbu", "blocked"),
    ("https://cms.bahria.edu.pk/logins/student", "blocked"),
    ("https://lms.bahria.edu.pk/", "other_subdomain"),
    ("https://example.org/", "external"),
    ("https://www.bahria.edu.pk/content/video.mp4", "video_or_audio"),
    ("https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=13", "login_link"),
    ("https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=10", "follow"),
])
def test_decisions(links, url, decision):
    link = next(l for (s, u), l in links.items() if u == url)
    assert decide(link) == decision


def test_homepage_style_layout_locations():
    page = """<html><body><div class="homepage"><div class="headerrowwrapper"><a href="/alumni">Alumni</a></div></div>
    <div class="content_container"><div class="academics_page"><a href="/Home/AcademicRoadmap?programType=Graduate">G</a></div>
    <div class="container-fluid footer_page"><a href="/page/PageTemplate4?pageContentId=3171">Office Directory</a></div></div>
    </body></html>"""
    loc = {l.normalised: l.location for l in links_in_html(page, "https://www.bahria.edu.pk/home/index")}
    assert loc["https://www.bahria.edu.pk/alumni"] == "header"
    assert loc["https://www.bahria.edu.pk/home/academicroadmap?programtype=Graduate"] == "main"
    assert loc["https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=3171"] == "footer"


def test_links_inside_pdfs():
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Fee structure")
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(70, 60, 200, 80),
                      "uri": "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=4666&websiteId=1"})
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(70, 100, 200, 120), "uri": "mailto:x@bahria.edu.pk"})
    found = links_in_pdf(doc.tobytes(), "https://www.bahria.edu.pk/content/Downloads/x.pdf")
    by_url = {l.normalised or l.url: l for l in found}
    assert set(by_url) == {"https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=4666", "mailto:x@bahria.edu.pk"}
    fee = by_url["https://www.bahria.edu.pk/page/pagetemplate4?pagecontentid=4666"]
    assert (fee.location, fee.source_tag, fee.anchor) == ("pdf", "pdf_link", "Fee structure")
    assert decide(by_url["mailto:x@bahria.edu.pk"]) == "blocked_scheme"


def test_found_link_key_uses_normalised_url():
    a = FoundLink("https://www.bahria.edu.pk/Page/X?websiteId=1", "https://www.bahria.edu.pk/page/x", "", "main", "a")
    assert a.key == ("https://www.bahria.edu.pk/page/x", "main", "a")
