/* Skill tag extractor. Run: node dashboard/test_skills_extract.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const staticDir = path.join(__dirname, "static");
const src = fs.readFileSync(path.join(staticDir, "skills_extract.js"), "utf8");
const context = {};
vm.createContext(context);
vm.runInContext(src, context);

const extract = context.extractSkillGroups;
const render = context.renderSkillSectionsHtml;
assert.equal(typeof extract, "function");
assert.equal(typeof render, "function");

const SAMPLE = [
  "Senior Data Scientist",
  "Build models in Python, SQL, and R.",
  "AWS and Docker run the jobs.",
  "PyTorch and scikit-learn for training.",
  "React for the review tool.",
  "Snowflake is the warehouse.",
  "Strong communication with partners.",
].join("\n");

const groups = extract({ title: "Senior Data Scientist", description: SAMPLE });
const flat = Object.values(groups).flat();
for (const name of ["Python", "SQL", "AWS", "Docker", "PyTorch", "React", "Snowflake"]) {
  assert.ok(flat.includes(name), "missing " + name + " in " + flat.join(","));
}
assert.ok(groups.languages.includes("Python"));
assert.ok(groups.languages.includes("SQL"));
assert.ok(groups.cloud.includes("AWS"));
assert.ok(groups.cloud.includes("Docker"));
assert.ok(groups.frameworks.includes("PyTorch"));
assert.ok(groups.frameworks.includes("React"));
assert.ok(groups.data.includes("Snowflake"));
assert.equal(groups.languages.includes("Java"), false);

const jsOnly = extract({ description: "We write JavaScript services." });
assert.ok(jsOnly.languages.includes("JavaScript"));
assert.equal(jsOnly.languages.includes("Java"), false);

const javaOnly = extract({ description: "Java 17 services, not a browser stack." });
assert.ok(javaOnly.languages.includes("Java"));
assert.equal(javaOnly.languages.includes("JavaScript"), false);

const noReact = extract({ description: "You will react to customer tickets quickly." });
assert.equal(noReact.frameworks.includes("React"), false);

const stored = extract({ skill_tags: ["python", "sql"], title: "Analyst" });
assert.ok(stored.languages.includes("Python"));
assert.ok(stored.languages.includes("SQL"));

const empty = extract({ title: "", description: "" });
assert.equal(Object.values(empty).flat().length, 0);

const added = extract({
  description: [
    "Build RAG pipelines and CI/CD with GraphQL, SQL Server, and Matplotlib.",
    "Use OpenAI, JAX, and S3.",
    "A background in statistics and neural networks.",
    "ChatGPT and GenAI are in the stack.",
    "Time-series features and microservices.",
  ].join(" "),
});
for (const name of [
  "RAG",
  "CI/CD",
  "GraphQL",
  "SQL Server",
  "Matplotlib",
  "OpenAI",
  "JAX",
  "S3",
  "Statistics",
  "Neural Networks",
  "GPT",
  "Generative AI",
  "Time Series",
  "Microservices",
]) {
  assert.ok(Object.values(added).flat().includes(name), "missing added " + name);
}
assert.ok(added.data.includes("RAG"));
assert.ok(added.cloud.includes("CI/CD"));
assert.ok(added.cloud.includes("S3"));
assert.ok(added.frameworks.includes("GraphQL"));
assert.ok(added.tools.includes("OpenAI"));
assert.equal(added.languages.includes("Java"), false);

const html = render(groups);
assert.ok(html.includes('id="job-skills"'));
assert.ok(html.includes("Languages"));
assert.ok(html.includes("Frameworks/Libraries"));
assert.ok(html.includes("Cloud/DevOps"));
assert.ok(html.includes("Data/ML"));
assert.ok(html.includes("skill-lang"));
assert.ok(html.includes("skill-cloud"));
assert.ok(html.includes("skill-data"));
assert.equal(html.includes("<script"), false);

const hostile = render({
  languages: ["<img src=x onerror=alert(1)>"],
  frameworks: [],
  tools: [],
  cloud: [],
  data: [],
  other: [],
});
assert.ok(hostile.includes("&lt;img"));
assert.equal(hostile.includes("<img"), false);

const portal = fs.readFileSync(path.join(staticDir, "portal.js"), "utf8");
const app = fs.readFileSync(path.join(staticDir, "app.js"), "utf8");
const portalHtml = fs.readFileSync(path.join(staticDir, "portal.html"), "utf8");
const indexHtml = fs.readFileSync(path.join(staticDir, "index.html"), "utf8");
assert.ok(portal.includes("skillsSectionHtml"));
assert.ok(portal.includes("detail-tags"));
assert.ok(portal.includes("sourceChipsHtml"));
assert.ok(app.includes("dossierSkillsHtml"));
assert.ok(app.includes("dossierOpenTagsHtml"));
/* Portal blaze-1 defers skills_extract until ensureJdTools (detail/Champion). */
assert.ok(portal.includes('skills_extract.js?v=skills-tags-6'));
assert.ok(portal.includes("ensureJdTools"));
assert.ok(!/src=["']\/skills_extract\.js/.test(portalHtml), "portal.html does not eagerly load skills");
assert.ok(indexHtml.includes("skills_extract.js"));
assert.ok(indexHtml.includes("skill-lang"));
assert.ok(portalHtml.includes("gap=skill-gap-1"));
assert.ok(portalHtml.includes("align=skill-col-1"));
function assertSkillChipGap(label, css) {
  const row = css.match(/\.skill-cat\s*\{([^}]+)\}/);
  assert.ok(row, label + " .skill-cat");
  assert.ok(/display:\s*grid/.test(row[1]), label + " display grid");
  assert.ok(/grid-template-columns:\s*14em\s+minmax\(0,\s*1fr\)/.test(row[1]), label + " 14em column");
  assert.ok(/font-size:\s*10px/.test(row[1]), label + " 10px so 14em is 140px");
  const rule = css.match(/\.skill-cat \.meta-line\s*\{([^}]+)\}/);
  assert.ok(rule, label + " .skill-cat .meta-line");
  assert.ok(/display:\s*flex/.test(rule[1]), label + " display flex");
  assert.ok(/flex-wrap:\s*wrap/.test(rule[1]), label + " flex-wrap");
  assert.ok(/gap:\s*4px\s*;/.test(rule[1]), label + " gap 4px");
}
assertSkillChipGap("index", indexHtml);
assertSkillChipGap("shell", fs.readFileSync(path.join(staticDir, "omnidex-shell.css"), "utf8"));

