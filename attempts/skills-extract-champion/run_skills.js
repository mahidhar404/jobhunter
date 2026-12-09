#!/usr/bin/env node
/* Audit, freeze, and score skill extraction. Does not modify product files.
   Usage:
     node attempts/skills-extract-champion/run_skills.js audit
     node attempts/skills-extract-champion/run_skills.js freeze
     node attempts/skills-extract-champion/run_skills.js score --extract dashboard/static/skills_extract.js --gold attempts/skills-extract-champion/corpus/gold_test.jsonl --jobs attempts/skills-extract-champion/corpus/test.jsonl --out attempts/skills-extract-champion/results/baseline-test.json [--misses]
*/
"use strict";

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..", "..");
const DIR = __dirname;
const CORPUS = path.join(DIR, "corpus");
const EXTRACT_DEFAULT = path.join(ROOT, "dashboard", "static", "skills_extract.js");
const EXTRA = require("./extra_lexicon.js");

const GUARDS = [
  { text: "You will react to customer tickets quickly.", absent: ["React"] },
  { text: "We need a go to market plan for the product.", absent: ["Go"] },
  { text: "We write JavaScript services.", absent: ["Java"], present: ["JavaScript"] },
  { text: "Java 17 services, not a browser stack.", absent: ["JavaScript"], present: ["Java"] },
  { text: "Excellent communication with stakeholders.", absent: ["Excel"], present: ["Communication"] },
  { text: "We trust the data pipeline.", absent: ["Rust"] },
  { text: "Join our team in Austin.", absent: ["R", "Go", "C"] },
  { text: "This is a C-suite leadership role.", absent: ["C", "C++", "C#"] },
  { text: "Use scikit-learn and sklearn APIs.", present: ["scikit-learn"] },
  { text: "GitHub Actions runs the deploy.", present: ["GitHub Actions", "GitHub"] },
  { text: "Python 3 and CUDA 12 power the trainer.", present: ["Python"] },
];

const WATCH = ["R", "Go", "Rust", "Flask", "Spark", "Excel", "SAS", "Helm", "Looker", "dbt", "Java", "React", "Hive"];

function loadExtract(file) {
  let src = fs.readFileSync(file, "utf8");
  if (!src.includes("root.SKILL_CATEGORIES = CATEGORIES;")) {
    throw new Error("extractor shape changed: " + file);
  }
  src = src.replace(
    "root.SKILL_CATEGORIES = CATEGORIES;",
    "root.SKILL_CATEGORIES = CATEGORIES; root.plainText = plainText; root.LEXICON = LEXICON;"
  );
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  if (typeof ctx.extractSkillGroups !== "function" || typeof ctx.plainText !== "function") {
    throw new Error("extractor did not export extractSkillGroups/plainText");
  }
  return ctx;
}

function compileExtra(rows) {
  return rows.map((row) => {
    let re;
    try {
      re = new RegExp(row.pattern, row.flags || "");
    } catch (err) {
      throw new Error("bad pattern for " + row.name + ": " + err.message);
    }
    return Object.assign({}, row, { re: re });
  });
}

function readJsonl(file) {
  return fs
    .readFileSync(file, "utf8")
    .split(/\n/)
    .filter((line) => line.trim())
    .map((line) => JSON.parse(line));
}

function flatten(groups) {
  const out = [];
  for (const cat of Object.keys(groups)) {
    const tags = groups[cat] || [];
    for (let i = 0; i < tags.length; i++) out.push({ name: tags[i], cat: cat });
  }
  return out;
}

function matchExtra(plain, compiled) {
  const hits = [];
  for (let i = 0; i < compiled.length; i++) {
    const row = compiled[i];
    row.re.lastIndex = 0;
    const found = row.re.exec(plain);
    if (!found) continue;
    const surface = found[0];
    if (!plain.includes(surface)) {
      throw new Error("surface not in text for " + row.name);
    }
    hits.push({
      name: row.name,
      cat: row.cat,
      surface: surface,
      alias: row.alias || surface,
    });
  }
  return hits;
}

