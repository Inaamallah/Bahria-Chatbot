"""A7 chunking: structure first, size second (chunk/chunker.py)."""
from __future__ import annotations

from ingestion import settings
from ingestion.chunk.chunker import campuses_in, grouping_columns, make_chunks, row_line

META = {"source_key": "page:1"}


def table(bid, header, rows, **kw):
    return {"id": bid, "type": "table", "header": header, "rows": rows, "caption": None, **kw}


def para(bid, text, **kw):
    return {"id": bid, "type": "paragraph", "text": text, **kw}


def test_short_page_is_one_chunk_and_menus_are_skipped():
    doc = {"title": "Food Gala", "blocks": [
        {"id": "b1", "type": "heading", "level": 1, "text": "Food Gala"},
        {"id": "b2", "type": "nav", "text": "Home About Contact"},
        para("b3", "Students cooked for the whole campus.")]}
    chunks, notes = make_chunks(doc, META, None, False)
    assert len(chunks) == 1
    assert chunks[0]["meta"]["recipe"] == "whole_page"
    assert chunks[0]["text"] == "Food Gala\n\nStudents cooked for the whole campus."
    assert chunks[0]["chunk_id"] == "page:1#c1"


def test_personal_data_gives_no_chunks():
    assert make_chunks({"title": "Merit list", "blocks": [para("b1", "Ali 98%")]}, META, None, True)[0] == []


def test_labels_before_tables_become_sections_and_campuses_never_mix():
    """The programme list: campus label + menu, then department label + table."""
    header = ["Program Title", "Duration", "Credit Hours"]
    filler = [[f"BS Subject {i} with a fairly long programme name", "4 Years", "130"] for i in range(30)]
    doc = {"title": "Undergraduate Programmes", "blocks": [
        para("b1", "Karachi Campus +"), {"id": "b2", "type": "nav", "text": "How to apply"},
        para("b3", "Computer Science +"), table("b4", header, [["BS Computer Science", "4 Years", "132"]] + filler[:15]),
        para("b5", "Lahore Campus +"), {"id": "b6", "type": "nav", "text": "How to apply"},
        para("b7", "Computer Science +"), table("b8", header, [["BS Artificial Intelligence", "4 Years", "136"]] + filler[15:]),
    ]}
    chunks, _ = make_chunks(doc, META, None, False)
    crumbs = [c["breadcrumb"] for c in chunks]
    assert crumbs == ["Undergraduate Programmes > Karachi Campus > Computer Science",
                      "Undergraduate Programmes > Lahore Campus > Computer Science"]
    assert "Program Title: BS Computer Science; Duration: 4 Years; Credit Hours: 132" in chunks[0]["text"]
    assert chunks[0]["meta"]["campus"] == "KHI" and chunks[1]["meta"]["campus"] == "LHR"
    assert chunks[0]["meta"]["table_rows"] == {"b4": [[1, 16]]}


def test_big_table_is_grouped_by_its_repeating_columns():
    header = ["Name", "Campus", "Department", "Designation", "Research Areas"]
    rows = [[f"Dr. Person {i}", "BUKC" if i % 2 else "BUIC_H11", f"Dept {i % 3}", "Lecturer",
             "Machine learning, data mining and computer vision"] for i in range(120)]
    assert [header[c] for c in grouping_columns(header, rows)] == ["Campus", "Department"]
    doc = {"title": "Faculty Members", "blocks": [table("b2", header, rows)]}
    chunks, notes = make_chunks(doc, META, None, False)
    assert {c["meta"]["recipe"] for c in chunks} == {"table_group"}
    assert "Faculty Members > Karachi Campus > Dept 1" in {c["breadcrumb"] for c in chunks}
    first = next(c for c in chunks if c["breadcrumb"].endswith("Karachi Campus > Dept 1"))
    assert first["meta"]["campus"] == "KHI" and first["meta"]["department"] == "Dept 1"
    assert "Campus:" not in first["text"]                     # the group is in the breadcrumb
    assert all(c["body_words"] <= settings.CHUNK_MAX_WORDS for c in chunks)
    assert any("grouped by Campus > Department" in n for n in notes)


