# Retrieval metrics: retrieval-results-2026-10-22_0653.json

Run settings: {"at": "2026-10-22T06:53:45", "questions": 97, "top": 8, "ai_rewrite": true, "rerank": true, "only_approved": false, "embedded_chunks": 13035, "total_chunks": 13035}

A question is found when its correct chunk (or an acceptable one) is retrieved.

## Overall

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| all | 97 | 0.68 | 0.70 | 0.55 |

## By question type

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| factual | 52 | 0.73 | 0.75 | 0.61 |
| how-to | 10 | 0.90 | 0.90 | 0.78 |
| reasoning | 11 | 0.64 | 0.64 | 0.34 |
| yes/no | 24 | 0.50 | 0.54 | 0.42 |

## By campus

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| campus detected | 32 | 0.72 | 0.72 | 0.55 |
| no campus | 65 | 0.66 | 0.69 | 0.55 |

## By ai rewrite

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| worked | 97 | 0.68 | 0.70 | 0.55 |

## Misses (29)

- **q_001** who heads physiology at the islamabad medical campus?  
  searched as: Who is the Head of the Physiology Department at the Bahria University Medical and Dental College in Islamabad? (campus: ISB)  
  wanted `faculty:index#c60`, got: `file:bdd52d5c-20be-4fc3-9733-b4b65a06f920#c4`, `file:007410a4-3b68-441a-b1b0-3791c99f462f#c38`, `file:007410a4-3b68-441a-b1b0-3791c99f462f#c39`, …
- **q_004** 2nd year mbbs karachi gut module - do we cover glycolysis and the krebs cycle?  
  searched as: Do the 2nd year MBBS Gut module at Bahria University Karachi cover glycolysis and the Krebs cycle? (campus: KHI)  
  wanted `file:0387376f-344c-4169-ba26-cf903c20b474#c30`, got: `file:e89dcde7-dce9-4cab-b679-33757400ca06#c41`, `file:28adf466-130a-4c18-93b7-d9757a214536#c2`, `file:4cd48cf5-0416-47a1-8c2a-3f7cf88922c4#c130`, …
- **q_007** when is the shipping operations class for BS maritime business 6th semester?  
  searched as: When is the shipping operations class for the 6th semester of the BS Maritime Business program? (campus: -)  
  wanted `file:0a1e56e1-939b-435c-ad61-668b03e25df3#c6`, got: `roadmap:69#c7`, `file:2a7b8d6f-91f0-4ee5-ab25-f531091f107f#c91`, `url:/home/academicroadmapdetails?roadmapid=21#c5`, …
- **q_008** what type of questions are in the phd comprehensive exam paper  
  searched as: What is the format and nature of questions included in the PhD comprehensive examination paper at Bahria University? (campus: -)  
  wanted `file:0d8025a9-9c7d-44a0-bf60-49ade01dfabb#c29`, got: `home:index#c1`, `file:2bfb068d-cbe5-4653-998c-cd63d874b272#c6`, `file:2bfb068d-cbe5-4653-998c-cd63d874b272#c2`, …
- **q_011** pm laptop scheme phase 4 provisional list, what's the status for H-11 BS CS 2nd semester students  
  searched as: What is the status of the provisional list for the PM Laptop Scheme Phase 4 for H-11 BS CS 2nd semester students? (campus: H11)  
  wanted `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c304`, got: `file:b3585135-8254-4fac-883c-b96adb5ad0c9#c318`, `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c306`, `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c300`, …
- **q_015** NUMS BDS overall merit private dental colleges, candidate 513251 aggregate?  
  searched as: What is the overall merit for private dental colleges for NUMS BDS, and what are the chances for a candidate with an aggregate of 51.3251? (campus: -)  
  wanted `file:5935f648-7213-49fd-9490-0ab447fad4e2#c155`, got: `file:5935f648-7213-49fd-9490-0ab447fad4e2#c51`, `file:5935f648-7213-49fd-9490-0ab447fad4e2#c175`, `file:5935f648-7213-49fd-9490-0ab447fad4e2#c180`, …
- **q_019** how do i prove my disability when applying to BU  
  searched as: How do I prove my disability when applying to BU? (campus: -)  
  wanted `file:69821e5a-2be7-4d84-8e6d-61ba18478b57#c4`, got: `file:6dcd82fd-6829-4702-885a-66b95189feb5#c73`, `file:3b8ce46a-ea39-4642-a1fa-a287d263fca4#c9`, `file:7ee35795-119a-4591-8c44-f93da14e5044#c73`, …
