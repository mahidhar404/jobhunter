We are restructuring the job description into clean Markdown.
 Steps:
 1. Drop tracking ids and HTML tags (there are none here).
 2. Use headings, short paragraphs, and bullets only for text that is already present.
 3. Never invent duties, tools, salary, degrees, visas, benefits, or employers.
 4. Do not add an equal-opportunity line.
 5. Output only the markdown.

 Original text:

 # Machine Learning Engineer - Lumen Labs

 **Location:** Austin, TX (hybrid, 2 days onsite)
 **Team:** Recommendations

 We already use markdown-ish text but it is messy.

 Responsibilities
 - Train ranking models for the home feed
 - Monitor offline metrics: NDCG and calibration
 - Ship features with the platform group

 Requirements
 * Python and PyTorch
 * Experience taking a model from notebook to a scheduled job
 * Clear writing

 Nice to have: feature stores. We do not require a PhD. Visa sponsorship is not mentioned in this posting.

 We note:
 - The title is "Machine Learning Engineer - Lumen Labs"
 - Location and Team are given as bolded text.
 - The phrase "We already use markdown-ish text but it is messy." is a comment that we should drop? The instruction says: "Drop tracking ids and HTML tags" and we don't have tracking ids. But note: the instruction says "use bullets only for text that is already present". The phrase "We already use markdown-ish text but it is messy." is not a bullet point and not a duty, so we drop it? Actually, the instruction says: "Never invent duties, ...". We are not to add anything. So we should remove that sentence because it's not part of the job description structure? The original says: "We already use markdown-ish text but it is messy." - this seems to be a note from the person writing the job description, not part of the actual job description. We are to restructure the existing job-description text. So we drop that sentence.

 Plan:
 - Start with a heading: # Machine Learning Engineer - Lumen Labs
 - Then a paragraph for location and team? But note: the original has them as bolded. We can do:
      **Location:** Austin, TX (hybrid, : 2 days onsite)
      **Team:** Recommendations

 However, the instruction says: "Use headings, short paragraphs, and bullets only for text that is already present". So we can write:

   ### Location
   Austin, TX (hybrid, 2 days onsite)

   ### Team
   Recommendations

 But note: the original has them as two lines with bold. Alternatively, we can do:

   **Location:** Austin, TX (hybrid, 2 days onsite)  
   **Team:** Recommendations

 But the instruction says: "Do not wrap the answer in a code fence". We output only markdown.

 However, the instruction says: "Never invent duties, ...". We are not to add anything. So we must not change the meaning.

 Let's restructure:

   We'll have:
     - A top-level heading: # Machine Learning Engineer - Lumen Labs
     - Then a section for Location and Team? Or we can do two paragraphs? But the original has them as two separate lines.

   Alternatively, we can do:

     # Machine Learning Engineer - Lumen Labs

     **Location:** Austin,