const fluff = extract({
  title: "Applied Software Engineer",
  description: [
    "You will join our leadership team.",
    "We value communication across the company.",
    "Stakeholder problem-solving is how we work.",
    "Build services in Python on AWS.",
  ].join("\n"),
});
assert.equal(fluff.other.includes("Leadership"), false);
assert.equal(fluff.other.includes("Communication"), false);
assert.equal(fluff.other.includes("Problem solving"), false);
assert.ok(fluff.languages.includes("Python"));
assert.ok(fluff.cloud.includes("AWS"));

const required = extract({
  description: [
    "About the company",
    "Our leadership team ships Python.",
    "Requirements",
    "Strong communication skills.",
    "Strong problem-solving skills.",
    "Must have SQL.",
  ].join("\n"),
});
assert.ok(required.other.includes("Communication"), required.other.join(","));
assert.ok(required.other.includes("Problem solving"), required.other.join(","));
assert.equal(required.other.includes("Leadership"), false);
assert.ok(required.languages.includes("Python"));
assert.ok(required.languages.includes("SQL"));

const looseSoft = extract({
  description: [
    "You must have excellent communication skills and the ability to show leadership.",
    "Build services in Python on AWS.",
  ].join("\n"),
});
assert.equal(looseSoft.other.includes("Communication"), false);
assert.equal(looseSoft.other.includes("Leadership"), false);
assert.ok(looseSoft.languages.includes("Python"));
assert.ok(looseSoft.cloud.includes("AWS"));

const season = extract({ description: "We hire this spring for a Python role." });
assert.equal(season.frameworks.includes("Spring"), false);
assert.ok(season.languages.includes("Python"));

const springBoot = extract({ description: "Java services on Spring Boot." });
assert.ok(springBoot.frameworks.includes("Spring"));
assert.ok(springBoot.languages.includes("Java"));

const SOFT = ["Leadership", "Communication", "Problem solving", "Collaboration", "Mentoring"];
let fluffJobs = 0;
let ungatedHits = 0;
let gatedHits = 0;
let techKept = 0;
for (let i = 0; i < 120; i++) {
  const fluff = i < 100;
  const description = fluff
    ? "Our leadership team values communication, collaboration, and problem-solving across the company. Build it in Python on AWS with SQL."
    : "Requirements\nStrong communication skills.\nMust have SQL.\nPython and AWS.\n";
  const groups = extract({ title: "Data Scientist", description: description });
  const other = groups.other || [];
  const hit = SOFT.some(name => other.includes(name));
  if (fluff) {
    fluffJobs += 1;
    ungatedHits += 1;
    if (hit) gatedHits += 1;
  }
  if ((groups.languages || []).includes("Python") && (groups.languages || []).includes("SQL") && (groups.cloud || []).includes("AWS")) {
    techKept += 1;
  }
}
const before = ungatedHits / fluffJobs;
const after = gatedHits / fluffJobs;
if (!(after <= before / 2)) {
  throw new Error("soft FP rate " + after + " not halved from " + before);
}
if (techKept !== 120) throw new Error("tech recall " + techKept + "/120");
console.log("soft-fp fluff before=" + before.toFixed(3) + " after=" + after.toFixed(3) + " tech=" + techKept + "/120");

