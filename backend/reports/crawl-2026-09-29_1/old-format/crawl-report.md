# Crawl report · run 1 (full-sweep)

2026-09-29 12:26 PKT · status **stopped** · page limit reached (200); 2126 URLs still queued

## 1 Summary

- Time taken: 0:38:56
- Requests: 391 (242 plain, 149 browser)
- Pages new / changed / unchanged / failed / skipped: 179 / 0 / 0 / 6 / 0
- Pages and files seen: 198
- URLs downloaded more than once: 0
- Data downloaded: 361.5 MB · average response 2766 ms (median 960 ms)
- MinIO: 212 files, 330.6 MB
- PostgreSQL rows: page 198, page_url 228, page_version 184, link 3,957, crawl_run 1, fetch_log 391, alert 34, alias 25, programme 127, block_repetition 1,181, fee_row 0, allied_charge 8, calendar_event 249, offering 384, eligibility_rule 0, faculty_member 1,042, contact 40

| severity | alert | count | example |
|---|---|---|---|
| warning | unknown_layout | 5 | Unknown layout (no template rule): div.contentpage \| div.container-fluid \| div.content_container — first seen on url:/page/jobspage?jobcontentid=1 |
| warning | page_limit_hit | 1 | The run stopped at the page limit (200); 2126 URLs were still queued. |
| info | new_important_page | 17 | New academic_calendar page: Academic Calendar Fall 2026 - Summer 2027 |
| info | pii_blocked_page | 10 | Personal data: © ANNUAL (177 enrolment-number patterns) |
| info | redirect_to_different_page | 1 | page:8895 redirects to page:5546 |

## 2 Coverage

**By website:** www.bahria.edu.pk 197, int.bahria.edu.pk 1

**By page type:** general 146, merit_list 9, programme_catalogue 6, image 5, fee_structure 3, scholarship 3, faculty_directory 3, contact 3, news_event 2, policy_document 2, admission_plan 1, academic_calendar 1

**By status:** active 198

**Files by type:** PDF 118, HTML 75, image 5

**By fetch outcome:** ok 198

**Pages that needed JavaScript:** 25 (24 rendered)

**Fallback by layout:**

| layout | pages | examples |
|---|---|---|
| div.homepage \| div.container-fluid \| div.content_container | 10 | page:8108, page:8109, page:8110, page:8111 |
| div.homepage \| div.content_container | 7 | url:/alumni, url:/home/qa, campus:islamabad, campus:lahore |
| div.homepage \| div.content_container \| div#announcementPopup | 6 | home:index, campus:islamabad-h11, campus:karachi, campus:karachi-ipp |
| div.contentpage \| div.container-fluid \| div.content_container | 2 | url:/page/jobspage?jobcontentid=1, url:/page/tenderspage?tendercontentid=1 |
| form#form1 | 1 | int:home:index |

**Redirects to a different page ID:** 1 — page:8895 redirects to page:5546
**Duplicates stored as aliases:** 14 · **pii_blocked:** 10

## 3 Key pages checklist

| page | expected | result | found |
|---|---|---|---|
| Current fee structure page | classified fee_structure, about 46 rows | partly | page:5659 'Open & Distance Learning (ODL)' · 0 fee rows · term None · 3 fee_structure page(s) in all: page:5659 (0), int:home:index (0), file:6dcd82fd-6829-4702-885a-66b95189feb5 (0) |
| Current admission plan | reached through a redirect (e.g. 8895 -> page:5546) | found | RedirectToPageTemplate 8895 -> page:5546 · admission_plan pages: page:5546 'ADMISSION PLAN - SPRING 2027' |
| Academic calendar | classified academic_calendar | found | page:3172 'Academic Calendar Fall 2026 - Summer 2027' (245 events) |
| Programme lists | Undergraduate, Graduate and Doctorate lists, plus their roadmapId detail pages | partly | 3 list page(s): url:/home/academicroadmap?programtype=Doctorate, url:/home/academicroadmap?programtype=Graduate, url:/home/academicroadmap?programtype=UnderGraduate · 0 programme detail page(s) |
| Faculty directory | found | found | faculty:index found · 1042 faculty_member rows · 0 profile page(s) fetched |
| Campus pages | one for each of the 7 campuses | found | 7: campus:islamabad, campus:islamabad-h11, campus:islamabad-hs, campus:karachi, campus:karachi-hs, campus:karachi-ipp, campus:lahore |
| Downloads page | its 140+ files found | found | downloads:1 found · 157 links on it (follow 150, blocked 7) · 24 page(s)/file(s) first found there |
| International pages | pages on int.bahria.edu.pk found | found | 1 page(s) on int.bahria.edu.pk |
| Library page | handled by the fallback, with an alert | NOT FOUND | not found |

## 4 Not fetched, by reason

