# Retrieval metrics: retrieval-results-2026-10-20_1255.json

Run settings: {"at": "2026-10-20T12:55:49", "questions": 97, "top": 8, "ai_rewrite": true, "rerank": false, "only_approved": false, "embedded_chunks": 13035, "total_chunks": 13035}

A question is found when its correct chunk (or an acceptable one) is retrieved.

## Overall

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| all | 97 | 0.60 | 0.66 | 0.45 |

## By question type

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| factual | 52 | 0.67 | 0.73 | 0.50 |
| how-to | 10 | 0.80 | 0.80 | 0.59 |
| reasoning | 11 | 0.55 | 0.64 | 0.47 |
| yes/no | 24 | 0.38 | 0.46 | 0.29 |

## By campus

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| campus detected | 30 | 0.60 | 0.63 | 0.42 |
| no campus | 67 | 0.60 | 0.67 | 0.46 |

## By ai rewrite

| | questions | Hit@5 | Hit@8 | MRR |
|---|---:|---:|---:|---:|
| not used | 9 | 0.67 | 0.67 | 0.58 |
| worked | 88 | 0.59 | 0.66 | 0.44 |

## Misses (33)

- **q_002** is the eye anatomy part of first year BDS module 3 at the karachi dental college?  
  searched as: Is eye anatomy part of first year BDS Module 3 at the Karachi Dental College? (campus: -)  
  wanted `file:007410a4-3b68-441a-b1b0-3791c99f462f#c71`, got: `file:007410a4-3b68-441a-b1b0-3791c99f462f#c77`, `file:007410a4-3b68-441a-b1b0-3791c99f462f#c72`, `file:c9876742-9aeb-45ca-93b7-9a4513621655#c172`, …
- **q_004** 2nd year mbbs karachi gut module - do we cover glycolysis and the krebs cycle?  
  searched as: In the 2nd year MBBS Karachi gut module, are glycolysis and the Krebs cycle covered? (campus: KHI)  
  wanted `file:0387376f-344c-4169-ba26-cf903c20b474#c30`, got: `file:5dac9595-b48f-476a-a6d4-83eaefcedee0#c23`, `file:5dac9595-b48f-476a-a6d4-83eaefcedee0#c44`, `file:5dac9595-b48f-476a-a6d4-83eaefcedee0#c130`, …
- **q_006** bahria dental karachi first BDS merit list 2025-26 what score did position 1389 have  
  searched as: What was the score for position 1389 in the first BDS merit list 2025-26 at Bahria Dental Karachi? (campus: KHI)  
  wanted `file:09790bfd-c088-4f6c-9910-632411288fec#c101`, got: `file:09790bfd-c088-4f6c-9910-632411288fec#c229`, `file:09790bfd-c088-4f6c-9910-632411288fec#c182`, `file:09790bfd-c088-4f6c-9910-632411288fec#c28`, …
- **q_007** when is the shipping operations class for BS maritime business 6th semester?  
  searched as: When is the shipping operations class for BS maritime business 6th semester? (campus: -)  
  wanted `file:0a1e56e1-939b-435c-ad61-668b03e25df3#c6`, got: `roadmap:23#c3`, `roadmap:24#c4`, `roadmap:69#c7`, …
- **q_010** does bahria publish its finances every year?  
  searched as: Does Bahria University publish its finances every year? (campus: -)  
  wanted `file:111a4f1b-eb42-4c3a-a804-69b0220424a9#c1`, got: `file:1f587d42-84a1-4bfd-9b7e-6ea3d6d5f1c1#c1`, `file:969ff6e7-a69c-4d22-8188-c9bd50956bd4#c1`, `file:0bfca8a3-76c6-4838-9386-f1b19f577886#c1`, …
- **q_011** pm laptop scheme phase 4 provisional list, what's the status for H-11 BS CS 2nd semester students  
  searched as: What is the status of the PM Laptop Scheme Phase 4 provisional list for H-11 BS CS 2nd semester students? (campus: H11)  
  wanted `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c304`, got: `file:b3585135-8254-4fac-883c-b96adb5ad0c9#c325`, `file:b3585135-8254-4fac-883c-b96adb5ad0c9#c319`, `file:b3585135-8254-4fac-883c-b96adb5ad0c9#c322`, …
- **q_019** how do i prove my disability when applying to BU  
  searched as: How do I prove my disability when applying to BU? (campus: -)  
  wanted `file:69821e5a-2be7-4d84-8e6d-61ba18478b57#c4`, got: `file:5c46e155-e2a4-48a0-b412-58fcc44cca88#c64`, `file:6dcd82fd-6829-4702-885a-66b95189feb5#c73`, `file:3b8ce46a-ea39-4642-a1fa-a287d263fca4#c9`, …
- **q_020** if i already passed a course at another uni do i have to take it again?  
  searched as: If I have already passed a course at another university, do I have to take it again? (campus: -)  
  wanted `file:6dcd82fd-6829-4702-885a-66b95189feb5#c7`, got: `file:6dcd82fd-6829-4702-885a-66b95189feb5#c5`, `file:ffbc502d-985d-42c5-9273-9cbd2e1131f5#c5`, `file:7a3d5c1f-e823-459d-ad80-aa68bd41cbd1#c5`, …