def test_rows_are_never_cut_and_parts_are_numbered():
    header = ["Office", "Phone", "Email"]
    rows = [[f"Office number {i} of the university", f"051-92600{i:02d}", f"office{i}@bahria.edu.pk"] for i in range(80)]
    chunks, _ = make_chunks({"title": "Directory", "blocks": [table("b1", header, rows)]}, META, None, False)
    assert len(chunks) > 1
    assert chunks[0]["text"].startswith(f"Directory (part 1 of {len(chunks)})")
    covered = []
    for c in chunks:
        for first, last in c["meta"]["table_rows"]["b1"]:
            covered += list(range(first, last + 1))
        assert all(line.startswith("Office: ") for line in c["text"].split("\n\n", 1)[1].split("\n"))
    assert covered == list(range(1, 81))


def test_pdf_lines_are_joined_and_long_text_overlaps():
    lines = []
    for i in range(1, 9):
        lines.append(para(f"b{2 * i}", f"{i}.1 Rule number {i} says that students", page=i))
        lines.append(para(f"b{2 * i + 1}", "must attend classes regularly and on time. " * 12, page=i))
    doc = {"title": "Handbook", "extraction": {"text_source": "pdf_text_layer"}, "blocks": lines}
    chunks, notes = make_chunks(doc, META, None, False)
    assert any("broken PDF line" in n for n in notes)
    assert "1.1 Rule number 1 says that students must attend" in chunks[0]["text"]
    assert chunks[1]["text"].split("\n\n", 1)[1].startswith("… ")
    assert chunks[1]["meta"]["overlap_words"] > 0
    assert chunks[0]["meta"]["pdf_pages"][0] == 1
    assert all(c["body_words"] <= settings.CHUNK_MAX_WORDS for c in chunks)


def test_table_continued_on_the_next_pdf_page_is_one_table():
    header = ["District", "Hospital Name", "Address"]
    p1 = [[f"District {i // 5}", f"Hospital {i}", f"Road {i}, City"] for i in range(60)]
    p2 = [[f"District {i // 5}", f"Hospital {i}", f"Road {i}, City"] for i in range(60, 120)]
    doc = {"title": "Panel hospitals", "extraction": {"text_source": "pdf_text_layer"}, "blocks": [
        table("b1", header, p1, page=1), table("b2", p2[0], p2[1:], page=2)]}
    chunks, notes = make_chunks(doc, META, None, False)
    assert any("continued on the next PDF page" in n for n in notes)
    assert "District 12: Hospital Name: Hospital 60" in "\n".join(c["text"] for c in chunks) or any(
        c["breadcrumb"].endswith("District 12") and "Hospital 60" in c["text"] for c in chunks)


def test_table_of_contents_and_crumbs_are_skipped():
    doc = {"title": "Policy", "extraction": {"text_source": "pdf_text_layer"}, "blocks": [
        para("b1", "1. Preamble ........................ 4", page=1), para("b2", "1", page=1),
        para("b3", "This policy applies to all students.", page=2)]}
    chunks, notes = make_chunks(doc, META, None, False)
    assert chunks[0]["text"] == "Policy\n\nThis policy applies to all students."


def test_fee_rows_are_also_one_sentence_each():
    parse = {"parser": "fees", "tables_parsed": ["b2"], "facts": [
        {"_kind": "charge_row", "fee_head": "Late fee", "amount": 500, "table_block": "b2", "row_index": 1}]}
    doc = {"title": "Fees", "blocks": [para("b1", "Charges for Spring 2027."),
                                       table("b2", ["Head", "Amount"], [["Late fee", "500"]])]}
    chunks, _ = make_chunks(doc, META, parse, False)
    assert [c["kind"] for c in chunks] == ["text", "fact_sentence"]
    assert "Late fee" not in chunks[0]["text"]                 # the parsed table is the sentences
    assert chunks[1]["text"] == "Fees\n\nLate fee: PKR 500."