function snippet(plain, surface) {
  const hay = plain.toLowerCase();
  const needle = String(surface || "").toLowerCase();
  const at = needle ? hay.indexOf(needle) : -1;
  if (at < 0) return String(surface || "").slice(0, 80);
  const start = Math.max(0, at - 70);
  const end = Math.min(plain.length, at + surface.length + 70);
  return plain.slice(start, end).replace(/\s+/g, " ");
}

function goldForJob(ctx, compiled, job) {
  const plain = ctx.plainText((job.title || "") + "\n" + (job.text || ""));
  const base = flatten(ctx.extractSkillGroups({ title: job.title, description: job.text })).filter((skill) =>
    keepBaseline(skill.name, plain)
  );
  const extra = matchExtra(plain, compiled);
  const map = new Map();
  for (const skill of base) {
    map.set(skill.name.toLowerCase(), {
      name: skill.name,
      cat: skill.cat,
      origin: "baseline",
    });
  }
  const extraOnly = [];
  for (const skill of extra) {
    const key = skill.name.toLowerCase();
    if (map.has(key)) continue;
    map.set(key, {
      name: skill.name,
      cat: skill.cat,
      origin: "extra",
      surface: skill.surface,
    });
    extraOnly.push(skill);
  }
  return { plain: plain, base: base, extraOnly: extraOnly, skills: Array.from(map.values()) };
}

function keepBaseline(name, plain) {
  if (name === "Excel") return /\bExcel\b/.test(plain);
  if (name === "Go") return hasGoLanguage(plain);
  if (name === "R") return hasRLanguage(plain);
  return true;
}

function hasGoLanguage(plain) {
  if (/\bGolang\b/i.test(plain)) return true;
  const re = /Go(?![A-Za-z])/g;
  let match;
  while ((match = re.exec(plain))) {
    const idx = match.index;
    if (idx > 0 && /[A-Za-z]/.test(plain[idx - 1])) continue;
    const rest = plain.slice(idx + 2);
    if (/^-Live\b/i.test(rest) || /^ Live\b/i.test(rest)) continue;
    return true;
  }
  return false;
}

function hasRLanguage(plain) {
  const re =
    /\bRStudio\b|\bR language\b|\bR programming\b|\bprogramming in R\b|(?:Python|SQL|Scala|Java|SAS),\s*R\b|\bR,\s*(?:Python|SQL|Scala)\b|\b(?:using|with|in) R\b/gi;
  let match;
  while ((match = re.exec(plain))) {
    const end = match.index + match[0].length;
    if (plain[end] === "&") continue;
    return true;
  }
  return false;
}

function productNameSet(ctx) {
  const names = new Set();
  const lex = ctx.LEXICON || [];
  for (let i = 0; i < lex.length; i++) names.add(String(lex[i][0]).toLowerCase());
  names.add("go");
  return names;
}