- **q_020** if i already passed a course at another uni do i have to take it again?  
  searched as: What is the policy for transferring credits for courses completed at another university at Bahria University? (campus: -)  
  wanted `file:6dcd82fd-6829-4702-885a-66b95189feb5#c7`, got: `file:fba5713a-0270-411c-a5c7-2ff96678e727#c17`, `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c555`, `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c560`, …
- **q_021** what's the CHPE course at the karachi health sciences campus  
  searched as: What is the CHPE course offered at the Bahria University Health Sciences Campus in Karachi? (campus: KHI)  
  wanted `file:7492763e-1e79-4b2f-b4c5-3a3b56ca4ce9#c4`, got: `file:e8a18abd-2dc6-43c6-ac8b-ae66ef0b9026#c11`, `file:a0e88465-da78-4359-bb30-a56a0b04d341#c10`, `file:b0f71bce-7ffe-4ec4-ac5d-2b395a6308e3#c11`, …
- **q_022** what happens if i keep breaking the dress code at the karachi medical campus  
  searched as: What are the consequences of repeatedly violating the dress code policy at the Bahria University Medical and Dental College in Karachi? (campus: KHI)  
  wanted `file:78281edf-4b06-4de2-b039-0e3aa5931ba0#c1`, got: `file:b1d8d208-8e26-455c-b323-07d7bdbc0e6b#c9`, `file:b852f11b-4a94-4005-8152-e29d865023ab#c11`, `file:c9876742-9aeb-45ca-93b7-9a4513621655#c7`, …
- **q_027** in 3rd year forensic medicine how do we work out someone's age  
  searched as: How is age estimation performed in the 3rd year Forensic Medicine curriculum at Bahria University? (campus: -)  
  wanted `file:9cf02ff4-b947-44a9-8f38-7ad73bac53ab#c44`, got: `file:e95538b9-b19e-4f33-9a6c-158dc1a666da#c13`, `page:3362#c1`, `file:9e1f9ab0-55cd-4d89-800a-8de75f34b219#c1`, …
- **q_037** bs nursing final semester in the new roadmap, how many credits  
  searched as: How many credits are required for the final semester of BS Nursing in the new roadmap? (campus: -)  
  wanted `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c541`, got: `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c533`, `file:a0e88465-da78-4359-bb30-a56a0b04d341#c322`, `page:3373#c6`, …
- **q_039** in 4th year mbbs are exam questions just from one subject?  
  searched as: In 4th year MBBS, are exam questions just from one subject? (campus: -)  
  wanted `file:dbf6b893-ea91-4614-8e6c-634381ae88d1#c2`, got: `file:dbf6b893-ea91-4614-8e6c-634381ae88d1#c27`, `file:7949c5e2-b6c9-43b8-8c9c-cf0535ccedae#c17`, `file:dbf6b893-ea91-4614-8e6c-634381ae88d1#c19`, …
- **q_040** why does the uni care about students' health  
  searched as: Why does the university care about students' health? (campus: -)  
  wanted `file:dde2c45f-8e2b-45a8-86ec-1355a8d80de5#c34`, got: `page:8871#c1`, `file:dde2c45f-8e2b-45a8-86ec-1355a8d80de5#c39`, `file:9e9c4292-8188-4c50-a678-35e10eef93a6#c1`, …
- **q_041** 3rd year BDS islamabad, do we learn about drug interactions in dental practice?  
  searched as: Do we learn about drug interactions in dental practice in the 3rd year of BDS in Islamabad? (campus: ISB)  
  wanted `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c189`, got: `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c231`, `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c218`, `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c213`, …
- **q_043** is there a quota for overseas pakistanis' kids?  
  searched as: Is there a quota for overseas Pakistanis' children? (campus: -)  
  wanted `file:fba5713a-0270-411c-a5c7-2ff96678e727#c18`, got: `file:2657117a-d8a0-472b-81cd-2bb55d327cf6#c1`, `file:238a3f3d-34ba-4290-b0f9-d64ea2e170f6#c1`, `file:b4581136-4050-4a98-8708-62dcb223d49f#c1`, …
- **q_044** can boys wear sandals at bahria?  
  searched as: Can boys wear sandals at Bahria University? (campus: -)  
  wanted `file:ffbc502d-985d-42c5-9273-9cbd2e1131f5#c36`, got: `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c9`, `file:add2c8b4-c266-4351-bd11-c90574d24d23#c178`, `file:7949c5e2-b6c9-43b8-8c9c-cf0535ccedae#c5`, …