| reason | URLs | links | examples |
|---|---|---|---|
| not a web link (mailto:, tel:, javascript:) | 182 | 264 | mailto:ddacademics.bukc@bahria.edu.pk; javascript:WebForm_DoPostBackWithOptions(new WebForm_PostBackOptions("ctl285", "", false, "", "view_details.aspx?ID=5202026123300PM", false, true)); javascript:WebForm_DoPostBackWithOptions(new WebForm_PostBackOptions("ctl225", "", false, "", "view_details.aspx?ID=814202633256PM", false, true)) |
| other *.bahria.edu.pk subdomain | 59 | 96 | https://bahria.edu.pk/page/pagetemplate4?pagecontentid=6869; https://lpdc.bahria.edu.pk/blog-details.php?news_id=18; https://bahria.edu.pk/page/pagetemplate4?pagecontentid=8302 |
| external website | 37 | 58 | https://en.wikipedia.org/wiki/dengue; https://en.wikipedia.org/wiki/long-term_effects_of_alcohol_consumption; https://www.ntaskmanager.com/blog/agile-benefits |
| blocked (portal, logins, webmail, heyzine, social media, YouTube) | 33 | 526 | https://www.linkedin.com/in/farrukh-khalid-siddiqui-ciscp-mba-408b7428; https://heyzine.com/flip-book/588bc9a8a6.html; https://www.linkedin.com/in/mirza-faizan-baig-hrod |
| video / audio | 2 | 3 | https://www.bahria.edu.pk/content/videos/mainadvancement.mp4; https://www.bahria.edu.pk/content/videos/advancement.mp4 |
| login / logout link | 1 | 11 | https://cms.bahria.edu.pk/logins/alumni |

Other subdomains: bahria.edu.pk (25), lpdc.bahria.edu.pk (17), archive.bahria.edu.pk (11), scholarships.bahria.edu.pk (3), jobs.bahria.edu.pk (1), bic.bahria.edu.pk (1), corecf.bahria.edu.pk (1)

## 5 Errors

**no page recorded** (6): https://www.bahria.edu.pk/page/PageTemplate5?pageContentId=2113&websiteId=1 (from home:index); https://www.bahria.edu.pk/page/PageTemplate5?pageContentId=2114&websiteId=1 (from home:index); https://www.bahria.edu.pk/page/RedirectToPageTemplate?pageContentId=2120&websiteId=1 (from home:index); https://www.bahria.edu.pk/page/RedirectToPageTemplate?pageContentId=2122&websiteId=1 (from home:index); https://www.bahria.edu.pk/page/RedirectToPageTemplate?pageContentId=2123&websiteId=1 (from home:index); https://www.bahria.edu.pk/page/RedirectToPageTemplate?pageContentId=2124&websiteId=1 (from home:index)

## 6 Validation flags

Page outcomes: PASS 113, PASS WITH FLAG 63, (not validated) 5, QUARANTINE 3

| table | reason | rows | example |
|---|---|---|---|
| allied_charge | not_a_number:Members | 3 | file:6dcd82fd-6829-4702-885a-66b95189feb5 |
| allied_charge | not_a_number:c. Letter of Warning. | 1 | file:6dcd82fd-6829-4702-885a-66b95189feb5 |
| allied_charge | multiline_cells_do_not_line_up: col0=3, col1=4 | 1 | file:6dcd82fd-6829-4702-885a-66b95189feb5 |
| allied_charge | not_a_number:a. Cancellation of | 1 | file:6dcd82fd-6829-4702-885a-66b95189feb5 |
| allied_charge | not_a_number:relevant paper. | 1 | file:6dcd82fd-6829-4702-885a-66b95189feb5 |
| calendar_event | term_missing | 11 | page:3172 |
| calendar_event | campus_missing | 11 | page:3172 |
| calendar_event | date_unparsed | 5 | page:3172 |
| faculty_member | campus_missing | 1 | page:2111 |

## 7 How was this found?

(Search any page in the HTML report.)

- page:5546: home:index → page:5546
- page:3172: home:index → page:3172
- faculty:index: home:index → faculty:index
- downloads:1: home:index → downloads:1

## 8 Problems and suggestions

| rank | problem | suggestion |
|---|---|---|
| 1 | Key page partly: Current fee structure page — page:5659 'Open & Distance Learning (ODL)' · 0 fee rows · term None · 3 fee_structure page(s) in all: page:5659 (0), int:home:index (0), file:6dcd82fd-6829-4702-885a-66b95189feb5 (0) | Check the key-pages section; if the page moved, confirm its new link. |
| 1 | 12 fee/date row flag(s) that would need a human (maths, ranges, unreadable numbers or dates) | See section 6; each row lists its reason. |
| 1 | 1 fee/calendar/admission page(s) read by the fallback, not a template rule | Write a template rule for their layout (section 2). |
| 2 | Key page partly: Programme lists — 3 list page(s): url:/home/academicroadmap?programtype=Doctorate, url:/home/academicroadmap?programtype=Graduate, url:/home/academicroadmap?programtype=UnderGraduate · 0 programme detail page(s) | Check the key-pages section; if the page moved, confirm its new link. |
| 2 | Key page not found: Library page — not found | Check the key-pages section; if the page moved, confirm its new link. |
| 2 | 6 linked URL(s) failed: no page recorded | See section 5; re-crawl with crawl --url later if it was a server problem. |
| 2 | 26 page(s) in 5 layout(s) had no template rule (fallback used) | Add template rules for the biggest layouts first (section 2). |
| 2 | Not tested on 1 page(s): ocrmypdf_failed: \Users\staff\AppData\Local\Temp\tmplvgb24km\out.pdf | Install the missing tool (see the backend README). |
| 3 | 14 page(s) have exactly the same main content as another page (stored as aliases) | Usually empty or template pages; see section 2. |

## Scope and gaps

- Scope (set 29 Sep 2026): data collection only. Chunking, embeddings, publishing, quarantine/approval, scheduled lanes and everything for the chatbot are not part of this run.
- Validation runs as flags only: each row's outcome and reasons are stored; nothing is held back. The label QUARANTINE means 'serious flag'.
- Page status (orphan / removed) is only updated after a complete full sweep; a run stopped by a limit changes none.
- Links from a page are collected from the whole page (header, main, footer), from PDFs and from rendered pages; extraction still keeps only the main content.
