#!/usr/bin/env node
"use strict";

var search = require("./static/list_search.js");
var n = 0;

function check(cond, msg) {
  n += 1;
  if (!cond) {
    console.error("FAIL", n, msg);
    process.exit(1);
  }
}

var stripe = search.rank([
  { id: "1", company: "Stripe", title: "Support", location: "NYC" },
  { id: "2", company: "Acme", title: "Stripe integration engineer", location: "NYC" },
  { id: "3", company: "Other", title: "Analyst", location: "Remote" }
], "stripe");
check(stripe.jobs[0].id === "1" && stripe.jobs[1].id === "2" && stripe.matched === 2, "company exact ranks first");

var anded = search.rank([
  { id: "a", company: "A", title: "Python", location: "Austin", skill_tags: [] },
  { id: "b", company: "B", title: "ML", location: "San Francisco", skill_tags: ["Python"] },
  { id: "c", company: "C", title: "Designer", location: "Paris" }
], "python san francisco");
check(anded.mode === "and" && anded.jobs.length === 1 && anded.jobs[0].id === "b", "AND keeps the job with every word");

var widened = search.rank([
  { id: "a", title: "Python", company: "A", location: "" },
  { id: "b", title: "Designer", company: "B", location: "Paris" }
], "python paris");
check(widened.mode === "or" && widened.matched === 2, "AND miss falls back to OR");

var strict = search.rank([
  { id: "a", company: "Stripe", title: "ML" },
  { id: "b", company: "Other", title: "Stripe analyst" }
], "company:stripe");
check(strict.power !== true && strict.query.power === true && strict.matched === 1 && strict.jobs[0].id === "a", "company: stays strict");

var staff = search.rank([
  { id: "a", company: "Staffing Co", title: "ML", staffing_agency: true },
  { id: "b", company: "Real", title: "ML engineer" }
], "ml -staffing");
check(staff.matched === 1 && staff.jobs[0].id === "b", "-staffing drops agencies");

var dropped = search.rank([
  { id: "a", company: "Acme", title: "ML" },
  { id: "b", company: "Real", title: "ML" }
], "ml -company:acme");
check(dropped.matched === 1 && dropped.jobs[0].id === "b", "-company: excludes that company");

var phrase = search.rank([
  { id: "a", title: "Machine Learning Engineer", company: "X" },
  { id: "b", title: "Learning operations", company: "Machine" }
], '"machine learning"');
check(phrase.matched === 1 && phrase.jobs[0].id === "a", "quotes are one phrase");

var all = search.rank([
  { id: "1", title: "A", company: "A" },
  { id: "2", title: "B", company: "B" }
], "  ");
check(all.mode === "empty" && all.jobs.map(function (job) { return job.id; }).join() === "1,2", "empty query keeps order");

var hint = search.emptyHint("remote python");
check(hint.indexOf("remote python") !== -1 && hint.indexOf("Filters") !== -1, "empty hint names the query");

check(search.shouldFocusSearch({ key: "/" }) === true, "slash focuses");
check(search.shouldFocusSearch({ key: "f", target: { tagName: "INPUT" } }) === false, "f inside a field does not");

search.noteCatalog([
  { id: "1", company: "Stripe", title: "ML Engineer" },
  { id: "2", company: "Stripe", title: "Data Scientist" },
  { id: "3", company: "Notion", title: "ML Engineer" }
]);
var ideas = search.suggest("str", ["python remote"]);
check(ideas.some(function (item) { return item.kind === "company" && item.label === "Stripe"; }), "suggests a loaded company");
check(!ideas.some(function (item) { return /google/i.test(item.label); }), "does not invent Google");

var nodeHit = search.rank([{ id: "1", title: "Node.js engineer", company: "A" }], "node");
check(nodeHit.matched === 1, "punctuation folds Node.js to node");

var missed = search.rank([{ id: "1", title: "Designer", company: "A" }], "kubernetes");
check(missed.mode === "and" && missed.matched === 0, "one missing word does not broaden");

var recent = search.rememberRecent(["a", "b", "c", "d", "e", "f", "g", "h"], "z");
check(recent.length === 8 && recent[0] === "z" && recent.indexOf("h") === -1, "recent queries stay at 8");

var jd = search.interpret("jd:kubernetes");
check(jd.power === true && jd.fields.jd && jd.fields.jd[0] === "kubernetes", "jd: is a power operator");