- **q_052** lahore campus fall 2026 - last day to apply and when classes begin  
  searched as: What is the last day to apply for the Lahore campus in Fall 2026 and when do classes begin? (campus: LHR)  
  wanted `page:3172#c4`, got: `page:8673#c1`, `page:8905#c1`, `page:4980#c1`, …
- **q_054** computer engineering karachi final semester how many credit hours  
  searched as: How many credit hours are required for the final semester of Computer Engineering in Karachi? (campus: KHI)  
  wanted `page:4577#c8`, got: `url:/home/academicroadmap?programtype=UnderGraduate#c5`, `roadmap_list:undergraduate#c5`, `file:8a20d607-4bfc-4e6b-859f-e8d369dac187#c61`, …
- **q_058** BS english E-8 merit list, when is the interview  
  searched as: When is the interview for the BS English merit list at E-8 campus? (campus: E8)  
  wanted `page:5106#c4`, got: `page:5106#c8`, `page:8024#c1`, `page:5106#c5`, …
- **q_059** application 5433 on the BS IR second list, what's my merit number  
  searched as: What is my merit number for application 5433 on the BS IR second list? (campus: -)  
  wanted `page:5213#c5`, got: `file:0189a3f0-698f-4ce1-8ed0-76f6a2826d02#c176`, `file:0189a3f0-698f-4ce1-8ed0-76f6a2826d02#c144`, `page:8937#c10`, …
- **q_069** is meezan bank one of bahria's corporate partners?  
  searched as: Is Meezan Bank one of Bahria University's corporate partners? (campus: -)  
  wanted `page:8400#c5`, got: `page:8400#c4`, `page:8400#c1`, `file:d2614f19-7d5e-4d74-abe5-a4e605ebdfb4#c1`, …
- **q_076** is bahria's phd in law focused on commercial law?  
  searched as: Does the PhD in Law program at Bahria University have a focus on commercial law? (campus: -)  
  wanted `roadmap:214#c3`, got: `file:a0e88465-da78-4359-bb30-a56a0b04d341#c122`, `page:2#c1`, `file:b1d8d208-8e26-455c-b323-07d7bdbc0e6b#c1`, …
- **q_078** core courses for MS cyber security  
  searched as: What are the core courses for the MS Cyber Security programme at Bahria University? (campus: -)  
  wanted `roadmap:236#c2`, got: `roadmap:236#c1`, `page:10105#c2`, `url:/home/facultydetails?facultyid=409#c1`, …
- **q_079** does the BBA have an elective on tech entrepreneurship?  
  searched as: Does the BBA programme at Bahria University offer an elective course on tech entrepreneurship? (campus: -)  
  wanted `roadmap:27#c8`, got: `page:8572#c1`, `page:3188#c1`, `home:index#c1`, …
- **q_084** does the MBA marketing track have a digital marketing course?  
  searched as: Does the MBA Marketing track at Bahria University include a course on digital marketing? (campus: -)  
  wanted `url:/home/academicroadmapdetails?roadmapid=101#c2`, got: `url:/home/facultydetails?facultyid=941#c1`, `url:/home/facultydetails?facultyid=685#c1`, `file:a0e88465-da78-4359-bb30-a56a0b04d341#c63`, …
- **q_087** which faculty member studied depression in new mothers in pakistan  
  searched as: Which faculty member at Bahria University has conducted research on depression in new mothers in Pakistan? (campus: -)  
  wanted `url:/home/facultydetails?facultyid=125#c2`, got: `page:2#c1`, `home:index#c1`, `file:b1d8d208-8e26-455c-b323-07d7bdbc0e6b#c1`, …
- **q_089** who wrote about fluoride being harmful in the bahria medical journal  
  searched as: Who is the author of the article regarding the harmful effects of fluoride published in the Bahria Medical and Dental Journal? (campus: -)  
  wanted `url:/home/facultydetails?facultyid=247#c3`, got: `page:4757#c1`, `url:/home/facultydetails?facultyid=72#c2`, `url:/home/facultydetails?facultyid=177#c3`, …
- **q_092** did engineer muhammad saim publish work on detecting eye disease?  
  searched as: Did engineer Muhammad Saim publish research work on detecting eye disease at Bahria University? (campus: -)  
  wanted `url:/home/facultydetails?facultyid=408#c2`, got: `file:0908e499-881e-4a27-9a26-5fe358039c09#c1`, `file:8a20d607-4bfc-4e6b-859f-e8d369dac187#c2`, `file:b0f71bce-7ffe-4ec4-ac5d-2b395a6308e3#c2`, …
