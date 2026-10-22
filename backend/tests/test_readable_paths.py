"""Readable raw-file paths in MinIO (and the export): the owner's examples, word for word."""
from __future__ import annotations

import pytest

from database.storage.readable_paths import page_folder, raw_file_path, section_of, title_slug, website_of


def test_owner_examples():
    assert raw_file_path(website_of("page:4666"), section_of("page:4666", "html"),
                         title_slug("Fee Structure Fall - 2026 & Spring - 2027"), "page:4666",
                         "2026-09-29T23:10:41+05:00", 1, ".html") == \
        "www.bahria.edu.pk/pages/fee-structure-fall-2026-spring-2027__page-4666/2026-09-29_23-10__version-1.html"
    assert raw_file_path(website_of("file:1234"), section_of("file:1234", "pdf"), title_slug("Admission Policy"),
                         "file:1234", "2026-09-29T23:40:00+05:00", 1, "pdf") == \
        "www.bahria.edu.pk/downloads/admission-policy__file-1234/2026-09-29_23-40__version-1.pdf"


@pytest.mark.parametrize("key,kind,data,section", [
    ("page:1", "html", False, "pages"), ("home:index", "html", False, "pages"),
    ("roadmap:41", "html", False, "programmes"), ("roadmap_list:graduate", "html", False, "programmes"),
    ("campus:karachi", "html", False, "campuses"), ("faculty:index", "html", False, "faculty"),
    ("file:admission-policy", "pdf", False, "downloads"), ("url:/x.docx", "office", False, "downloads"),
    ("file:images/a.jpg", "image", False, "images"), ("url:/home/getdates", "data", True, "data-urls"),
])
def test_section_from_key_type(key, kind, data, section):
    assert section_of(key, kind, data) == section


def test_international_site_and_windows_safe_key():
    assert page_folder(website_of("int:page:7"), "pages", "apply", "int:page:7") == "int.bahria.edu.pk/pages/apply__int-page-7"
    assert ":" not in raw_file_path("www.bahria.edu.pk", "pages", "x", "url:/a/b?c=1", "2026-09-29T01:02:03+05:00", 2, ".html")


def test_title_slug_rules():
    assert len(title_slug("word " * 40)) <= 60
    assert title_slug("") == "untitled"
    assert title_slug("داخلہ", "https://int.bahria.edu.pk/content/Admission-Guide.pdf") == "admission-guide"
    assert title_slug("Café & Résumé — 2026") == "cafe-resume-2026"


def test_time_is_pakistan_time_and_rendered_variant():
    assert raw_file_path("www.bahria.edu.pk", "pages", "home", "home:index", "2026-09-29T18:10:00+00:00", 3, ".html",
                         "rendered").endswith("2026-09-29_23-10__version-3.rendered.html")
