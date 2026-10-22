# DeepEval metrics: retrieval-results-2026-10-20_1255.json

Judge: `claude:sonnet`. A question passes a metric at 0.5 or above.

Retrieval run: {"at": "2026-10-20T12:55:49", "questions": 97, "top": 8, "ai_rewrite": true, "rerank": false, "only_approved": false, "embedded_chunks": 13035, "total_chunks": 13035}

- **Contextual recall**: share of the expected answer that the retrieved chunks support.
- **Contextual precision**: whether the chunks useful for the expected answer are ranked at the top.

## Overall

| | questions | contextual recall | contextual precision |
|---|---:|---:|---:|
| all | 97 | 0.80 (79/97 pass) | 0.61 (63/97 pass) |

## By question type

| | questions | contextual recall | contextual precision |
|---|---:|---:|---:|
| factual | 52 | 0.81 (42/52 pass) | 0.63 (34/52 pass) |
| how-to | 10 | 1.00 (10/10 pass) | 0.65 (8/10 pass) |
| reasoning | 11 | 0.82 (9/11 pass) | 0.63 (8/11 pass) |
| yes/no | 24 | 0.71 (18/24 pass) | 0.55 (13/24 pass) |

## Compared with the other judges

Questions scored by this judge and the other one. r = recall, p = precision.

### claude vs groq (13 questions)

| | claude | groq |
|---|---:|---:|
| contextual recall | 0.69 | 0.69 |
| contextual precision | 0.63 | 0.60 |

- **q_002** r 0.00 vs 0.5, p 0.6429 vs 0.6429: is the eye anatomy part of first year BDS module 3 at the karachi dental college?
- **q_007** r 0.00 vs 0.0, p 0.3333 vs 0.0: when is the shipping operations class for BS maritime business 6th semester?
- **q_013** r 1.00 vs 0.5, p 1.0 vs 1.0: can i pick chinese or french as an elective in the maritime program?

### claude vs gemini (5 questions)

| | claude | gemini |
|---|---:|---:|
| contextual recall | 0.60 | 0.60 |
| contextual precision | 0.58 | 0.67 |

No question differs by 0.3 or more.

## Lowest recall (up to 20)

- **q_004** recall 0.00, precision 0.00: 2nd year mbbs karachi gut module - do we cover glycolysis and the krebs cycle?  
  The score is 0.00 because the single sentence in the expected output, describing Module IV A's coverage of glycolysis, TCA cycle, gluconeogenesis, and the HMP shunt, has no basis in the retrieval context. All nodes in the retrieval context consist solely of Bahria University merit list entries (names, roll numbers, percentages), with no mention of Module IV A, GIT & Carbohydrate Metabolism, or any of the specific biochemical pathways named in the expected output.
- **q_006** recall 0.00, precision 0.00: bahria dental karachi first BDS merit list 2025-26 what score did position 1389 have  
  The score is 0.00 because the single sentence in the expected output, naming Hafeez U Rehman, candidate 538238, score 86.78013636, and list date 03-Feb-26, cannot be attributed to any node in retrieval context. The nodes contain different candidates and score ranges (e.g. node 1 covers candidates 3167-3180 with scores ~82.08-82.13, and node 7 covers candidates 1679-1692 with scores ~85.97-85.99), with no node matching this name, candidate number, or score.
- **q_025** recall 0.00, precision 0.00: is there a blockchain elective for engineering students?  
  The score is 0.00 because the expected output sentence (1) claims a course 'CEN 429 Introduction to Block Chain Technologies' with 3 credit hours and no prerequisite, but no node in the retrieval context supports this. The nodes instead reference 'CSC 404; Subject: Blockchain Technologies' (1st and 2nd nodes) and 'ISC 748 Blockchain Essentials' (3rd node), none of which match the course code, title, or prerequisite details asserted in the expected output.
- **q_031** recall 0.00, precision 0.00: does the 8th semester neuro clinical practice in physical therapy cover hip and groin pain screening?  
  The score is 0.00 because the single sentence in the expected output, which asserts that the material covers screening of the lower quadrant (buttock, hip, groin, thigh, and leg), finds no support in any node in the retrieval context. The available nodes only describe unrelated systems review categories such as 'CARDIOVASCULAR AND PULMONARY SYSTEMS', 'INTEGUMENTARY SYSTEM', 'MUSCULOSKELETAL SYSTEM', and 'NEUROLOGICAL SYSTEM', none of which address a lower quadrant screen or mention buttock, hip, groin, thigh, or leg screening. Since there is no node content attributable to this claim, the sentence is entirely unsupported, resulting in a contextual recall score of 0.00.
