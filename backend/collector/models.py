"""Output 1 (extracted document, §6.6) and Output 2 (typed fact rows, §6.8)."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator


# --- Output 1 ---------------------------------------------------------------

class Source(BaseModel):
    url: str
    final_url: Optional[str]
    canonical_key: str
    content_type: str
    fetched_at: Optional[str]
    raw_snapshot: Optional[str]


class Extraction(BaseModel):
    method: str                 # template:bu_standard | fallback:trafilatura | pdf:pymupdf | image:tesseract ...
    text_source: str            # html | pdf_text_layer | ocr
    ocr: bool = False
    content_hash: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class ExtractedDoc(BaseModel):
    """Every file becomes this same document. Numbers are still text here.

    Block types: heading, paragraph, list, nav, table, ocr_line.
    Blocks are plain dicts: {"id", "type", "text" | "items" | header/rows, ...}.
    """
    doc_id: str
    source: Source
    extraction: Extraction
    title: Optional[str]
    language: Optional[str]
    blocks: list[dict[str, Any]]
    warnings: list[str] = Field(default_factory=list)


# --- Output 2 ---------------------------------------------------------------

class FeeRow(BaseModel):
    """One programme row of a fee table (Appendix B, plus raw cells for audit)."""
    programme: Optional[str]                 # name after the alias table, or None if unknown
    programme_id: Optional[int] = None
    programme_label_raw: str
    section: Optional[str] = None            # e.g. "Undergraduate Programs" row above it
    campus_codes: list[str]
    campus_label_raw: str = ""
    duration_years: Optional[float]
    per_credit_hour: Optional[int]
    first_sem_credit_hours: Optional[int]
    first_sem_tuition: Optional[int]
    misc_per_semester: Optional[int]
    total_per_semester: Optional[int]
    terms: list[str]
    source_key: str
    table_block: str
    row_index: int
    raw: dict[str, str]                      # field -> cell text as extracted
    flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def checks(self):
        if None not in (self.per_credit_hour, self.first_sem_credit_hours, self.first_sem_tuition):
            if self.per_credit_hour * self.first_sem_credit_hours != self.first_sem_tuition:
                self.flags.append("tuition_maths_mismatch")
        if None not in (self.first_sem_tuition, self.total_per_semester):
            if self.first_sem_tuition + (self.misc_per_semester or 0) != self.total_per_semester:
                self.flags.append("total_maths_mismatch")
        if not self.campus_codes:
            self.flags.append("campus_missing")
        if self.misc_per_semester is None:
            self.flags.append("misc_empty")
        for f in ("per_credit_hour", "first_sem_credit_hours", "first_sem_tuition", "total_per_semester"):
            if getattr(self, f) is None:
                self.flags.append(f"{f}_missing")
        return self


class ChargeRow(BaseModel):
    """Other charges (fee head -> amount), e.g. admission / allied charges tables."""
    fee_head: str
    amount: Optional[int]
    amount_raw: str
    extra: dict[str, str] = Field(default_factory=dict)
    split_from_multiline: bool = False
    terms: list[str]
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)


class DateFact(BaseModel):
    dates: list[str] = Field(default_factory=list)   # ISO dates
    date_kind: str = "none"                          # single | list | range | none
    status: str = "none"                             # confirmed | tentative | tbd | none | unparsed
    qualifier: Optional[str] = None                  # with_effect_from | onwards | deadline ...
    year_known: bool = True
    weekday_raw: Optional[str] = None
    raw_text: str = ""


class CalendarRow(BaseModel):
    campus: Optional[str]
    campus_label_raw: Optional[str]
    section: Optional[str]
    term: Optional[str]
    activity: str
    date: DateFact
    timing: str                                      # past | upcoming | ongoing | unknown
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)


class AdmissionPlanRow(BaseModel):
    programme: Optional[str]
    term: Optional[str]
    campus: Optional[str]
    campus_label_raw: Optional[str]
    caption_raw: Optional[str]
    activity: str
    date: DateFact
    day_raw: Optional[str] = None
    weekday_check: Optional[str] = None              # pass | fail | n/a
    timing: str = "unknown"
    extra: dict[str, str] = Field(default_factory=dict)
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)
