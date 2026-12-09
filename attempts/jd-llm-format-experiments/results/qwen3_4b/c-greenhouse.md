Okay, the user wants me to restructure a job description into clean Markdown. Let me go through this carefully.

First, I need to identify all the key sections from the original text. The job title is "Data Scientist" at Harbor Analytics in the US with remote work. The original has a "The Role" section, "What you will do", "What you bring", "How we work", and a note about compensation.

I should use headings for each major section. For "The Role", I'll make it a level 2 heading. Then "What you will do" becomes another level 2 heading with bullet points since the original lists specific duties. 

Looking at the duties: "Define the prediction target with the clinical operations lead." That's one bullet. "Build a baseline before any complex model." Second bullet. "Report precision and recall at the operating point the clinic chooses." Third bullet. "Hand the scored file to the warehouse team." Fourth bullet. "You will not deploy to production yourself." Fifth bullet. 

For "What you bring", it's a list too: "Two years in a data science role." "SQL you can read aloud." "Comfort explaining a false positive to a non-technical lead." "Python for analysis." I'll make these bullet points.

"How we work" section has: "Small team of six." "Written updates every Friday." "No on-call." These should be bullet points as well.

The last sentence says this description doesn't list compensation etc., so I'll add that as a note after the sections without using markdown for it.

Important rules: Never invent anything. Don't add equal-opportunity line. Drop tracking IDs and HTML tags. Don't wrap in code fence. Output only markdown.

I need to check if I'm missing any details. The original says "United States - Remote" - I'll put that in the job title section as a subtitle. 

Let me structure it:

# Data Scientist
*Harbor Analytics*  
*United States - Remote*

## The Role
[paragraph]

## What you will do
- bullet 1
- bullet 2
...

Wait, the original says "You will own one forecasting model..." but in the restructured version, I should keep it as is without adding. The user said "use headings, short paragraphs, and bullets only for text that is already present". So for "What you will do", it's a list of actions that are already in bullet form in the original? Wait no, the original has it as a paragraph but with semicolons? Let me check.

Original text: "What you will do\nDefine the prediction target with the clinical operations lead. Build a baseline before any complex model. Report precision and recall at the operating point the clinic chooses. Hand the scored file to the warehouse team. You will not deploy to production yourself."

Ah, it's written as a list of sentences without bullets. But the user says "bullets only for text that is already present". Since the original has these as separate phrases, I can convert to bullet points because that's how the text is structured (it's a list of actions). The user says "use bullets only for text that is already present" - meaning if the original has a list, use bullets. Here it's written as a run-on sentence but it's clearly four distinct actions. I think it's safe to use bullets.

Similarly for