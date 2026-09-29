"""Output 2 (typed fact rows, guide §6.8): what the fact parsers produce."""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, model_validator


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


class OfferingRow(BaseModel):
    """One programme at one campus, from a programme list (Undergraduate / Graduate / Doctorate)."""
    programme_label_raw: str
    level: Optional[str]                             # undergraduate | graduate | doctorate
    campus: Optional[str]
    campus_label_raw: Optional[str]
    department: Optional[str]
    duration_years: Optional[float]
    credit_hours: Optional[int]
    roadmap_id: Optional[int]
    detail_url: Optional[str]
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)


class EligibilityRow(BaseModel):
    """One minimum requirement from a programme detail page ("Minimum 50% marks in HSSC ...")."""
    programme_label_raw: Optional[str]
    roadmap_id: Optional[int]
    qualification: str                               # the requirement as written
    minimum_percent: Optional[float]
    note: Optional[str]
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)


class FacultyRow(BaseModel):
    name: str
    normalised_name: str
    designation: Optional[str]
    department: Optional[str]
    campus: Optional[str]
    campus_label_raw: Optional[str]
    profile_url: Optional[str]
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)


class ContactRow(BaseModel):
    """An office's or campus's phone, email or address (no person names are kept)."""
    office: Optional[str]
    campus: Optional[str]
    campus_label_raw: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    address: Optional[str]
    source_key: str
    table_block: str
    row_index: int
    flags: list[str] = Field(default_factory=list)
