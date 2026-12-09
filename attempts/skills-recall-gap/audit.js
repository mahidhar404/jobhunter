/* Score skills_extract.js against a JSONL of {id,title,description,skill_tags}.
   Read-only. No jobs.db write. Run: node attempts/skills-recall-gap/audit.js [jsonl] */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..", "..");
const jsonl = process.argv[2] || "/tmp/jh-skills-full.jsonl";
const src = fs.readFileSync(path.join(root, "dashboard/static/skills_extract.js"), "utf8");
const context = {};
vm.createContext(context);
vm.runInContext(src, context);
const extract = context.extractSkillGroups;

const extra = require(path.join(root, "attempts/skills-extract-champion/extra_lexicon.js"));

const SUPPLEMENT = [
  { name: "Guidewire", cat: "tools", pattern: "\\bGuidewire\\b", flags: "" },
  { name: "Guidewire ClaimCenter", cat: "tools", pattern: "\\bGuidewire\\s+ClaimCenter\\b", flags: "" },
  { name: "ClaimCenter", cat: "tools", pattern: "\\bClaimCenter\\b", flags: "" },
  { name: "PolicyCenter", cat: "tools", pattern: "\\bPolicyCenter\\b", flags: "" },
  { name: "BillingCenter", cat: "tools", pattern: "\\bBillingCenter\\b", flags: "" },
  { name: "SOAP", cat: "tools", pattern: "\\bSOAP\\b", flags: "" },
  { name: "Agile", cat: "tools", pattern: "\\bAgile\\b", flags: "" },
  { name: "Scrum", cat: "tools", pattern: "\\bScrum\\b", flags: "" },
  { name: "Kanban", cat: "tools", pattern: "\\bKanban\\b", flags: "" },
  { name: "Integration Gateway", cat: "tools", pattern: "\\bIntegration\\s+Gateway\\b", flags: "" },
  { name: "XML", cat: "languages", pattern: "\\bXML\\b", flags: "" },
  { name: "YAML", cat: "languages", pattern: "\\bYAML\\b", flags: "i" },
  { name: "gRPC", cat: "frameworks", pattern: "\\bgRPC\\b", flags: "" },
  { name: "RabbitMQ", cat: "data", pattern: "\\bRabbitMQ\\b", flags: "i" },
  { name: "DynamoDB", cat: "data", pattern: "\\bDynamoDB\\b", flags: "i" },
  { name: "Cassandra", cat: "data", pattern: "\\bCassandra\\b", flags: "i" },
  { name: "Informatica", cat: "tools", pattern: "\\bInformatica\\b", flags: "i" },
  { name: "Talend", cat: "tools", pattern: "\\bTalend\\b", flags: "i" },
  { name: "Airbyte", cat: "data", pattern: "\\bAirbyte\\b", flags: "i" },
  { name: "Kafka", cat: "data", pattern: "\\bKafka\\b", flags: "i" },
  { name: "Snowflake", cat: "data", pattern: "\\bSnowflake\\b", flags: "i" },
  { name: "dbt", cat: "data", pattern: "\\bdbt\\b", flags: "" },
  { name: "Spark", cat: "data", pattern: "\\b(?:Apache\\s+)?Spark\\b", flags: "i" },
  { name: "Python", cat: "languages", pattern: "\\bPython\\b", flags: "i" },
  { name: "SQL", cat: "languages", pattern: "\\bSQL\\b", flags: "i" },
  { name: "AWS", cat: "cloud", pattern: "\\bAWS\\b", flags: "" },
];

const SOFT = ["Leadership", "Communication", "Mentoring", "Collaboration", "Stakeholder management", "Problem solving"];
const ROLE = /^(?:(?:senior|junior|staff|principal|lead|sr|jr|associate|applied|forward deployed)\s+)*(?:data|software|machine learning|ml|ai|genai|backend|frontend|full[\s-]?stack|devops|platform|cloud|analytics|bi|research|analytics|database|prompt|mlops|etl|infra|infrastructure)?\s*(?:engineer|engineers|developer|developers|scientist|scientists|analyst|analysts|architect|architects|manager|consultant|specialist|researcher|intern)s?$/i;

function heldOut(id) {
  let h = 0;
  const s = String(id || "");
  for (let i = 0; i < s.length; i++) h = (Math.imul(h, 33) + s.charCodeAt(i)) >>> 0;
  return h % 5 === 0;
}

function flatNames(groups) {
  const out = [];
  for (const k of Object.keys(groups || {})) {
    for (const name of groups[k] || []) out.push(name);
  }
  return out;
}

function hasName(names, probe) {
  const want = probe.toLowerCase();
  return names.some((n) => String(n).toLowerCase() === want);
}

