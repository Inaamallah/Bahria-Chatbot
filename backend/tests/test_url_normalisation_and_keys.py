"""URL normalisation (never queue the same page twice) and canonical keys (guide §6.4)."""
from __future__ import annotations

import pytest

from data_collection.crawling.page_keys import canonical_key, fetchable_url, normalise_url

B = "https://www.bahria.edu.pk"


@pytest.mark.parametrize("a,b", [
    (f"{B}/page/PageTemplate4?pageContentId=4666&websiteId=1", f"{B}/page/pagetemplate4?pagecontentid=4666"),
    (f"{B}/page/PageTemplate4?pageContentId=4666&WebsiteID=1", f"{B}/page/pagetemplate4?PageContentId=4666"),
    (f"http://www.bahria.edu.pk/Home/Faculty", f"{B}/home/faculty/"),
    (f"{B}/Home/AcademicRoadmap?programType=UnderGraduate&utm_source=fb&fbclid=abc#list",
     f"{B}/home/academicroadmap?programtype=UnderGraduate"),
    (f"{B}//home//index", f"{B}/home/index"),
    (f"{B}:443/x?b=2&a=1", f"{B}/x?a=1&b=2"),
])
def test_same_page_same_normalised_url(a, b):
    assert normalise_url(a) == normalise_url(b)


@pytest.mark.parametrize("a,b", [
    (f"{B}/Home/AcademicRoadmap?programType=UnderGraduate", f"{B}/Home/AcademicRoadmap?programType=Graduate"),
    (f"{B}/page/PageTemplate4?pageContentId=1", f"{B}/page/PageTemplate4?pageContentId=10"),
    (f"{B}/page/RedirectToPageTemplate?pageContentId=8895", f"{B}/page/PageTemplate4?pageContentId=8895"),
])
def test_different_pages_stay_different(a, b):
    assert normalise_url(a) != normalise_url(b)


def test_parameter_values_keep_their_case_names_do_not():
    assert normalise_url(f"{B}/Home/AcademicRoadmap?ProgramType=UnderGraduate") == \
        f"{B}/home/academicroadmap?programtype=UnderGraduate"


@pytest.mark.parametrize("url", ["mailto:a@bahria.edu.pk", "javascript:void(0)", "tel:123", "ftp://x/y", ""])
def test_not_web_urls(url):
    assert normalise_url(url) is None


def test_relative_links_resolve_against_the_page():
    assert normalise_url("../Downloads/a.PDF", f"{B}/content/images/x.html") == f"{B}/content/downloads/a.pdf"
    assert fetchable_url("/page/PageTemplate4?pageContentId=1&websiteId=1#top", B + "/home/index") == \
        f"{B}/page/PageTemplate4?pageContentId=1&websiteId=1"


@pytest.mark.parametrize("final_url,key", [
    (f"{B}/page/PageTemplate4?pageContentId=5546&websiteId=1", "page:5546"),       # 8895 redirects here
    (f"{B}/page/PageTemplate5?pageContentId=2113&websiteId=1", "page:2113"),
    (f"{B}/home/index", "home:index"), (f"{B}/", "home:index"),
    (f"{B}/home/campus?campus=Karachi", "campus:karachi"),
    (f"{B}/page/DownloadsPage?websiteId=1&downloadContentId=1", "downloads:1"),
    ("https://int.bahria.edu.pk/page/PageTemplate4?pageContentId=7", "int:page:7"),
    (f"{B}/content/Downloads/Admission-Policy.pdf", "file:admission-policy"),
])
def test_canonical_keys_from_the_final_url(final_url, key):
    assert canonical_key(final_url) == key


def test_normalised_urls_of_one_page_give_one_key():
    urls = [f"{B}/page/PageTemplate4?pageContentId=4666&websiteId=1", f"{B}/page/pagetemplate4?PAGECONTENTID=4666",
            f"{B}/page/PageTemplate1?pageContentId=4666&WebsiteID=1&utm_campaign=x"]
    assert {canonical_key(normalise_url(u)) for u in urls} == {"page:4666"}