var chips = search.cheatsheet().map(function (chip) { return chip.label; }).join(" ");
check(chips.indexOf("company:") !== -1 && chips.indexOf("-word") !== -1, "cheatsheet shows operators");

var plural = search.rank([
  { id: "1", title: "ML Engineer", company: "A" },
  { id: "2", title: "Designer", company: "B" }
], "engineers");
check(plural.matched === 1 && plural.jobs[0].id === "1", "plural folds to singular title");

var typoCo = search.rank([
  { id: "1", company: "Stripe", title: "ML" },
  { id: "2", company: "Notion", title: "ML" }
], "stirpe");
check(typoCo.matched === 1 && typoCo.jobs[0].id === "1", "1-edit matches a catalog company");

var companyOpTypo = search.rank([
  { id: "1", company: "Stripe", title: "ML" },
  { id: "2", company: "Other", title: "ML" }
], "company:stirpe");
check(companyOpTypo.matched === 1 && companyOpTypo.jobs[0].id === "1", "company: allows 1-edit vs catalog names");

var jdTag = search.rank([
  { id: "1", company: "A", title: "Analyst", skill_tags: ["kubernetes", "python"] },
  { id: "2", company: "B", title: "Analyst", skill_tags: ["java"] }
], "jd:kubernetes");
check(jdTag.matched === 1 && jdTag.jobs[0].id === "1", "jd: matches skill tags on the card");

var jdTitle = search.rank([
  { id: "1", company: "A", title: "PyTorch research engineer" },
  { id: "2", company: "B", title: "Java engineer" }
], "jd:pytorch");
check(jdTitle.matched === 1 && jdTitle.jobs[0].id === "1", "jd: matches title when catalog has no JD body");

check(search.jdSearchBlocked === true, "full JD store search stays blocked for portal");

check(search.stamp === "list-search-7", "cache stamp is list-search-7");
check(search.findbarStamp === "findbar-chips-1", "findbar stamp is findbar-chips-1");
var findbarCss = require("fs").readFileSync(require("path").join(__dirname, "static/list_search.css"), "utf8");
check(
  findbarCss.indexOf("#jh-findbar .list-search") !== -1 && findbarCss.indexOf("flex: 1 1 0%") !== -1,
  "findbar search flex basis is 0% for one-row layout"
);
check(findbarCss.indexOf(".jh-op-chip") !== -1, "findbar CSS paints operator chips");
check(
  findbarCss.indexOf("#jh-findbar .filters-toggle") !== -1 && findbarCss.indexOf("min-height: 38px") !== -1,
  "Filters toggle matches search height with quiet outline"
);
check(search.suggestDebounceMs >= 80 && search.suggestDebounceMs <= 120, "suggest debounce is 80–120ms");

var peeled = search.peelChips('company:Stripe title:"ML Engineer" remote ', {});
check(
  peeled.chips.length === 2 &&
    peeled.chips[0].op === "company" &&
    peeled.chips[0].value === "stripe" &&
    peeled.chips[1].op === "title" &&
    /ml engineer/i.test(peeled.chips[1].value) &&
    peeled.free === "remote",
  "peelChips lifts company: and title: leaving free text"
);
var midType = search.peelChips("company:stri", {});
check(midType.chips.length === 0 && /company:stri/i.test(midType.free), "incomplete company: stays free while typing");
var forced = search.peelChips("location:Austin tag:python", { force: true });
check(
  forced.chips.length === 2 &&
    forced.chips[0].op === "location" &&
    forced.chips[1].op === "tag" &&
    forced.free === "",
  "Enter force-peels location: and tag:"
);
var composed = search.composeQuery("remote", [
  { op: "company", value: "stripe", display: "Stripe" },
  { op: "source", value: "greenhouse", display: "greenhouse" }
]);
check(composed === "company:stripe source:greenhouse remote", "composeQuery joins chips then free text");
var removed = search.mergeChips(
  [{ op: "company", value: "stripe", display: "Stripe" }, { op: "title", value: "ml", display: "ML" }],
  []
);
search.setCommittedChips(removed);
search.removeCommittedChip(0);
check(
  search.getCommittedChips().length === 1 && search.getCommittedChips()[0].op === "title",
  "removing a chip drops that constraint"
);
var fromSuggest = search.chipFromSuggest({ kind: "company", label: "Notion" });
check(fromSuggest && fromSuggest.op === "company" && fromSuggest.value === "notion", "typeahead company becomes company chip");
var skillChip = search.chipFromSuggest({ kind: "skill", label: "Python" });
check(skillChip && skillChip.op === "tag" && skillChip.value === "python", "typeahead skill becomes tag chip");

