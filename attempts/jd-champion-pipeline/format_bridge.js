const fs = require("fs");
const jsPath = process.argv[2];
const { formatJdHtml } = require(jsPath);
const items = JSON.parse(fs.readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(items.map((text) => formatJdHtml(text || ""))));