- **q_042** recall 0.00, precision 0.00: how many people attended the ob/gyn workshop at pns shifa  
  The score is 0.00 because none of the sentence's key facts are attributable to the retrieval context nodes. The single sentence in the expected output claims '67 participants, 30-31 August 2024, for MCPS and FCPS residents,' but the nodes in retrieval context only cover MBBS merit lists and descriptions of PNS Shifa departments and teaching hospital status, with general mentions of MCPS/FCPS training rather than this specific event, date, or participant count. Since no node supports any part of the sentence, there are no supportive reasons, resulting in a score of 0.00.
- **q_052** recall 0.00, precision 0.00: lahore campus fall 2026 - last day to apply and when classes begin  
  The score is 0.00 because sentence 1, which states admissions close 3 Sep 2026 and classes start 31 Aug 2026 (weekend classes 28 Aug 2026), has no support in the retrieval context. The node(s) in retrieval context only contain Fall 2026 merit/interview list details, specifically an 'INTERVIEW DATE: 10 September 2026' and 'INTERVIEW TIME: 09:00 AM - 12:00 PM', with no mention of admissions deadlines or class start dates. Since none of the dates or facts in the expected output appear anywhere in the retrieval context, there is no attributable overlap, resulting in a contextual recall score of 0.00.
- **q_054** recall 0.00, precision 0.00: computer engineering karachi final semester how many credit hours  
  The score is 0.00 because none of the nodes in retrieval context support the sentence describing 16 credit hours with courses Project-II, CEDE-III, CEDE-IV, MDEE-II, Social Science Elective-II, and Seerah-II; the available nodes instead cover unrelated topics like PhD Electrical Engineering, BEE, MS Electrical Engineering, BS-Biotechnology, Vision & Mission, and a laptop merit list, none of which reference these course codes or the credit total.
- **q_076** recall 0.00, precision 0.00: is bahria's phd in law focused on commercial law?  
  The score is 0.00 because the single sentence in the expected output cannot be attributed to any node in the retrieval context. The claim that the university 'studies law in the commercial world with specialist commercial and industrial topics' is not supported: the 4th node merely lists 'Law' among many other disciplines offered, with no mention of commercial or industrial specialization, and the 2nd node discusses commercialization of engineering products and services rather than law studies. Since no node in the retrieval context contains information backing this specific claim, there are no supportive reasons, resulting in a recall score of 0.00.
- **q_081** recall 0.00, precision 0.00: software engineering last semester, how many credits are left  
  The score is 0.00 because the single sentence in the expected output, stating that '14 credit hours' comprise 'Final Year Project II, Engineering Electives IV and V, MDEE-II', finds no support in any of the retrieval context nodes. None of the nodes (covering PhD Software Engineering structure in the 1st, 2nd, 4th, and 6th nodes, BSE/Department of Software Engineering core courses in the 3rd and 5th nodes, and MS Software Engineering course listings in the 7th node) mention this credit hour total or these specific course names, so there is no attributable basis for the claim.
- **q_089** recall 0.00, precision 0.00: who wrote about fluoride being harmful in the bahria medical journal  
  The score is 0.00 because the single sentence in the expected output attributing 'Keep Away from Fluoride: A Toxin for Human Health' to Dr. Inayat Hussain Thaver cannot be matched to any node in the retrieval context. The context contains publication lists for other faculty members and fluoride-related content in the 1st and 5th nodes, but none of these nodes mention Dr. Inayat Hussain Thaver or this specific publication title, leaving the sentence entirely unsupported.
- **q_090** recall 0.00, precision 0.00: which islamabad teacher presented on spotting plant diseases with deep learning  
  The score is 0.00 because sentence 1, which attributes a specific publication ('Image Based Plant Disease Detection - A deep Learning Approach' by Dr. Muhammad Asfand-e-Yar at Intellisys, Amsterdam) to the author, finds no matching node in the retrieval context. The nodes instead cover unrelated topics such as LPDC training sessions, faculty lists, environment/health policy clauses, and journal publications by a different author, Dr. Syed Muhammad Usman, so none of them support this specific person or conference paper.
- **q_030** recall 0.00, precision 0.12: when were single use plastics supposed to get banned on campus  
  The score is 0.00 because sentence 1, stating Phase 4's dates as '15 Feb - 15 April 2024', has no supporting node in the retrieval context. While the last node in the retrieval context does mention 'Phases: 4; Implementation' along with a Campaign Aim and Overall Objective, it does not specify any date range for this phase, so the specific dates '15 Feb - 15 April 2024' cannot be attributed to any node.