var chips2 = search.cheatsheet().map(function (chip) { return chip.label; }).join(" ");
check(chips2.indexOf("location:") !== -1 && chips2.indexOf("tag:") !== -1, "cheatsheet shows location: and tag:");

var empty = search.emptyHtml('company:"NoSuchCo"');
check(empty.indexOf("jh-search-empty-clear") !== -1 && empty.indexOf("jh-search-empty-widen") !== -1, "empty state offers clear and widen");

var loc = search.rank([
  { id: "1", company: "A", title: "ML", location: "Austin, TX" },
  { id: "2", company: "B", title: "ML", location: "Remote" }
], "location:austin");
check(loc.matched === 1 && loc.jobs[0].id === "1", "location: stays strict");

var titleOp = search.rank([
  { id: "1", company: "A", title: "Staff ML Engineer" },
  { id: "2", company: "B", title: "Designer" }
], "title:staff");
check(titleOp.matched === 1 && titleOp.jobs[0].id === "1", "title: stays strict");

search.noteCatalog([
  { id: "c1", company: "Stripe", title: "ML Engineer", location: "SF" },
  { id: "c2", company: "Notion", title: "Data Scientist", location: "NYC" },
  { id: "c3", company: "Stripe", title: "Support", location: "Remote" }
]);
var before = search.indexStats();
check(before.builds >= 1 && before.cards === 3 && before.companies === 2, "noteCatalog builds card and company indexes");
var rebuilt = search.noteCatalog([
  { id: "c1", company: "Stripe", title: "ML Engineer", location: "SF" },
  { id: "c2", company: "Notion", title: "Data Scientist", location: "NYC" },
  { id: "c3", company: "Stripe", title: "Support", location: "Remote" }
]);
var after = search.indexStats();
check(rebuilt === false && after.builds === before.builds, "same catalog signature skips index rebuild");

var cachedRank = search.rank([
  { id: "c1", company: "Stripe", title: "ML Engineer", location: "SF" },
  { id: "c3", company: "Stripe", title: "Support", location: "Remote" }
], "stripe");
check(cachedRank.matched === 2 && cachedRank.jobs[0].id === "c1", "cached card views still rank exact company first");

search.noteCatalog([
  { id: "t1", company: "Stripe", title: "Data Engineer", location: "Remote", skill_tags: ["python", "spark"] },
  { id: "t2", company: "Stripe", title: "Staff Data Engineer", location: "San Francisco", skill_tags: ["python"] },
  { id: "t3", company: "Notion", title: "ML Engineer", location: "New York", skill_tags: ["pytorch"] },
  { id: "t4", company: "Acme Remote Ops", title: "Support", location: "Austin", skill_tags: [] },
  { id: "t5", company: "Datadog", title: "Data Engineering Manager", location: "Remote", skill_tags: ["spark"] }
]);

var strHits = search.suggest("str", []);
check(strHits[0] && strHits[0].kind === "company" && /stripe/i.test(strHits[0].label), "typing str suggests Stripe first");

var remoteHits = search.suggest("remote", ["python remote"]);
check(remoteHits.some(function (item) { return item.kind === "location" && /remote/i.test(item.label); }), "typing remote suggests location Remote");
check(remoteHits.some(function (item) { return item.kind === "recent"; }), "typing remote can surface matching recent queries");

var dataEng = search.suggest("data eng", []);
check(dataEng.some(function (item) { return item.kind === "title" && /data engineer/i.test(item.label); }), "typing data eng suggests Data Engineer titles");
check(dataEng.some(function (item) { return item.kind === "role" && /data eng/i.test(item.label); }) || dataEng.some(function (item) { return /data engineer/i.test(item.label); }), "data eng also hits role/title fragments");

var emptyFocus = search.suggest("", ["stripe", "remote python"]);
check(emptyFocus.length >= 2 && emptyFocus[0].kind === "recent" && emptyFocus[0].label === "stripe", "empty focus shows recent searches");

var mark = search.highlightMatch("Stripe", "str");
check(mark.indexOf("<mark>") !== -1 && mark.indexOf("Str") !== -1, "highlight wraps the matching substring");

if (n !== 51) {
  console.error("expected 51 assertions, ran", n);
  process.exit(1);
}
console.log("pass", n);