def test_charge_rows_without_an_amount_make_no_sentence():
    parse = {"parser": "fees", "tables_parsed": ["b2"], "facts": [
        {"_kind": "charge_row", "fee_head": "Communicating or attempting to", "amount": None, "amount_raw": "a. Cancellation of"}]}
    doc = {"title": "Handbook", "blocks": [para("b1", "Rules."), table("b2", ["Head", "Amount"], [["x", "y"]])]}
    assert [c["kind"] for c in make_chunks(doc, META, parse, False)[0]] == ["text"]


def test_a_group_lists_exactly_its_rows():
    from ingestion.chunk.chunker import row_ranges
    assert row_ranges({1, 2, 3, 7, 9, 10}) == [[1, 3], [7, 7], [9, 10]]


def test_row_line():
    assert row_line(["A", "B"], ["1", ""]) == "A: 1"
    assert row_line(["A", "B"], ["", ""]) is None
    assert row_line(["A", "B", "C"], ["Total", "Total", "Total"]) == "Total"
    assert row_line(["A"], ["1", "2"]) == "A: 1; 2"


# --- every chunk carries its own context (what, where, from which page) ---------------------------------

MERIT_TITLES = ["BAHRIA UNIVERSITY LAHORE CAMPUS", "LIST OF SELECTED CANDIDATES FOR INTERVIEW - FALL 2026", "PROGRAM: BS (AI)"]


def merit_list(rows=130):
    """Shaped like page:4983: the campus is said only in the table's own title lines."""
    return {"title": "Merit List BS(AI) - 4 Years", "blocks": [
        {"id": "b1", "type": "heading", "level": 1, "text": "Merit List BS(AI) - 4 Years"},
        table("b2", ["Merit No.", "App. No.", "Name", "Choice No."],
              [[str(i), str(700 + i), f"CANDIDATE NUMBER {i} OF THE LIST", "1"] for i in range(1, rows + 1)],
              caption=MERIT_TITLES[0], title_rows=MERIT_TITLES)]}


def test_every_part_of_a_split_table_carries_its_title_lines_and_campus():
    chunks, notes = make_chunks(merit_list(), {**META, "page_type": "merit_list"}, None, False)
    assert len(chunks) > 2
    for c in chunks:
        assert c["breadcrumb"] == "Lahore Campus > Merit List BS(AI) - 4 Years"
        assert all(line in c["text"] for line in MERIT_TITLES)      # not only part 1
        assert c["text"].count(MERIT_TITLES[0]) == 1                # and only once
        assert c["meta"]["campus"] == "LHR" and c["meta"]["campus_source"] == "table title"
        assert c["meta"]["gaps"] == []
        assert c["body_words"] <= settings.CHUNK_MAX_WORDS
    assert chunks[0]["meta"]["table_titles_repeated"] is None and chunks[1]["meta"]["table_titles_repeated"] == ["b2"]
    assert "table title lines repeated in every part of the table" in notes
    rows = sorted(r for c in chunks for r in c["meta"]["table_rows"]["b2"])
    assert rows[0][0] == 1 and rows[-1][1] == 130 and all(a[1] + 1 == b[0] for a, b in zip(rows, rows[1:]))


def test_groups_of_a_big_table_carry_its_title_lines():
    rows = [[f"Teacher {i} With A Long Name", "Lecturer", campus, dept] for campus in ("BUKC", "BULC")
            for dept in ("Computer Science", "Management Studies") for i in range(40)]
    doc = {"title": "Faculty", "blocks": [table("b1", ["Name", "Designation", "Campus", "Department"], rows,
                                                 title_rows=["Teaching staff, Fall 2026"])]}
    chunks, _ = make_chunks(doc, META, None, False)
    assert all("Teaching staff, Fall 2026" in c["text"] for c in chunks)
    assert {c["meta"]["campus_source"] for c in chunks} == {"table column"}