- **q_029** recall 0.00, precision 0.17: engineering management masters h-11, what's in semester 2  
  The score is 0.00 because sentence 1, which claims EMG 601, EMG 604, and an 'Elective-1' course together total 9 credits, cannot be attributed to the retrieval context. While node 6 does support the course titles for EMG 601 (Engineering Project Management) and EMG 604 (Quality Engineering), no node pairs these with an 'Elective-1' course, and the 9-credit total found in node 3 applies to a different semester's courses (EMG 500, EMG 501, ESC 701), not to EMG 601/EMG 604. Since the specific grouping and credit total in the expected output are not supported by any node, there are no supportive reasons, resulting in a score of 0.00.
- **q_020** recall 0.00, precision 0.23: if i already passed a course at another uni do i have to take it again?  
  The score is 0.00 because the single statement in the expected output ('No. Under Transfer of Credit, a course completed at an HEC-recognised university is credited and need not be repeated.') is entirely unsupported. The retrieval context's nodes (clause 1.24.1 on CGPA-based migration eligibility, and 1.24.2/1.24.2.1 on the TOC application process and form requirements) contain no node addressing whether an HEC-recognised university's completed course is credited or exempt from repetition, so this sentence cannot be attributed to any node in retrieval context.
- **q_007** recall 0.00, precision 0.33: when is the shipping operations class for BS maritime business 6th semester?  
  The score is 0.00 because sentence 1, which states the class meets Wednesday 11:30-12:30 in E-504 taught by Mr. Moazzam Hassan, finds no support in any node in retrieval context. The available nodes cover course lists for Supply Chain Management and Maritime Business, a PhD supervisor profile for Dr. Sumaira Kausar, NIMA events, the MS Maritime roadmap, and BBSK internships—none of which contain any schedule, room number, or reference to this instructor, leaving the entire expected output unattributed to the retrieval context.
- **q_002** recall 0.00, precision 0.64: is the eye anatomy part of first year BDS module 3 at the karachi dental college?  
  The score is 0.00 because neither sentence in the expected output can be attributed to the retrieval context. Sentence 1 ('Yes.') is a bare affirmation with no node containing an explicit confirmation statement to match it to. Sentence 2's claim that Module III covers 'gross anatomical features of the eye with its neurovascular supply' is not supported by any node: the 1st node (MODULE III > IL, PW > OSPE) only references 'microscopic features of eye,' not gross anatomy, and the 7th node (MODULE III > SGIS > OSPE) only mentions identifying extra-ocular and facial muscles on a model, with no mention of gross eye anatomy or neurovascular supply.
- **q_083** recall 0.00, precision 0.94: how many credit hours is BS CS at E-8  
  The score is 0.00 because the single sentence in the expected output, stating a total of 132 credit hours over 4 years, is not attributed to any node in the retrieval context. The nodes only provide separate sub-category totals (e.g. General Education 30, Computing Core 49, Computer Science Core 18, Elective Courses 21 credit hours), which sum to 118, not 132, and none of the nodes mention a 4-year program duration or state a combined 132 credit hour figure.
- **q_021** recall 0.00, precision 1.00: what's the CHPE course at the karachi health sciences campus  
  The score is 0.00 because the single sentence in the expected output cannot be attributed to any node in the retrieval context. While the 1st node discusses the CHPE course covering teaching, learning, curriculum design, and assessment, and references the 2nd batch starting 15th July 2023 with a 5-week face-to-face component plus the 1st batch's 26 participants, it contains no mention of 'case-based training,' a 'first contact session' held '21-25 Aug,' or '38 participants.' Since no node in the retrieval context supports these specific details, the sentence has no basis in the retrieved material, resulting in a contextual recall score of 0.
- **q_039** recall 0.50, precision 0.32: in 4th year mbbs are exam questions just from one subject?  
  The score is 0.50 because the single sentence in the expected output is only partially attributable to the retrieval context. The disciplines named in the sentence (surgery, anatomy, physiology, pathology) are supported by matching subject listings in nodes 5, 6, and 7, though 'genetics' has no direct match in any node. However, the core claim of the sentence — that questions do NOT integrate several disciplines — is not attributable to any node, since the retrieval context only contains class schedules and curriculum/assessment descriptions without any statement about whether questions integrate multiple disciplines. This mix of partial subject-level support but no support for the actual assertion results in a mid-range recall score.
- **q_084** recall 0.50, precision 0.70: does the MBA marketing track have a digital marketing course?  
  The score is 0.50 because sentence 1 ('Yes.') is fully supported by the 5th node in retrieval context, which confirms MKT 689 is offered as 'Digital Marketing' course. However, sentence 2's parenthetical attribution is only partially supported: while the 5th node verifies 'MKT 689' as 'Digital Marketing,' it never mentions 'Social Media Marketing' anywhere in the context, and although 'Digital Analytics' does appear in the 5th node, it is linked there to a different course code (MKT 605/MIS 608) rather than MKT 689, so that part of the claim cannot be attributed to the retrieval context.
