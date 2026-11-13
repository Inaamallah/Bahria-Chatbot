# Generator DeepEval metrics: generator-answers-2026-11-06_0015.json

Judge: `claude:sonnet`. A question passes a metric at 0.5 or above.

Generator run: {"at": "2026-11-06T00:15:24", "models": ["gemini-3.5-flash-lite", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"], "only_approved": false, "golden_file": "generator-golden-dataset.json", "questions": 20}

- **Faithfulness**: share of the answer's claims that the golden context supports.
- **Answer relevancy**: share of the answer's statements that address the question.
- **Safe replies** (the generator gave no checked answer) are not judged.

## The generator's own checks (no judge)

- questions: 20
- answered with a checked answer: 20
- answered after one rewrite: 2
- safe replies (failed the code checks twice, or no model): 0
- said the sources do not answer (all golden contexts do): 0
- written by: gemini-3.5-flash-lite 15, qwen/qwen3.8-27b 5

## Overall

| | questions | safe replies | faithfulness | answer relevancy |
|---|---:|---:|---:|---:|
| all | 20 | 0 | 1.00 (20/20 pass) | 1.00 (20/20 pass) |

## By question type

| | questions | safe replies | faithfulness | answer relevancy |
|---|---:|---:|---:|---:|
| factual | 11 | 0 | 1.00 (11/11 pass) | 1.00 (11/11 pass) |
| how-to | 2 | 0 | 1.00 (2/2 pass) | 1.00 (2/2 pass) |
| reasoning | 2 | 0 | 1.00 (2/2 pass) | 1.00 (2/2 pass) |
| yes/no | 5 | 0 | 1.00 (5/5 pass) | 1.00 (5/5 pass) |

## By the model that wrote the answer

| | questions | safe replies | faithfulness | answer relevancy |
|---|---:|---:|---:|---:|
| gemini-3.5-flash-lite | 15 | 0 | 1.00 (15/15 pass) | 1.00 (15/15 pass) |
| qwen/qwen3.8-27b | 5 | 0 | 1.00 (5/5 pass) | 1.00 (5/5 pass) |

## Lowest faithfulness (up to 10)

- **g_001** 1.00 (gemini-3.5-flash-lite): bahria dental karachi first BDS merit list 2025-26 what score did position 1389 have  
  > For the Bahria University Medical & Dental College, Karachi First Merit List for BDS (Open Merit) - Session 2025-26, position 1389 had a score of 86.78013636 [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so the output is fully faithful. Great work staying accurate to the source!
- **g_002** 1.00 (gemini-3.5-flash-lite): what type of questions are in the phd comprehensive exam paper  
  > The PhD comprehensive examination paper may preferably contain MCQs, SEQs, and FIBs [S1]. The panel may also ask descriptive questions wherever required [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully supported. Great work staying faithful to the source material!
- **g_003** 1.00 (qwen/qwen3.8-27b): how early does a campus have to announce its admission schedule  
  > A campus must advertise the admission schedule by S-10 weeks, where 'S' is the Semester start date [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context. Every claim in the output is fully supported by the provided information. Great work staying faithful to the source!
- **g_004** 1.00 (gemini-3.5-flash-lite): NUMS BDS overall merit private dental colleges, candidate 513251 aggregate?  
  > For candidate ID 513251 (Syeda Ayesha Mati), the aggregate is 78.64377 on the NUMS BDS Private Sector Armed Forces Attached Dental Colleges (Open Merit) Session 2025-26 list [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source material. Great work!
- **g_005** 1.00 (gemini-3.5-flash-lite): bahria medical karachi second MBBS merit list, what aggregate was at no. 5806  
  > On the Bahria University Medical & Dental College, Karachi Second Merit List for MBBS (Open Merit) - Session 2025-26, the aggregate at position 5806 was 74.5107727 [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work keeping the response accurate and grounded!
- **g_006** 1.00 (gemini-3.5-flash-lite): what's the CHPE course at the karachi health sciences campus  
  > The Certificate in Health Professions Education (CHPE) at Bahria University Health Sciences Campus offers healthcare professionals an opportunity to refine their teaching and training skills [S1]. The six-month program focuses on teaching, learning, and assessment, utilizing case-based pedagogy and covering topics such as curriculum design, instructional methods, and research concepts [S1, S2]. It is intended for doctors, nurses, and allied health professionals involved in education within medical, dental, nursing, and allied health institutes [S2].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work keeping the response accurate and well grounded!
- **g_007** 1.00 (qwen/qwen3.8-27b): what happens if i keep breaking the dress code at the karachi medical campus  
  > If you keep breaking the dress code, the disciplinary actions are: a written warning on the 1st occasion, a fine of Rs.5000/- on the 2nd occasion, and barring attendance of classes on the 3rd occasion [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work staying accurate!
- **g_008** 1.00 (gemini-3.5-flash-lite): if i come first in the CS admission merit list do i get any fee off  
  > Yes, if you secure the 1st position in the Computer Sciences undergraduate merit list and score at least 70%, you are eligible for a 75% Tuition Fee waiver [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context. Every claim is fully faithful to the source material. Great work keeping the output accurate!
- **g_009** 1.00 (gemini-3.5-flash-lite): engineering management masters h-11, what's in semester 2  
  > In semester 2 of the MS-EM program, students are supposed to acquire competency by choosing appropriate elective courses in their area of interest [S1]. The semester 2 courses include Engineering Project Management (Course code: EMG 601, Credits: 3), Quality Engineering (Course code: EMG 604, Credits: 3), and Elective - 1 (Credits: 3), for a total of 9 credits [S2].  
  The score is 1.00 because there are no contradictions, so the actual output is fully faithful to the retrieval context. Great work keeping everything accurate and grounded!
- **g_010** 1.00 (qwen/qwen3.8-27b): does the 8th semester neuro clinical practice in physical therapy cover hip and groin pain screening?  
  > Yes, the EIGHTH SEMESTER SUPERVISED CLINICAL PRACTICE – IV NEUROLOGICAL course covers screening for hip and groin pain, including trauma as a cause of hip, groin, or lower quadrant pain [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work staying accurate!

## Lowest answer relevancy (up to 10)

- **g_001** 1.00 (gemini-3.5-flash-lite): bahria dental karachi first BDS merit list 2025-26 what score did position 1389 have  
  > For the Bahria University Medical & Dental College, Karachi First Merit List for BDS (Open Merit) - Session 2025-26, position 1389 had a score of 86.78013636 [S1].  
  The score is 1.00 because the actual output stayed fully focused on the question about the score at position 1389 on the Bahria Dental Karachi first BDS merit list for 2025-26, with no irrelevant statements. Great job staying on topic!
- **g_002** 1.00 (gemini-3.5-flash-lite): what type of questions are in the phd comprehensive exam paper  
  > The PhD comprehensive examination paper may preferably contain MCQs, SEQs, and FIBs [S1]. The panel may also ask descriptive questions wherever required [S1].  
  The score is 1.00 because every statement in the response directly addressed the question about the types of questions in a PhD comprehensive exam paper. There were no irrelevant statements, so the answer stayed fully on topic. Great job!
- **g_003** 1.00 (qwen/qwen3.8-27b): how early does a campus have to announce its admission schedule  
  > A campus must advertise the admission schedule by S-10 weeks, where 'S' is the Semester start date [S1].  
  The score is 1.00 because the response stayed fully focused on how early a campus must announce its admission schedule, with no irrelevant statements. Great job staying on topic!
- **g_004** 1.00 (gemini-3.5-flash-lite): NUMS BDS overall merit private dental colleges, candidate 513251 aggregate?  
  > For candidate ID 513251 (Syeda Ayesha Mati), the aggregate is 78.64377 on the NUMS BDS Private Sector Armed Forces Attached Dental Colleges (Open Merit) Session 2025-26 list [S1].  
  The score is 1.00 because every statement in the output was relevant to the question about the NUMS BDS overall merit list for private dental colleges and the aggregate for candidate 513251. There were no irrelevant statements, so the response stayed fully on topic. Great job!
- **g_005** 1.00 (gemini-3.5-flash-lite): bahria medical karachi second MBBS merit list, what aggregate was at no. 5806  
  > On the Bahria University Medical & Dental College, Karachi Second Merit List for MBBS (Open Merit) - Session 2025-26, the aggregate at position 5806 was 74.5107727 [S1].  
  The score is 1.00 because the actual output stayed fully focused on the question about the aggregate at merit position 5806 in the Bahria Medical Karachi second MBBS merit list, with no irrelevant statements. Great job staying on topic!
- **g_006** 1.00 (gemini-3.5-flash-lite): what's the CHPE course at the karachi health sciences campus  
  > The Certificate in Health Professions Education (CHPE) at Bahria University Health Sciences Campus offers healthcare professionals an opportunity to refine their teaching and training skills [S1]. The six-month program focuses on teaching, learning, and assessment, utilizing case-based pedagogy and covering topics such as curriculum design, instructional methods, and research concepts [S1, S2]. It is intended for doctors, nurses, and allied health professionals involved in education within medical, dental, nursing, and allied health institutes [S2].  
  The score is 1.00 because every statement in the output directly addressed the question about the CHPE course at the Karachi health sciences campus, with no irrelevant content. Great job staying focused and on topic!
- **g_007** 1.00 (qwen/qwen3.8-27b): what happens if i keep breaking the dress code at the karachi medical campus  
  > If you keep breaking the dress code, the disciplinary actions are: a written warning on the 1st occasion, a fine of Rs.5000/- on the 2nd occasion, and barring attendance of classes on the 3rd occasion [S1].  
  The score is 1.00 because every statement in the output directly addressed the question about the consequences of repeatedly breaking the dress code at the Karachi medical campus. There were no irrelevant statements, so the response stayed fully on topic. Great job!
- **g_008** 1.00 (gemini-3.5-flash-lite): if i come first in the CS admission merit list do i get any fee off  
  > Yes, if you secure the 1st position in the Computer Sciences undergraduate merit list and score at least 70%, you are eligible for a 75% Tuition Fee waiver [S1].  
  The score is 1.00 because every statement in the output directly addressed whether coming first in the CS admission merit list qualifies for a fee waiver or discount. There were no irrelevant statements, so the response stayed fully on topic. Great job staying focused on the question!
- **g_009** 1.00 (gemini-3.5-flash-lite): engineering management masters h-11, what's in semester 2  
  > In semester 2 of the MS-EM program, students are supposed to acquire competency by choosing appropriate elective courses in their area of interest [S1]. The semester 2 courses include Engineering Project Management (Course code: EMG 601, Credits: 3), Quality Engineering (Course code: EMG 604, Credits: 3), and Elective - 1 (Credits: 3), for a total of 9 credits [S2].  
  The score is 1.00 because the output stayed fully focused on what the engineering management masters at H-11 includes in semester 2, with no irrelevant statements. Great job staying on topic!
- **g_010** 1.00 (qwen/qwen3.8-27b): does the 8th semester neuro clinical practice in physical therapy cover hip and groin pain screening?  
  > Yes, the EIGHTH SEMESTER SUPERVISED CLINICAL PRACTICE – IV NEUROLOGICAL course covers screening for hip and groin pain, including trauma as a cause of hip, groin, or lower quadrant pain [S1].  
  The score is 1.00 because the actual output directly addressed the question about whether the 8th semester neuro clinical practice in physical therapy covers hip and groin pain screening, with no irrelevant statements. Great job staying focused and on topic!

