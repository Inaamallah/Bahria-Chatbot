# DeepEval metrics: retrieval-results-2026-10-20_1255.json

Judge: `groq:openai/gpt-oss-120b`. A question passes a metric at 0.5 or above.

Retrieval run: {"at": "2026-10-20T12:55:49", "questions": 97, "top": 8, "ai_rewrite": true, "rerank": false, "only_approved": false, "embedded_chunks": 13035, "total_chunks": 13035}

- **Contextual recall**: share of the expected answer that the retrieved chunks support.
- **Contextual precision**: whether the chunks useful for the expected answer are ranked at the top.

## Overall

| | questions | contextual recall | contextual precision |
|---|---:|---:|---:|
| all | 13 | 0.69 (10/13 pass) | 0.60 (10/13 pass) |

## By question type

| | questions | contextual recall | contextual precision |
|---|---:|---:|---:|
| factual | 8 | 0.75 (6/8 pass) | 0.56 (6/8 pass) |
| how-to | 1 | 1.00 (1/1 pass) | 0.73 (1/1 pass) |
| yes/no | 4 | 0.50 (3/4 pass) | 0.66 (3/4 pass) |

Chunks cut shorter to fit Groq's request limit (5 questions; scores may be lower than with full text): q_003 (28,571 → 15,000 chars), q_004 (24,753 → 20,000 chars), q_006 (24,691 → 20,000 chars), q_011 (23,068 → 15,000 chars), q_012 (19,618 → 15,000 chars)

## Lowest recall (up to 20)

- **q_004** recall 0.00, precision 0.00: 2nd year mbbs karachi gut module - do we cover glycolysis and the krebs cycle?  
  The score is 0.00 because sentence 1 about Module IV A and its metabolic pathways cannot be linked to any node(s) in retrieval context, which only contain unrelated merit‑list entries and no mention of glycolysis, TCA cycle, gluconeogenesis, or the HMP shunt.
- **q_006** recall 0.00, precision 0.00: bahria dental karachi first BDS merit list 2025-26 what score did position 1389 have  
  The score is 0.00 because sentence 1 cannot be linked to any node in retrieval context; no node contains the score 86.78013636 or the name Hafeez U Rehman.
- **q_007** recall 0.00, precision 0.00: when is the shipping operations class for BS maritime business 6th semester?  
  The score is 0.00 because the sole sentence (sentence 1) cannot be linked to any node in retrieval context; none of the nodes mention Wednesday, the 11:30‑12:30 time slot, room E‑504, or Mr. Moazzam Hassan.
- **q_002** recall 0.50, precision 0.64: is the eye anatomy part of first year BDS module 3 at the karachi dental college?  
  The score is 0.50 because sentence 1 is linked to node 1 in the retrieval context, yet the exact wording is not found in any node, giving only partial attribution.
- **q_013** recall 0.50, precision 1.00: can i pick chinese or french as an elective in the maritime program?  
  The score is 0.50 because sentence 2 (“Elective list includes Arabic (HSS 109), Chinese (HSS 163) and French (HSS 160), 2 credit hours each.”) is directly supported by node 1 in the retrieval context, while sentence 1 (“Yes.”) has no supporting node.
- **q_001** recall 1.00, precision 0.50: who heads physiology at the islamabad medical campus?  
  The score is 1.00 because sentence 1 is directly supported by node 2 in the retrieval context.
- **q_012** recall 1.00, precision 0.50: which companies are doing r&d at the PMSTP science park with BU  
  The score is 1.00 because sentence 1 is fully supported by node 4 in retrieval context, matching all details perfectly.
- **q_011** recall 1.00, precision 0.70: pm laptop scheme phase 4 provisional list, what's the status for H-11 BS CS 2nd semester students  
  The score is 1.00 because sentence 1 is directly supported by node 1 in retrieval context, which contains entries ending with "...; Waiting" indicating they are marked Waiting on the provisional merit list.
- **q_009** recall 1.00, precision 0.73: my MS thesis involves people as participants, how do i get ethics clearance  
  The score is 1.00 because the sole sentence is directly supported by node 4 in the retrieval context, which mentions Ethical Review Form Part‑I and the conditional rule for filling Part‑II and ERC review.
- **q_005** recall 1.00, precision 0.76: what's in the chemical pathology course CPT 209 and how many credits  
  The score is 1.00 because the sole sentence (sentence 1) matches node 1 in the retrieval context, which explicitly lists urea, uric acid, creatinine, blood lipids, hormones, tumour markers and the related practicals.
- **q_003** recall 1.00, precision 1.00: nums private sector mbbs open merit 2025-26, candidate 512570 got what aggregate  
  The score is 1.00 because sentence 1 aligns perfectly with node 1 in retrieval context, which contains the exact S.No and aggregate value.
- **q_008** recall 1.00, precision 1.00: what type of questions are in the phd comprehensive exam paper  
  The score is 1.00 because node 1 (and duplicate node 2) in retrieval context directly covers every element of the expected sentence, matching it perfectly.
- **q_010** recall 1.00, precision 1.00: does bahria publish its finances every year?  
  The score is 1.00 because node 1 in retrieval context directly affirms “Yes” and mentions the annual report’s Budget and Finance section, perfectly matching the expected sentence.
