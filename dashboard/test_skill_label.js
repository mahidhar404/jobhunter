/* Display formatter for skill names (display only; lives in filter_drawer.js). Run: node test_skill_label.js */
const assert = require("assert");
const { skillLabel } = require("./static/filter_drawer.js");
const cases = {
  "machine learning": "Machine Learning", "MACHINE LEARNING": "Machine Learning", "  deep   learning ": "Deep Learning",
  sql: "SQL", aws: "AWS", gcp: "GCP", nlp: "NLP", etl: "ETL", ml: "ML", ai: "AI", llm: "LLM", llms: "LLMs", api: "API", rest: "REST",
  "ci/cd": "CI/CD", "ab testing": "A/B Testing", "a/b testing": "A/B Testing", pytorch: "PyTorch", tensorflow: "TensorFlow",
  "scikit-learn": "Scikit-learn", postgresql: "PostgreSQL", mysql: "MySQL", nosql: "NoSQL", mongodb: "MongoDB",
  javascript: "JavaScript", typescript: "TypeScript", graphql: "GraphQL", dbt: "dbt", "power bi": "Power BI", tableau: "Tableau",
  spark: "Spark", pyspark: "PySpark", hadoop: "Hadoop", kafka: "Kafka", airflow: "Airflow", docker: "Docker", kubernetes: "Kubernetes",
  r: "R", "c++": "C++", "c#": "C#", ".net": ".NET", "node.js": "Node.js",
  "stakeholder management": "Stakeholder Management", "ruby on rails": "Ruby on Rails", "data engineering and analytics": "Data Engineering and Analytics",
  "event-driven": "Event-driven", "pub/sub": "Pub/Sub", "ai/ml": "AI/ML", "t-sql": "T-SQL", "vs code": "VS Code",
  langchain: "LangChain", LangChain: "LangChain", "natural language processing (nlp)": "Natural Language Processing (NLP)", "": ""
};
for (const k of Object.keys(cases)) assert.strictEqual(skillLabel(k), cases[k], JSON.stringify(k));
assert.strictEqual(skillLabel(null), "");
assert.strictEqual(skillLabel("Python"), "Python");
console.log("skill label ok (" + Object.keys(cases).length + " cases)");