function audit() {
  const ctx = loadExtract(EXTRACT_DEFAULT);
  const compiled = compileExtra(EXTRA);
  const names = productNameSet(ctx);
  const jobs = readJsonl(path.join(CORPUS, "train.jsonl"));
  const agg = new Map();
  let extraMentions = 0;
  let aliasMentions = 0;
  let newMentions = 0;
  const watch = {};
  for (const name of WATCH) watch[name] = { n: 0, snippets: [] };
  for (const job of jobs) {
    const row = goldForJob(ctx, compiled, job);
    for (const skill of row.base) {
      if (!watch[skill.name]) continue;
      watch[skill.name].n += 1;
      if (watch[skill.name].snippets.length < 2) {
        const lex = (ctx.LEXICON || []).find((item) => item[0] === skill.name);
        let surface = skill.name;
        if (lex && lex[2]) {
          lex[2].lastIndex = 0;
          const found = lex[2].exec(row.plain);
          if (found) surface = found[0];
        }
        watch[skill.name].snippets.push(job.id + " :: " + snippet(row.plain, surface));
      }
    }
    for (const skill of row.extraOnly) {
      extraMentions += 1;
      const kind = names.has(skill.name.toLowerCase()) ? "alias" : "new";
      if (kind === "alias") aliasMentions += 1;
      else newMentions += 1;
      if (!agg.has(skill.name)) {
        agg.set(skill.name, { name: skill.name, cat: skill.cat, kind: kind, n: 0, snippets: [] });
      }
      const bucket = agg.get(skill.name);
      bucket.n += 1;
      if (bucket.snippets.length < 2) {
        bucket.snippets.push(job.id + " :: " + snippet(row.plain, skill.surface));
      }
    }
  }
  const ranked = Array.from(agg.values()).sort((a, b) => b.n - a.n || a.name.localeCompare(b.name));
  const lines = [];
  lines.push(
    "train_jobs " +
      jobs.length +
      " extra_only_mentions " +
      extraMentions +
      " alias_mentions " +
      aliasMentions +
      " new_mentions " +
      newMentions
  );
  lines.push("--- extra skills ---");
  for (const row of ranked) {
    lines.push(row.kind + "\t" + row.n + "\t" + row.cat + "\t" + row.name);
    for (const snip of row.snippets) lines.push("  " + snip);
  }
  lines.push("--- baseline watch ---");
  for (const name of WATCH) {
    lines.push(name + "\t" + watch[name].n);
    for (const snip of watch[name].snippets) lines.push("  " + snip);
  }
  const outDir = path.join(DIR, "results");
  fs.mkdirSync(outDir, { recursive: true });
  const out = path.join(outDir, "train-audit.txt");
  fs.writeFileSync(out, lines.join("\n") + "\n");
  console.log(lines.slice(0, 80).join("\n"));
  console.log("WROTE " + out + " skills " + ranked.length);
}

function freeze() {
  const metaPath = path.join(CORPUS, "gold_meta.json");
  if (fs.existsSync(metaPath)) {
    throw new Error("gold already frozen at " + metaPath);
  }
  const ctx = loadExtract(EXTRACT_DEFAULT);
  const compiled = compileExtra(EXTRA);
  const hash = crypto.createHash("sha256").update(fs.readFileSync(EXTRACT_DEFAULT)).digest("hex");
  const summary = {};
  for (const split of ["train", "dev", "test"]) {
    const jobs = readJsonl(path.join(CORPUS, split + ".jsonl"));
    let mentions = 0;
    let extra = 0;
    const lines = [];
    for (const job of jobs) {
      const row = goldForJob(ctx, compiled, job);
      mentions += row.skills.length;
      extra += row.extraOnly.length;
      lines.push(JSON.stringify({ id: job.id, skills: row.skills }));
    }
    fs.writeFileSync(path.join(CORPUS, "gold_" + split + ".jsonl"), lines.join("\n") + "\n");
    summary[split] = { jobs: jobs.length, mentions: mentions, extra_only: extra };
  }
  const meta = {
    frozen_at: new Date().toISOString(),
    extractor: "dashboard/static/skills_extract.js",
    extractor_sha256: hash,
    extra_lexicon: "attempts/skills-extract-champion/extra_lexicon.js",
    rule: "gold = current extractor spans union extra lexicon spans. Extra spans are regex copies of JD text. Test labels are not a fitting set.",
    summary: summary,
  };
  fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2) + "\n");
  console.log(JSON.stringify(summary, null, 2));
}

function literalHit(term, text) {
  if (term === "Go") {
    return /(?:^|[^A-Za-z])Go(?![A-Za-z])/.test(text) || /\bgolang\b/i.test(text);
  }
  if (term === "R") return false;
  const sensitive = new Set([
    "dbt", "ETL", "ELT", "RAG", "BERT", "GPT", "ML", "JSON", "XML", "YAML", "IAM", "S3",
    "EC2", "ECS", "EKS", "AKS", "GKE", "SQS", "SNS", "RDS", "EMR", "HDFS", "SSIS", "SSRS",
    "DB2", "JAX", "ONNX", "REST", "ELK", "CDK", "CUDA",
  ]);
  const parts = String(term)
    .split(/\s+/)
    .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const flags = sensitive.has(term) ? "" : "i";
  const re = new RegExp("(?<![A-Za-z0-9])" + parts.join("\\s+") + "(?![A-Za-z0-9])", flags);
  return re.test(text);
}