function parseTags(raw) {
  if (Array.isArray(raw)) return raw;
  const s = String(raw || "").trim();
  if (!s) return [];
  try {
    if (s.startsWith("[")) return JSON.parse(s);
  } catch (err) { /* fall through */ }
  return s.split(/[,;|]/).map((t) => t.trim()).filter(Boolean);
}

function normRole(s) {
  return String(s || "")
    .toLowerCase()
    .replace(/\([^)]*\)/g, " ")
    .replace(/[^a-z0-9+.#\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const jobs = fs.readFileSync(jsonl, "utf8").split("\n").filter(Boolean).map((line) => JSON.parse(line));
const probes = [];
const seenProbe = {};
for (const row of extra.concat(SUPPLEMENT)) {
  const key = row.name.toLowerCase();
  if (seenProbe[key]) continue;
  seenProbe[key] = true;
  probes.push({ name: row.name, re: new RegExp(row.pattern, row.flags || "") });
}

const miss = {};
const hit = {};
const present = {};
let microHit = { all: 0, held: 0, train: 0 };
let microN = { all: 0, held: 0, train: 0 };
let softJobs = 0;
let echoJobs = 0;
let echoTags = 0;
let tagCount = 0;
let detectedCount = 0;
let detectedMax = 0;
const detectedTerms = {};
let flexon = null;
const knownKeep = ["Python", "SQL", "AWS"];
let knownHit = 0;
let knownN = 0;

for (const job of jobs) {
  const text = String(job.description || "");
  const tags = parseTags(job.skill_tags);
  const groups = extract({
    title: job.title,
    description: text,
    skill_tags: tags,
    skills: parseTags(job.skills),
    tags: parseTags(job.tags),
  });
  const names = flatNames(groups);
  tagCount += names.length;
  const detected = groups.detected || [];
  detectedCount += detected.length;
  if (detected.length > detectedMax) detectedMax = detected.length;
  for (const name of detected) detectedTerms[name] = (detectedTerms[name] || 0) + 1;
  const bucket = heldOut(job.id) ? "held" : "train";
  if (SOFT.some((n) => names.includes(n))) softJobs += 1;
  const role = normRole(job.title);
  let echoed = false;
  for (const name of groups.other || []) {
    const t = normRole(name);
    if (!t) continue;
    if (ROLE.test(t) || t === role || (role && role.includes(t) && t.length >= 8)) {
      echoTags += 1;
      echoed = true;
    }
  }
  if (echoed) echoJobs += 1;
  for (const probe of probes) {
    if (!probe.re.test(text)) continue;
    present[probe.name] = (present[probe.name] || 0) + 1;
    microN.all += 1;
    microN[bucket] += 1;
    if (knownKeep.includes(probe.name)) {
      knownN += 1;
      if (hasName(names, probe.name)) knownHit += 1;
    }
    if (hasName(names, probe.name)) {
      hit[probe.name] = (hit[probe.name] || 0) + 1;
      microHit.all += 1;
      microHit[bucket] += 1;
    } else {
      miss[probe.name] = (miss[probe.name] || 0) + 1;
    }
  }
  if (String(job.id).includes("116355")) {
    flexon = {
      id: job.id,
      heldOut: heldOut(job.id),
      names,
      groups,
    };
  }
}

const ranked = Object.keys(miss)
  .map((name) => ({ name, miss: miss[name], present: present[name] || 0, hit: hit[name] || 0 }))
  .sort((a, b) => b.miss - a.miss || b.present - a.present);

const summary = {
  jobs: jobs.length,
  heldOutJobs: jobs.filter((j) => heldOut(j.id)).length,
  trainJobs: jobs.filter((j) => !heldOut(j.id)).length,
  microRecallAll: microN.all ? microHit.all / microN.all : 0,
  microRecallHeld: microN.held ? microHit.held / microN.held : 0,
  microRecallTrain: microN.train ? microHit.train / microN.train : 0,
  microN,
  microHit,
  knownRecall: knownN ? knownHit / knownN : 0,
  knownN,
  knownHit,
  softEmitJobs: softJobs,
  softEmitRate: jobs.length ? softJobs / jobs.length : 0,
  echoJobs,
  echoTags,
  meanTags: jobs.length ? tagCount / jobs.length : 0,
  meanDetected: jobs.length ? detectedCount / jobs.length : 0,
  detectedMax,
  topDetected: Object.entries(detectedTerms).sort((a, b) => b[1] - a[1]).slice(0, 30),
  flexon,
  topMisses: ranked.slice(0, 40),
};

console.log(JSON.stringify(summary, null, 2));
