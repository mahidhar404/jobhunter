We are given a div with class "job" containing the job description.
 Steps:
 1. Drop tracking ids and HTML tags. We see a span with class "track" and a div with class "job" but we are to output only markdown.
 2. The job title is in a h1: "Analytics Engineer"
 3. There's a paragraph: "Company: Paper Kite"
 4. Another paragraph: "Location: Chicago, IL, United States. Onsite."
 5. A paragraph that has a strong text: "You will<strong> clean messy operational tables</strong>, build the metrics layer, and keep definitions of revenue and active customer in one place. Tools in use: SQL, dbt, and a BI tool. You will not own machine learning models. The hiring manager wants someone who has maintained a dbt project for at least one year. Travel: none."
 6. Then there's a list of 3 bullet points.

 Important: 
   - We must not invent any duties, tools, salary, degrees, visas, benefits, or employers.
   - Do not add an equal-opportunity line.
   - Drop tracking ids and HTML tags.

 Let's break down the text:

   - The paragraph about the job description has a strong text that we need to handle. We can convert the strong text to a markdown bold by using **text**.

   - The list is already in bullet points (ul) but we have to output as markdown bullets.

   - We note that the page repeats the title for tracking pixels, but we are to ignore that.

 Plan for the markdown:

   - Start with a level 1 heading: # Analytics Engineer

   - Then a paragraph for the company: "Company: Paper K.ite" -> but note: the text says "Paper Kite", so we write it as is.

   - Location: "Chicago, IL, United States. Onsite." -> we can write as a paragraph.

   - The next paragraph: we have to convert the strong text to bold. Also, note that the text says: "You will ...". We'll write the entire paragraph as a paragraph.

   - Then the list of 3 bullet points.

 However, note: the original text has a paragraph that says: "The page repeats the title Analytics Engineer again below for tracking pixels. Ignore tracking text." -> we ignore that.

 Steps for the paragraph:

   Original: "You will<strong> clean messy operational tables</strong>, build the metrics layer, and keep definitions of revenue and active customer in one place. Tools in use: SQL, dbt, and a BI tool. You will not own machine learning models. The hiring manager wants someone who has maintained a dbt project for at least one year. Travel: none."

   We convert the strong to bold: so it becomes: "You will **clean messy operational tables**, build the metrics layer, and keep definitions of revenue and active customer in one place. Tools in use: SQL, dbt, and a BI tool. You will not own machine learning models. The hiring manager wants someone who has maintained a dbt project for at least one year. Travel: none."

   But note: the original has a period after "tables" and then a comma? Actually, the strong is only for "clean messy operational tables". So we write it as is.

   Also, note: the text