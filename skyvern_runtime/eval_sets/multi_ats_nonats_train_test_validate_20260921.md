# Multi-ATS + non-ATS train/test/validate

Locked by Nami (Cases) 2026-09-21 for Yogesh multi-ATS+non-ATS scope.
Rules: live GET (soft-404/410 filtered); disjoint tenants; **TRAIN = fixes only**; **TEST/VALIDATE sealed**.
Platforms covered: Workday, Greenhouse, Lever, Ashby, SmartRecruiters, iCIMS, applytojob/JazzHR, unknown/non-ATS.
Total **15** · TRAIN 9 · TEST 3 · VALIDATE 3

## TRAIN (9) — fixes only
1. **workday** · Generac — Data Science Analyst
   tenant=`generac`
   `https://generac.wd5.myworkdayjobs.com/external/job/waukesha-wi---usa/data-science-analyst_jr15318/apply`
2. **workday** · Brown Brothers Harriman — Senior AI Engineer
   tenant=`bbh`
   `https://bbh.wd5.myworkdayjobs.com/BBH/job/Boston/Senior-AI-Engineer_72160/apply`
3. **greenhouse** · Dragos — Senior AI/ML Engineer
   tenant=`dragos`
   `https://job-boards.greenhouse.io/dragos/jobs/5364876008`
4. **lever** · Grid — Senior Machine Learning Engineer
   tenant=`Grid`
   `https://jobs.lever.co/Grid/835ebab1-aa70-44da-be98-2329b32eba4c`
5. **ashby** · LAI — Senior/Staff/Principal ML Engineer
   tenant=`LAI`
   `https://jobs.ashbyhq.com/LAI/796b3ef2-c7c5-438a-8b4f-5ee1ee316668`
6. **unknown** · Rockefeller Capital Management — Summer Analyst - Program Management
   tenant=`rockco`
   `https://careers.rockco.com/jobs/5353/job`
7. **smartrecruiters** · ServiceNow — ML Engineer, Agentic AI Systems
   tenant=`servicenow`
   `https://jobs.smartrecruiters.com/ServiceNow/744000139371929-machine-learning-engineer-agentic-ai-systems-moveworks`
8. **icims** · TekSynap — iCIMS career job
   tenant=`teksynap`
   `https://careers-teksynap.icims.com/jobs/9495/job`
9. **applytojob** · Fresh Consulting — Senior Electrical Engineer
   tenant=`freshconsulting`
   `https://freshconsulting.applytojob.com/apply/L2WS0ed27M/Senior-Electrical-Engineer`

## TEST (3) — SEALED
1. **ashby** · Socure — Senior Product Manager, Core Fraud
   tenant=`socure`
   `https://jobs.ashbyhq.com/socure/c102743f-f368-4393-8776-3a83a461fd0d`
2. **greenhouse** · Stripe — Open role (GH board)
   tenant=`stripe`
   `https://job-boards.greenhouse.io/stripe/jobs/5515078`
3. **lever** · Egen — Senior AI Engineer
   tenant=`egen`
   `https://jobs.lever.co/egen/1b870652-5768-45e9-b55b-4420e6402314`

## VALIDATE (3) — SEALED
1. **greenhouse** · Tax Relief Advocates — Junior ML Engineer
   tenant=`taxreliefadvocates`
   `https://job-boards.greenhouse.io/taxreliefadvocates/jobs/4759563008`
2. **lever** · Utility Global — Director, Ceramic Technology
   tenant=`utilityglobal`
   `https://jobs.lever.co/utilityglobal/ba22d077-faeb-4665-8b49-a178a66c9021`
3. **workday** · Quantiphi — Senior Data Engineer AWS Quicksight
   tenant=`quantiphi`
   `https://quantiphi.wd1.myworkdayjobs.com/Careers_at_Quantiphi/job/USA---Remote/Senior-Data-Engineer---AWS---Quicksight_JR11459/apply`
