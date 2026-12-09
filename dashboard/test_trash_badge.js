/* Trash badge count must track optimistic soft-delete / empty before poll. */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "static", "app.js"), "utf8");

function extractBlock(names) {
  let out = "";
  for (const name of names) {
    const token = `function ${name}(`;
    const start = src.indexOf(token);
    if (start === -1) throw new Error(`missing function ${name}`);
    const end = src.indexOf("\nfunction ", start + 1);
    out += `${src.slice(start, end === -1 ? src.length : end)}\n`;
  }
  return out;
}

assert.ok(src.includes("adjustJobsListDeletedCount"), "trash badge helpers must exist");
assert.ok(src.includes("deletedQueueCount"), "deletedQueueCount must exist");
assert.ok(src.includes("setJobsListDeletedCount"), "setJobsListDeletedCount must exist");

const ctx = vm.createContext({
  jobs: [],
  jobsListCounts: { open: 100, deleted: 42 },
  LEGACY_SKIPPED_STATUSES: new Set(["skipped_manual"]),
});

vm.runInContext(
  extractBlock([
    "countLoadedDeletedJobs",
    "deletedQueueCount",
    "ensureJobsListCounts",
    "adjustJobsListDeletedCount",
    "setJobsListDeletedCount",
  ]),
  ctx,
);

assert.strictEqual(ctx.deletedQueueCount(), 42, "prefers store-wide API deleted total");

ctx.jobsListCounts = null;
ctx.jobs = [
  { id: "d1", status: "deleted" },
  { id: "d2", status: "skipped_manual" },
  { id: "o1", status: "discovered" },
];
ctx.isHiddenFromDeletedUi = () => false;
assert.strictEqual(ctx.deletedQueueCount(), 2, "falls back to loaded deleted rows");

ctx.jobsListCounts = { open: 50, deleted: 10 };
ctx.adjustJobsListDeletedCount(3);
assert.strictEqual(ctx.jobsListCounts.deleted, 13);
assert.strictEqual(ctx.jobsListCounts.open, 50, "other bucket counts untouched");

ctx.adjustJobsListDeletedCount(-20);
assert.strictEqual(ctx.jobsListCounts.deleted, 0, "clamps at zero");

ctx.setJobsListDeletedCount(7);
assert.strictEqual(ctx.jobsListCounts.deleted, 7);

ctx.setJobsListDeletedCount(-5);
assert.strictEqual(ctx.jobsListCounts.deleted, 0);

console.log("ok test_trash_badge");