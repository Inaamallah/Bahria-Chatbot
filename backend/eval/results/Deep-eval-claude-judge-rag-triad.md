# RAG triad (DeepEval): rag-triad-2026-11-07_2113.json

Judge: `claude:sonnet`. A question passes a metric at 0.5 or above.

Pipeline: AI rewrite **off**, rerank **on**, 8 chunks to the generator, generator chain gemini-3.5-flash-lite, qwen/qwen3.8-27b, openai/gpt-oss-120b. Dataset: `rag-triad-dataset.json` (20 questions answered, 20 scored).

- **Contextual relevancy** (retrieval): share of the retrieved chunks' statements relevant to the question.
- **Faithfulness** (generator): share of the answer's claims that the sources it was given support.
- **Answer relevancy** (generator): share of the answer's statements that address the question.
- **Safe replies** get no faithfulness or answer relevancy score; their contextual relevancy is scored.

## Scores

| questions | safe replies | contextual relevancy | faithfulness | answer relevancy |
|---:|---:|---:|---:|---:|
| 20 | 0 | 0.35 (7/20 pass) | 0.98 (20/20 pass) | 1.00 (20/20 pass) |

## Time

- **average retrieval time: 296.29 s** per question
- **average generator time: 2.47 s** per question

### Pipeline steps (phase 1)

| | questions | average (s) | median (s) | fastest (s) | slowest (s) | total (s) |
|---|---:|---:|---:|---:|---:|---:|
| **retrieval** (search) | 20 | 296.29 | 281.47 | 245.04 | 402.24 | 5925.83 |
| **generator** | 20 | 2.47 | 2.02 | 1.55 | 9.37 | 49.49 |
| whole pipeline | 20 | 298.77 | 283.70 | 246.59 | 404.32 | 5975.32 |

Loading bge-m3 and the reranker before the first question: 968.6 s (not in the table). Phase 1 took 5975.73 s of work plus 95.00 s of pauses for the free-tier limits. The generator time includes a rewrite after failed checks and moving on to a backup model.

### Judging (phase 2)

| | questions | average (s) | median (s) | fastest (s) | slowest (s) | total (s) |
|---|---:|---:|---:|---:|---:|---:|
| contextual relevancy | 20 | 74.56 | 73.48 | 56.34 | 98.37 | 1491.20 |
| faithfulness | 20 | 28.96 | 28.81 | 22.02 | 36.62 | 579.23 |
| answer relevancy | 20 | 17.47 | 18.35 | 12.34 | 22.78 | 349.36 |
| per question | 20 | 120.99 | 118.59 | 99.19 | 149.50 | 2419.79 |

Phase 2 took 2419.8 s in this run (questions already scored earlier are not counted).

## Per question

| id | question | contextual relevancy | faithfulness | answer relevancy | retrieval (s) | generator (s) |
|---:|---|---:|---:|---:|---:|---:|
| 1 | bahria k kitny campus hain? | 0.30 | 1.00 | 1.00 | 321.65 | 3.00 |
| 2 | what is the address and phone number of Karachi campus? i want to visit | 0.08 | 1.00 | 1.00 | 402.24 | 2.08 |
| 3 | is BS CS fee higher then BS AI? kitna farq hai? | 0.00 | 1.00 | 1.00 | 321.53 | 1.88 |
| 4 | what one time charges do i have to pay at admission? are any of them refundable | 0.51 | 0.67 | 1.00 | 319.40 | 1.64 |
| 5 | mera CMS ka password bhool gya hu, reset kese karun? | 0.00 | 1.00 | 1.00 | 319.61 | 2.35 |
| 6 | how do i apply online? step by step btao plz | 0.68 | 1.00 | 1.00 | 356.33 | 2.69 |
| 7 | how many MCQs are there in BUET and is there negative marking? time kitna milta hy | 0.30 | 1.00 | 1.00 | 360.35 | 1.68 |
| 8 | if i cancel my admission will i get my fee refunded? refund policy kya hy | 0.73 | 1.00 | 1.00 | 248.00 | 2.31 |
| 9 | till when are admissions open for lahore campus spring 27? | 0.19 | 1.00 | 1.00 | 245.04 | 1.55 |
| 10 | when does MBBS BDS admission start at the karachi health sciences campus? | 0.24 | 1.00 | 1.00 | 251.56 | 9.37 |
| 11 | A levels me 3 A's hain to scholrship milti hy? kitni percent? | 0.34 | 1.00 | 1.00 | 258.42 | 1.80 |
| 12 | can i get merit scholarship and FAS together? dono ek sath mil skti hain? | 0.33 | 1.00 | 1.00 | 260.19 | 1.91 |
| 13 | my parents live abroad, what documents are needed for the overseas quota? | 0.40 | 1.00 | 1.00 | 257.82 | 1.68 |
| 14 | ODL k liye eligibilty kya hy? exams online hote hain ya center jana parta hy? | 0.13 | 1.00 | 1.00 | 257.25 | 3.10 |
| 15 | student exchange prgram me apply krna hy, do i have to pay tution to the host uni? last date kya hy? | 0.32 | 1.00 | 1.00 | 259.10 | 1.69 |
| 16 | does islmabad camps offers bs in ai and what is the fees, also provide the  course outline thorugh all semestrs | 0.55 | 1.00 | 1.00 | 255.84 | 1.97 |
| 17 | LLB karachi campus me krwata hy kya? | 0.53 | 1.00 | 1.00 | 252.10 | 1.63 |
| 18 | fees kitni hy bahria ki? | 0.62 | 1.00 | 1.00 | 350.60 | 2.41 |
| 19 | do they have hostel facility? fees kitni hy? bus service bhi hoti hy? | 0.53 | 1.00 | 1.00 | 302.74 | 2.55 |
| 20 | what is bahria's exact world ranking right now? aj kal kia position hy? | 0.27 | 1.00 | 1.00 | 326.06 | 2.20 |