- **q_021** what's the CHPE course at the karachi health sciences campus  
  searched as: What is the CHPE course at the Karachi Health Sciences campus? (campus: KHI)  
  wanted `file:7492763e-1e79-4b2f-b4c5-3a3b56ca4ce9#c4`, got: `file:abf7c587-4540-4cb7-b6cd-f447e9a12efd#c6`, `page:4574#c1`, `url:/home/facultydetails?facultyid=20#c1`, …
- **q_023** if i come first in the CS admission merit list do i get any fee off  
  searched as: If I come first in the CS admission merit list, do I get any fee off? (campus: -)  
  wanted `file:7a3d5c1f-e823-459d-ad80-aa68bd41cbd1#c38`, got: `file:a0e88465-da78-4359-bb30-a56a0b04d341#c13`, `file:e8a18abd-2dc6-43c6-ac8b-ae66ef0b9026#c14`, `file:b0f71bce-7ffe-4ec4-ac5d-2b395a6308e3#c14`, …
- **q_025** is there a blockchain elective for engineering students?  
  searched as: Is there a blockchain elective for engineering students? (campus: -)  
  wanted `file:8a20d607-4bfc-4e6b-859f-e8d369dac187#c228`, got: `roadmap:22#c4`, `roadmap:233#c4`, `page:4618#c2`, …
- **q_029** engineering management masters h-11, what's in semester 2  
  searched as: What subjects are in semester 2 of the Engineering Management Masters program at H-11? (campus: H11)  
  wanted `file:a0e88465-da78-4359-bb30-a56a0b04d341#c186`, got: `url:/home/academicroadmap?programtype=Graduate#c3`, `roadmap_list:graduate#c3`, `file:a0e88465-da78-4359-bb30-a56a0b04d341#c185`, …
- **q_030** when were single use plastics supposed to get banned on campus  
  searched as: When were single-use plastics supposed to be banned on campus? (campus: -)  
  wanted `file:ad80c6fb-2acc-4f4e-9050-c902586ec21c#c6`, got: `file:180a6cbe-788c-4405-bc64-0868caf481e9#c15`, `file:180a6cbe-788c-4405-bc64-0868caf481e9#c10`, `file:ad80c6fb-2acc-4f4e-9050-c902586ec21c#c3`, …
- **q_031** does the 8th semester neuro clinical practice in physical therapy cover hip and groin pain screening?  
  searched as: Does the 8th semester Neuro Clinical Practice in Physical Therapy cover hip and groin pain screening? (campus: -)  
  wanted `file:add2c8b4-c266-4351-bd11-c90574d24d23#c137`, got: `file:add2c8b4-c266-4351-bd11-c90574d24d23#c134`, `file:add2c8b4-c266-4351-bd11-c90574d24d23#c103`, `page:3372#c6`, …
- **q_037** bs nursing final semester in the new roadmap, how many credits  
  searched as: How many credits are required for the final semester of the BS Nursing program in the new roadmap? (campus: -)  
  wanted `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c541`, got: `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c37`, `file:2bfb068d-cbe5-4653-998c-cd63d874b272#c208`, `file:2bfb068d-cbe5-4653-998c-cd63d874b272#c247`, …
- **q_039** in 4th year mbbs are exam questions just from one subject?  
  searched as: In the 4th year MBBS, are exam questions only from one subject? (campus: -)  
  wanted `file:dbf6b893-ea91-4614-8e6c-634381ae88d1#c2`, got: `file:96377900-5d7a-4183-a09f-272c0c556ebf#c94`, `file:dbf6b893-ea91-4614-8e6c-634381ae88d1#c20`, `file:d1a7f47c-4086-4e14-a4a2-fa89c5103eb3#c94`, …
- **q_040** why does the uni care about students' health  
  searched as: Why does the university care about students' health? (campus: -)  
  wanted `file:dde2c45f-8e2b-45a8-86ec-1355a8d80de5#c34`, got: `file:dde2c45f-8e2b-45a8-86ec-1355a8d80de5#c37`, `file:9e9c4292-8188-4c50-a678-35e10eef93a6#c1`, `file:5c46e155-e2a4-48a0-b412-58fcc44cca88#c41`, …
- **q_041** 3rd year BDS islamabad, do we learn about drug interactions in dental practice?  
  searched as: In the 3rd year BDS program in Islamabad, do we learn about drug interactions in dental practice? (campus: ISB)  
  wanted `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c189`, got: `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c209`, `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c231`, `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c194`, …
- **q_042** how many people attended the ob/gyn workshop at pns shifa  
  searched as: How many people attended the OB/GYN workshop at PNS Shifa? (campus: -)  
  wanted `file:e5ddd717-f116-4c26-bfce-8d41764007a7#c3`, got: `file:0189a3f0-698f-4ce1-8ed0-76f6a2826d02#c160`, `page:4566#c1`, `file:0189a3f0-698f-4ce1-8ed0-76f6a2826d02#c21`, …
