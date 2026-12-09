const fs = require("fs");
const extra = require("./extra_lexicon.js");
const audit = fs.readFileSync("./results/train-audit.txt", "utf8");
const want = new Map();
for (const line of audit.split("\n")) {
  const m = line.match(/^new\t(\d+)\t\w+\t(.+)$/);
  if (m && Number(m[1]) >= 3) want.set(m[2].trim(), Number(m[1]));
}
const rows = extra.filter((row) => want.has(row.name));
if (rows.length !== want.size) {
  const have = new Set(rows.map((row) => row.name));
  for (const name of want.keys()) {
    if (!have.has(name)) console.error("missing pattern", name);
  }
  process.exit(1);
}
function lit(pattern, flags) {
  return "/" + pattern.replace(/\//g, "\\/") + "/" + (flags || "");
}
const lines = rows.map(
  (row) => '    ["' + row.name.replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '", "' + row.cat + '", ' + lit(row.pattern, row.flags) + "],"
);
process.stdout.write(lines.join("\n") + "\n");