function grounded(name, text, aliases, baselineNames, extraCompiled) {
  if (baselineNames.has(name.toLowerCase())) return true;
  const terms = [name].concat(aliases[name.toLowerCase()] || []);
  for (let i = 0; i < terms.length; i++) {
    if (literalHit(terms[i], text)) return true;
  }
  const key = name.toLowerCase();
  for (let i = 0; i < extraCompiled.length; i++) {
    const row = extraCompiled[i];
    if (row.name.toLowerCase() !== key) continue;
    row.re.lastIndex = 0;
    if (row.re.test(text)) return true;
  }
  return false;
}

function aliasMap() {
  const map = {};
  function add(name, term) {
    const key = name.toLowerCase();
    if (!map[key]) map[key] = [];
    if (!map[key].includes(term)) map[key].push(term);
  }
  const builtin = {
    JavaScript: ["JavaScript", "JSX", "JS"],
    Go: ["Golang"],
    "Machine Learning": ["Machine Learning", "Deep Learning", "ML"],
    "Node.js": ["Node.js", "NodeJS", "Node JS"],
    "scikit-learn": ["scikit-learn", "sklearn", "scikit learn"],
    PostgreSQL: ["PostgreSQL", "Postgres"],
    Kubernetes: ["Kubernetes", "k8s"],
    ETL: ["ETL", "ELT"],
    ".NET": [".NET", "dotnet"],
    "Power BI": ["Power BI", "PowerBI"],
    NLP: ["NLP", "Natural Language Processing"],
    LLM: ["LLM", "LLMs", "Large Language Model"],
    AWS: ["AWS", "Amazon Web Services"],
    GCP: ["GCP", "Google Cloud", "Google Cloud Platform"],
    React: ["React", "React.js", "ReactJS"],
    Vue: ["Vue", "Vue.js", "VueJS"],
    "Next.js": ["Next.js", "NextJS", "Next JS"],
    "Express.js": ["Express.js", "ExpressJS"],
    "Ruby on Rails": ["Ruby on Rails", "Rails", "RoR"],
    "Hugging Face": ["Hugging Face", "HuggingFace"],
    "GitHub Actions": ["GitHub Actions"],
    "C++": ["C++"],
    "C#": ["C#"],
    Elasticsearch: ["Elasticsearch", "OpenSearch"],
    Hive: ["Hive", "Apache Hive", "HiveQL"],
    Spark: ["Spark", "Apache Spark"],
    Swift: ["Swift", "SwiftUI"],
    Communication: ["communication", "communications"],
    Bash: ["Bash", "shell scripting"],
    "CI/CD": ["CI/CD", "CI / CD"],
  };
  for (const name of Object.keys(builtin)) {
    for (const term of builtin[name]) add(name, term);
  }
  for (const row of EXTRA) {
    add(row.name, row.alias || row.name);
    add(row.name, row.name);
  }
  return map;
}

function guardsOf(extract) {
  const fails = [];
  for (const row of GUARDS) {
    const names = new Set(flatten(extract({ title: "", description: row.text })).map((s) => s.name));
    for (const absent of row.absent || []) {
      if (names.has(absent)) fails.push("present " + absent + " in: " + row.text);
    }
    for (const present of row.present || []) {
      if (!names.has(present)) fails.push("missing " + present + " in: " + row.text);
    }
  }
  return fails;
}