def test_campus_comes_from_the_sub_site_when_the_page_does_not_say():
    doc = {"title": "Vision & Mission", "blocks": [para("b1", "To be a leading university.")]}
    url = "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=1&WebsiteID=4"
    c = make_chunks(doc, {**META, "url": url}, None, False)[0][0]
    assert (c["meta"]["campus"], c["meta"]["campus_source"]) == ("LHR", "sub-site")
    assert c["text"].startswith("Lahore Campus > Vision & Mission\n")
    office = make_chunks({"title": "About", "blocks": [para("b1", "We keep in touch with graduates.")]},
                         {**META, "url": url.replace("WebsiteID=4", "websiteId=15")}, None, False)[0][0]
    assert office["breadcrumb"] == "Alumni > About" and office["meta"]["campus"] is None
    assert office["meta"]["campus_source"] == "not stated" and office["meta"]["gaps"] == []


def test_nearest_source_wins_and_a_bare_city_is_not_a_campus():
    assert campuses_in("Sector E-8, Islamabad") == ["E8"]
    assert campuses_in("Bahria University, Islamabad") == []            # the head office address
    assert campuses_in("Delays in diagnosis at a hospital in Karachi") == []
    assert campuses_in("Bahria University Karachi Campus") == ["KHI"]
    assert campuses_in("Department of Professional Psychology") == []
    assert campuses_in("Programmes Offered Islamabad Lahore Campus Karachi") == ["KHI", "LHR", "ISB"]
    doc = {"title": "Honours list", "blocks": [
        {"id": "b1", "type": "heading", "level": 2, "text": "Karachi Campus"}, para("b2", "Ali Khan, BS (CS)")]}
    url = "https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=1&WebsiteID=4"
    c = make_chunks(doc, {**META, "url": url}, None, False)[0][0]
    assert (c["meta"]["campus"], c["meta"]["campus_source"]) == ("KHI", "heading")


def test_a_page_with_no_title_is_named_by_the_links_to_it():
    doc = {"title": "Bahria University", "blocks": [para("b1", "Applicant 1, applicant 2.")]}
    links = {"texts": ["Click here", "MBBS 1st Merit List (download here)"],
             "from_urls": ["https://www.bahria.edu.pk/page/PageTemplate4?pageContentId=9&WebsiteID=4"]}
    c = make_chunks(doc, META, None, False, links)[0][0]
    assert c["breadcrumb"] == "MBBS 1st Merit List" and c["meta"]["title_from"] == "link text"
    # linked only from Lahore's pages: said in words, but not proof enough to fill the campus label
    assert c["meta"]["campus"] is None and c["meta"]["linked_from_campus"] == "LHR"
    assert "Linked from the Lahore Campus pages of the website." in c["text"]
    home = make_chunks(doc, META, None, False, {"texts": ["www.bahria.edu.pk", "Offered Programmes"]})[0][0]
    assert home["breadcrumb"] == "Bahria University" and home["meta"]["gaps"] == []
    nameless = make_chunks({"title": None, "blocks": [para("b1", "Some text.")]}, META, None, False)[0][0]
    assert nameless["meta"]["gaps"] == ["no page title"]


def test_gaps_name_what_a_chunk_lacks():
    doc = {"title": "Merit list", "blocks": [table("b1", ["", "", ""], [["1", "718", "Ali"], ["2", "724", "Sara"]])]}
    c = make_chunks(doc, {**META, "page_type": "merit_list", "terms": []}, None, False)[0][0]
    assert c["meta"]["gaps"] == ["table rows without column names", "no term or year"]
    pairs = {"title": "Dr. A", "blocks": [table("b1", ["", ""], [["Email", "a@bahria.edu.pk"], ["Phone", "123"]])]}
    assert make_chunks(pairs, META, None, False)[0][0]["meta"]["gaps"] == []      # label and value need no names


def test_embeddings_are_written_in_the_forms_pgvector_reads():
    from ingestion.embed.embedder import as_sparse_vector, as_vector
    assert as_vector([0.5, -0.25]) == "[0.500000,-0.250000]"
    assert as_sparse_vector({906: 0.4, 4: 0.21, 7: 0.0}) == "{5:0.21000,907:0.40000}/250002"      # counts from 1; zeros left out