- **q_044** can boys wear sandals at bahria?  
  searched as: Can boys wear sandals at Bahria? (campus: -)  
  wanted `file:ffbc502d-985d-42c5-9273-9cbd2e1131f5#c36`, got: `file:7949c5e2-b6c9-43b8-8c9c-cf0535ccedae#c5`, `file:e4a7f617-b267-4072-815b-0c79ef71ad2f#c9`, `file:b0f71bce-7ffe-4ec4-ac5d-2b395a6308e3#c8`, …
- **q_050** how do i apply for the financial assistance scholarship for fall 2026  
  searched as: How do I apply for the financial assistance scholarship for Fall 2026? (campus: -)  
  wanted `page:10137#c1`, got: `page:10127#c1`, `file:2bfb068d-cbe5-4653-998c-cd63d874b272#c13`, `file:2f3769b8-498c-41d9-98fe-05152e0b11ad#c2`, …
- **q_052** lahore campus fall 2026 - last day to apply and when classes begin  
  searched as: What is the last day to apply for the Fall 2026 intake at the Lahore campus, and when do classes begin? (campus: LHR)  
  wanted `page:3172#c4`, got: `page:8908#c1`, `page:4983#c4`, `page:4980#c2`, …
- **q_054** computer engineering karachi final semester how many credit hours  
  searched as: How many credit hours are required for the final semester of Computer Engineering in Karachi? (campus: KHI)  
  wanted `page:4577#c8`, got: `page:3487#c3`, `page:3487#c2`, `page:3485#c2`, …
- **q_058** BS english E-8 merit list, when is the interview  
  searched as: BS english E-8 merit list, when is the interview (campus: -)  
  wanted `page:5106#c4`, got: `page:8024#c1`, `page:5106#c11`, `page:5106#c9`, …
- **q_063** is dr hina shakir in karachi's software engineering dept, what's her rank  
  searched as: Is Dr. Hina Shakir in Karachi's Software Engineering department, and what is her rank? (campus: KHI)  
  wanted `page:5411#c1`, got: `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c254`, `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c255`, `file:1bf250e7-3bd5-442d-9c1e-87bd8f6b2e95#c249`, …
- **q_069** is meezan bank one of bahria's corporate partners?  
  searched as: is meezan bank one of bahria's corporate partners? (campus: -)  
  wanted `page:8400#c5`, got: `page:8881#c3`, `file:26052d3a-7fb8-483a-9b6b-164e1e93f8fb#c75`, `page:8937#c8`, …
- **q_076** is bahria's phd in law focused on commercial law?  
  searched as: Is Bahria University's PhD in Law focused on commercial law? (campus: -)  
  wanted `roadmap:214#c3`, got: `url:/page/message?messageid=7#c1`, `page:3215#c1`, `home:index#c1`, …
- **q_079** does the BBA have an elective on tech entrepreneurship?  
  searched as: Does the BBA have an elective on tech entrepreneurship? (campus: -)  
  wanted `roadmap:27#c8`, got: `file:bc6e597b-797e-4524-8ead-6bdf8827bd07#c15`, `file:6dcd82fd-6829-4702-885a-66b95189feb5#c15`, `file:7ee35795-119a-4591-8c44-f93da14e5044#c15`, …
- **q_081** software engineering last semester, how many credits are left  
  searched as: How many credits are left in the last semester of the Software Engineering program? (campus: -)  
  wanted `roadmap:37#c8`, got: `roadmap:161#c3`, `roadmap:220#c3`, `file:a0e88465-da78-4359-bb30-a56a0b04d341#c189`, …
- **q_083** how many credit hours is BS CS at E-8  
  searched as: How many credit hours is the BS (CS) programme at E-8? (campus: E8)  
  wanted `roadmap_list:undergraduate#c3`, got: `page:4688#c15`, `page:4688#c8`, `page:4688#c9`, …
- **q_084** does the MBA marketing track have a digital marketing course?  
  searched as: Does the MBA marketing track have a digital marketing course? (campus: -)  
  wanted `url:/home/academicroadmapdetails?roadmapid=101#c2`, got: `file:2a7b8d6f-91f0-4ee5-ab25-f531091f107f#c17`, `file:c4f236fd-5f24-4673-b366-0110c973ed4c#c111`, `file:2a7b8d6f-91f0-4ee5-ab25-f531091f107f#c92`, …
- **q_089** who wrote about fluoride being harmful in the bahria medical journal  
  searched as: who wrote about fluoride being harmful in the bahria medical journal (campus: -)  
  wanted `url:/home/facultydetails?facultyid=247#c3`, got: `url:/home/facultydetails?facultyid=83#c2`, `url:/home/facultydetails?facultyid=73#c6`, `url:/home/facultydetails?facultyid=145#c2`, …
- **q_090** which islamabad teacher presented on spotting plant diseases with deep learning  
  searched as: Which Islamabad teacher presented on spotting plant diseases with deep learning? (campus: ISB)  
  wanted `url:/home/facultydetails?facultyid=3#c4`, got: `file:deda693a-141e-4fdd-ac99-15cbf0e367e7#c7`, `file:1bf8edca-9ba0-4888-91b9-a898a74dba12#c13`, `faculty:index#c46`, …