function score(argv) {
  const extractPath = absArg(argv, "--extract", EXTRACT_DEFAULT);
  const goldPath = absArg(argv, "--gold");
  const jobsPath = absArg(argv, "--jobs");
  const outPath = absArg(argv, "--out", "");
  const wantMisses = argv.includes("--misses");
  const ctx = loadExtract(extractPath);
  const baseCtx = loadExtract(EXTRACT_DEFAULT);
  const jobs = readJsonl(jobsPath);
  const goldRows = readJsonl(goldPath);
  const goldById = new Map(goldRows.map((row) => [row.id, row.skills || []]));
  const aliases = aliasMap();
  const extraCompiled = compileExtra(EXTRA);
  let goldN = 0;
  let predN = 0;
  let tp = 0;
  let catGold = 0;
  let catHit = 0;
  let goldNonempty = 0;
  let emptyMiss = 0;
  let ungrounded = 0;
  let macroR = 0;
  let macroP = 0;
  const fnCounts = {};
  const fpCounts = {};
  const ungroundedExamples = [];
  for (const job of jobs) {
    const gold = goldById.get(job.id) || [];
    const goldNames = new Map();
    for (const skill of gold) goldNames.set(skill.name.toLowerCase(), skill);
    const plain = baseCtx.plainText((job.title || "") + "\n" + (job.text || ""));
    const baseNames = new Set(
      flatten(baseCtx.extractSkillGroups({ title: job.title, description: job.text })).map((s) =>
        s.name.toLowerCase()
      )
    );
    const pred = flatten(ctx.extractSkillGroups({ title: job.title, description: job.text }));
    const predNames = new Map();
    for (const skill of pred) predNames.set(skill.name.toLowerCase(), skill);
    let tpJ = 0;
    for (const [key, skill] of goldNames) {
      goldN += 1;
      if (predNames.has(key)) {
        tp += 1;
        tpJ += 1;
      } else {
        fnCounts[skill.name] = (fnCounts[skill.name] || 0) + 1;
      }
    }
    const covered = new Set();
    for (const [key, skill] of predNames) {
      predN += 1;
      const g = goldNames.get(key);
      if (!g) fpCounts[skill.name] = (fpCounts[skill.name] || 0) + 1;
      if (g && g.cat === skill.cat) covered.add(g.cat);
      if (!grounded(skill.name, plain, aliases, baseNames, extraCompiled)) {
        ungrounded += 1;
        if (ungroundedExamples.length < 12) {
          ungroundedExamples.push(job.id + " :: " + skill.name);
        }
      }
    }
    const goldCats = new Set(Array.from(goldNames.values()).map((s) => s.cat));
    catGold += goldCats.size;
    for (const cat of goldCats) if (covered.has(cat)) catHit += 1;
    if (goldNames.size) {
      goldNonempty += 1;
      if (!predNames.size) emptyMiss += 1;
      macroR += tpJ / goldNames.size;
      const predHit = Array.from(predNames.keys()).filter((key) => goldNames.has(key)).length;
      macroP += predNames.size ? predHit / predNames.size : 0;
    }
  }
  const result = {
    jobs: jobs.length,
    gold_missing_ids: jobs.filter((job) => !goldById.has(job.id)).length,
    gold_mentions: goldN,
    pred_mentions: predN,
    tp: tp,
    recall_micro: goldN ? tp / goldN : 0,
    precision_micro: predN ? tp / predN : 0,
    recall_macro: goldNonempty ? macroR / goldNonempty : 0,
    precision_macro: goldNonempty ? macroP / goldNonempty : 0,
    category_coverage: catGold ? catHit / catGold : 0,
    category_pairs: catGold,
    empty_when_gold: emptyMiss,
    gold_nonempty: goldNonempty,
    empty_rate: goldNonempty ? emptyMiss / goldNonempty : 0,
    ungrounded: ungrounded,
    ungrounded_rate: predN ? ungrounded / predN : 0,
    ungrounded_examples: ungroundedExamples,
    guard_fails: guardsOf(ctx.extractSkillGroups),
  };
  if (wantMisses) {
    result.top_fn = Object.entries(fnCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 40)
      .map(([name, n]) => ({ name: name, n: n }));
    result.top_fp = Object.entries(fpCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 20)
      .map(([name, n]) => ({ name: name, n: n }));
  }
  const text = JSON.stringify(result, null, 2);
  if (outPath) {
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, text + "\n");
  }
  console.log(text);
}

function absArg(argv, flag, fallback) {
  const i = argv.indexOf(flag);
  if (i < 0 || !argv[i + 1]) {
    if (fallback !== undefined && fallback !== "") return fallback;
    if (fallback === "") return "";
    throw new Error("missing " + flag);
  }
  const value = argv[i + 1];
  return path.isAbsolute(value) ? value : path.join(ROOT, value);
}

const mode = process.argv[2];
if (mode === "audit") audit();
else if (mode === "freeze") freeze();
else if (mode === "score") score(process.argv.slice(3));
else {
  console.error("mode: audit | freeze | score");
  process.exit(1);
}