## Lowest contextual relevancy (up to 5)

- **3** 0.00: is BS CS fee higher then BS AI? kitna farq hai?  
  > The provided sources do not contain information about the fee structure of BS CS and BS AI. Please visit https://www.bahria.edu.pk/ for fee details.  
  The score is 0.00 because the retrieval context has no fee or tuition information for BS CS or BS AI, so it cannot show whether BS CS costs more or by how much. It only lists course sections and timetable entries such as 'BS (CS)-1 (A) Morning' and 'BS (AI)-1 (A) Morning', which show the programs exist but give no fee amounts. Other content, like 'Brand Management' and the climate science research centre question, is unrelated. No statements were found relevant to the input.
- **5** 0.00: mera CMS ka password bhool gya hu, reset kese karun?  
  > Dey gai sources mein CMS ka password reset karne ka tareeqa mojood nahi hai. Bara-e-mehrbani mazeed maloomat ke liye https://www.bahria.edu.pk/ par rujoo karein.  
  The score is 0.00 because the retrieval context has no statements relevant to resetting a forgotten CMS password; the relevant statements list is empty. The content covers unrelated topics such as the '47th Board of Governors meeting' chaired by the Chief of the Naval Staff, the 'Arbisoft Recruitment Drive Fellowship Program 2023', and 'Revenue Generated by Startups at BICs'. Where CMS appears, such as 'issued the Enrollment Number through CMS' or the 'Timetable module', it describes profile creation or scheduling, not password recovery. Course codes like 'CMS 604' refer to Coastal and Marine Sciences, not the system.
- **2** 0.08: what is the address and phone number of Karachi campus? i want to visit  
  > Bahria University Karachi Campus is located at 13 National Stadium Road, Karachi, Sindh [S1]. You can contact them via telephone numbers 021-99240002-6 or 111-111-028 [S1].  
  The score is 0.08 because the context contains only a little relevant information: 'Bahria Business School Karachi (BBSK), Bahria University, Karachi campus is located at 13 National Stadium Road, Karachi, Sindh' and 'The telephone numbers are 021-99240002-6 and 111-111-028.' Almost everything else is irrelevant, including student roster entries like '107; 02-167212-004; BS (ES); KAINAT; 7; 1', the note 'Linked from the Karachi Campus pages of the website', and email and social media links such as 'info@bahria.edu.pk' and 'www.bahria.edu.pk/bukc/', none of which give an address or phone number for a visit.
- **14** 0.13: ODL k liye eligibilty kya hy? exams online hote hain ya center jana parta hy?  
  > ODL kay liye eligibility criteria yeh hai keh minimum 12 years of education (Intermediate or equivalent) with at least 45% marks in any discipline honay chahiyein [S1]. Exams ke baray mein yeh hai keh students ko designated exam centers par physical appearance deni parti hai for summative assessments jismein mid-term aur final exams shamil hain, ek secure aur controlled environment mein [S1].  
  The score is 0.13 because only a few statements are relevant, such as 'Eligibility Criteria: Minimum 12 years of education (Intermediate or equivalent) with at least 45% marks in any discipline' and 'The students will physically appear for summative assessments comprising mid-term and final exams at designated exam centers', which answer both questions. However, most of the context is irrelevant, including application steps, fee details like 'Total first semester 27,500 PKR', semester course lists such as 'ENG 413; Course Title: Pragmatics', and general university statistics like 'seven campuses across Islamabad, Lahore, and Karachi', none of which address ODL eligibility or exam mode.
