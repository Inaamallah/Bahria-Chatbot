"""The code checks on a written answer (guide §8.6, the ones that need no AI).

  citations   every sentence of an answer must cite a source [S#], and only sources that exist,
  numbers     every number the writer typed must be in a source the sentence cites
              (any source, when the writer says the sources do not answer),
  links       every link must be a Bahria University link that appears in the sources.
Each check returns plain-English problems; they are sent back to the writer for its one rewrite.
The claim judge (an AI comparing each sentence with its cited chunk) is not built yet.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from ingestion import settings

CITATION_RE = re.compile(r"\[(S\d+(?:\s*,\s*S?\d+)*)\]")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
URL_RE = re.compile(r"https?://[^\s<>\"'\])]+")
SENTENCE_END_RE = re.compile(r"(?<=[.!?۔؟])\s+")
# a word that ends in a full stop without ending the sentence: titles, "e.g.", "vs.", "Ext.", or one capital letter (an initial)
SHORT_FORM_END_RE = re.compile(r"(?:^|[\s(\[\"'])(?:dr|prof|mr|mrs|ms|engr|lt|col|maj|capt|gen|vs|ext|fig|approx|dept|e\.g|i\.e|(?-i:[A-Z]))\.$",
                               re.IGNORECASE)
URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MIN_WORDS_NEEDING_A_CITATION = 4     # shorter lines are labels such as "Fees:"


def cited_numbers(text: str) -> list[int]:
    """The source numbers cited in a text, e.g. "[S1, S3]" -> [1, 3]."""
    return [int(n) for group in CITATION_RE.findall(text) for n in re.findall(r"\d+", group)]


def numbers_in(text: str) -> set[str]:
    """The numbers in a text, written one way: Urdu digits as 0-9, no thousands commas, no leading zeros."""
    text = URL_RE.sub(" ", CITATION_RE.sub(" ", text.translate(URDU_DIGITS)))
    found = set()
    for n in NUMBER_RE.findall(text):
        n = n.replace(",", "")
        whole, dot, rest = n.partition(".")
        found.add((whole.lstrip("0") or "0") + dot + rest)
    return found


def ends_with_short_form(text: str) -> bool:
    """True when a full stop after the last word does not end a sentence: "Dr.", "Prof.", "e.g." or an initial ("M.")."""
    return bool(SHORT_FORM_END_RE.search(text.rstrip()))


def sentences(answer: str) -> list[str]:
    """The answer cut into sentences. A citation written after the full stop stays with its sentence, and a
    full stop after a title or an initial ("led by Dr. Ahmed [S1].") does not end one."""
    out: list[str] = []
    for line in answer.splitlines():
        first_of_line = True
        for part in SENTENCE_END_RE.split(line.strip()):
            if not part:
                continue
            citation_only = bool(CITATION_RE.fullmatch(part.split()[0])) and not CITATION_RE.sub("", part).strip(" .۔")
            if out and (citation_only or (not first_of_line and ends_with_short_form(out[-1]))):
                out[-1] += " " + part
            else:
                out.append(part)
            first_of_line = False
    return out


def _link(url: str) -> str:
    return url.rstrip(".,;:!?۔").rstrip("/").lower()


def check_generated_answer(answer: str, found_answer: bool, sources: list) -> list[str]:
    """Problems with the answer; an empty list means it passed. `sources` are the numbered Source objects."""
    problems: list[str] = []
    if not answer.strip():
        return ["The answer is empty."]
    by_number = {s.number: s for s in sources}
    all_numbers = set().union(*(numbers_in(s.text) for s in sources)) if sources else set()

    for sentence in sentences(answer):
        cited = cited_numbers(sentence)
        missing = sorted({n for n in cited if n not in by_number})
        if missing:
            problems.append(f"\"{sentence}\" cites {', '.join(f'S{n}' for n in missing)}, which is not a source.")
        words = len(CITATION_RE.sub("", sentence).split())
        if found_answer and not cited and words >= MIN_WORDS_NEEDING_A_CITATION:
            problems.append(f"\"{sentence}\" has no citation [S#].")
        allowed = (set().union(*(numbers_in(by_number[n].text) for n in cited if n in by_number))
                   if cited else all_numbers)
        typed = sorted(numbers_in(sentence) - allowed)
        if typed:
            where = "the source it cites" if cited else "any source"
            problems.append(f"\"{sentence}\" has {', '.join(typed)}, which is not in {where}. "
                            "Copy numbers exactly as the source writes them.")

    allowed_links = {_link(settings.GENERATOR_HELP_URL)}
    for s in sources:
        allowed_links.update(_link(u) for u in [s.url or "", *URL_RE.findall(s.text)] if u)
    for url in URL_RE.findall(answer):
        host = urlsplit(url).hostname or ""
        if not settings.BAHRIA_DOMAIN_RE.search(host) or _link(url) not in allowed_links:
            problems.append(f"The link {url} is not a Bahria University link from the sources.")
    return problems
