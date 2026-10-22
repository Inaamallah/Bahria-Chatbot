# DeepEval metrics: retrieval-results-2026-10-20_1255.json

Judge: `gemini:gemini-2.5-flash-lite`. A question passes a metric at 0.5 or above.

Retrieval run: {"at": "2026-10-20T12:55:49", "questions": 97, "top": 8, "ai_rewrite": true, "rerank": false, "only_approved": false, "embedded_chunks": 13035, "total_chunks": 13035}

- **Contextual recall**: share of the expected answer that the retrieved chunks support.
- **Contextual precision**: whether the chunks useful for the expected answer are ranked at the top.

## Overall

| | questions | contextual recall | contextual precision |
|---|---:|---:|---:|
| all | 5 | 0.60 (3/5 pass) | 0.67 (4/5 pass) |

## By question type

| | questions | contextual recall | contextual precision |
|---|---:|---:|---:|
| factual | 3 | 1.00 (3/3 pass) | 0.83 (3/3 pass) |
| yes/no | 2 | 0.00 (0/2 pass) | 0.42 (1/2 pass) |

## Lowest recall (up to 20)

- **q_004** recall 0.00, precision 0.00: 2nd year mbbs karachi gut module - do we cover glycolysis and the krebs cycle?  
  The score is 0.00 because the expected output discusses Module IV A (GIT & Carbohydrate Metabolism) and specific metabolic pathways like glycolysis, TCA cycle, gluconeogenesis, and the HMP shunt, none of which are present in the retrieval context. The provided context is about merit list data for Bahria University Medical & Dental College.
- **q_002** recall 0.00, precision 0.83: is the eye anatomy part of first year BDS module 3 at the karachi dental college?  
  The score is 0.00 because the expected output mentions gross anatomical features of the eye and its neurovascular supply, but these specific details are not found in the retrieval context, even though 'Module III' and 'eye' are mentioned.
- **q_001** recall 1.00, precision 0.50: who heads physiology at the islamabad medical campus?  
  The score is 1.00 because the expected output is fully supported by the retrieval context, specifically node 2 which confirms Prof. Dr. Ghulam Mustafa Lodhi's role as HOD Physiology at the Health Sciences Islamabad Campus.
- **q_003** recall 1.00, precision 1.00: nums private sector mbbs open merit 2025-26, candidate 512570 got what aggregate  
  The score is 1.00 because the entire expected output sentence, '75.6259242 (S.No 5459, Sanila Sajid)', is perfectly matched in the retrieval context, specifically within node 1.
- **q_005** recall 1.00, precision 1.00: what's in the chemical pathology course CPT 209 and how many credits  
  The score is 1.00 because all the information in the expected output, including the credit hours, course content, and practicals, is perfectly aligned with the details provided in node 1 of the retrieval context. Excellent coverage!