const FLEXON = [
  "Pay Range:$50/hr - $60/hr on C2C",
  "Job Description",
  "Lead the design, development, implementation, and support of Guidewire ClaimCenter integration solutions across enterprise applications and third-party systems.",
  "Own end-to-end integration architecture involving Guidewire ClaimCenter, vendor systems, financial systems, and external service providers.",
  "Provide technical leadership to onsite and offshore development teams, ensuring adherence to solution architecture, coding standards, and best practices.",
  "Drive requirements analysis, solution design, effort estimation, sprint planning, and technical delivery in Agile/Scrum environments.",
  "Design and develop REST/SOAP services, messaging integrations, batch interfaces, event-driven integrations, and Integration Gateway solutions.",
  "Collaborate with business stakeholders, architects, product owners, and project managers to translate business requirements into scalable technical solutions.",
  "Ensure seamless integration between Guidewire ClaimCenter and cloud/on-premise enterprise applications while maintaining performance, scalability, and security standards.",
  "Lead code reviews, technical design reviews, root cause analysis, and resolution of complex production issues.",
  "Support Guidewire Cloud implementation and migration initiatives, including modernization of legacy integrations and services.",
  "Mentor and guide development teams on Guidewire best practices, integration frameworks, cloud technologies, and enterprise architecture standards.",
  "Work closely with QA, and business teams to ensure successful delivery of releases and production deployments.",
].join("\n");
const flexGroups = extract({
  title: "Data Engineer(116355-1)",
  description: FLEXON,
  skill_tags: ["data engineer"],
});
const flexNames = Object.values(flexGroups).flat();
for (const name of [
  "Guidewire ClaimCenter",
  "Guidewire",
  "ClaimCenter",
  "SOAP",
  "Agile",
  "Scrum",
  "Integration Gateway",
  "Guidewire Cloud",
  "Event-driven",
  "On-premise",
  "REST",
]) {
  assert.ok(flexNames.includes(name), "flexon missing " + name + " in " + flexNames.join(","));
}
assert.equal(flexNames.includes("data engineer"), false);
assert.equal(flexNames.includes("Leadership"), false);
assert.equal(flexNames.map((n) => n.toLowerCase()).includes("cloud"), false);
assert.equal(flexNames.map((n) => n.toLowerCase()).includes("enterprise"), false);

const narrative = extract({
  title: "Data Engineer",
  description: [
    "Our leadership team values communication and collaboration.",
    "We hire this spring.",
    "You will react to tickets quickly.",
    "The data engineer will join the team in New York.",
  ].join("\n"),
  skill_tags: ["data engineer"],
});
assert.equal(Object.values(narrative).flat().length, 0, JSON.stringify(narrative));

const detectedHtml = render({
  languages: [],
  frameworks: [],
  tools: [],
  cloud: [],
  data: [],
  detected: ["Temporal"],
  other: [],
});
assert.ok(detectedHtml.includes("Detected"));
assert.ok(detectedHtml.includes("Temporal"));
assert.ok(detectedHtml.includes("skill-tool"));

const hl = {};
hl.globalThis = hl;
vm.createContext(hl);
vm.runInContext(src, hl);
vm.runInContext(fs.readFileSync(path.join(staticDir, "jd_format.js"), "utf8"), hl);
const markedHtml = hl.highlightJdPlain(FLEXON, {});
const marked = [];
const markRe = /<mark class="jd-hl jd-hl-skill">([\s\S]*?)<\/mark>/g;
let markHit;
while ((markHit = markRe.exec(markedHtml))) marked.push(markHit[1]);
const markedBlob = marked.join("\n").toLowerCase();
for (const name of ["Guidewire ClaimCenter", "SOAP", "Agile", "Scrum", "Integration Gateway", "REST", "event-driven", "on-premise"]) {
  assert.ok(markedBlob.includes(name.toLowerCase()), "highlight missing " + name);
}

assert.ok(portal.includes("skills_extract.js?v=skills-tags-6"));
assert.ok(indexHtml.includes("skills_extract.js?v=skills-tags-6"));
console.log("OK test_skills_extract.js");
