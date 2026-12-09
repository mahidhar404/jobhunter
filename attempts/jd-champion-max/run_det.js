/* Deterministic P0 / P1 using the repo formatter. No network. */
const fs = require("fs");
const fmt = require("../../dashboard/static/jd_format.js");

const mode = process.argv[2];
const input = process.argv[3];
if (!mode || !input) {
  process.stderr.write("usage: node run_det.js p0|p1 corpus.jsonl\n");
  process.exit(2);
}
const lines = fs.readFileSync(input, "utf8").split("\n");
for (const line of lines) {
  if (!line.trim()) continue;
  const row = JSON.parse(line);
  let html = "";
  let arm = "p0";
  if (mode === "p0") {
    html = fmt.formatJdHtml(row.text || "");
  } else if (mode === "p1") {
    const stored = fmt.renderStoredJdHtml(row.html || "");
    if (stored) {
      html = stored;
      arm = "p1-html";
    } else {
      html = fmt.formatJdHtml(row.text || "");
      arm = "p1-plain";
    }
  } else {
    process.stderr.write("unknown mode\n");
    process.exit(2);
  }
  process.stdout.write(JSON.stringify({ id: row.id, arm: arm, output: html }) + "\n");
}