- **9** 0.19: till when are admissions open for lahore campus spring 27?  
  > Admissions for the Lahore campus Spring 2027 close on 14 Jan 27 [S1].  
  The score is 0.19 because only a few statements are relevant, such as 'Admissions Close: Spring 2027 is 17 Dec 26, the last date for online submission of application forms (listed for BUIC H-11)' and 'Admissions Open: Spring 2027 is 11 Oct 26'. These conflict with another listing that says 'Spring 2027 on 14 Jan 27', so the closing date is not clear. Most of the context is irrelevant: it covers class commencement ('25 Jan 27'), exam and result dates ('25 Jun 27'), a different semester ('Fall 2026', 'Summer 2027'), course lists, and blank templates like 'complete the required admission formalities latest by ___________'.

## Lowest faithfulness (up to 5)

- **4** 0.67: what one time charges do i have to pay at admission? are any of them refundable  
  > The admission fee shall not be refunded in any case [S3]. However, security fees and degree fees may be refunded depending on the timeline of discontinuation or migration [S3].  
  The score is 0.67 because the actual output claimed the admission fee is never refunded in any case, but the context says this applies only to non-MBBS/BDS students, and that if a program is cancelled, all charges including the admission fee are refunded. The admission fee is therefore not refunded in every case.
- **1** 1.00: bahria k kitny campus hain?  
  > Bahria University has campuses located in Islamabad, Karachi, and Lahore [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim in the output is fully faithful to the source. Great work staying accurate!
- **2** 1.00: what is the address and phone number of Karachi campus? i want to visit  
  > Bahria University Karachi Campus is located at 13 National Stadium Road, Karachi, Sindh [S1]. You can contact them via telephone numbers 021-99240002-6 or 111-111-028 [S1].  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work staying accurate!
- **3** 1.00: is BS CS fee higher then BS AI? kitna farq hai?  
  > The provided sources do not contain information about the fee structure of BS CS and BS AI. Please visit https://www.bahria.edu.pk/ for fee details.  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work, keep it up!
- **5** 1.00: mera CMS ka password bhool gya hu, reset kese karun?  
  > Dey gai sources mein CMS ka password reset karne ka tareeqa mojood nahi hai. Bara-e-mehrbani mazeed maloomat ke liye https://www.bahria.edu.pk/ par rujoo karein.  
  The score is 1.00 because there are no contradictions between the actual output and the retrieval context, so every claim is fully faithful to the source. Great work staying accurate!

## Lowest answer relevancy (up to 5)

- **1** 1.00: bahria k kitny campus hain?  
  > Bahria University has campuses located in Islamabad, Karachi, and Lahore [S1].  
  The score is 1.00 because the response stayed fully on topic and directly addressed the question about how many campuses Bahria has, with no irrelevant statements. Great job staying focused!
- **2** 1.00: what is the address and phone number of Karachi campus? i want to visit  
  > Bahria University Karachi Campus is located at 13 National Stadium Road, Karachi, Sindh [S1]. You can contact them via telephone numbers 021-99240002-6 or 111-111-028 [S1].  
  The score is 1.00 because every statement in the output was relevant to the request for the Karachi campus address and phone number for a visit. There were no irrelevant statements, so the response stayed fully on topic. Great job!
- **3** 1.00: is BS CS fee higher then BS AI? kitna farq hai?  
  > The provided sources do not contain information about the fee structure of BS CS and BS AI. Please visit https://www.bahria.edu.pk/ for fee details.  
  The score is 1.00 because the response stayed fully on topic, directly addressing whether the BS CS fee is higher than BS AI and how big the difference is, with no irrelevant statements. Great job staying focused on the question!
- **4** 1.00: what one time charges do i have to pay at admission? are any of them refundable  
  > The admission fee shall not be refunded in any case [S3]. However, security fees and degree fees may be refunded depending on the timeline of discontinuation or migration [S3].  
  The score is 1.00 because the response stayed fully focused on the question about one-time admission charges and whether any of them are refundable, with no irrelevant statements. Great job staying on topic!
- **5** 1.00: mera CMS ka password bhool gya hu, reset kese karun?  
  > Dey gai sources mein CMS ka password reset karne ka tareeqa mojood nahi hai. Bara-e-mehrbani mazeed maloomat ke liye https://www.bahria.edu.pk/ par rujoo karein.  
  The score is 1.00 because the response stayed fully focused on how to reset a forgotten CMS password, with no irrelevant statements. Great job addressing the user's question directly!

