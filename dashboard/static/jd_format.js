/* Deterministic job-description renderer. No network, no LLM.
   Whitespace is normalized, then the whole string is HTML-escaped,
   and only after that are layout tags emitted. Same input → same HTML.
   Does not read or write stored descriptions. */
(function (root) {
  "use strict";

  var STRONG_HEADERS = [
    "Equal Opportunity Employer",
    "Equal Opportunity",
    "Minimum Qualifications",
    "Minimum Requirements",
    "Preferred Qualifications",
    "Basic Qualifications",
    "Required Qualifications",
    "Key Responsibilities",
    "Key job responsibilities",
    "A day in the life",
    "We are open to hiring candidates",
    "Essential Functions",
    "What You Will Do",
    "What You'll Do",
    "What You’ll Do",
    "What you will be doing",
    "What you should have",
    "What We Offer",
    "What You Bring",
    "What You'll Bring",
    "What You’ll Bring",
    "Nice to Have",
    "About the Company",
    "About the Role",
    "About the Job",
    "About the Team",
    "About Us",
    "About You",
    "All About You",
    "Role Overview",
    "The Opportunity",
    "Intro to Position",
    "You Have",
    "Who You Are",
    "Who We Are",
    "Responsibilities",
    "Qualifications",
    "Requirements",
    "Benefits",
    "Equal Employment Opportunity",
    "Must Have",
    "Compensation",
    "Location",
    "EOE",
    "EEO"
  ];
  var WEAK_HEADERS = ["Preferred", "Minimum"];
  /* Short labels are headings only at a line edge or before a colon. jd-section-headings-1 */
  var SHORT_HEADER = {
    benefits: 1,
    requirements: 1,
    qualifications: 1,
    responsibilities: 1,
    compensation: 1,
    location: 1,
    preferred: 1,
    minimum: 1,
    eeo: 1,
    eoe: 1,
    "must have": 1,
    "nice to have": 1
  };
  var ALL_HEADERS = STRONG_HEADERS.concat(WEAK_HEADERS);

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function escapeReg(s) {
    return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function normalizeWs(s) {
    return s
      .replace(/\r\n/g, "\n")
      .replace(/\r/g, "\n")
      .replace(/[\t\f\v\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]/g, " ")
      .replace(/ {2,}/g, " ")
      .replace(/ *\n/g, "\n")
      .replace(/\n /g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  function inlineStrong(s) {
    return s.replace(/\*\*([^*\n]+)\*\*/g, function (_m, inner) {
      return '<strong class="jd-strong">' + inner + "</strong>";
    });
  }

  function ul(items) {
    return (
      '<ul class="jd-list">' +
      items
        .map(function (item) {
          return "<li>" + inlineStrong(item) + "</li>";
        })
        .join("") +
      "</ul>"
    );
  }

  function ol(items) {
    return (
      '<ol class="jd-list jd-ol">' +
      items
        .map(function (item) {
          var text = typeof item === "string" ? item : item.text;
          var extra = typeof item === "string" ? null : item.extra;
          var body = inlineStrong(text);
          if (extra && extra.length) body += "<br>" + extra.map(inlineStrong).join("<br>");
          return "<li>" + body + "</li>";
        })
        .join("") +
      "</ol>"
    );
  }

  function headerKey(s) {
    return String(s || "")
      .trim()
      .replace(/:\s*$/, "")
      .replace(/&#39;|&apos;|’|‘/gi, "'")
      .replace(/\s+/g, " ")
      .toLowerCase();
  }

  function isHeaderLine(line) {
    var t = headerKey(line);
    if (!t) return false;
    for (var i = 0; i < ALL_HEADERS.length; i++) {
      if (headerKey(ALL_HEADERS[i]) === t) return true;
    }
    return false;
  }

  function isVisualHeading(line) {
    var t = String(line || "").replace(/:\s*$/, "").replace(/&amp;/g, "&").trim();
    if (t.length < 3 || t.length > 60) return false;
    if (/[.!?]/.test(t)) return false;
    var words = t.split(/\s+/);
    if (words.length < 2 || words.length > 8) return false;
    var caps = words.every(function (w) {
      return /^[A-Z0-9][A-Z0-9&/'\u2019\-]*$/.test(w);
    });
    if (caps && /[A-Z]{3,}/.test(t)) return true;
    return words.every(function (w) {
      return /^(?:[A-Z][a-z0-9'\u2019/-]*|[A-Z]{2,}[A-Z0-9'\u2019/-]*|of|the|and|for|to|a|an|in|on|with|&)$/.test(w);
    });
  }

  function lineIsHeading(line) {
    return isHeaderLine(line) || isVisualHeading(line);
  }

  function headerPattern(phrases) {
    return phrases
      .slice()
      .sort(function (a, b) {
        return b.length - a.length;
      })
      .map(function (phrase) {
        var out = "";
        var i;
        var ch;
        var low;
        var up;
        for (i = 0; i < phrase.length; i++) {
          ch = phrase.charAt(i);
          if (ch === " ") {
            out += "\\s+";
            continue;
          }
          if (ch === "'") {
            out += "(?:'|’|&#39;|&apos;)";
            continue;
          }
          low = ch.toLowerCase();
          up = ch.toUpperCase();
          if (low !== up) out += "[" + escapeReg(up) + escapeReg(low) + "]";
          else out += escapeReg(ch);
        }
        return out;
      })
      .join("|");
  }

  /* Glue only at CamelCase, so EEOC stays one token and QualificationsWe splits. */
  function glueOk(phrase, after) {
    if (!/^[A-Z]/.test(after)) return false;
    if (/[a-z]/.test(phrase.charAt(phrase.length - 1))) return true;
    return /^[A-Z][a-z]/.test(after);
  }

  function insertBreaks(text, phrases, weak) {
    var tail = weak
      ? "(?=$|\\n)"
      : "(?=$|\\n|(?=[A-Z])|\\s+[A-Z0-9•*&]|\\s+[-–—])";
    var re = new RegExp(
      "(^|[\\n.!?]|[ \\t])(" + headerPattern(phrases) + ")(?:([ \\t]*:)|" + tail + ")",
      "g"
    );
    return text.replace(re, function (full, boundary, phrase, colon, offset) {
      var at = offset + (boundary ? boundary.length : 0);
      var lineStart = text.lastIndexOf("\n", at - 1);
      var lineEnd = text.indexOf("\n", at);
      var line;
      var after;
      var key;
      var edge;
      var nextWord;
      var lowerNext;
      lineStart = lineStart < 0 ? 0 : lineStart + 1;
      if (lineEnd < 0) lineEnd = text.length;
      line = text.slice(lineStart, lineEnd);
      if (/^\s*(?:[•●]|\d{1,2}[.)]\s|[-*–—]\s)/.test(line)) return full;
      after = text.slice(offset + full.length);
      key = headerKey(phrase);
      edge = !boundary || boundary === "\n" || /[.!?]/.test(boundary);
      nextWord = after.replace(/^\s+/, "");
      lowerNext = /^[a-z]/.test(nextWord);
      if (!colon && !glueOk(phrase, after) && lowerNext) return full;
      if (/^[A-Z]/.test(after) && !glueOk(phrase, after)) return full;
      if (SHORT_HEADER[key] && !edge && !colon) return full;
      var lineRest = text.slice(offset + full.length, lineEnd);
      if (/^[ \t]*(?:&amp;|&|\/|\band\b)[ \t]+\S/i.test(lineRest)) return full;
      var lead = "";
      if (boundary === "." || boundary === "!" || boundary === "?") lead = boundary + "\n\n";
      else if (boundary === "\n" || boundary === " " || boundary === "\t") lead = "\n\n";
      return lead + phrase + "\n";
    });
  }

  function insertHeaderBreaks(text) {
    return insertBreaks(insertBreaks(text, STRONG_HEADERS, false), WEAK_HEADERS, true);
  }

  var AMAZON_HEADERS = [
    "We are open to hiring candidates",
    "Key job responsibilities",
    "Preferred Qualifications",
    "Basic Qualifications",
    "A day in the life",
    "About the team"
  ];

  function insertAmazonBreaks(text) {
    var re = new RegExp(
      "(^|[\\n.!?]|[ \\t])(" + headerPattern(AMAZON_HEADERS) + ")(?=$|\\n|\\s*:|\\s+\\S)",
      "gi"
    );
    return text.replace(re, function (_full, boundary, phrase) {
      var lead = "";
      if (boundary === "." || boundary === "!" || boundary === "?") lead = boundary + "\n\n";
      else if (boundary === "\n" || boundary === " " || boundary === "\t") lead = "\n\n";
      return lead + phrase + "\n";
    });
  }

  function breakDashBullets(text) {
    return text
      .split("\n")
      .map(function (line) {
        var re = /(?:^|\s)-\s+/g;
        var marks = [];
        var m;
        while ((m = re.exec(line))) marks.push(m.index);
        if (marks.length < 2) return line;
        var items = [];
        for (var i = 0; i < marks.length; i++) {
          var contentAt = marks[i] + line.slice(marks[i]).match(/^\s*-\s+/)[0].length;
          var end = i + 1 < marks.length ? marks[i + 1] : line.length;
          items.push(line.slice(contentAt, end).trim());
        }
        if (
          items.some(function (it) {
            return it.length < 20 || !/[A-Za-z]{3,}/.test(it);
          })
        ) {
          return line;
        }
        var prefix = line.slice(0, marks[0]).trim();
        var rebuilt = items
          .map(function (it) {
            return "- " + it;
          })
          .join("\n");
        return prefix ? prefix + "\n" + rebuilt : rebuilt;
      })
      .join("\n");
  }

  function breakSparseSentences(text) {
    var re = /(?<![A-Z])(?<!e\.g)(?<!i\.e)(?<!U\.S)(?<!Mr)(?<!Mrs)(?<!Ms)(?<!Dr)(?<!Inc)(?<!Ltd)(?<!Jr)(?<!Sr)(?<!vs)(?<!etc)[.!?]["']?\s+(?=[A-Z])/g;
    return text
      .split("\n")
      .map(function (line) {
        if (line.length < 240) return line;
        var out = "";
        var last = 0;
        var count = 0;
        var m;
        re.lastIndex = 0;
        while ((m = re.exec(line))) {
          var boundary = m.index + 1;
          var ch = line.charAt(boundary);
          if (ch === '"' || ch === "'") boundary += 1;
          out += line.slice(last, boundary) + "\n";
          last = m.index + m[0].length;
          count += 1;
          if (m.index === re.lastIndex) re.lastIndex += 1;
        }
        if (!count) return line;
        return out + line.slice(last);
      })
      .join("\n");
  }

  var LOOSE_SECTION = "(?:About|Requirements|Responsibilities|What You|We are|Qualifications|Benefits)";

  function insertLooseSectionBreaks(text) {
    var re = new RegExp("([.!?])\\s*(?=" + LOOSE_SECTION + "\\b)", "gi");
    return text.replace(re, function (_m, punct) {
      return punct + "\n\n";
    });
  }

  function insertCapsHeadings(text) {
    return text.replace(
      /([.!?])\s+([A-Z][A-Z0-9]+(?:\s+[A-Z][A-Z0-9'’&/-]+){0,5})(?=\s+[A-Za-z])/g,
      function (full, punct, caps) {
        if (caps.length < 3 || caps.length > 48) return full;
        if (caps.split(/\s+/).length < 2) return full;
        return punct + "\n\n" + caps + "\n";
      }
    );
  }

  function prepareProseBreaks(text) {
    return breakSparseSentences(
      breakDashBullets(
        insertAmazonBreaks(insertHeaderBreaks(insertCapsHeadings(insertLooseSectionBreaks(text))))
      )
    );
  }

  function headingHtml(line) {
    return '<h2 class="jd-heading jd-section">' + inlineStrong(String(line || "").replace(/:\s*$/, "")) + "</h2>";
  }

  function splitDuty(line) {
    var re = /(?:^|(?<=[.!?])\s+)((?:You will|You'll|You’ll))\s*:\s*/i;
    var m = re.exec(line);
    if (!m) return null;
    var rest = line.slice(m.index + m[0].length).trim();
    var parts = rest
      .split(/\s*;\s*/)
      .map(function (s) {
        return s.replace(/[.\s]+$/, "").trim();
      })
      .filter(Boolean);
    if (parts.length < 2) return null;
    if (
      !parts.every(function (p) {
        return p.length >= 2 && p.length <= 180;
      })
    ) {
      return null;
    }
    return {
      before: line.slice(0, m.index).trim(),
      lead: m[1] + ":",
      items: parts
    };
  }

  function splitNumbered(line) {
    var re = /(^|\s)(\d{1,2})[.)]\s+/g;
    var matches = [];
    var m;
    while ((m = re.exec(line))) {
      matches.push({
        at: m.index + m[1].length,
        contentAt: m.index + m[0].length,
        n: Number(m[2])
      });
    }
    if (matches.length < 2 || matches[0].n !== 1) return null;
    for (var i = 1; i < matches.length; i++) {
      if (matches[i].n !== matches[i - 1].n + 1) return null;
    }
    var items = [];
    for (var j = 0; j < matches.length; j++) {
      var end = j + 1 < matches.length ? matches[j + 1].at : line.length;
      var item = line.slice(matches[j].contentAt, end).replace(/[.\s]+$/, "").trim();
      if (!item) return null;
      items.push(item);
    }
    return { before: line.slice(0, matches[0].at).trim(), items: items };
  }

  function splitInlineBullets(line) {
    var marks = line.match(/•/g);
    if (!marks || marks.length < 2) return null;
    var parts = line
      .split(/\s*•\s*/)
      .map(function (s) {
        return s.trim();
      })
      .filter(Boolean);
    return parts.length >= 2 ? parts : null;
  }

  function structuredHtml(line) {
    var duty = splitDuty(line);
    if (duty) {
      var html = "";
      if (duty.before) html += '<p class="jd-p">' + inlineStrong(duty.before) + "</p>";
      html += '<p class="jd-p">' + inlineStrong(duty.lead) + "</p>";
      html += ul(duty.items);
      return html;
    }
    var numbered = splitNumbered(line);
    if (numbered) {
      var numHtml = "";
      if (numbered.before) numHtml += '<p class="jd-p">' + inlineStrong(numbered.before) + "</p>";
      numHtml += ol(numbered.items);
      return numHtml;
    }
    var many = splitInlineBullets(line);
    if (many) return ul(many);
    var one = line.match(/^(?:[•●]|[-*](?!\*))\s+(.+)$/);
    if (one) return { bullet: one[1] };
    return null;
  }

  function renderProse(text) {
    var chunks = prepareProseBreaks(text).split(/\n{2,}/);
    var out = [];
    chunks.forEach(function (chunk) {
      var lines = chunk
        .split("\n")
        .map(function (l) {
          return l.trim();
        })
        .filter(Boolean);
      var i = 0;
      var buf = [];
      var bullets = [];
      function flushBuf() {
        if (!buf.length) return;
        buf.forEach(function (line) {
          out.push('<p class="jd-p">' + inlineStrong(line) + "</p>");
        });
        buf = [];
      }
      function flushBullets() {
        if (!bullets.length) return;
        var ordered = bullets[0].kind === "ol";
        if (ordered && bullets.length >= 2) {
          out.push(ol(bullets));
        } else if (!ordered) {
          out.push(ul(bullets.map(function (b) { return b.text; })));
        } else {
          bullets.forEach(function (b) {
            buf.push(b.n + ". " + b.text);
            (b.extra || []).forEach(function (extra) { buf.push(extra); });
          });
        }
        bullets = [];
      }
      function pushItem(item) {
        if (bullets.length && bullets[0].kind !== item.kind) flushBullets();
        if (
          item.kind === "ol" &&
          bullets.length &&
          bullets[bullets.length - 1].n + 1 !== item.n
        ) {
          flushBullets();
        }
        bullets.push(item);
      }
      if (lines.length && lineIsHeading(lines[0])) {
        out.push(headingHtml(lines[0]));
        i = 1;
      }
      for (; i < lines.length; i++) {
        if (lineIsHeading(lines[i])) {
          flushBullets();
          flushBuf();
          out.push(headingHtml(lines[i]));
          continue;
        }
        var num = lines[i].match(/^(\d{1,2})[.)]\s+(.+)$/);
        if (num) {
          flushBuf();
          pushItem({ kind: "ol", n: Number(num[1]), text: num[2], extra: [] });
          continue;
        }
        var piece = structuredHtml(lines[i]);
        if (piece && piece.bullet) {
          if (bullets.length && bullets[0].kind === "ol") {
            bullets[bullets.length - 1].extra.push(piece.bullet);
            continue;
          }
          flushBuf();
          pushItem({ kind: "ul", text: piece.bullet });
          continue;
        }
        if (bullets.length && bullets[0].kind === "ol") {
          if (typeof piece === "string") {
            flushBullets();
            out.push(piece);
          } else {
            bullets[bullets.length - 1].extra.push(lines[i]);
          }
          continue;
        }
        flushBullets();
        if (typeof piece === "string") {
          flushBuf();
          out.push(piece);
        } else {
          buf.push(lines[i]);
        }
      }
      flushBullets();
      flushBuf();
    });
    return out.join("");
  }

  function renderMarkdown(text) {
    var lines = text.split("\n");
    var out = [];
    var para = [];
    var bullets = [];
    function flushPara() {
      if (!para.length) return;
      out.push('<p class="jd-p">' + para.map(inlineStrong).join("<br>") + "</p>");
      para = [];
    }
    function flushBullets() {
      if (!bullets.length) return;
      var ordered = bullets[0].kind === "ol";
      if (ordered && bullets.length >= 2) {
        out.push(ol(bullets.map(function (b) { return b.text; })));
      } else if (!ordered) {
        out.push(ul(bullets.map(function (b) { return b.text; })));
      } else {
        bullets.forEach(function (b) {
          para.push(b.n + ". " + b.text);
        });
      }
      bullets = [];
    }
    function pushItem(item) {
      if (bullets.length && bullets[0].kind !== item.kind) flushBullets();
      if (
        item.kind === "ol" &&
        bullets.length &&
        bullets[bullets.length - 1].n + 1 !== item.n
      ) {
        flushBullets();
      }
      bullets.push(item);
    }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      var next = i + 1 < lines.length ? lines[i + 1].trim() : "";
      if (!line) {
        flushBullets();
        flushPara();
        continue;
      }
      if (/^[-=]{3,}$/.test(line)) continue;
      if (/^[-=]{3,}$/.test(next)) {
        flushBullets();
        flushPara();
        out.push(headingHtml(line));
        i += 1;
        continue;
      }
      var field = line.match(/^\*\*([^*]+):\*\*\s*(.*)$/);
      if (field) {
        flushBullets();
        flushPara();
        var value = field[2] ? " " + inlineStrong(field[2]) : "";
        out.push(
          '<div class="jd-field"><strong class="jd-strong">' + field[1] + ":</strong>" + value + "</div>"
        );
        continue;
      }
      var onlyBold = line.match(/^\*\*([^*]+)\*\*$/);
      if (onlyBold) {
        flushBullets();
        flushPara();
        out.push('<h2 class="jd-heading jd-section"><strong class="jd-strong">' + onlyBold[1] + "</strong></h2>");
        continue;
      }
      if (lineIsHeading(line)) {
        flushBullets();
        flushPara();
        out.push(headingHtml(line));
        continue;
      }
      var num = line.match(/^(\d{1,2})[.)]\s+(.+)$/);
      if (num) {
        flushPara();
        pushItem({ kind: "ol", n: Number(num[1]), text: num[2] });
        continue;
      }
      var bullet = line.match(/^(?:[•●]|[-*](?!\*))\s+(.+)$/);
      if (bullet) {
        flushPara();
        pushItem({ kind: "ul", text: bullet[1] });
        continue;
      }
      flushBullets();
      para.push(line);
    }
    flushBullets();
    flushPara();
    return out.join("");
  }

  function isMarkdown(text) {
    return /\*\*/.test(text) || /^[-=]{3,}$/m.test(text);
  }

  /* cp1252 bytes for the Unicode characters that differ from Latin-1. jd-defect-scrub-1 */
  var CP1252_BYTE = {
    8364: 0x80, 8218: 0x82, 402: 0x83, 8222: 0x84, 8230: 0x85,
    8224: 0x86, 8225: 0x87, 710: 0x88, 8240: 0x89, 352: 0x8a,
    8249: 0x8b, 338: 0x8c, 381: 0x8e, 8216: 0x91, 8217: 0x92,
    8220: 0x93, 8221: 0x94, 8226: 0x95, 8211: 0x96, 8212: 0x97,
    732: 0x98, 8482: 0x99, 353: 0x9a, 8250: 0x9b, 339: 0x9c,
    382: 0x9e, 376: 0x9f
  };
  var C1_CHAR = {
    0x80: "\u20ac", 0x82: "\u201a", 0x83: "\u0192", 0x84: "\u201e", 0x85: "\u2026",
    0x86: "\u2020", 0x87: "\u2021", 0x88: "\u02c6", 0x89: "\u2030", 0x8a: "\u0160",
    0x8b: "\u2039", 0x8c: "\u0152", 0x8e: "\u017d", 0x91: "\u2018", 0x92: "\u2019",
    0x93: "\u201c", 0x94: "\u201d", 0x95: "\u2022", 0x96: "\u2013", 0x97: "\u2014",
    0x98: "\u02dc", 0x99: "\u2122", 0x9a: "\u0161", 0x9b: "\u203a", 0x9c: "\u0153",
    0x9e: "\u017e", 0x9f: "\u0178"
  };

  function jdBadMarks(s) {
    var n = 0;
    var i;
    var c;
    for (i = 0; i < s.length; i++) {
      c = s.charCodeAt(i);
      if (c === 0xc2 || c === 0xc3 || c === 0xe2 || c === 0xf0 || c === 0xfffd) n++;
      else if (c >= 0x80 && c <= 0x9f) n++;
    }
    return n;
  }

  function jdUtf8Decode(bytes) {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  }

  function encodeCp1252(s) {
    var arr = new Uint8Array(s.length);
    var i;
    var c;
    for (i = 0; i < s.length; i++) {
      c = s.charCodeAt(i);
      if (c < 128 || (c >= 0xa0 && c <= 255)) arr[i] = c;
      else if (c >= 0x80 && c <= 0x9f) arr[i] = c;
      else if (Object.prototype.hasOwnProperty.call(CP1252_BYTE, c)) arr[i] = CP1252_BYTE[c];
      else return null;
    }
    return arr;
  }

  function repairMojibakeRuns(text) {
    var out = "";
    var i = 0;
    var c;
    var k;
    var n;
    var bytes;
    var dec;
    var consumed;
    var trial;
    while (i < text.length) {
      c = text.charCodeAt(i);
      if (c < 0xc2 || c > 0xf4) {
        out += text.charAt(i);
        i++;
        continue;
      }
      bytes = [c];
      dec = "";
      consumed = 0;
      for (k = 1; k <= 3 && i + k < text.length; k++) {
        n = text.charCodeAt(i + k);
        if (n > 255) break;
        bytes.push(n);
        try {
          trial = jdUtf8Decode(new Uint8Array(bytes));
        } catch (err) {
          trial = "";
        }
        if (trial && trial.length < bytes.length && trial.indexOf("\ufffd") < 0) {
          dec = trial;
          consumed = bytes.length;
        }
      }
      if (dec && jdBadMarks(dec) < jdBadMarks(text.slice(i, i + consumed))) {
        out += dec;
        i += consumed;
        continue;
      }
      out += text.charAt(i);
      i++;
    }
    return out;
  }

  function mapC1(text) {
    var out = "";
    var i;
    var c;
    for (i = 0; i < text.length; i++) {
      c = text.charCodeAt(i);
      if (c >= 0x80 && c <= 0x9f) {
        if (Object.prototype.hasOwnProperty.call(C1_CHAR, c)) out += C1_CHAR[c];
        continue;
      }
      out += text.charAt(i);
    }
    return out;
  }

  function repairJdLine(line) {
    var cur = String(line);
    var pass;
    var bytes;
    var dec;
    var improved;
    for (pass = 0; pass < 2; pass++) {
      if (!/[\u00c2\u00c3\u00e2\u00f0]/.test(cur) && !/[\u0080-\u009f]/.test(cur)) break;
      improved = false;
      bytes = encodeCp1252(cur);
      if (bytes) {
        try {
          dec = jdUtf8Decode(bytes);
          if (jdBadMarks(dec) < jdBadMarks(cur)) {
            cur = dec;
            improved = true;
          }
        } catch (err) { /* mixed line; repair the marker runs below */ }
      }
      if (!improved) {
        dec = repairMojibakeRuns(cur);
        if (dec !== cur && jdBadMarks(dec) <= jdBadMarks(cur)) cur = dec;
        else break;
      }
    }
    cur = mapC1(cur);
    return cur.replace(/\u00c2(?![a-z])/g, "");
  }

  function repairStrandedLines(text) {
    var lines = String(text).split("\n");
    var out = [];
    var i;
    var t;
    var prev;
    var next;
    var j;
    for (i = 0; i < lines.length; i++) {
      t = lines[i].replace(/^\s+|\s+$/g, "");
      if (t === ":" || t === ";") {
        if (out.length) {
          prev = out[out.length - 1].replace(/\s+$/, "");
          if (prev && !/[;:]$/.test(prev)) out[out.length - 1] = prev + t;
        }
        continue;
      }
      if (t === ",") {
        if (out.length) {
          prev = out[out.length - 1].replace(/\s+$/, "");
          if (prev && prev.length <= 48 && !/,$/.test(prev)) out[out.length - 1] = prev + ",";
        }
        continue;
      }
      if (/^[.;:]\s+\S/.test(t)) {
        prev = out.length ? out[out.length - 1].replace(/\s+$/, "") : "";
        if (prev && !/[.;:]$/.test(prev)) out[out.length - 1] = prev + t.charAt(0);
        out.push(t.replace(/^[.;:]\s+/, ""));
        continue;
      }
      if (t === ".") {
        if (out.length) {
          prev = out[out.length - 1].replace(/\s+$/, "");
          if (prev.length >= 80 && /[A-Za-z0-9)]$/.test(prev)) out[out.length - 1] = prev + ".";
        }
        continue;
      }
      if (/\s-\s*$/.test(lines[i]) && t.length <= 48) {
        next = "";
        j = i + 1;
        while (j < lines.length && lines[j].replace(/\s/g, "") === "") j++;
        if (j < lines.length) next = lines[j].replace(/^\s+|\s+$/g, "");
        if (next && next.length < 80 && !/^[-*•]/.test(next) && /,|\$|\d/.test(next)) {
          out.push(t.replace(/\s*-\s*$/, "") + " - " + next);
          i = j;
          continue;
        }
      }
      if (t === "-" || t === "|") {
        next = "";
        j = i + 1;
        while (j < lines.length && lines[j].replace(/\s/g, "") === "") j++;
        prev = out.length ? out[out.length - 1].replace(/^\s+|\s+$/g, "") : "";
        if (j < lines.length) next = lines[j].replace(/^\s+|\s+$/g, "");
        if (prev && next && prev.length <= 40 && next.length < 80 && !/^[-*•]/.test(next) && /,|\$|\d/.test(next)) {
          out[out.length - 1] = prev + (t === "|" ? " | " : " - ") + next;
          i = j;
          continue;
        }
      }
      if (t === "\u2014" || t === "\u2013") {
        next = "";
        j = i + 1;
        while (j < lines.length && lines[j].replace(/\s/g, "") === "") j++;
        prev = out.length ? out[out.length - 1].replace(/^\s+|\s+$/g, "") : "";
        if (j < lines.length) next = lines[j].replace(/^\s+|\s+$/g, "");
        if (
          prev && next && prev.length < 80 && next.length < 80
          && /\$|\d/.test(prev) && /\$|\d/.test(next)
        ) {
          out[out.length - 1] = prev + " \u2014 " + next;
          i = j;
          continue;
        }
      }
      if (/^[A-Za-z]{1,2}$/.test(t)) {
        next = "";
        j = i + 1;
        while (j < lines.length && lines[j].replace(/\s/g, "") === "") j++;
        if (j < lines.length) next = lines[j].replace(/^\s+|\s+$/g, "");
        var joinedHead = joinSplitHeading(t, next);
        if (joinedHead) {
          out.push(joinedHead);
          i = j;
          continue;
        }
      }
      out.push(lines[i]);
    }
    return out.join("\n");
  }

  var SPLIT_HEADS = {
    salary: 1, location: 1, requirements: 1, qualifications: 1,
    responsibilities: 1, benefits: 1, overview: 1, summary: 1,
    description: 1, experience: 1, education: 1, skills: 1,
    additional: 1, minimum: 1, preferred: 1, compensation: 1,
    eligibility: 1, about: 1, position: 1
  };

  function joinSplitHeading(stub, nextLine) {
    var head = String(stub || "").replace(/^\s+|\s+$/g, "");
    var rest = String(nextLine || "").replace(/^\s+|\s+$/g, "");
    var m;
    var word;
    var pretty;
    if (!/^[A-Za-z]{1,2}$/.test(head)) return "";
    m = rest.match(/^([a-z][a-z-]{2,})([\s\S]*)$/);
    if (!m) return "";
    word = (head + m[1]).toLowerCase();
    if (!SPLIT_HEADS[word]) return "";
    pretty = word.charAt(0).toUpperCase() + word.slice(1);
    return pretty + m[2];
  }

  /**
   * Display repair only. full=true rejoins punctuation that landed on its own
   * line. Text nodes inside HTML pass full=false so a lone colon stays for the
   * tag-level reattach. jd-defect-scrub-1
   */
  function scrubJdText(text, full) {
    var s = text == null ? "" : String(text);
    if (!s) return "";
    s = s.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
    s = s.replace(/[\u2028\u2029]/g, "\n");
    s = decodeJdEntities(s);
    if (full) s = s.split("\n").map(repairJdLine).join("\n");
    else s = repairJdLine(s);
    s = s.replace(/[\u00ad\u200b\u200c\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff\u180e]/g, "");
    s = s.replace(/(^|\s)\u200d+(?=\s|$)/g, "$1");
    s = s.replace(/[\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]/g, " ");
    s = s.replace(/(^|\n)[ \t]{0,3}#{1,6}[ \t]+/g, "$1");
    if (full) s = repairStrandedLines(s);
    s = s.replace(/[ \t]+\n/g, "\n").replace(/\n[ \t]+/g, "\n");
    s = s.replace(/\n{3,}/g, "\n\n");
    return s;
  }

  function tidyJdStructure(html) {
    var s = String(html || "");
    var prev;
    do {
      prev = s;
      s = s.replace(/<p\b[^>]*>\s*(?:<br\s*\/?>\s*)*<\/p>/gi, "");
    } while (s !== prev);
    s = s.replace(/(?:<br\s*\/?>\s*){3,}/gi, "<br><br>");
    s = s.replace(/<p\b[^>]*>\s*\.\s*<\/p>/gi, "");
    s = s.replace(
      /(<(?:h[1-4]|p)\b[^>]*>)([\s\S]*?)(<\/(?:h[1-4]|p)>)\s*<p\b[^>]*>\s*([;:])\s*<\/p>/gi,
      function (_m, open, inner, close, punct) {
        var visible = inner.replace(/<[^>]+>/g, "").replace(/\s+$/, "");
        if (!visible || /[;:]$/.test(visible)) return open + inner + close;
        return open + inner.replace(/\s*$/, "") + punct + close;
      }
    );
    s = s.replace(
      /<(p|h[1-4])\b[^>]*>\s*([A-Za-z]{1,2})\s*<\/\1>\s*<(p|h[1-4])\b[^>]*>\s*([a-z][^<]*)<\/\3>/gi,
      function (full, tagA, stub, tagB, rest) {
        var joined = joinSplitHeading(stub, rest);
        var tag;
        if (!joined) return full;
        tag = /^h/i.test(tagA) || /^h/i.test(tagB) ? "h2" : "p";
        if (tag === "h2") return '<h2 class="jd-heading jd-section">' + escapeHtml(joined) + "</h2>";
        return '<p class="jd-p">' + escapeHtml(joined) + "</p>";
      }
    );
    s = s.replace(
      /<p\b[^>]*>([^<]*\d[^<]*)<\/p>\s*<p\b[^>]*>\s*[\u2013\u2014]\s*<\/p>\s*<p\b[^>]*>([^<]*\d[^<]*)<\/p>/gi,
      function (full, a, b) {
        if (a.length >= 80 || b.length >= 80) return full;
        return '<p class="jd-p">' + a.replace(/\s+$/, "") + " \u2014 " + b.replace(/^\s+/, "") + "</p>";
      }
    );
    return s;
  }

  function scrubJdHtml(html) {
    var original = String(html || "");
    var s;
    if (!original) return "";
    function fixText(text) {
      return escapeHtml(scrubJdText(text, false));
    }
    s = original.replace(/^([^<]*)/, function (_m, text) {
      return fixText(text);
    });
    s = s.replace(/>([^<]*)/g, function (_m, text) {
      return ">" + fixText(text);
    });
    s = tidyJdStructure(s);
    if (jdStructureWorse(jdStructureStats(s), jdStructureStats(original))) return original;
    return s;
  }

  function safeJdHref(raw) {
    var href = String(raw || "").replace(/[\u0000-\u001f]+/g, "").trim();
    if (/%[0-9a-f]{2}/i.test(href)) {
      try { href = decodeURIComponent(href); } catch (err) { /* keep the raw token */ }
    }
    href = href.replace(/[\u0000-\u001f\s]+/g, "");
    if (!/^https?:\/\//i.test(href)) return "";
    return href;
  }

  function liftJdAnchors(raw) {
    var anchors = [];
    var text = String(raw || "").replace(/<a\b([^>]*)>([\s\S]*?)<\/a>/gi, function (_full, attrs, inner) {
      var hrefM = String(attrs || "").match(/\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/i);
      var href = safeJdHref(hrefM ? (hrefM[1] || hrefM[2] || hrefM[3] || "") : "");
      var label = String(inner || "").replace(/<[^>]+>/g, "");
      if (!href) return label;
      anchors.push({ href: href, text: label });
      return "\uE020" + (anchors.length - 1) + "\uE021";
    });
    return { text: text, anchors: anchors };
  }

  function restoreJdAnchors(html, anchors) {
    return String(html || "").replace(/\uE020(\d+)\uE021/g, function (_m, idx) {
      var a = anchors[Number(idx)];
      if (!a) return "";
      return '<a href="' + escapeHtml(a.href) + '" target="_blank" rel="noopener noreferrer">'
        + escapeHtml(a.text) + "</a>";
    });
  }

  function formatJdHtml(raw) {
    if (raw == null || raw === "") return "";
    var lifted = liftJdAnchors(String(raw));
    var text = normalizeWs(escapeHtml(scrubJdText(lifted.text, true)));
    var html;
    if (!text && !lifted.anchors.length) return "";
    html = isMarkdown(text) ? renderMarkdown(text) : renderProse(text);
    return restoreJdAnchors(html, lifted.anchors);
  }

  var HTML_ALLOW = {
    a: 1,
    p: 1, br: 1, ul: 1, ol: 1, li: 1,
    h1: 1, h2: 1, h3: 1, h4: 1,
    strong: 1, em: 1,
    table: 1, thead: 1, tbody: 1, tr: 1, th: 1, td: 1
  };

  function sanitizeJdHtml(raw) {
    var s = String(raw || "");
    if (!s) return "";
    if (s.length > 80000) s = s.slice(0, 80000);
    s = s.replace(/<!--[\s\S]*?-->/g, "");
    var out = "";
    var i = 0;
    while (i < s.length) {
      var lt = s.indexOf("<", i);
      if (lt < 0) {
        out += escapeHtml(scrubJdText(s.slice(i), false));
        break;
      }
      out += escapeHtml(scrubJdText(s.slice(i, lt), false));
      var gt = s.indexOf(">", lt + 1);
      if (gt < 0) {
        out += escapeHtml(scrubJdText(s.slice(lt), false));
        break;
      }
      var token = s.slice(lt + 1, gt).trim();
      i = gt + 1;
      if (!token || token.charAt(0) === "!") continue;
      var closing = token.charAt(0) === "/";
      var body = closing ? token.slice(1).trim() : token;
      if (/\/$/.test(body)) body = body.slice(0, -1).trim();
      var name = (body.split(/\s+/)[0] || "").toLowerCase().replace(/\/$/, "");
      if (!/^[a-z][a-z0-9]*$/.test(name) || !HTML_ALLOW[name]) continue;
      if (name === "br") {
        out += "<br>";
        continue;
      }
      if (name === "a") {
        if (closing) {
          out += "</a>";
          continue;
        }
        var hrefMatch = body.match(/\bhref\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/i);
        var href = safeJdHref(hrefMatch ? (hrefMatch[1] || hrefMatch[2] || hrefMatch[3] || "") : "");
        if (!href) continue;
        out += '<a href="' + escapeHtml(href) + '" target="_blank" rel="noopener noreferrer">';
        continue;
      }
      if (closing) {
        out += "</" + name + ">";
        continue;
      }
      var cls = "";
      if (name === "p") cls = ' class="jd-p"';
      else if (name === "ul") cls = ' class="jd-list"';
      else if (name === "ol") cls = ' class="jd-list jd-ol"';
      else if (/^h[1-4]$/.test(name)) cls = ' class="jd-heading jd-section"';
      else if (name === "strong") cls = ' class="jd-strong"';
      else if (name === "em") cls = ' class="jd-em"';
      out += "<" + name + cls + ">";
    }
    return out;
  }

  function renderStoredJdHtml(raw) {
    var safe = sanitizeJdHtml(raw);
    var tidy;
    if (!safe || !/<(?:p|ul|ol|li|h[1-4]|table|br)\b/i.test(safe)) return "";
    tidy = tidyJdStructure(safe);
    if (jdStructureWorse(jdStructureStats(tidy), jdStructureStats(safe))) return safe;
    return tidy;
  }

  var KW_OPEN = "\uE000";
  var KW_CLOSE = "\uE001";
  var SEARCH_OPEN = "\uE002";
  var SEARCH_CLOSE = "\uE003";
  /* Skill-category sentinels. One open/close pair per chip class. */
  var SKILL_MARK = {
    "skill-lang": { open: "\uE010", close: "\uE011" },
    "skill-fw": { open: "\uE012", close: "\uE013" },
    "skill-tool": { open: "\uE014", close: "\uE015" },
    "skill-cloud": { open: "\uE016", close: "\uE017" },
    "skill-data": { open: "\uE018", close: "\uE019" },
    "skill-other": { open: "\uE01A", close: "\uE01B" }
  };
  var SENTINEL_RE = /[\uE000-\uE003\uE010-\uE01B]/g;

  /*
   * Skill marks in the JD share one blue (text / edge / fill), whichever
   * chip category the term came from. Skill chips keep their category colors.
   * Meta chips and the JD highlights that match them each use one --meta-*
   * triplet. Those triplets are not #3b9eff and are not each other.
   * index.html still has the old chip rules and is on an open claim, so this
   * sheet also restyles the chips after it loads.
   */
  var META_DARK = [
    "--meta-salary:#e04a1a;--meta-salary-edge:#5a2210;--meta-salary-dim:#e04a1a24",
    "--meta-yoe:#fde047;--meta-yoe-edge:#5b5019;--meta-yoe-dim:#fde04724",
    "--meta-region:#7ef0c4;--meta-region-edge:#2d5646;--meta-region-dim:#7ef0c424",
    "--meta-clearance:#fb7185;--meta-clearance-edge:#5a282f;--meta-clearance-dim:#fb718524",
    "--meta-staffing:#8b5cf6;--meta-staffing-edge:#322158;--meta-staffing-dim:#8b5cf624",
    "--meta-direct:#3dbf8a;--meta-direct-edge:#1a4030;--meta-direct-dim:#3dbf8a24",
    "--meta-mode:#a3e635;--meta-mode-edge:#3a5213;--meta-mode-dim:#a3e63524",
    "--meta-visa-no:#94a3b8;--meta-visa-no-edge:#353a42;--meta-visa-no-dim:#94a3b824",
    "--meta-visa-yes:#e879f9;--meta-visa-yes-edge:#532b59;--meta-visa-yes-dim:#e879f924",
    "--meta-easy:#fb923c;--meta-easy-edge:#5a3415;--meta-easy-dim:#fb923c24",
    "--meta-unresolved:#f43f5e;--meta-unresolved-edge:#571621;--meta-unresolved-dim:#f43f5e24",
    "--meta-posted:#d4a574;--meta-posted-edge:#4c3b29;--meta-posted-dim:#d4a57424",
    "--meta-us-person:#d9f99d;--meta-us-person-edge:#4e5938;--meta-us-person-dim:#d9f99d24",
    "--meta-c2c:#cbd5e1;--meta-c2c-edge:#494c51;--meta-c2c-dim:#cbd5e124",
    "--meta-incomplete:#c4b5fd;--meta-incomplete-edge:#46415b;--meta-incomplete-dim:#c4b5fd24",
    "--meta-closed:#fecaca;--meta-closed-edge:#5b4848;--meta-closed-dim:#fecaca24"
  ].join(";");
  var META_LIGHT = [
    "--meta-salary:#c2410c;--meta-salary-edge:#fdba74;--meta-salary-dim:rgba(194,65,12,0.12)",
    "--meta-yoe:#a16207;--meta-yoe-edge:#fde68a;--meta-yoe-dim:rgba(161,98,7,0.12)",
    "--meta-region:#0f766e;--meta-region-edge:#99f6e4;--meta-region-dim:rgba(15,118,110,0.12)",
    "--meta-clearance:#be185d;--meta-clearance-edge:#fbcfe8;--meta-clearance-dim:rgba(190,24,93,0.12)",
    "--meta-staffing:#6d28d9;--meta-staffing-edge:#ddd6fe;--meta-staffing-dim:rgba(109,40,217,0.12)",
    "--meta-direct:#047857;--meta-direct-edge:#a7f3d0;--meta-direct-dim:rgba(4,120,87,0.12)",
    "--meta-mode:#4d7c0f;--meta-mode-edge:#d9f99d;--meta-mode-dim:rgba(77,124,15,0.12)",
    "--meta-visa-no:#475569;--meta-visa-no-edge:#cbd5e1;--meta-visa-no-dim:rgba(71,85,105,0.12)",
    "--meta-visa-yes:#a21caf;--meta-visa-yes-edge:#f5d0fe;--meta-visa-yes-dim:rgba(162,28,175,0.12)",
    "--meta-easy:#b45309;--meta-easy-edge:#fed7aa;--meta-easy-dim:rgba(180,83,9,0.12)",
    "--meta-unresolved:#be123c;--meta-unresolved-edge:#fecdd3;--meta-unresolved-dim:rgba(190,18,60,0.12)",
    "--meta-posted:#92400e;--meta-posted-edge:#fde68a;--meta-posted-dim:rgba(146,64,14,0.12)",
    "--meta-us-person:#854d0e;--meta-us-person-edge:#fde68a;--meta-us-person-dim:rgba(133,77,14,0.12)",
    "--meta-c2c:#44403c;--meta-c2c-edge:#d6d3d1;--meta-c2c-dim:rgba(68,64,60,0.12)",
    "--meta-incomplete:#86198f;--meta-incomplete-edge:#f5d0fe;--meta-incomplete-dim:rgba(134,25,143,0.12)",
    "--meta-closed:#9f1239;--meta-closed-edge:#fecdd3;--meta-closed-dim:rgba(159,18,57,0.12)"
  ].join(";");
  var META_CHIP = [
    [".tag.salary", "salary"],
    [".tag.yoe", "yoe"],
    [".tag.region", "region"],
    [".tag.clearance", "clearance"],
    [".tag.staffing-agency", "staffing"],
    [".tag.us-person", "us-person"],
    [".tag.c2c", "c2c"],
    [".tag.work-mode,.tag.mode-tag", "mode"],
    [".tag.visa-sponsorship.visa-no", "visa-no"],
    [".tag.visa-sponsorship.visa-yes", "visa-yes"],
    [".tag.apply-direct", "direct"],
    [".tag.easy-apply", "easy"],
    [".tag.unresolved-url", "unresolved"],
    [".tag.incomplete-jd", "incomplete"],
    [".tag.posted", "posted"],
    [".tag.closed-posting", "closed"]
  ];
  var META_MARK = ["salary", "yoe", "mode", "visa-no", "visa-yes", "clearance", "us-person", "region"];
  function metaChipRule(selector, key) {
    return selector + "{color:var(--meta-" + key + ");border-color:var(--meta-" + key + "-edge);background:var(--meta-" + key + "-dim)}";
  }
  function metaMarkRule(key) {
    return ".jd-body mark.jd-hl-" + key + ",.jd-body mark.jd-prune-hit.jd-hl-" + key +
      "{color:var(--meta-" + key + ");background:var(--meta-" + key + "-dim);box-shadow:inset 0 0 0 1px var(--meta-" + key + "-edge)}";
  }
  var JD_HL_CSS = [
    ":root{" + META_DARK + "}",
    "html[data-theme=\"light\"]{" + META_LIGHT + "}",
    ".jd-body mark.jd-hl{border-radius:2px;padding:0 0.12em;font-weight:650;box-decoration-break:clone;-webkit-box-decoration-break:clone}",
    ".jd-body mark.jd-hl-skill,.jd-body mark.jd-prune-hit.jd-hl-skill,.jd-body mark.jd-hl-skill-lang,.jd-body mark.jd-hl-skill-fw,.jd-body mark.jd-hl-skill-tool,.jd-body mark.jd-hl-skill-cloud,.jd-body mark.jd-hl-skill-data,.jd-body mark.jd-hl-skill-other,.jd-body mark.jd-prune-hit.jd-hl-skill-lang,.jd-body mark.jd-prune-hit.jd-hl-skill-fw,.jd-body mark.jd-prune-hit.jd-hl-skill-tool,.jd-body mark.jd-prune-hit.jd-hl-skill-cloud,.jd-body mark.jd-prune-hit.jd-hl-skill-data,.jd-body mark.jd-prune-hit.jd-hl-skill-other{color:var(--blue);background:var(--blue-dim);box-shadow:inset 0 0 0 1px var(--blue-edge)}"
  ].concat(META_CHIP.map(function (row) { return metaChipRule(row[0], row[1]); }))
    .concat(META_MARK.map(metaMarkRule))
    .concat([
      ".jd-body mark.jd-prune-hit.jd-hl-neutral{color:var(--text);background:color-mix(in srgb, var(--text-mute) 22%, transparent);box-shadow:inset 0 0 0 1px var(--border)}",
      ".jd-body mark.jd-hl mark.search-hit,.jd-body mark.jd-prune-hit mark.search-hit{color:var(--green);background:#3dbf8a44}"
    ]).join("\n");

  var HL_SALARY_RE = /(?:\$\s?\d|\b\d[\d,]*(?:\.\d+)?\s*[kK]\b)/;
  var HL_YOE_RE = /\b\d{1,2}\s*(?:\+|[-–—]|to\b)?\s*(?:\d{1,2}\s*\+?\s*)?(?:years|yrs)\b/i;
  var HL_VISA_NO_RE = /\b(?:no\s+(?:visa\s+)?sponsorship|no\s+visa|does\s+not\s+sponsor|do\s+not\s+sponsor|will\s+not\s+sponsor|cannot\s+sponsor|unable\s+to\s+sponsor|not\s+(?:able|willing)\s+to\s+sponsor|sponsorship\s+(?:is\s+)?(?:not\s+available|unavailable)|without\s+(?:visa\s+)?sponsorship)\b/i;
  var HL_VISA_YES_RE = /\b(?:visa\s+sponsorship|will\s+sponsor|h-?1b|h1b|sponsors?\s+(?:h-?1b|visas?)|sponsorship\s+(?:is\s+)?(?:available|provided|offered))\b/i;
  var HL_CLEAR_RE = /\b(?:security\s+clearance|clearance\s+required|top\s+secret|ts\s*\/\s*sci|u\.?s\.?\s+person|u\.?s\.?\s+citizen|itar|green\s*card|citizens?\s+only|citizenship|\busc\b|\bgc\s+only)\b/i;
  var HL_MODE_RE = /\b(?:hybrid|fully\s+remote|remote|work\s+from\s+home|on-?site|onsite|in-?person|in-?office|wfh)\b/i;
  var HL_US_PERSON_RE = /\b(?:u\.?s\.?\s+person|u\.?s\.?\s+citizen|itar|\busc\b|green\s*card|citizens?\s+only|citizenship|\bgc\s+only)\b/i;

  function liveLocationRegexes() {
    var out = [];
    try {
      if (typeof NON_US_LOCATION_RE !== "undefined" && NON_US_LOCATION_RE) out.push(NON_US_LOCATION_RE);
    } catch (err) { /* portal has no snapshot binding */ }
    try {
      if (typeof INDIA_LOCATION_RE !== "undefined" && INDIA_LOCATION_RE) out.push(INDIA_LOCATION_RE);
    } catch (err2) { /* absent */ }
    try {
      if (typeof INDIA_REMOTE_RE !== "undefined" && INDIA_REMOTE_RE) out.push(INDIA_REMOTE_RE);
    } catch (err3) { /* absent */ }
    return out;
  }

  function textMatchesRegex(text, rx) {
    if (!rx || !rx.source) return false;
    var flags = String(rx.flags || "").replace(/[gy]/g, "");
    return new RegExp(rx.source, flags).test(text);
  }

  function skillLabelsIn(text) {
    if (typeof root.extractSkillGroups !== "function" || !root.SKILL_CATEGORIES) return [];
    var groups;
    try {
      groups = root.extractSkillGroups({ description: text, title: "" });
    } catch (err) {
      return [];
    }
    var labels = [];
    var cats = root.SKILL_CATEGORIES;
    for (var i = 0; i < cats.length; i++) {
      var tags = (groups && groups[cats[i].key]) || [];
      for (var j = 0; j < tags.length; j++) {
        var label = String(tags[j] || "");
        if (label.length < 2) continue;
        labels.push({ label: label, cls: cats[i].cls });
      }
    }
    labels.sort(function (a, b) { return b.label.length - a.label.length; });
    return labels;
  }

  function labelPattern(label) {
    if (label === "Go") return /(^|[^A-Za-z])(Go)(?![A-Za-z])/g;
    var flags = label === "dbt" ? "g" : "gi";
    return new RegExp("(^|[^A-Za-z0-9])(" + escapeReg(label) + ")(?![A-Za-z0-9])", flags);
  }

  function rangesOverlap(occupied, start, end) {
    for (var i = 0; i < occupied.length; i++) {
      if (start < occupied[i][1] && end > occupied[i][0]) return true;
    }
    return false;
  }

  function findLabelRanges(text, label, occupied) {
    var re = labelPattern(label);
    var out = [];
    var match;
    while ((match = re.exec(text))) {
      var prefix = match[1] ? match[1].length : 0;
      var word = match[2] || "";
      var start = match.index + prefix;
      var end = start + word.length;
      if (end <= start) {
        if (re.lastIndex <= match.index) re.lastIndex = match.index + 1;
        continue;
      }
      if (!rangesOverlap(occupied, start, end) && !rangesOverlap(out, start, end)) out.push([start, end]);
      if (re.lastIndex <= start) re.lastIndex = end;
    }
    return out;
  }

  function collectSkillRangeGroups(text) {
    var labels = skillLabelsIn(text);
    var occupied = [];
    var byCls = {};
    for (var i = 0; i < labels.length; i++) {
      var found = findLabelRanges(text, labels[i].label, occupied);
      if (!found.length) continue;
      var cls = labels[i].cls;
      if (!byCls[cls]) byCls[cls] = [];
      for (var r = 0; r < found.length; r++) {
        byCls[cls].push(found[r]);
        occupied.push(found[r]);
      }
    }
    return byCls;
  }

  function exactSkillClass(text) {
    var norm = String(text || "").replace(/\s+/g, " ").trim();
    if (!norm) return "";
    var labels = skillLabelsIn(norm);
    for (var i = 0; i < labels.length; i++) {
      var label = labels[i].label;
      var same = label === "Go" || label === "dbt"
        ? norm === label
        : label.toLowerCase() === norm.toLowerCase();
      if (same) return "jd-hl-skill";
    }
    return "";
  }

  function classifyJdHighlightKind(text) {
    var t = String(text || "").replace(/\s+/g, " ").trim();
    if (!t) return "jd-hl-neutral";
    var skill = exactSkillClass(t);
    if (skill) return skill;
    if (HL_SALARY_RE.test(t)) return "jd-hl-salary";
    if (HL_YOE_RE.test(t)) return "jd-hl-yoe";
    if (HL_VISA_NO_RE.test(t)) return "jd-hl-visa-no";
    if (HL_VISA_YES_RE.test(t)) return "jd-hl-visa-yes";
    if (HL_US_PERSON_RE.test(t)) return "jd-hl-us-person";
    if (HL_CLEAR_RE.test(t)) return "jd-hl-clearance";
    if (HL_MODE_RE.test(t)) return "jd-hl-mode";
    var locs = liveLocationRegexes();
    for (var i = 0; i < locs.length; i++) {
      if (textMatchesRegex(t, locs[i])) return "jd-hl-region";
    }
    return "jd-hl-neutral";
  }

  function decorateJdHighlightHtml(html) {
    return String(html || "").replace(
      /<mark class="jd-prune-hit">([\s\S]*?)<\/mark>/g,
      function (full, inner) {
        if (inner.indexOf("<") >= 0) return full;
        var kind = classifyJdHighlightKind(inner);
        return '<mark class="jd-prune-hit ' + kind + '">' + inner + "</mark>";
      }
    );
  }

  var KEYWORD_SPECS = [
    { re: /\bhybrid\b/gi },
    { re: /\b(?:fully[ -])?remote\b/gi },
    { re: /\bwork from home\b/gi },
    { re: /\bon-?site\b/gi },
    { re: /\bin-?person\b/gi },
    {
      re: /\$\s?\d[\d,]*(?:\.\d+)?\s*[kK]?(?:\s*(?:-|–|—|to)\s*\$?\s?\d[\d,]*(?:\.\d+)?\s*[kK]?)?/g,
      salary: true
    },
    { re: /\b\d{1,2}\s*(?:-|–|to)\s*\d{1,2}\s*\+?\s*(?:years|yrs)\b/gi },
    { re: /\b\d{1,2}\s*\+\s*(?:years|yrs)\b/gi },
    { re: /\b\d{1,2}\s*(?:years|yrs)\b(?!\s+ago\b)/gi },
    { re: /\b(?:no visa(?: sponsorship)?|visa sponsorship|will sponsor|h-1b|h1b)\b/gi },
    { re: /\b(?:security clearance|clearance required|top secret|ts\/sci)\b/gi },
    { re: /\b(?:u\.?s\.?\s+person|u\.?s\.?\s+citizen|itar)\b/gi }
  ];

  function mergeRanges(ranges) {
    if (!ranges.length) return [];
    var sorted = ranges.slice().sort(function (a, b) {
      return a[0] - b[0] || a[1] - b[1];
    });
    var out = [[sorted[0][0], sorted[0][1]]];
    for (var i = 1; i < sorted.length; i++) {
      var start = sorted[i][0];
      var end = sorted[i][1];
      var last = out[out.length - 1];
      if (start <= last[1]) last[1] = Math.max(last[1], end);
      else out.push([start, end]);
    }
    return out;
  }

  function collectNeedleRanges(text, needles) {
    var lower = text.toLowerCase();
    var ranges = [];
    for (var n = 0; n < needles.length; n++) {
      var needle = String(needles[n] || "").toLowerCase();
      if (!needle) continue;
      var from = 0;
      while (from < lower.length) {
        var idx = lower.indexOf(needle, from);
        if (idx < 0) break;
        ranges.push([idx, idx + needle.length]);
        from = idx + needle.length;
      }
    }
    return mergeRanges(ranges);
  }

  function collectKeywordRanges(text) {
    var ranges = [];
    for (var s = 0; s < KEYWORD_SPECS.length; s++) {
      var spec = KEYWORD_SPECS[s];
      var rx = new RegExp(spec.re.source, spec.re.flags.indexOf("g") >= 0 ? spec.re.flags : spec.re.flags + "g");
      var match;
      while ((match = rx.exec(text))) {
        if (!match[0]) {
          rx.lastIndex += 1;
          continue;
        }
        var start = match.index;
        var end = start + match[0].length;
        if (spec.salary) {
          var after = text.slice(end, end + 18).toLowerCase();
          if (/^\s*(?:\/\s*hr|\/\s*hour|per\s+hour|an\s+hour|hourly)\b/.test(after)) {
            continue;
          }
        }
        ranges.push([start, end]);
        if (rx.lastIndex === start) rx.lastIndex = end;
      }
    }
    return mergeRanges(ranges);
  }

  function applyLayers(raw, layers) {
    var s = String(raw || "");
    var n = s.length;
    var opens = new Array(n + 1);
    var closes = new Array(n + 1);
    for (var i = 0; i <= n; i++) {
      opens[i] = [];
      closes[i] = [];
    }
    for (var L = 0; L < layers.length; L++) {
      var layer = layers[L];
      for (var r = 0; r < layer.ranges.length; r++) {
        var start = Math.max(0, layer.ranges[r][0]);
        var end = Math.min(n, layer.ranges[r][1]);
        if (end <= start) continue;
        opens[start].push(layer.open);
        closes[end].push(layer.close);
      }
    }
    var out = "";
    for (var c = 0; c < n; c++) {
      if (closes[c].length) {
        for (var k = closes[c].length - 1; k >= 0; k--) out += closes[c][k];
      }
      for (var o = 0; o < opens[c].length; o++) out += opens[c][o];
      out += s.charAt(c);
    }
    if (closes[n].length) {
      for (var z = closes[n].length - 1; z >= 0; z--) out += closes[n][z];
    }
    return out;
  }

  function swapMarks(html) {
    var out = String(html)
      .split(KW_OPEN).join('<mark class="jd-prune-hit">')
      .split(KW_CLOSE).join("</mark>")
      .split(SEARCH_OPEN).join('<mark class="search-hit">')
      .split(SEARCH_CLOSE).join("</mark>");
    var keys = Object.keys(SKILL_MARK);
    for (var i = 0; i < keys.length; i++) {
      var pair = SKILL_MARK[keys[i]];
      out = out.split(pair.open).join('<mark class="jd-hl jd-hl-skill">').split(pair.close).join("</mark>");
    }
    return out;
  }

  /**
   * Highlight on plain text, then formatJdHtml (which escapes), then swap
   * private-use sentinels for marks. Input sentinels are stripped first.
   * opts.needles: search strings. opts.keywords: always-on pay/YOE/mode/visa hits.
   */
  function highlightJdPlain(raw, opts) {
    var text = String(raw == null ? "" : raw).replace(SENTINEL_RE, "");
    if (!text) return "";
    var options = opts || {};
    var needles = Array.isArray(options.needles) ? options.needles : [];
    var layers = [];
    if (options.keywords) {
      var kw = collectKeywordRanges(text);
      if (kw.length) layers.push({ open: KW_OPEN, close: KW_CLOSE, ranges: kw });
    }
    var skillGroups = collectSkillRangeGroups(text);
    var skillKeys = Object.keys(skillGroups);
    for (var s = 0; s < skillKeys.length; s++) {
      var spec = SKILL_MARK[skillKeys[s]];
      if (!spec || !skillGroups[skillKeys[s]].length) continue;
      layers.push({ open: spec.open, close: spec.close, ranges: skillGroups[skillKeys[s]] });
    }
    var search = collectNeedleRanges(text, needles);
    if (search.length) layers.push({ open: SEARCH_OPEN, close: SEARCH_CLOSE, ranges: search });
    var marked = layers.length ? applyLayers(text, layers) : text;
    return swapMarks(formatJdHtml(marked));
  }

  // HTML5 named entities, filled at build from Python html.entities.html5.
  var JD_HTML5 = {"Aacute":"\u00c1","aacute":"\u00e1","Aacute;":"\u00c1","aacute;":"\u00e1","Abreve;":"\u0102","abreve;":"\u0103","ac;":"\u223e","acd;":"\u223f","acE;":"\u223e\u0333","Acirc":"\u00c2","acirc":"\u00e2","Acirc;":"\u00c2","acirc;":"\u00e2","acute":"\u00b4","acute;":"\u00b4","Acy;":"\u0410","acy;":"\u0430","AElig":"\u00c6","aelig":"\u00e6","AElig;":"\u00c6","aelig;":"\u00e6","af;":"\u2061","Afr;":"\ud835\udd04","afr;":"\ud835\udd1e","Agrave":"\u00c0","agrave":"\u00e0","Agrave;":"\u00c0","agrave;":"\u00e0","alefsym;":"\u2135","aleph;":"\u2135","Alpha;":"\u0391","alpha;":"\u03b1","Amacr;":"\u0100","amacr;":"\u0101","amalg;":"\u2a3f","AMP":"&","amp":"&","AMP;":"&","amp;":"&","And;":"\u2a53","and;":"\u2227","andand;":"\u2a55","andd;":"\u2a5c","andslope;":"\u2a58","andv;":"\u2a5a","ang;":"\u2220","ange;":"\u29a4","angle;":"\u2220","angmsd;":"\u2221","angmsdaa;":"\u29a8","angmsdab;":"\u29a9","angmsdac;":"\u29aa","angmsdad;":"\u29ab","angmsdae;":"\u29ac","angmsdaf;":"\u29ad","angmsdag;":"\u29ae","angmsdah;":"\u29af","angrt;":"\u221f","angrtvb;":"\u22be","angrtvbd;":"\u299d","angsph;":"\u2222","angst;":"\u00c5","angzarr;":"\u237c","Aogon;":"\u0104","aogon;":"\u0105","Aopf;":"\ud835\udd38","aopf;":"\ud835\udd52","ap;":"\u2248","apacir;":"\u2a6f","apE;":"\u2a70","ape;":"\u224a","apid;":"\u224b","apos;":"'","ApplyFunction;":"\u2061","approx;":"\u2248","approxeq;":"\u224a","Aring":"\u00c5","aring":"\u00e5","Aring;":"\u00c5","aring;":"\u00e5","Ascr;":"\ud835\udc9c","ascr;":"\ud835\udcb6","Assign;":"\u2254","ast;":"*","asymp;":"\u2248","asympeq;":"\u224d","Atilde":"\u00c3","atilde":"\u00e3","Atilde;":"\u00c3","atilde;":"\u00e3","Auml":"\u00c4","auml":"\u00e4","Auml;":"\u00c4","auml;":"\u00e4","awconint;":"\u2233","awint;":"\u2a11","backcong;":"\u224c","backepsilon;":"\u03f6","backprime;":"\u2035","backsim;":"\u223d","backsimeq;":"\u22cd","Backslash;":"\u2216","Barv;":"\u2ae7","barvee;":"\u22bd","Barwed;":"\u2306","barwed;":"\u2305","barwedge;":"\u2305","bbrk;":"\u23b5","bbrktbrk;":"\u23b6","bcong;":"\u224c","Bcy;":"\u0411","bcy;":"\u0431","bdquo;":"\u201e","becaus;":"\u2235","Because;":"\u2235","because;":"\u2235","bemptyv;":"\u29b0","bepsi;":"\u03f6","bernou;":"\u212c","Bernoullis;":"\u212c","Beta;":"\u0392","beta;":"\u03b2","beth;":"\u2136","between;":"\u226c","Bfr;":"\ud835\udd05","bfr;":"\ud835\udd1f","bigcap;":"\u22c2","bigcirc;":"\u25ef","bigcup;":"\u22c3","bigodot;":"\u2a00","bigoplus;":"\u2a01","bigotimes;":"\u2a02","bigsqcup;":"\u2a06","bigstar;":"\u2605","bigtriangledown;":"\u25bd","bigtriangleup;":"\u25b3","biguplus;":"\u2a04","bigvee;":"\u22c1","bigwedge;":"\u22c0","bkarow;":"\u290d","blacklozenge;":"\u29eb","blacksquare;":"\u25aa","blacktriangle;":"\u25b4","blacktriangledown;":"\u25be","blacktriangleleft;":"\u25c2","blacktriangleright;":"\u25b8","blank;":"\u2423","blk12;":"\u2592","blk14;":"\u2591","blk34;":"\u2593","block;":"\u2588","bne;":"=\u20e5","bnequiv;":"\u2261\u20e5","bNot;":"\u2aed","bnot;":"\u2310","Bopf;":"\ud835\udd39","bopf;":"\ud835\udd53","bot;":"\u22a5","bottom;":"\u22a5","bowtie;":"\u22c8","boxbox;":"\u29c9","boxDL;":"\u2557","boxDl;":"\u2556","boxdL;":"\u2555","boxdl;":"\u2510","boxDR;":"\u2554","boxDr;":"\u2553","boxdR;":"\u2552","boxdr;":"\u250c","boxH;":"\u2550","boxh;":"\u2500","boxHD;":"\u2566","boxHd;":"\u2564","boxhD;":"\u2565","boxhd;":"\u252c","boxHU;":"\u2569","boxHu;":"\u2567","boxhU;":"\u2568","boxhu;":"\u2534","boxminus;":"\u229f","boxplus;":"\u229e","boxtimes;":"\u22a0","boxUL;":"\u255d","boxUl;":"\u255c","boxuL;":"\u255b","boxul;":"\u2518","boxUR;":"\u255a","boxUr;":"\u2559","boxuR;":"\u2558","boxur;":"\u2514","boxV;":"\u2551","boxv;":"\u2502","boxVH;":"\u256c","boxVh;":"\u256b","boxvH;":"\u256a","boxvh;":"\u253c","boxVL;":"\u2563","boxVl;":"\u2562","boxvL;":"\u2561","boxvl;":"\u2524","boxVR;":"\u2560","boxVr;":"\u255f","boxvR;":"\u255e","boxvr;":"\u251c","bprime;":"\u2035","Breve;":"\u02d8","breve;":"\u02d8","brvbar":"\u00a6","brvbar;":"\u00a6","Bscr;":"\u212c","bscr;":"\ud835\udcb7","bsemi;":"\u204f","bsim;":"\u223d","bsime;":"\u22cd","bsol;":"\\","bsolb;":"\u29c5","bsolhsub;":"\u27c8","bull;":"\u2022","bullet;":"\u2022","bump;":"\u224e","bumpE;":"\u2aae","bumpe;":"\u224f","Bumpeq;":"\u224e","bumpeq;":"\u224f","Cacute;":"\u0106","cacute;":"\u0107","Cap;":"\u22d2","cap;":"\u2229","capand;":"\u2a44","capbrcup;":"\u2a49","capcap;":"\u2a4b","capcup;":"\u2a47","capdot;":"\u2a40","CapitalDifferentialD;":"\u2145","caps;":"\u2229\ufe00","caret;":"\u2041","caron;":"\u02c7","Cayleys;":"\u212d","ccaps;":"\u2a4d","Ccaron;":"\u010c","ccaron;":"\u010d","Ccedil":"\u00c7","ccedil":"\u00e7","Ccedil;":"\u00c7","ccedil;":"\u00e7","Ccirc;":"\u0108","ccirc;":"\u0109","Cconint;":"\u2230","ccups;":"\u2a4c","ccupssm;":"\u2a50","Cdot;":"\u010a","cdot;":"\u010b","cedil":"\u00b8","cedil;":"\u00b8","Cedilla;":"\u00b8","cemptyv;":"\u29b2","cent":"\u00a2","cent;":"\u00a2","CenterDot;":"\u00b7","centerdot;":"\u00b7","Cfr;":"\u212d","cfr;":"\ud835\udd20","CHcy;":"\u0427","chcy;":"\u0447","check;":"\u2713","checkmark;":"\u2713","Chi;":"\u03a7","chi;":"\u03c7","cir;":"\u25cb","circ;":"\u02c6","circeq;":"\u2257","circlearrowleft;":"\u21ba","circlearrowright;":"\u21bb","circledast;":"\u229b","circledcirc;":"\u229a","circleddash;":"\u229d","CircleDot;":"\u2299","circledR;":"\u00ae","circledS;":"\u24c8","CircleMinus;":"\u2296","CirclePlus;":"\u2295","CircleTimes;":"\u2297","cirE;":"\u29c3","cire;":"\u2257","cirfnint;":"\u2a10","cirmid;":"\u2aef","cirscir;":"\u29c2","ClockwiseContourIntegral;":"\u2232","CloseCurlyDoubleQuote;":"\u201d","CloseCurlyQuote;":"\u2019","clubs;":"\u2663","clubsuit;":"\u2663","Colon;":"\u2237","colon;":":","Colone;":"\u2a74","colone;":"\u2254","coloneq;":"\u2254","comma;":",","commat;":"@","comp;":"\u2201","compfn;":"\u2218","complement;":"\u2201","complexes;":"\u2102","cong;":"\u2245","congdot;":"\u2a6d","Congruent;":"\u2261","Conint;":"\u222f","conint;":"\u222e","ContourIntegral;":"\u222e","Copf;":"\u2102","copf;":"\ud835\udd54","coprod;":"\u2210","Coproduct;":"\u2210","COPY":"\u00a9","copy":"\u00a9","COPY;":"\u00a9","copy;":"\u00a9","copysr;":"\u2117","CounterClockwiseContourIntegral;":"\u2233","crarr;":"\u21b5","Cross;":"\u2a2f","cross;":"\u2717","Cscr;":"\ud835\udc9e","cscr;":"\ud835\udcb8","csub;":"\u2acf","csube;":"\u2ad1","csup;":"\u2ad0","csupe;":"\u2ad2","ctdot;":"\u22ef","cudarrl;":"\u2938","cudarrr;":"\u2935","cuepr;":"\u22de","cuesc;":"\u22df","cularr;":"\u21b6","cularrp;":"\u293d","Cup;":"\u22d3","cup;":"\u222a","cupbrcap;":"\u2a48","CupCap;":"\u224d","cupcap;":"\u2a46","cupcup;":"\u2a4a","cupdot;":"\u228d","cupor;":"\u2a45","cups;":"\u222a\ufe00","curarr;":"\u21b7","curarrm;":"\u293c","curlyeqprec;":"\u22de","curlyeqsucc;":"\u22df","curlyvee;":"\u22ce","curlywedge;":"\u22cf","curren":"\u00a4","curren;":"\u00a4","curvearrowleft;":"\u21b6","curvearrowright;":"\u21b7","cuvee;":"\u22ce","cuwed;":"\u22cf","cwconint;":"\u2232","cwint;":"\u2231","cylcty;":"\u232d","Dagger;":"\u2021","dagger;":"\u2020","daleth;":"\u2138","Darr;":"\u21a1","dArr;":"\u21d3","darr;":"\u2193","dash;":"\u2010","Dashv;":"\u2ae4","dashv;":"\u22a3","dbkarow;":"\u290f","dblac;":"\u02dd","Dcaron;":"\u010e","dcaron;":"\u010f","Dcy;":"\u0414","dcy;":"\u0434","DD;":"\u2145","dd;":"\u2146","ddagger;":"\u2021","ddarr;":"\u21ca","DDotrahd;":"\u2911","ddotseq;":"\u2a77","deg":"\u00b0","deg;":"\u00b0","Del;":"\u2207","Delta;":"\u0394","delta;":"\u03b4","demptyv;":"\u29b1","dfisht;":"\u297f","Dfr;":"\ud835\udd07","dfr;":"\ud835\udd21","dHar;":"\u2965","dharl;":"\u21c3","dharr;":"\u21c2","DiacriticalAcute;":"\u00b4","DiacriticalDot;":"\u02d9","DiacriticalDoubleAcute;":"\u02dd","DiacriticalGrave;":"`","DiacriticalTilde;":"\u02dc","diam;":"\u22c4","Diamond;":"\u22c4","diamond;":"\u22c4","diamondsuit;":"\u2666","diams;":"\u2666","die;":"\u00a8","DifferentialD;":"\u2146","digamma;":"\u03dd","disin;":"\u22f2","div;":"\u00f7","divide":"\u00f7","divide;":"\u00f7","divideontimes;":"\u22c7","divonx;":"\u22c7","DJcy;":"\u0402","djcy;":"\u0452","dlcorn;":"\u231e","dlcrop;":"\u230d","dollar;":"$","Dopf;":"\ud835\udd3b","dopf;":"\ud835\udd55","Dot;":"\u00a8","dot;":"\u02d9","DotDot;":"\u20dc","doteq;":"\u2250","doteqdot;":"\u2251","DotEqual;":"\u2250","dotminus;":"\u2238","dotplus;":"\u2214","dotsquare;":"\u22a1","doublebarwedge;":"\u2306","DoubleContourIntegral;":"\u222f","DoubleDot;":"\u00a8","DoubleDownArrow;":"\u21d3","DoubleLeftArrow;":"\u21d0","DoubleLeftRightArrow;":"\u21d4","DoubleLeftTee;":"\u2ae4","DoubleLongLeftArrow;":"\u27f8","DoubleLongLeftRightArrow;":"\u27fa","DoubleLongRightArrow;":"\u27f9","DoubleRightArrow;":"\u21d2","DoubleRightTee;":"\u22a8","DoubleUpArrow;":"\u21d1","DoubleUpDownArrow;":"\u21d5","DoubleVerticalBar;":"\u2225","DownArrow;":"\u2193","Downarrow;":"\u21d3","downarrow;":"\u2193","DownArrowBar;":"\u2913","DownArrowUpArrow;":"\u21f5","DownBreve;":"\u0311","downdownarrows;":"\u21ca","downharpoonleft;":"\u21c3","downharpoonright;":"\u21c2","DownLeftRightVector;":"\u2950","DownLeftTeeVector;":"\u295e","DownLeftVector;":"\u21bd","DownLeftVectorBar;":"\u2956","DownRightTeeVector;":"\u295f","DownRightVector;":"\u21c1","DownRightVectorBar;":"\u2957","DownTee;":"\u22a4","DownTeeArrow;":"\u21a7","drbkarow;":"\u2910","drcorn;":"\u231f","drcrop;":"\u230c","Dscr;":"\ud835\udc9f","dscr;":"\ud835\udcb9","DScy;":"\u0405","dscy;":"\u0455","dsol;":"\u29f6","Dstrok;":"\u0110","dstrok;":"\u0111","dtdot;":"\u22f1","dtri;":"\u25bf","dtrif;":"\u25be","duarr;":"\u21f5","duhar;":"\u296f","dwangle;":"\u29a6","DZcy;":"\u040f","dzcy;":"\u045f","dzigrarr;":"\u27ff","Eacute":"\u00c9","eacute":"\u00e9","Eacute;":"\u00c9","eacute;":"\u00e9","easter;":"\u2a6e","Ecaron;":"\u011a","ecaron;":"\u011b","ecir;":"\u2256","Ecirc":"\u00ca","ecirc":"\u00ea","Ecirc;":"\u00ca","ecirc;":"\u00ea","ecolon;":"\u2255","Ecy;":"\u042d","ecy;":"\u044d","eDDot;":"\u2a77","Edot;":"\u0116","eDot;":"\u2251","edot;":"\u0117","ee;":"\u2147","efDot;":"\u2252","Efr;":"\ud835\udd08","efr;":"\ud835\udd22","eg;":"\u2a9a","Egrave":"\u00c8","egrave":"\u00e8","Egrave;":"\u00c8","egrave;":"\u00e8","egs;":"\u2a96","egsdot;":"\u2a98","el;":"\u2a99","Element;":"\u2208","elinters;":"\u23e7","ell;":"\u2113","els;":"\u2a95","elsdot;":"\u2a97","Emacr;":"\u0112","emacr;":"\u0113","empty;":"\u2205","emptyset;":"\u2205","EmptySmallSquare;":"\u25fb","emptyv;":"\u2205","EmptyVerySmallSquare;":"\u25ab","emsp13;":"\u2004","emsp14;":"\u2005","emsp;":"\u2003","ENG;":"\u014a","eng;":"\u014b","ensp;":"\u2002","Eogon;":"\u0118","eogon;":"\u0119","Eopf;":"\ud835\udd3c","eopf;":"\ud835\udd56","epar;":"\u22d5","eparsl;":"\u29e3","eplus;":"\u2a71","epsi;":"\u03b5","Epsilon;":"\u0395","epsilon;":"\u03b5","epsiv;":"\u03f5","eqcirc;":"\u2256","eqcolon;":"\u2255","eqsim;":"\u2242","eqslantgtr;":"\u2a96","eqslantless;":"\u2a95","Equal;":"\u2a75","equals;":"=","EqualTilde;":"\u2242","equest;":"\u225f","Equilibrium;":"\u21cc","equiv;":"\u2261","equivDD;":"\u2a78","eqvparsl;":"\u29e5","erarr;":"\u2971","erDot;":"\u2253","Escr;":"\u2130","escr;":"\u212f","esdot;":"\u2250","Esim;":"\u2a73","esim;":"\u2242","Eta;":"\u0397","eta;":"\u03b7","ETH":"\u00d0","eth":"\u00f0","ETH;":"\u00d0","eth;":"\u00f0","Euml":"\u00cb","euml":"\u00eb","Euml;":"\u00cb","euml;":"\u00eb","euro;":"\u20ac","excl;":"!","exist;":"\u2203","Exists;":"\u2203","expectation;":"\u2130","ExponentialE;":"\u2147","exponentiale;":"\u2147","fallingdotseq;":"\u2252","Fcy;":"\u0424","fcy;":"\u0444","female;":"\u2640","ffilig;":"\ufb03","fflig;":"\ufb00","ffllig;":"\ufb04","Ffr;":"\ud835\udd09","ffr;":"\ud835\udd23","filig;":"\ufb01","FilledSmallSquare;":"\u25fc","FilledVerySmallSquare;":"\u25aa","fjlig;":"fj","flat;":"\u266d","fllig;":"\ufb02","fltns;":"\u25b1","fnof;":"\u0192","Fopf;":"\ud835\udd3d","fopf;":"\ud835\udd57","ForAll;":"\u2200","forall;":"\u2200","fork;":"\u22d4","forkv;":"\u2ad9","Fouriertrf;":"\u2131","fpartint;":"\u2a0d","frac12":"\u00bd","frac12;":"\u00bd","frac13;":"\u2153","frac14":"\u00bc","frac14;":"\u00bc","frac15;":"\u2155","frac16;":"\u2159","frac18;":"\u215b","frac23;":"\u2154","frac25;":"\u2156","frac34":"\u00be","frac34;":"\u00be","frac35;":"\u2157","frac38;":"\u215c","frac45;":"\u2158","frac56;":"\u215a","frac58;":"\u215d","frac78;":"\u215e","frasl;":"\u2044","frown;":"\u2322","Fscr;":"\u2131","fscr;":"\ud835\udcbb","gacute;":"\u01f5","Gamma;":"\u0393","gamma;":"\u03b3","Gammad;":"\u03dc","gammad;":"\u03dd","gap;":"\u2a86","Gbreve;":"\u011e","gbreve;":"\u011f","Gcedil;":"\u0122","Gcirc;":"\u011c","gcirc;":"\u011d","Gcy;":"\u0413","gcy;":"\u0433","Gdot;":"\u0120","gdot;":"\u0121","gE;":"\u2267","ge;":"\u2265","gEl;":"\u2a8c","gel;":"\u22db","geq;":"\u2265","geqq;":"\u2267","geqslant;":"\u2a7e","ges;":"\u2a7e","gescc;":"\u2aa9","gesdot;":"\u2a80","gesdoto;":"\u2a82","gesdotol;":"\u2a84","gesl;":"\u22db\ufe00","gesles;":"\u2a94","Gfr;":"\ud835\udd0a","gfr;":"\ud835\udd24","Gg;":"\u22d9","gg;":"\u226b","ggg;":"\u22d9","gimel;":"\u2137","GJcy;":"\u0403","gjcy;":"\u0453","gl;":"\u2277","gla;":"\u2aa5","glE;":"\u2a92","glj;":"\u2aa4","gnap;":"\u2a8a","gnapprox;":"\u2a8a","gnE;":"\u2269","gne;":"\u2a88","gneq;":"\u2a88","gneqq;":"\u2269","gnsim;":"\u22e7","Gopf;":"\ud835\udd3e","gopf;":"\ud835\udd58","grave;":"`","GreaterEqual;":"\u2265","GreaterEqualLess;":"\u22db","GreaterFullEqual;":"\u2267","GreaterGreater;":"\u2aa2","GreaterLess;":"\u2277","GreaterSlantEqual;":"\u2a7e","GreaterTilde;":"\u2273","Gscr;":"\ud835\udca2","gscr;":"\u210a","gsim;":"\u2273","gsime;":"\u2a8e","gsiml;":"\u2a90","GT":">","gt":">","GT;":">","Gt;":"\u226b","gt;":">","gtcc;":"\u2aa7","gtcir;":"\u2a7a","gtdot;":"\u22d7","gtlPar;":"\u2995","gtquest;":"\u2a7c","gtrapprox;":"\u2a86","gtrarr;":"\u2978","gtrdot;":"\u22d7","gtreqless;":"\u22db","gtreqqless;":"\u2a8c","gtrless;":"\u2277","gtrsim;":"\u2273","gvertneqq;":"\u2269\ufe00","gvnE;":"\u2269\ufe00","Hacek;":"\u02c7","hairsp;":"\u200a","half;":"\u00bd","hamilt;":"\u210b","HARDcy;":"\u042a","hardcy;":"\u044a","hArr;":"\u21d4","harr;":"\u2194","harrcir;":"\u2948","harrw;":"\u21ad","Hat;":"^","hbar;":"\u210f","Hcirc;":"\u0124","hcirc;":"\u0125","hearts;":"\u2665","heartsuit;":"\u2665","hellip;":"\u2026","hercon;":"\u22b9","Hfr;":"\u210c","hfr;":"\ud835\udd25","HilbertSpace;":"\u210b","hksearow;":"\u2925","hkswarow;":"\u2926","hoarr;":"\u21ff","homtht;":"\u223b","hookleftarrow;":"\u21a9","hookrightarrow;":"\u21aa","Hopf;":"\u210d","hopf;":"\ud835\udd59","horbar;":"\u2015","HorizontalLine;":"\u2500","Hscr;":"\u210b","hscr;":"\ud835\udcbd","hslash;":"\u210f","Hstrok;":"\u0126","hstrok;":"\u0127","HumpDownHump;":"\u224e","HumpEqual;":"\u224f","hybull;":"\u2043","hyphen;":"\u2010","Iacute":"\u00cd","iacute":"\u00ed","Iacute;":"\u00cd","iacute;":"\u00ed","ic;":"\u2063","Icirc":"\u00ce","icirc":"\u00ee","Icirc;":"\u00ce","icirc;":"\u00ee","Icy;":"\u0418","icy;":"\u0438","Idot;":"\u0130","IEcy;":"\u0415","iecy;":"\u0435","iexcl":"\u00a1","iexcl;":"\u00a1","iff;":"\u21d4","Ifr;":"\u2111","ifr;":"\ud835\udd26","Igrave":"\u00cc","igrave":"\u00ec","Igrave;":"\u00cc","igrave;":"\u00ec","ii;":"\u2148","iiiint;":"\u2a0c","iiint;":"\u222d","iinfin;":"\u29dc","iiota;":"\u2129","IJlig;":"\u0132","ijlig;":"\u0133","Im;":"\u2111","Imacr;":"\u012a","imacr;":"\u012b","image;":"\u2111","ImaginaryI;":"\u2148","imagline;":"\u2110","imagpart;":"\u2111","imath;":"\u0131","imof;":"\u22b7","imped;":"\u01b5","Implies;":"\u21d2","in;":"\u2208","incare;":"\u2105","infin;":"\u221e","infintie;":"\u29dd","inodot;":"\u0131","Int;":"\u222c","int;":"\u222b","intcal;":"\u22ba","integers;":"\u2124","Integral;":"\u222b","intercal;":"\u22ba","Intersection;":"\u22c2","intlarhk;":"\u2a17","intprod;":"\u2a3c","InvisibleComma;":"\u2063","InvisibleTimes;":"\u2062","IOcy;":"\u0401","iocy;":"\u0451","Iogon;":"\u012e","iogon;":"\u012f","Iopf;":"\ud835\udd40","iopf;":"\ud835\udd5a","Iota;":"\u0399","iota;":"\u03b9","iprod;":"\u2a3c","iquest":"\u00bf","iquest;":"\u00bf","Iscr;":"\u2110","iscr;":"\ud835\udcbe","isin;":"\u2208","isindot;":"\u22f5","isinE;":"\u22f9","isins;":"\u22f4","isinsv;":"\u22f3","isinv;":"\u2208","it;":"\u2062","Itilde;":"\u0128","itilde;":"\u0129","Iukcy;":"\u0406","iukcy;":"\u0456","Iuml":"\u00cf","iuml":"\u00ef","Iuml;":"\u00cf","iuml;":"\u00ef","Jcirc;":"\u0134","jcirc;":"\u0135","Jcy;":"\u0419","jcy;":"\u0439","Jfr;":"\ud835\udd0d","jfr;":"\ud835\udd27","jmath;":"\u0237","Jopf;":"\ud835\udd41","jopf;":"\ud835\udd5b","Jscr;":"\ud835\udca5","jscr;":"\ud835\udcbf","Jsercy;":"\u0408","jsercy;":"\u0458","Jukcy;":"\u0404","jukcy;":"\u0454","Kappa;":"\u039a","kappa;":"\u03ba","kappav;":"\u03f0","Kcedil;":"\u0136","kcedil;":"\u0137","Kcy;":"\u041a","kcy;":"\u043a","Kfr;":"\ud835\udd0e","kfr;":"\ud835\udd28","kgreen;":"\u0138","KHcy;":"\u0425","khcy;":"\u0445","KJcy;":"\u040c","kjcy;":"\u045c","Kopf;":"\ud835\udd42","kopf;":"\ud835\udd5c","Kscr;":"\ud835\udca6","kscr;":"\ud835\udcc0","lAarr;":"\u21da","Lacute;":"\u0139","lacute;":"\u013a","laemptyv;":"\u29b4","lagran;":"\u2112","Lambda;":"\u039b","lambda;":"\u03bb","Lang;":"\u27ea","lang;":"\u27e8","langd;":"\u2991","langle;":"\u27e8","lap;":"\u2a85","Laplacetrf;":"\u2112","laquo":"\u00ab","laquo;":"\u00ab","Larr;":"\u219e","lArr;":"\u21d0","larr;":"\u2190","larrb;":"\u21e4","larrbfs;":"\u291f","larrfs;":"\u291d","larrhk;":"\u21a9","larrlp;":"\u21ab","larrpl;":"\u2939","larrsim;":"\u2973","larrtl;":"\u21a2","lat;":"\u2aab","lAtail;":"\u291b","latail;":"\u2919","late;":"\u2aad","lates;":"\u2aad\ufe00","lBarr;":"\u290e","lbarr;":"\u290c","lbbrk;":"\u2772","lbrace;":"{","lbrack;":"[","lbrke;":"\u298b","lbrksld;":"\u298f","lbrkslu;":"\u298d","Lcaron;":"\u013d","lcaron;":"\u013e","Lcedil;":"\u013b","lcedil;":"\u013c","lceil;":"\u2308","lcub;":"{","Lcy;":"\u041b","lcy;":"\u043b","ldca;":"\u2936","ldquo;":"\u201c","ldquor;":"\u201e","ldrdhar;":"\u2967","ldrushar;":"\u294b","ldsh;":"\u21b2","lE;":"\u2266","le;":"\u2264","LeftAngleBracket;":"\u27e8","LeftArrow;":"\u2190","Leftarrow;":"\u21d0","leftarrow;":"\u2190","LeftArrowBar;":"\u21e4","LeftArrowRightArrow;":"\u21c6","leftarrowtail;":"\u21a2","LeftCeiling;":"\u2308","LeftDoubleBracket;":"\u27e6","LeftDownTeeVector;":"\u2961","LeftDownVector;":"\u21c3","LeftDownVectorBar;":"\u2959","LeftFloor;":"\u230a","leftharpoondown;":"\u21bd","leftharpoonup;":"\u21bc","leftleftarrows;":"\u21c7","LeftRightArrow;":"\u2194","Leftrightarrow;":"\u21d4","leftrightarrow;":"\u2194","leftrightarrows;":"\u21c6","leftrightharpoons;":"\u21cb","leftrightsquigarrow;":"\u21ad","LeftRightVector;":"\u294e","LeftTee;":"\u22a3","LeftTeeArrow;":"\u21a4","LeftTeeVector;":"\u295a","leftthreetimes;":"\u22cb","LeftTriangle;":"\u22b2","LeftTriangleBar;":"\u29cf","LeftTriangleEqual;":"\u22b4","LeftUpDownVector;":"\u2951","LeftUpTeeVector;":"\u2960","LeftUpVector;":"\u21bf","LeftUpVectorBar;":"\u2958","LeftVector;":"\u21bc","LeftVectorBar;":"\u2952","lEg;":"\u2a8b","leg;":"\u22da","leq;":"\u2264","leqq;":"\u2266","leqslant;":"\u2a7d","les;":"\u2a7d","lescc;":"\u2aa8","lesdot;":"\u2a7f","lesdoto;":"\u2a81","lesdotor;":"\u2a83","lesg;":"\u22da\ufe00","lesges;":"\u2a93","lessapprox;":"\u2a85","lessdot;":"\u22d6","lesseqgtr;":"\u22da","lesseqqgtr;":"\u2a8b","LessEqualGreater;":"\u22da","LessFullEqual;":"\u2266","LessGreater;":"\u2276","lessgtr;":"\u2276","LessLess;":"\u2aa1","lesssim;":"\u2272","LessSlantEqual;":"\u2a7d","LessTilde;":"\u2272","lfisht;":"\u297c","lfloor;":"\u230a","Lfr;":"\ud835\udd0f","lfr;":"\ud835\udd29","lg;":"\u2276","lgE;":"\u2a91","lHar;":"\u2962","lhard;":"\u21bd","lharu;":"\u21bc","lharul;":"\u296a","lhblk;":"\u2584","LJcy;":"\u0409","ljcy;":"\u0459","Ll;":"\u22d8","ll;":"\u226a","llarr;":"\u21c7","llcorner;":"\u231e","Lleftarrow;":"\u21da","llhard;":"\u296b","lltri;":"\u25fa","Lmidot;":"\u013f","lmidot;":"\u0140","lmoust;":"\u23b0","lmoustache;":"\u23b0","lnap;":"\u2a89","lnapprox;":"\u2a89","lnE;":"\u2268","lne;":"\u2a87","lneq;":"\u2a87","lneqq;":"\u2268","lnsim;":"\u22e6","loang;":"\u27ec","loarr;":"\u21fd","lobrk;":"\u27e6","LongLeftArrow;":"\u27f5","Longleftarrow;":"\u27f8","longleftarrow;":"\u27f5","LongLeftRightArrow;":"\u27f7","Longleftrightarrow;":"\u27fa","longleftrightarrow;":"\u27f7","longmapsto;":"\u27fc","LongRightArrow;":"\u27f6","Longrightarrow;":"\u27f9","longrightarrow;":"\u27f6","looparrowleft;":"\u21ab","looparrowright;":"\u21ac","lopar;":"\u2985","Lopf;":"\ud835\udd43","lopf;":"\ud835\udd5d","loplus;":"\u2a2d","lotimes;":"\u2a34","lowast;":"\u2217","lowbar;":"_","LowerLeftArrow;":"\u2199","LowerRightArrow;":"\u2198","loz;":"\u25ca","lozenge;":"\u25ca","lozf;":"\u29eb","lpar;":"(","lparlt;":"\u2993","lrarr;":"\u21c6","lrcorner;":"\u231f","lrhar;":"\u21cb","lrhard;":"\u296d","lrm;":"\u200e","lrtri;":"\u22bf","lsaquo;":"\u2039","Lscr;":"\u2112","lscr;":"\ud835\udcc1","Lsh;":"\u21b0","lsh;":"\u21b0","lsim;":"\u2272","lsime;":"\u2a8d","lsimg;":"\u2a8f","lsqb;":"[","lsquo;":"\u2018","lsquor;":"\u201a","Lstrok;":"\u0141","lstrok;":"\u0142","LT":"<","lt":"<","LT;":"<","Lt;":"\u226a","lt;":"<","ltcc;":"\u2aa6","ltcir;":"\u2a79","ltdot;":"\u22d6","lthree;":"\u22cb","ltimes;":"\u22c9","ltlarr;":"\u2976","ltquest;":"\u2a7b","ltri;":"\u25c3","ltrie;":"\u22b4","ltrif;":"\u25c2","ltrPar;":"\u2996","lurdshar;":"\u294a","luruhar;":"\u2966","lvertneqq;":"\u2268\ufe00","lvnE;":"\u2268\ufe00","macr":"\u00af","macr;":"\u00af","male;":"\u2642","malt;":"\u2720","maltese;":"\u2720","Map;":"\u2905","map;":"\u21a6","mapsto;":"\u21a6","mapstodown;":"\u21a7","mapstoleft;":"\u21a4","mapstoup;":"\u21a5","marker;":"\u25ae","mcomma;":"\u2a29","Mcy;":"\u041c","mcy;":"\u043c","mdash;":"\u2014","mDDot;":"\u223a","measuredangle;":"\u2221","MediumSpace;":"\u205f","Mellintrf;":"\u2133","Mfr;":"\ud835\udd10","mfr;":"\ud835\udd2a","mho;":"\u2127","micro":"\u00b5","micro;":"\u00b5","mid;":"\u2223","midast;":"*","midcir;":"\u2af0","middot":"\u00b7","middot;":"\u00b7","minus;":"\u2212","minusb;":"\u229f","minusd;":"\u2238","minusdu;":"\u2a2a","MinusPlus;":"\u2213","mlcp;":"\u2adb","mldr;":"\u2026","mnplus;":"\u2213","models;":"\u22a7","Mopf;":"\ud835\udd44","mopf;":"\ud835\udd5e","mp;":"\u2213","Mscr;":"\u2133","mscr;":"\ud835\udcc2","mstpos;":"\u223e","Mu;":"\u039c","mu;":"\u03bc","multimap;":"\u22b8","mumap;":"\u22b8","nabla;":"\u2207","Nacute;":"\u0143","nacute;":"\u0144","nang;":"\u2220\u20d2","nap;":"\u2249","napE;":"\u2a70\u0338","napid;":"\u224b\u0338","napos;":"\u0149","napprox;":"\u2249","natur;":"\u266e","natural;":"\u266e","naturals;":"\u2115","nbsp":"\u00a0","nbsp;":"\u00a0","nbump;":"\u224e\u0338","nbumpe;":"\u224f\u0338","ncap;":"\u2a43","Ncaron;":"\u0147","ncaron;":"\u0148","Ncedil;":"\u0145","ncedil;":"\u0146","ncong;":"\u2247","ncongdot;":"\u2a6d\u0338","ncup;":"\u2a42","Ncy;":"\u041d","ncy;":"\u043d","ndash;":"\u2013","ne;":"\u2260","nearhk;":"\u2924","neArr;":"\u21d7","nearr;":"\u2197","nearrow;":"\u2197","nedot;":"\u2250\u0338","NegativeMediumSpace;":"\u200b","NegativeThickSpace;":"\u200b","NegativeThinSpace;":"\u200b","NegativeVeryThinSpace;":"\u200b","nequiv;":"\u2262","nesear;":"\u2928","nesim;":"\u2242\u0338","NestedGreaterGreater;":"\u226b","NestedLessLess;":"\u226a","NewLine;":"\n","nexist;":"\u2204","nexists;":"\u2204","Nfr;":"\ud835\udd11","nfr;":"\ud835\udd2b","ngE;":"\u2267\u0338","nge;":"\u2271","ngeq;":"\u2271","ngeqq;":"\u2267\u0338","ngeqslant;":"\u2a7e\u0338","nges;":"\u2a7e\u0338","nGg;":"\u22d9\u0338","ngsim;":"\u2275","nGt;":"\u226b\u20d2","ngt;":"\u226f","ngtr;":"\u226f","nGtv;":"\u226b\u0338","nhArr;":"\u21ce","nharr;":"\u21ae","nhpar;":"\u2af2","ni;":"\u220b","nis;":"\u22fc","nisd;":"\u22fa","niv;":"\u220b","NJcy;":"\u040a","njcy;":"\u045a","nlArr;":"\u21cd","nlarr;":"\u219a","nldr;":"\u2025","nlE;":"\u2266\u0338","nle;":"\u2270","nLeftarrow;":"\u21cd","nleftarrow;":"\u219a","nLeftrightarrow;":"\u21ce","nleftrightarrow;":"\u21ae","nleq;":"\u2270","nleqq;":"\u2266\u0338","nleqslant;":"\u2a7d\u0338","nles;":"\u2a7d\u0338","nless;":"\u226e","nLl;":"\u22d8\u0338","nlsim;":"\u2274","nLt;":"\u226a\u20d2","nlt;":"\u226e","nltri;":"\u22ea","nltrie;":"\u22ec","nLtv;":"\u226a\u0338","nmid;":"\u2224","NoBreak;":"\u2060","NonBreakingSpace;":"\u00a0","Nopf;":"\u2115","nopf;":"\ud835\udd5f","not":"\u00ac","Not;":"\u2aec","not;":"\u00ac","NotCongruent;":"\u2262","NotCupCap;":"\u226d","NotDoubleVerticalBar;":"\u2226","NotElement;":"\u2209","NotEqual;":"\u2260","NotEqualTilde;":"\u2242\u0338","NotExists;":"\u2204","NotGreater;":"\u226f","NotGreaterEqual;":"\u2271","NotGreaterFullEqual;":"\u2267\u0338","NotGreaterGreater;":"\u226b\u0338","NotGreaterLess;":"\u2279","NotGreaterSlantEqual;":"\u2a7e\u0338","NotGreaterTilde;":"\u2275","NotHumpDownHump;":"\u224e\u0338","NotHumpEqual;":"\u224f\u0338","notin;":"\u2209","notindot;":"\u22f5\u0338","notinE;":"\u22f9\u0338","notinva;":"\u2209","notinvb;":"\u22f7","notinvc;":"\u22f6","NotLeftTriangle;":"\u22ea","NotLeftTriangleBar;":"\u29cf\u0338","NotLeftTriangleEqual;":"\u22ec","NotLess;":"\u226e","NotLessEqual;":"\u2270","NotLessGreater;":"\u2278","NotLessLess;":"\u226a\u0338","NotLessSlantEqual;":"\u2a7d\u0338","NotLessTilde;":"\u2274","NotNestedGreaterGreater;":"\u2aa2\u0338","NotNestedLessLess;":"\u2aa1\u0338","notni;":"\u220c","notniva;":"\u220c","notnivb;":"\u22fe","notnivc;":"\u22fd","NotPrecedes;":"\u2280","NotPrecedesEqual;":"\u2aaf\u0338","NotPrecedesSlantEqual;":"\u22e0","NotReverseElement;":"\u220c","NotRightTriangle;":"\u22eb","NotRightTriangleBar;":"\u29d0\u0338","NotRightTriangleEqual;":"\u22ed","NotSquareSubset;":"\u228f\u0338","NotSquareSubsetEqual;":"\u22e2","NotSquareSuperset;":"\u2290\u0338","NotSquareSupersetEqual;":"\u22e3","NotSubset;":"\u2282\u20d2","NotSubsetEqual;":"\u2288","NotSucceeds;":"\u2281","NotSucceedsEqual;":"\u2ab0\u0338","NotSucceedsSlantEqual;":"\u22e1","NotSucceedsTilde;":"\u227f\u0338","NotSuperset;":"\u2283\u20d2","NotSupersetEqual;":"\u2289","NotTilde;":"\u2241","NotTildeEqual;":"\u2244","NotTildeFullEqual;":"\u2247","NotTildeTilde;":"\u2249","NotVerticalBar;":"\u2224","npar;":"\u2226","nparallel;":"\u2226","nparsl;":"\u2afd\u20e5","npart;":"\u2202\u0338","npolint;":"\u2a14","npr;":"\u2280","nprcue;":"\u22e0","npre;":"\u2aaf\u0338","nprec;":"\u2280","npreceq;":"\u2aaf\u0338","nrArr;":"\u21cf","nrarr;":"\u219b","nrarrc;":"\u2933\u0338","nrarrw;":"\u219d\u0338","nRightarrow;":"\u21cf","nrightarrow;":"\u219b","nrtri;":"\u22eb","nrtrie;":"\u22ed","nsc;":"\u2281","nsccue;":"\u22e1","nsce;":"\u2ab0\u0338","Nscr;":"\ud835\udca9","nscr;":"\ud835\udcc3","nshortmid;":"\u2224","nshortparallel;":"\u2226","nsim;":"\u2241","nsime;":"\u2244","nsimeq;":"\u2244","nsmid;":"\u2224","nspar;":"\u2226","nsqsube;":"\u22e2","nsqsupe;":"\u22e3","nsub;":"\u2284","nsubE;":"\u2ac5\u0338","nsube;":"\u2288","nsubset;":"\u2282\u20d2","nsubseteq;":"\u2288","nsubseteqq;":"\u2ac5\u0338","nsucc;":"\u2281","nsucceq;":"\u2ab0\u0338","nsup;":"\u2285","nsupE;":"\u2ac6\u0338","nsupe;":"\u2289","nsupset;":"\u2283\u20d2","nsupseteq;":"\u2289","nsupseteqq;":"\u2ac6\u0338","ntgl;":"\u2279","Ntilde":"\u00d1","ntilde":"\u00f1","Ntilde;":"\u00d1","ntilde;":"\u00f1","ntlg;":"\u2278","ntriangleleft;":"\u22ea","ntrianglelefteq;":"\u22ec","ntriangleright;":"\u22eb","ntrianglerighteq;":"\u22ed","Nu;":"\u039d","nu;":"\u03bd","num;":"#","numero;":"\u2116","numsp;":"\u2007","nvap;":"\u224d\u20d2","nVDash;":"\u22af","nVdash;":"\u22ae","nvDash;":"\u22ad","nvdash;":"\u22ac","nvge;":"\u2265\u20d2","nvgt;":">\u20d2","nvHarr;":"\u2904","nvinfin;":"\u29de","nvlArr;":"\u2902","nvle;":"\u2264\u20d2","nvlt;":"<\u20d2","nvltrie;":"\u22b4\u20d2","nvrArr;":"\u2903","nvrtrie;":"\u22b5\u20d2","nvsim;":"\u223c\u20d2","nwarhk;":"\u2923","nwArr;":"\u21d6","nwarr;":"\u2196","nwarrow;":"\u2196","nwnear;":"\u2927","Oacute":"\u00d3","oacute":"\u00f3","Oacute;":"\u00d3","oacute;":"\u00f3","oast;":"\u229b","ocir;":"\u229a","Ocirc":"\u00d4","ocirc":"\u00f4","Ocirc;":"\u00d4","ocirc;":"\u00f4","Ocy;":"\u041e","ocy;":"\u043e","odash;":"\u229d","Odblac;":"\u0150","odblac;":"\u0151","odiv;":"\u2a38","odot;":"\u2299","odsold;":"\u29bc","OElig;":"\u0152","oelig;":"\u0153","ofcir;":"\u29bf","Ofr;":"\ud835\udd12","ofr;":"\ud835\udd2c","ogon;":"\u02db","Ograve":"\u00d2","ograve":"\u00f2","Ograve;":"\u00d2","ograve;":"\u00f2","ogt;":"\u29c1","ohbar;":"\u29b5","ohm;":"\u03a9","oint;":"\u222e","olarr;":"\u21ba","olcir;":"\u29be","olcross;":"\u29bb","oline;":"\u203e","olt;":"\u29c0","Omacr;":"\u014c","omacr;":"\u014d","Omega;":"\u03a9","omega;":"\u03c9","Omicron;":"\u039f","omicron;":"\u03bf","omid;":"\u29b6","ominus;":"\u2296","Oopf;":"\ud835\udd46","oopf;":"\ud835\udd60","opar;":"\u29b7","OpenCurlyDoubleQuote;":"\u201c","OpenCurlyQuote;":"\u2018","operp;":"\u29b9","oplus;":"\u2295","Or;":"\u2a54","or;":"\u2228","orarr;":"\u21bb","ord;":"\u2a5d","order;":"\u2134","orderof;":"\u2134","ordf":"\u00aa","ordf;":"\u00aa","ordm":"\u00ba","ordm;":"\u00ba","origof;":"\u22b6","oror;":"\u2a56","orslope;":"\u2a57","orv;":"\u2a5b","oS;":"\u24c8","Oscr;":"\ud835\udcaa","oscr;":"\u2134","Oslash":"\u00d8","oslash":"\u00f8","Oslash;":"\u00d8","oslash;":"\u00f8","osol;":"\u2298","Otilde":"\u00d5","otilde":"\u00f5","Otilde;":"\u00d5","otilde;":"\u00f5","Otimes;":"\u2a37","otimes;":"\u2297","otimesas;":"\u2a36","Ouml":"\u00d6","ouml":"\u00f6","Ouml;":"\u00d6","ouml;":"\u00f6","ovbar;":"\u233d","OverBar;":"\u203e","OverBrace;":"\u23de","OverBracket;":"\u23b4","OverParenthesis;":"\u23dc","par;":"\u2225","para":"\u00b6","para;":"\u00b6","parallel;":"\u2225","parsim;":"\u2af3","parsl;":"\u2afd","part;":"\u2202","PartialD;":"\u2202","Pcy;":"\u041f","pcy;":"\u043f","percnt;":"%","period;":".","permil;":"\u2030","perp;":"\u22a5","pertenk;":"\u2031","Pfr;":"\ud835\udd13","pfr;":"\ud835\udd2d","Phi;":"\u03a6","phi;":"\u03c6","phiv;":"\u03d5","phmmat;":"\u2133","phone;":"\u260e","Pi;":"\u03a0","pi;":"\u03c0","pitchfork;":"\u22d4","piv;":"\u03d6","planck;":"\u210f","planckh;":"\u210e","plankv;":"\u210f","plus;":"+","plusacir;":"\u2a23","plusb;":"\u229e","pluscir;":"\u2a22","plusdo;":"\u2214","plusdu;":"\u2a25","pluse;":"\u2a72","PlusMinus;":"\u00b1","plusmn":"\u00b1","plusmn;":"\u00b1","plussim;":"\u2a26","plustwo;":"\u2a27","pm;":"\u00b1","Poincareplane;":"\u210c","pointint;":"\u2a15","Popf;":"\u2119","popf;":"\ud835\udd61","pound":"\u00a3","pound;":"\u00a3","Pr;":"\u2abb","pr;":"\u227a","prap;":"\u2ab7","prcue;":"\u227c","prE;":"\u2ab3","pre;":"\u2aaf","prec;":"\u227a","precapprox;":"\u2ab7","preccurlyeq;":"\u227c","Precedes;":"\u227a","PrecedesEqual;":"\u2aaf","PrecedesSlantEqual;":"\u227c","PrecedesTilde;":"\u227e","preceq;":"\u2aaf","precnapprox;":"\u2ab9","precneqq;":"\u2ab5","precnsim;":"\u22e8","precsim;":"\u227e","Prime;":"\u2033","prime;":"\u2032","primes;":"\u2119","prnap;":"\u2ab9","prnE;":"\u2ab5","prnsim;":"\u22e8","prod;":"\u220f","Product;":"\u220f","profalar;":"\u232e","profline;":"\u2312","profsurf;":"\u2313","prop;":"\u221d","Proportion;":"\u2237","Proportional;":"\u221d","propto;":"\u221d","prsim;":"\u227e","prurel;":"\u22b0","Pscr;":"\ud835\udcab","pscr;":"\ud835\udcc5","Psi;":"\u03a8","psi;":"\u03c8","puncsp;":"\u2008","Qfr;":"\ud835\udd14","qfr;":"\ud835\udd2e","qint;":"\u2a0c","Qopf;":"\u211a","qopf;":"\ud835\udd62","qprime;":"\u2057","Qscr;":"\ud835\udcac","qscr;":"\ud835\udcc6","quaternions;":"\u210d","quatint;":"\u2a16","quest;":"?","questeq;":"\u225f","QUOT":"\"","quot":"\"","QUOT;":"\"","quot;":"\"","rAarr;":"\u21db","race;":"\u223d\u0331","Racute;":"\u0154","racute;":"\u0155","radic;":"\u221a","raemptyv;":"\u29b3","Rang;":"\u27eb","rang;":"\u27e9","rangd;":"\u2992","range;":"\u29a5","rangle;":"\u27e9","raquo":"\u00bb","raquo;":"\u00bb","Rarr;":"\u21a0","rArr;":"\u21d2","rarr;":"\u2192","rarrap;":"\u2975","rarrb;":"\u21e5","rarrbfs;":"\u2920","rarrc;":"\u2933","rarrfs;":"\u291e","rarrhk;":"\u21aa","rarrlp;":"\u21ac","rarrpl;":"\u2945","rarrsim;":"\u2974","Rarrtl;":"\u2916","rarrtl;":"\u21a3","rarrw;":"\u219d","rAtail;":"\u291c","ratail;":"\u291a","ratio;":"\u2236","rationals;":"\u211a","RBarr;":"\u2910","rBarr;":"\u290f","rbarr;":"\u290d","rbbrk;":"\u2773","rbrace;":"}","rbrack;":"]","rbrke;":"\u298c","rbrksld;":"\u298e","rbrkslu;":"\u2990","Rcaron;":"\u0158","rcaron;":"\u0159","Rcedil;":"\u0156","rcedil;":"\u0157","rceil;":"\u2309","rcub;":"}","Rcy;":"\u0420","rcy;":"\u0440","rdca;":"\u2937","rdldhar;":"\u2969","rdquo;":"\u201d","rdquor;":"\u201d","rdsh;":"\u21b3","Re;":"\u211c","real;":"\u211c","realine;":"\u211b","realpart;":"\u211c","reals;":"\u211d","rect;":"\u25ad","REG":"\u00ae","reg":"\u00ae","REG;":"\u00ae","reg;":"\u00ae","ReverseElement;":"\u220b","ReverseEquilibrium;":"\u21cb","ReverseUpEquilibrium;":"\u296f","rfisht;":"\u297d","rfloor;":"\u230b","Rfr;":"\u211c","rfr;":"\ud835\udd2f","rHar;":"\u2964","rhard;":"\u21c1","rharu;":"\u21c0","rharul;":"\u296c","Rho;":"\u03a1","rho;":"\u03c1","rhov;":"\u03f1","RightAngleBracket;":"\u27e9","RightArrow;":"\u2192","Rightarrow;":"\u21d2","rightarrow;":"\u2192","RightArrowBar;":"\u21e5","RightArrowLeftArrow;":"\u21c4","rightarrowtail;":"\u21a3","RightCeiling;":"\u2309","RightDoubleBracket;":"\u27e7","RightDownTeeVector;":"\u295d","RightDownVector;":"\u21c2","RightDownVectorBar;":"\u2955","RightFloor;":"\u230b","rightharpoondown;":"\u21c1","rightharpoonup;":"\u21c0","rightleftarrows;":"\u21c4","rightleftharpoons;":"\u21cc","rightrightarrows;":"\u21c9","rightsquigarrow;":"\u219d","RightTee;":"\u22a2","RightTeeArrow;":"\u21a6","RightTeeVector;":"\u295b","rightthreetimes;":"\u22cc","RightTriangle;":"\u22b3","RightTriangleBar;":"\u29d0","RightTriangleEqual;":"\u22b5","RightUpDownVector;":"\u294f","RightUpTeeVector;":"\u295c","RightUpVector;":"\u21be","RightUpVectorBar;":"\u2954","RightVector;":"\u21c0","RightVectorBar;":"\u2953","ring;":"\u02da","risingdotseq;":"\u2253","rlarr;":"\u21c4","rlhar;":"\u21cc","rlm;":"\u200f","rmoust;":"\u23b1","rmoustache;":"\u23b1","rnmid;":"\u2aee","roang;":"\u27ed","roarr;":"\u21fe","robrk;":"\u27e7","ropar;":"\u2986","Ropf;":"\u211d","ropf;":"\ud835\udd63","roplus;":"\u2a2e","rotimes;":"\u2a35","RoundImplies;":"\u2970","rpar;":")","rpargt;":"\u2994","rppolint;":"\u2a12","rrarr;":"\u21c9","Rrightarrow;":"\u21db","rsaquo;":"\u203a","Rscr;":"\u211b","rscr;":"\ud835\udcc7","Rsh;":"\u21b1","rsh;":"\u21b1","rsqb;":"]","rsquo;":"\u2019","rsquor;":"\u2019","rthree;":"\u22cc","rtimes;":"\u22ca","rtri;":"\u25b9","rtrie;":"\u22b5","rtrif;":"\u25b8","rtriltri;":"\u29ce","RuleDelayed;":"\u29f4","ruluhar;":"\u2968","rx;":"\u211e","Sacute;":"\u015a","sacute;":"\u015b","sbquo;":"\u201a","Sc;":"\u2abc","sc;":"\u227b","scap;":"\u2ab8","Scaron;":"\u0160","scaron;":"\u0161","sccue;":"\u227d","scE;":"\u2ab4","sce;":"\u2ab0","Scedil;":"\u015e","scedil;":"\u015f","Scirc;":"\u015c","scirc;":"\u015d","scnap;":"\u2aba","scnE;":"\u2ab6","scnsim;":"\u22e9","scpolint;":"\u2a13","scsim;":"\u227f","Scy;":"\u0421","scy;":"\u0441","sdot;":"\u22c5","sdotb;":"\u22a1","sdote;":"\u2a66","searhk;":"\u2925","seArr;":"\u21d8","searr;":"\u2198","searrow;":"\u2198","sect":"\u00a7","sect;":"\u00a7","semi;":";","seswar;":"\u2929","setminus;":"\u2216","setmn;":"\u2216","sext;":"\u2736","Sfr;":"\ud835\udd16","sfr;":"\ud835\udd30","sfrown;":"\u2322","sharp;":"\u266f","SHCHcy;":"\u0429","shchcy;":"\u0449","SHcy;":"\u0428","shcy;":"\u0448","ShortDownArrow;":"\u2193","ShortLeftArrow;":"\u2190","shortmid;":"\u2223","shortparallel;":"\u2225","ShortRightArrow;":"\u2192","ShortUpArrow;":"\u2191","shy":"\u00ad","shy;":"\u00ad","Sigma;":"\u03a3","sigma;":"\u03c3","sigmaf;":"\u03c2","sigmav;":"\u03c2","sim;":"\u223c","simdot;":"\u2a6a","sime;":"\u2243","simeq;":"\u2243","simg;":"\u2a9e","simgE;":"\u2aa0","siml;":"\u2a9d","simlE;":"\u2a9f","simne;":"\u2246","simplus;":"\u2a24","simrarr;":"\u2972","slarr;":"\u2190","SmallCircle;":"\u2218","smallsetminus;":"\u2216","smashp;":"\u2a33","smeparsl;":"\u29e4","smid;":"\u2223","smile;":"\u2323","smt;":"\u2aaa","smte;":"\u2aac","smtes;":"\u2aac\ufe00","SOFTcy;":"\u042c","softcy;":"\u044c","sol;":"/","solb;":"\u29c4","solbar;":"\u233f","Sopf;":"\ud835\udd4a","sopf;":"\ud835\udd64","spades;":"\u2660","spadesuit;":"\u2660","spar;":"\u2225","sqcap;":"\u2293","sqcaps;":"\u2293\ufe00","sqcup;":"\u2294","sqcups;":"\u2294\ufe00","Sqrt;":"\u221a","sqsub;":"\u228f","sqsube;":"\u2291","sqsubset;":"\u228f","sqsubseteq;":"\u2291","sqsup;":"\u2290","sqsupe;":"\u2292","sqsupset;":"\u2290","sqsupseteq;":"\u2292","squ;":"\u25a1","Square;":"\u25a1","square;":"\u25a1","SquareIntersection;":"\u2293","SquareSubset;":"\u228f","SquareSubsetEqual;":"\u2291","SquareSuperset;":"\u2290","SquareSupersetEqual;":"\u2292","SquareUnion;":"\u2294","squarf;":"\u25aa","squf;":"\u25aa","srarr;":"\u2192","Sscr;":"\ud835\udcae","sscr;":"\ud835\udcc8","ssetmn;":"\u2216","ssmile;":"\u2323","sstarf;":"\u22c6","Star;":"\u22c6","star;":"\u2606","starf;":"\u2605","straightepsilon;":"\u03f5","straightphi;":"\u03d5","strns;":"\u00af","Sub;":"\u22d0","sub;":"\u2282","subdot;":"\u2abd","subE;":"\u2ac5","sube;":"\u2286","subedot;":"\u2ac3","submult;":"\u2ac1","subnE;":"\u2acb","subne;":"\u228a","subplus;":"\u2abf","subrarr;":"\u2979","Subset;":"\u22d0","subset;":"\u2282","subseteq;":"\u2286","subseteqq;":"\u2ac5","SubsetEqual;":"\u2286","subsetneq;":"\u228a","subsetneqq;":"\u2acb","subsim;":"\u2ac7","subsub;":"\u2ad5","subsup;":"\u2ad3","succ;":"\u227b","succapprox;":"\u2ab8","succcurlyeq;":"\u227d","Succeeds;":"\u227b","SucceedsEqual;":"\u2ab0","SucceedsSlantEqual;":"\u227d","SucceedsTilde;":"\u227f","succeq;":"\u2ab0","succnapprox;":"\u2aba","succneqq;":"\u2ab6","succnsim;":"\u22e9","succsim;":"\u227f","SuchThat;":"\u220b","Sum;":"\u2211","sum;":"\u2211","sung;":"\u266a","sup1":"\u00b9","sup1;":"\u00b9","sup2":"\u00b2","sup2;":"\u00b2","sup3":"\u00b3","sup3;":"\u00b3","Sup;":"\u22d1","sup;":"\u2283","supdot;":"\u2abe","supdsub;":"\u2ad8","supE;":"\u2ac6","supe;":"\u2287","supedot;":"\u2ac4","Superset;":"\u2283","SupersetEqual;":"\u2287","suphsol;":"\u27c9","suphsub;":"\u2ad7","suplarr;":"\u297b","supmult;":"\u2ac2","supnE;":"\u2acc","supne;":"\u228b","supplus;":"\u2ac0","Supset;":"\u22d1","supset;":"\u2283","supseteq;":"\u2287","supseteqq;":"\u2ac6","supsetneq;":"\u228b","supsetneqq;":"\u2acc","supsim;":"\u2ac8","supsub;":"\u2ad4","supsup;":"\u2ad6","swarhk;":"\u2926","swArr;":"\u21d9","swarr;":"\u2199","swarrow;":"\u2199","swnwar;":"\u292a","szlig":"\u00df","szlig;":"\u00df","Tab;":"\t","target;":"\u2316","Tau;":"\u03a4","tau;":"\u03c4","tbrk;":"\u23b4","Tcaron;":"\u0164","tcaron;":"\u0165","Tcedil;":"\u0162","tcedil;":"\u0163","Tcy;":"\u0422","tcy;":"\u0442","tdot;":"\u20db","telrec;":"\u2315","Tfr;":"\ud835\udd17","tfr;":"\ud835\udd31","there4;":"\u2234","Therefore;":"\u2234","therefore;":"\u2234","Theta;":"\u0398","theta;":"\u03b8","thetasym;":"\u03d1","thetav;":"\u03d1","thickapprox;":"\u2248","thicksim;":"\u223c","ThickSpace;":"\u205f\u200a","thinsp;":"\u2009","ThinSpace;":"\u2009","thkap;":"\u2248","thksim;":"\u223c","THORN":"\u00de","thorn":"\u00fe","THORN;":"\u00de","thorn;":"\u00fe","Tilde;":"\u223c","tilde;":"\u02dc","TildeEqual;":"\u2243","TildeFullEqual;":"\u2245","TildeTilde;":"\u2248","times":"\u00d7","times;":"\u00d7","timesb;":"\u22a0","timesbar;":"\u2a31","timesd;":"\u2a30","tint;":"\u222d","toea;":"\u2928","top;":"\u22a4","topbot;":"\u2336","topcir;":"\u2af1","Topf;":"\ud835\udd4b","topf;":"\ud835\udd65","topfork;":"\u2ada","tosa;":"\u2929","tprime;":"\u2034","TRADE;":"\u2122","trade;":"\u2122","triangle;":"\u25b5","triangledown;":"\u25bf","triangleleft;":"\u25c3","trianglelefteq;":"\u22b4","triangleq;":"\u225c","triangleright;":"\u25b9","trianglerighteq;":"\u22b5","tridot;":"\u25ec","trie;":"\u225c","triminus;":"\u2a3a","TripleDot;":"\u20db","triplus;":"\u2a39","trisb;":"\u29cd","tritime;":"\u2a3b","trpezium;":"\u23e2","Tscr;":"\ud835\udcaf","tscr;":"\ud835\udcc9","TScy;":"\u0426","tscy;":"\u0446","TSHcy;":"\u040b","tshcy;":"\u045b","Tstrok;":"\u0166","tstrok;":"\u0167","twixt;":"\u226c","twoheadleftarrow;":"\u219e","twoheadrightarrow;":"\u21a0","Uacute":"\u00da","uacute":"\u00fa","Uacute;":"\u00da","uacute;":"\u00fa","Uarr;":"\u219f","uArr;":"\u21d1","uarr;":"\u2191","Uarrocir;":"\u2949","Ubrcy;":"\u040e","ubrcy;":"\u045e","Ubreve;":"\u016c","ubreve;":"\u016d","Ucirc":"\u00db","ucirc":"\u00fb","Ucirc;":"\u00db","ucirc;":"\u00fb","Ucy;":"\u0423","ucy;":"\u0443","udarr;":"\u21c5","Udblac;":"\u0170","udblac;":"\u0171","udhar;":"\u296e","ufisht;":"\u297e","Ufr;":"\ud835\udd18","ufr;":"\ud835\udd32","Ugrave":"\u00d9","ugrave":"\u00f9","Ugrave;":"\u00d9","ugrave;":"\u00f9","uHar;":"\u2963","uharl;":"\u21bf","uharr;":"\u21be","uhblk;":"\u2580","ulcorn;":"\u231c","ulcorner;":"\u231c","ulcrop;":"\u230f","ultri;":"\u25f8","Umacr;":"\u016a","umacr;":"\u016b","uml":"\u00a8","uml;":"\u00a8","UnderBar;":"_","UnderBrace;":"\u23df","UnderBracket;":"\u23b5","UnderParenthesis;":"\u23dd","Union;":"\u22c3","UnionPlus;":"\u228e","Uogon;":"\u0172","uogon;":"\u0173","Uopf;":"\ud835\udd4c","uopf;":"\ud835\udd66","UpArrow;":"\u2191","Uparrow;":"\u21d1","uparrow;":"\u2191","UpArrowBar;":"\u2912","UpArrowDownArrow;":"\u21c5","UpDownArrow;":"\u2195","Updownarrow;":"\u21d5","updownarrow;":"\u2195","UpEquilibrium;":"\u296e","upharpoonleft;":"\u21bf","upharpoonright;":"\u21be","uplus;":"\u228e","UpperLeftArrow;":"\u2196","UpperRightArrow;":"\u2197","Upsi;":"\u03d2","upsi;":"\u03c5","upsih;":"\u03d2","Upsilon;":"\u03a5","upsilon;":"\u03c5","UpTee;":"\u22a5","UpTeeArrow;":"\u21a5","upuparrows;":"\u21c8","urcorn;":"\u231d","urcorner;":"\u231d","urcrop;":"\u230e","Uring;":"\u016e","uring;":"\u016f","urtri;":"\u25f9","Uscr;":"\ud835\udcb0","uscr;":"\ud835\udcca","utdot;":"\u22f0","Utilde;":"\u0168","utilde;":"\u0169","utri;":"\u25b5","utrif;":"\u25b4","uuarr;":"\u21c8","Uuml":"\u00dc","uuml":"\u00fc","Uuml;":"\u00dc","uuml;":"\u00fc","uwangle;":"\u29a7","vangrt;":"\u299c","varepsilon;":"\u03f5","varkappa;":"\u03f0","varnothing;":"\u2205","varphi;":"\u03d5","varpi;":"\u03d6","varpropto;":"\u221d","vArr;":"\u21d5","varr;":"\u2195","varrho;":"\u03f1","varsigma;":"\u03c2","varsubsetneq;":"\u228a\ufe00","varsubsetneqq;":"\u2acb\ufe00","varsupsetneq;":"\u228b\ufe00","varsupsetneqq;":"\u2acc\ufe00","vartheta;":"\u03d1","vartriangleleft;":"\u22b2","vartriangleright;":"\u22b3","Vbar;":"\u2aeb","vBar;":"\u2ae8","vBarv;":"\u2ae9","Vcy;":"\u0412","vcy;":"\u0432","VDash;":"\u22ab","Vdash;":"\u22a9","vDash;":"\u22a8","vdash;":"\u22a2","Vdashl;":"\u2ae6","Vee;":"\u22c1","vee;":"\u2228","veebar;":"\u22bb","veeeq;":"\u225a","vellip;":"\u22ee","Verbar;":"\u2016","verbar;":"|","Vert;":"\u2016","vert;":"|","VerticalBar;":"\u2223","VerticalLine;":"|","VerticalSeparator;":"\u2758","VerticalTilde;":"\u2240","VeryThinSpace;":"\u200a","Vfr;":"\ud835\udd19","vfr;":"\ud835\udd33","vltri;":"\u22b2","vnsub;":"\u2282\u20d2","vnsup;":"\u2283\u20d2","Vopf;":"\ud835\udd4d","vopf;":"\ud835\udd67","vprop;":"\u221d","vrtri;":"\u22b3","Vscr;":"\ud835\udcb1","vscr;":"\ud835\udccb","vsubnE;":"\u2acb\ufe00","vsubne;":"\u228a\ufe00","vsupnE;":"\u2acc\ufe00","vsupne;":"\u228b\ufe00","Vvdash;":"\u22aa","vzigzag;":"\u299a","Wcirc;":"\u0174","wcirc;":"\u0175","wedbar;":"\u2a5f","Wedge;":"\u22c0","wedge;":"\u2227","wedgeq;":"\u2259","weierp;":"\u2118","Wfr;":"\ud835\udd1a","wfr;":"\ud835\udd34","Wopf;":"\ud835\udd4e","wopf;":"\ud835\udd68","wp;":"\u2118","wr;":"\u2240","wreath;":"\u2240","Wscr;":"\ud835\udcb2","wscr;":"\ud835\udccc","xcap;":"\u22c2","xcirc;":"\u25ef","xcup;":"\u22c3","xdtri;":"\u25bd","Xfr;":"\ud835\udd1b","xfr;":"\ud835\udd35","xhArr;":"\u27fa","xharr;":"\u27f7","Xi;":"\u039e","xi;":"\u03be","xlArr;":"\u27f8","xlarr;":"\u27f5","xmap;":"\u27fc","xnis;":"\u22fb","xodot;":"\u2a00","Xopf;":"\ud835\udd4f","xopf;":"\ud835\udd69","xoplus;":"\u2a01","xotime;":"\u2a02","xrArr;":"\u27f9","xrarr;":"\u27f6","Xscr;":"\ud835\udcb3","xscr;":"\ud835\udccd","xsqcup;":"\u2a06","xuplus;":"\u2a04","xutri;":"\u25b3","xvee;":"\u22c1","xwedge;":"\u22c0","Yacute":"\u00dd","yacute":"\u00fd","Yacute;":"\u00dd","yacute;":"\u00fd","YAcy;":"\u042f","yacy;":"\u044f","Ycirc;":"\u0176","ycirc;":"\u0177","Ycy;":"\u042b","ycy;":"\u044b","yen":"\u00a5","yen;":"\u00a5","Yfr;":"\ud835\udd1c","yfr;":"\ud835\udd36","YIcy;":"\u0407","yicy;":"\u0457","Yopf;":"\ud835\udd50","yopf;":"\ud835\udd6a","Yscr;":"\ud835\udcb4","yscr;":"\ud835\udcce","YUcy;":"\u042e","yucy;":"\u044e","yuml":"\u00ff","Yuml;":"\u0178","yuml;":"\u00ff","Zacute;":"\u0179","zacute;":"\u017a","Zcaron;":"\u017d","zcaron;":"\u017e","Zcy;":"\u0417","zcy;":"\u0437","Zdot;":"\u017b","zdot;":"\u017c","zeetrf;":"\u2128","ZeroWidthSpace;":"\u200b","Zeta;":"\u0396","zeta;":"\u03b6","Zfr;":"\u2128","zfr;":"\ud835\udd37","ZHcy;":"\u0416","zhcy;":"\u0436","zigrarr;":"\u21dd","Zopf;":"\u2124","zopf;":"\ud835\udd6b","Zscr;":"\ud835\udcb5","zscr;":"\ud835\udccf","zwj;":"\u200d","zwnj;":"\u200c"};
  var JD_BAD_CP = {"1":1,"2":1,"3":1,"4":1,"5":1,"6":1,"7":1,"8":1,"11":1,"14":1,"15":1,"16":1,"17":1,"18":1,"19":1,"20":1,"21":1,"22":1,"23":1,"24":1,"25":1,"26":1,"27":1,"28":1,"29":1,"30":1,"31":1,"589823":1,"1114111":1,"655358":1,"589822":1,"655359":1,"1114110":1,"127":1,"128":1,"129":1,"130":1,"131":1,"132":1,"133":1,"134":1,"135":1,"136":1,"137":1,"138":1,"139":1,"140":1,"141":1,"142":1,"143":1,"144":1,"145":1,"146":1,"147":1,"148":1,"149":1,"150":1,"151":1,"152":1,"153":1,"154":1,"155":1,"156":1,"157":1,"158":1,"159":1,"196607":1,"720895":1,"786430":1,"720894":1,"262143":1,"786431":1,"851966":1,"327679":1,"851967":1,"917502":1,"393215":1,"917503":1,"983038":1,"1048575":1,"458751":1,"983039":1,"1048574":1,"64976":1,"64977":1,"64978":1,"64979":1,"64980":1,"64981":1,"64982":1,"64983":1,"64984":1,"64985":1,"64986":1,"64987":1,"64988":1,"64989":1,"64990":1,"64991":1,"64992":1,"64993":1,"64994":1,"64995":1,"64996":1,"64997":1,"64998":1,"64999":1,"65000":1,"65001":1,"65002":1,"65003":1,"65004":1,"65005":1,"65006":1,"65007":1,"524287":1,"131070":1,"196606":1,"262142":1,"327678":1,"393214":1,"131071":1,"458750":1,"524286":1,"65534":1,"65535":1};
  var JD_BAD_REF = {"0":"\ufffd","13":"\r","128":"\u20ac","129":"\u0081","130":"\u201a","131":"\u0192","132":"\u201e","133":"\u2026","134":"\u2020","135":"\u2021","136":"\u02c6","137":"\u2030","138":"\u0160","139":"\u2039","140":"\u0152","141":"\u008d","142":"\u017d","143":"\u008f","144":"\u0090","145":"\u2018","146":"\u2019","147":"\u201c","148":"\u201d","149":"\u2022","150":"\u2013","151":"\u2014","152":"\u02dc","153":"\u2122","154":"\u0161","155":"\u203a","156":"\u0153","157":"\u009d","158":"\u017e","159":"\u0178"};
  var JD_CHARREF = /&(#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\f <&#;]{1,32};?)/g;
  var JD_RULE = /^[-=]{3,}$/;

  function replaceCharRef(full, body) {
    var num;
    var x;
    var prefix;
    if (body.charAt(0) === "#") {
      if (body.charAt(1) === "x" || body.charAt(1) === "X") {
        num = parseInt(body.slice(2).replace(/;+$/, ""), 16);
      } else {
        num = parseInt(body.slice(1).replace(/;+$/, ""), 10);
      }
      if (!isFinite(num)) return full;
      if (Object.prototype.hasOwnProperty.call(JD_BAD_REF, num)) return JD_BAD_REF[num];
      if ((num >= 0xD800 && num <= 0xDFFF) || num > 0x10FFFF) return "\uFFFD";
      if (Object.prototype.hasOwnProperty.call(JD_BAD_CP, num)) return "";
      return String.fromCodePoint(num);
    }
    if (Object.prototype.hasOwnProperty.call(JD_HTML5, body)) return JD_HTML5[body];
    for (x = body.length - 1; x >= 2; x--) {
      prefix = body.slice(0, x);
      if (Object.prototype.hasOwnProperty.call(JD_HTML5, prefix)) {
        return JD_HTML5[prefix] + body.slice(x);
      }
    }
    return "&" + body;
  }

  function unescapeJdEntities(text) {
    if (text.indexOf("&") < 0) return text;
    JD_CHARREF.lastIndex = 0;
    return text.replace(JD_CHARREF, replaceCharRef);
  }

  /** At most three HTML-unescape passes. Does not strip tags. */
  function decodeJdEntities(text) {
    var cur = text == null ? "" : String(text);
    var i;
    var nxt;
    for (i = 0; i < 3; i++) {
      nxt = unescapeJdEntities(cur);
      if (nxt === cur) break;
      cur = nxt;
    }
    return cur;
  }

  /**
   * Copy source lines of only dashes or equals back when formatting dropped them.
   * A CommonMark setext underline (spec 4.3) is the heading marker, not text,
   * when the previous line is already the heading and no blank line separates them.
   */
  function restoreJdRuleLines(source, html) {
    var visible = String(html || "").replace(/<[^>]+>/g, " ");
    var extra = "";
    var lines = String(source || "").split(/\r\n|\n|\r/);
    var i;
    var token;
    var prev = "";
    var bare;
    var setext;
    var setextRe;
    var setextM;
    var setextText;
    for (i = 0; i < lines.length; i++) {
      token = lines[i].replace(/^\s+|\s+$/g, "");
      if (!token) {
        prev = "";
        continue;
      }
      if (JD_RULE.test(token)) {
        bare = decodeJdEntities(prev.replace(/[*_#]+/g, " ")).replace(/\u00a0/g, " ").replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
        setext = false;
        if (bare && bare.length <= 120) {
          setextRe = /<h[1-4][^>]*>([\s\S]*?)<\/h[1-4]>/gi;
          while ((setextM = setextRe.exec(html))) {
            setextText = decodeJdEntities(setextM[1].replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "").toLowerCase();
            if (setextText === bare.toLowerCase()) {
              setext = true;
              break;
            }
          }
        }
        if (!setext && visible.indexOf(token) < 0) {
          extra += '<p class="jd-p">' + token + "</p>";
          visible += " " + token;
        }
        prev = "";
        continue;
      }
      prev = token;
    }
    if (!extra) return html || "";
    return (html || "") + extra;
  }

  /**
   * chain-decode-rules for one string: unescape, formatJdHtml, restore rule lines.
   * Not used by the default description render.
   */
  function formatJdChampionHtml(raw) {
    var source = raw == null ? "" : String(raw);
    if (!source) return "";
    return restoreJdRuleLines(source, formatJdHtml(decodeJdEntities(source)));
  }

  var JD_STOP = {
    a: 1, an: 1, the: 1, and: 1, or: 1, of: 1, to: 1, in: 1, for: 1, on: 1, with: 1,
    at: 1, by: 1, from: 1, as: 1, is: 1, are: 1, be: 1, our: 1, your: 1, we: 1, you: 1,
    that: 1, this: 1, it: 1, its: 1, will: 1, can: 1, may: 1, not: 1, into: 1, over: 1,
    per: 1, via: 1, than: 1, then: 1, if: 1, but: 1, about: 1, across: 1, their: 1, they: 1
  };

  function jdVisibleNorm(value) {
    var s = decodeJdEntities(String(value || "").replace(/<[^>]+>/g, " "));
    s = s.replace(/\u00a0/g, " ")
      .replace(/[\u2018\u2019]/g, "'")
      .replace(/[\u201c\u201d]/g, '"')
      .replace(/[•●]/g, " ")
      .replace(/[\u2013\u2014]/g, "-")
      .toLowerCase();
    s = s.replace(/[#*_`]+/g, " ").replace(/\s+/g, " ").trim();
    return s;
  }

  function jdGramRecall(src, out) {
    var n = 5;
    var grams;
    var i;
    var total;
    var hit;
    if (src.length < n) return !src || out.indexOf(src) >= 0 ? 1 : 0;
    if (out.length < n) return 0;
    grams = Object.create(null);
    for (i = 0; i <= out.length - n; i++) grams[out.slice(i, i + n)] = 1;
    total = src.length - n + 1;
    hit = 0;
    for (i = 0; i < total; i++) if (grams[src.slice(i, i + n)]) hit++;
    return hit / total;
  }

  function jdTokens(text) {
    var found = String(text || "").match(/[a-z0-9]+(?:'[a-z0-9]+)?|\$\d[\d,]*(?:\.\d+)?%?|\d[\d,]*(?:\.\d+)?%?/g);
    return found || [];
  }

  /** Longest novel token run. Same rule as attempts/jd-champion-max/score_jd.py. */
  function jdLongestInvented(src, out) {
    var words = Object.create(null);
    var srcTokens = jdTokens(src);
    var outTokens = jdTokens(String(out || "").slice(0, 12000));
    var i;
    var token;
    var best = 0;
    var run = 0;
    var novel = false;
    for (i = 0; i < srcTokens.length; i++) words[srcTokens[i]] = 1;
    for (i = 0; i < outTokens.length; i++) {
      token = outTokens[i];
      if (words[token] && !JD_STOP[token]) {
        if (novel) best = Math.max(best, run);
        run = 0;
        novel = false;
        continue;
      }
      if (JD_STOP[token]) {
        if (novel) run += token.length + 1;
        continue;
      }
      if (novel) run += token.length + 1;
      else {
        run = token.length;
        novel = true;
      }
    }
    if (novel) best = Math.max(best, run);
    return best;
  }

  function jdStructureStats(html) {
    var s = String(html || "");
    var text = s.replace(/<br\s*\/?>/gi, "\n").replace(/<\/(?:p|li|h[1-4]|div|tr)>/gi, "\n").replace(/<[^>]+>/g, "");
    var parts = text.split(/\n/);
    var longest = 0;
    var i;
    var line;
    for (i = 0; i < parts.length; i++) {
      line = parts[i].replace(/^\s+|\s+$/g, "");
      if (line.length > longest) longest = line.length;
    }
    return {
      li: (s.match(/<li\b/gi) || []).length,
      heads: (s.match(/<h[1-4]\b/gi) || []).length,
      paras: (s.match(/<p\b/gi) || []).length,
      blocks: (s.match(/<(?:li|h[1-4]|p)\b/gi) || []).length,
      longest: longest
    };
  }

  function jdStructureWorse(champ, current) {
    if (!current) return false;
    if (champ.li < current.li) return true;
    if (champ.heads < current.heads) return true;
    if (
      current.blocks >= 4
      && champ.blocks + 2 < current.blocks
      && champ.longest > current.longest + 80
    ) return true;
    return false;
  }

  /** One HTML-parser unescape. Used to see whether a patch changed the screen. */
  function jdShownText(html) {
    var text = String(html || "").replace(/<[^>]+>/g, " ");
    if (text.indexOf("&") >= 0) {
      JD_CHARREF.lastIndex = 0;
      text = text.replace(JD_CHARREF, replaceCharRef);
    }
    return text.replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
  }

  function jdFidelityJustifies(plain, currentHtml, championHtml) {
    var src = jdVisibleNorm(plain);
    var cur;
    var ch;
    if (!src) return false;
    cur = jdVisibleNorm(currentHtml);
    ch = jdVisibleNorm(championHtml);
    return jdLongestInvented(src, ch) <= 40
      && jdGramRecall(src, ch) >= jdGramRecall(src, cur) + 0.08
      && ch.length >= cur.length * 1.15;
  }

  /** Decode entities in text nodes. Tag bytes, including heading attributes, stay put. */
  function jdDecodeTextNodes(html) {
    var s = String(html || "");
    s = s.replace(/^([^<]+)/, function (_m, text) {
      return escapeHtml(decodeJdEntities(text));
    });
    return s.replace(/>([^<]*)/g, function (_m, text) {
      return ">" + escapeHtml(decodeJdEntities(text));
    });
  }

  function stripJdChrome(html) {
    var s = String(html || "");
    var wrap;
    var nodes;
    var i;
    if (!s) return "";
    if (s.indexOf("jd-ident") < 0 && s.indexOf("jd-view-note") < 0) return s;
    if (typeof document !== "undefined" && document.createElement) {
      wrap = document.createElement("div");
      wrap.innerHTML = s;
      nodes = wrap.querySelectorAll(".jd-ident, .jd-view-note");
      for (i = nodes.length - 1; i >= 0; i--) {
        if (nodes[i].parentNode) nodes[i].parentNode.removeChild(nodes[i]);
      }
      return wrap.innerHTML;
    }
    return s
      .replace(/<div class="jd-ident"[\s\S]*?<\/div>/gi, "")
      .replace(/<p class="jd-view-note"[\s\S]*?<\/p>/gi, "");
  }

  function currentJdHtml(spec) {
    var fromDom = stripJdChrome(spec.currentHtml || "");
    var stored;
    if (fromDom && /<(?:p|ul|ol|li|h[1-4]|table|br)\b/i.test(fromDom)) return fromDom;
    stored = renderStoredJdHtml(spec.html || "");
    if (stored) return stored;
    return formatJdHtml(spec.plain || "");
  }

  function jdChampionPack(html, note, source, kept, curStats, shownStats) {
    return {
      html: html || "",
      note: note,
      source: source,
      keptCurrent: kept,
      currentLi: curStats.li,
      championLi: shownStats.li,
      currentHeads: curStats.heads,
      championHeads: shownStats.heads
    };
  }

  /** One long paragraph with no lists or headings. Several paragraphs are prose. */
  function jdCurrentIsWall(stats) {
    if (!stats) return true;
    if (stats.li > 0 || stats.heads > 0) return false;
    if (stats.blocks >= 2) return false;
    return true;
  }

  var JD_NOTE_CLEAN = "No safe cleanup \u2014 text already clean";
  var JD_NOTE_STRUCTURE = "Champion \u2014 section labels and lists from this description.";
  var JD_NOTE_REPAIR = "Champion \u2014 display repair on the current description.";
  var JD_NOTE_PLAIN = "Champion \u2014 display repair, format, and dash or equals lines restored for this job.";
  /* Imperative openers are duties, not section titles. jd-prose-wall-1 */
  var JD_IMPERATIVE = {
    build: 1, design: 1, lead: 1, own: 1, create: 1, develop: 1, manage: 1,
    write: 1, drive: 1, help: 1, join: 1, work: 1, make: 1, run: 1, set: 1,
    use: 1, know: 1, ship: 1, train: 1, test: 1, share: 1, review: 1,
    provide: 1, ensure: 1, support: 1, deliver: 1, analyze: 1, maintain: 1,
    partner: 1, collaborate: 1
  };

  function jdBlockText(inner) {
    var text = String(inner || "").replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]+>/g, "");
    text = decodeJdEntities(text).replace(/\u00a0/g, " ");
    return text.replace(/[ \t]+/g, " ").replace(/ *\n */g, "\n").replace(/^\s+|\s+$/g, "");
  }

  function jdCollectBlocks(html) {
    var re = /<(p|h[1-4])\b[^>]*>([\s\S]*?)<\/\1>/gi;
    var blocks = [];
    var m;
    var last = 0;
    var gap;
    function pushParts(inner) {
      var parts = String(inner || "").split(/<br\s*\/?>/gi);
      var n = 0;
      var i;
      var text;
      for (i = 0; i < parts.length; i++) {
        text = jdBlockText(parts[i]);
        if (!text) continue;
        blocks.push({ kind: "block", tag: "p", inner: parts[i], text: text, raw: "" });
        n++;
      }
      return n;
    }
    while ((m = re.exec(html))) {
      if (m.index > last) {
        gap = html.slice(last, m.index);
        if (gap.replace(/\s+/g, "")) blocks.push({ kind: "raw", raw: gap, text: "", inner: "" });
      }
      if (m[1].toLowerCase() === "p" && /<br\b/i.test(m[2])) {
        if (!pushParts(m[2])) blocks.push({ kind: "block", tag: "p", inner: m[2], text: "", raw: m[0] });
      } else {
        blocks.push({
          kind: "block",
          tag: m[1].toLowerCase(),
          inner: m[2],
          text: jdBlockText(m[2]),
          raw: m[0]
        });
      }
      last = re.lastIndex;
    }
    if (last < html.length) {
      gap = html.slice(last);
      if (gap.replace(/\s+/g, "")) blocks.push({ kind: "raw", raw: gap, text: "", inner: "" });
    }
    return blocks;
  }

  function jdExpandKnownHeaders(blocks) {
    var out = [];
    var i;
    var b;
    var broken;
    var lines;
    var headed;
    var j;
    var line;
    for (i = 0; i < blocks.length; i++) {
      b = blocks[i];
      if (b.kind !== "block" || b.tag !== "p" || !b.text || b.text.indexOf("\n") >= 0) {
        out.push(b);
        continue;
      }
      broken = insertHeaderBreaks(b.text);
      if (broken === b.text) {
        out.push(b);
        continue;
      }
      lines = broken.split(/\n+/);
      headed = false;
      for (j = 0; j < lines.length; j++) {
        line = lines[j].replace(/^\s+|\s+$/g, "").replace(/:\s*$/, "");
        if (line && isHeaderLine(line)) headed = true;
      }
      if (!headed) {
        out.push(b);
        continue;
      }
      for (j = 0; j < lines.length; j++) {
        line = lines[j].replace(/^\s+|\s+$/g, "");
        if (!line) continue;
        out.push({ kind: "block", tag: "p", inner: escapeHtml(line), text: line, raw: "" });
      }
    }
    return out;
  }

  function jdLabelText(text) {
    return String(text || "").replace(/:\s*$/, "").replace(/^\s+|\s+$/g, "");
  }

  function jdExactHeading(text) {
    var t = jdLabelText(text);
    if (!t || /[.!?]/.test(t) || t.length > 80) return false;
    return isHeaderLine(t);
  }

  function jdAllCapsLabel(text) {
    var t = jdLabelText(text);
    var words;
    if (!t || t.length < 3 || t.length > 48 || /[.!?,:;]/.test(t)) return false;
    words = t.split(/\s+/);
    if (words.length < 2 || words.length > 6) return false;
    return words.every(function (w) {
      return /^[A-Z0-9][A-Z0-9&/'\u2019\-]*$/.test(w) && /[A-Z]{2,}/.test(w);
    });
  }

  /**
   * Unseen section label. Same shape JD parsers use for "other" headings:
   * not a bullet, no full stop, at most four words, sentence case, and not an
   * imperative duty. A city in Title Case fails the lowercase-tail check.
   * Known labels such as "A day in the life" stay on the allow-list.
   */
  function jdSentenceCaseTitle(text) {
    var t = jdLabelText(text);
    var words;
    var i;
    var w;
    if (!t || t.length < 3 || t.length > 42 || /[.!?,:;]/.test(t)) return false;
    if (/^(?:you|we|our|this|that|it|they|please|if|when|your|their|these|those)\b/i.test(t)) return false;
    if (!/^[A-Z]/.test(t)) return false;
    words = t.split(/\s+/);
    if (words.length < 2 || words.length > 4) return false;
    if (JD_IMPERATIVE[words[0].toLowerCase()]) return false;
    for (i = 0; i < words.length; i++) {
      w = words[i];
      if (i > 0 && /^(?:is|are|was|were|has|have|had|will|can|could|do|does|did)$/i.test(w)) return false;
      if (i === 0) {
        if (!/^[A-Z][A-Za-z0-9'\u2019\-]*$/.test(w)) return false;
      } else if (!/^(?:[a-z][a-z0-9'\u2019\-]*|&)$/.test(w)) return false;
    }
    return true;
  }

  function jdEndsColon(text) {
    return /:\s*$/.test(String(text || "").trim());
  }

  function jdColonItem(text) {
    var t = String(text || "").trim();
    var words;
    if (!t || jdExactHeading(t) || jdSentenceCaseTitle(t) || jdAllCapsLabel(t)) return false;
    if (jdEndsColon(t) || t.length > 140 || /[.!?]["']?$/.test(t)) return false;
    words = t.split(/\s+/);
    return words.length <= 16;
  }

  function jdPeerItem(text) {
    var t = String(text || "").trim();
    var words;
    if (!t || jdExactHeading(t) || jdEndsColon(t) || t.length > 140) return false;
    if (/[.!?]["']?$/.test(t)) return false;
    words = t.split(/\s+/);
    if (jdSentenceCaseTitle(t) || jdAllCapsLabel(t)) return words.length <= 4;
    return words.length <= 14;
  }

  function jdCountKind(blocks, i, pred) {
    var n = 0;
    while (i + n < blocks.length && blocks[i + n].kind === "block" && blocks[i + n].tag === "p" && pred(blocks[i + n].text)) {
      n++;
    }
    return n;
  }

  function jdIntroducesBody(blocks, i) {
    var k;
    var t;
    var words;
    for (k = 1; k <= 2 && i + k < blocks.length; k++) {
      if (blocks[i + k].kind !== "block") return false;
      t = blocks[i + k].text.trim();
      if (!t) continue;
      if (jdSentenceCaseTitle(t) || jdExactHeading(t) || jdAllCapsLabel(t)) return false;
      if (jdEndsColon(t)) return true;
      words = t.split(/\s+/);
      if (/[.!?]["']?$/.test(t) && words.length >= 6) return true;
      if (t.length >= 80) return true;
    }
    return false;
  }

  function jdHeadingHtml(text) {
    return '<h2 class="jd-heading jd-section">' + escapeHtml(jdLabelText(text)) + "</h2>";
  }

  function jdListHtml(blocks, start, count) {
    var html = '<ul class="jd-list">';
    var k;
    for (k = 0; k < count; k++) html += "<li>" + blocks[start + k].inner + "</li>";
    return html + "</ul>";
  }

  function jdKeepBlock(block) {
    if (block.kind === "raw") return block.raw;
    if (block.raw) return block.raw;
    if (block.tag === "p") return '<p class="jd-p">' + block.inner + "</p>";
    return '<h2 class="jd-heading jd-section">' + block.inner + "</h2>";
  }

  /**
   * Promote grounded labels inside a list-free description.
   * Readability keeps headings that are already headings. JobStructHTML and
   * the short-line JD split (no full stop, at most six words, or a colon)
   * supply the rest. The heading string is the source line.
   */
  function structureJdProseHtml(html) {
    var s = String(html || "");
    var blocks;
    var out;
    var i;
    var text;
    var peers;
    var items;
    if (!s || /<(?:ul|ol|li|table)\b/i.test(s)) return s;
    blocks = jdExpandKnownHeaders(jdCollectBlocks(s));
    if (!blocks.length) return s;
    out = [];
    i = 0;
    while (i < blocks.length) {
      if (blocks[i].kind !== "block" || blocks[i].tag !== "p") {
        out.push(jdKeepBlock(blocks[i]));
        i++;
        continue;
      }
      text = blocks[i].text.trim();
      if (jdExactHeading(text)) {
        out.push(jdHeadingHtml(text));
        i++;
        items = jdCountKind(blocks, i, jdPeerItem);
        if (items >= 2) {
          out.push(jdListHtml(blocks, i, items));
          i += items;
        }
        continue;
      }
      if (jdSentenceCaseTitle(text) || jdAllCapsLabel(text)) {
        peers = jdCountKind(blocks, i + 1, jdPeerItem);
        if (peers >= 2) {
          out.push(jdHeadingHtml(text));
          out.push(jdListHtml(blocks, i + 1, peers));
          i += 1 + peers;
          continue;
        }
        if (jdIntroducesBody(blocks, i)) {
          out.push(jdHeadingHtml(text));
          i++;
          continue;
        }
      }
      if (jdEndsColon(text)) {
        out.push(jdKeepBlock(blocks[i]));
        i++;
        items = jdCountKind(blocks, i, jdColonItem);
        if (items >= 2) {
          out.push(jdListHtml(blocks, i, items));
          i += items;
        }
        continue;
      }
      out.push(jdKeepBlock(blocks[i]));
      i++;
    }
    return out.join("");
  }

  function jdHeadingTexts(html) {
    var out = [];
    var re = /<h[1-4][^>]*>([\s\S]*?)<\/h[1-4]>/gi;
    var m;
    var text;
    while ((m = re.exec(html))) {
      text = jdVisibleNorm(m[1].replace(/<[^>]+>/g, ""));
      if (text) out.push(text);
    }
    return out;
  }

  function jdProseGrounded(plain, current, html) {
    var src = jdVisibleNorm(plain) + " " + jdVisibleNorm(current);
    var heads = jdHeadingTexts(html);
    var i;
    var re;
    var m;
    var text;
    var tokens;
    for (i = 0; i < heads.length; i++) {
      if (src.indexOf(heads[i]) < 0) return false;
    }
    re = /<li[^>]*>([\s\S]*?)<\/li>/gi;
    while ((m = re.exec(html))) {
      text = jdVisibleNorm(m[1].replace(/<[^>]+>/g, ""));
      if (text && src.indexOf(text) < 0) return false;
    }
    tokens = jdTokens(jdVisibleNorm(html));
    for (i = 0; i < tokens.length; i++) {
      if (JD_STOP[tokens[i]]) continue;
      if (src.indexOf(tokens[i]) < 0) return false;
    }
    return true;
  }

  function jdChampionNote(candidate, current, source) {
    var cs = jdStructureStats(candidate);
    var us = jdStructureStats(current);
    if (candidate === current) return JD_NOTE_CLEAN;
    if (cs.heads > us.heads || cs.li > us.li) return JD_NOTE_STRUCTURE;
    if (source === "plain") return JD_NOTE_PLAIN;
    return JD_NOTE_REPAIR;
  }

  /** Display scrub, entity decode, and dropped dash or equals lines. Tags stay put. */
  function jdSurgical(current, plain) {
    var scrubbed;
    var patched;
    if (!current) return "";
    scrubbed = scrubJdHtml(current);
    patched = restoreJdRuleLines(plain || "", scrubbed);
    if (jdStructureWorse(jdStructureStats(patched), jdStructureStats(current))) {
      if (jdStructureWorse(jdStructureStats(scrubbed), jdStructureStats(current))) return current;
      return scrubbed;
    }
    return patched;
  }

  /**
   * Champion for one job. Lists stay put and are only scrubbed.
   * A single paragraph still uses chain-decode-rules. Prose with no lists
   * can gain headings and colon lists taken from the source lines.
   * jd-champion-nodegrade-1 jd-defect-scrub-1 jd-prose-wall-1
   */
  function selectJdChampion(spec) {
    var plain = !spec || spec.plain == null ? "" : String(spec.plain);
    var current = currentJdHtml(spec || {});
    var curStats = jdStructureStats(current);
    var source = "current";
    var candidate;
    var structured;
    var candStats;
    var safe;
    var safeStats;
    var shown;
    if (curStats.li > 0) {
      candidate = jdSurgical(current, plain);
    } else if (jdCurrentIsWall(curStats) && plain) {
      candidate = formatJdChampionHtml(plain);
      source = "plain";
    } else if (curStats.blocks >= 2) {
      structured = structureJdProseHtml(current);
      if (
        structured
        && !jdStructureWorse(jdStructureStats(structured), curStats)
        && jdProseGrounded(plain, current, structured)
      ) {
        candidate = jdSurgical(structured, plain);
        if (jdStructureWorse(jdStructureStats(candidate), jdStructureStats(structured))) {
          candidate = structured;
        }
      } else {
        candidate = jdSurgical(current, plain);
      }
    } else {
      candidate = jdSurgical(current, plain);
    }
    candStats = jdStructureStats(candidate);
    if (jdStructureWorse(candStats, curStats) && !jdFidelityJustifies(plain, current, candidate)) {
      safe = jdSurgical(current, plain);
      safeStats = jdStructureStats(safe);
      if (jdStructureWorse(safeStats, curStats)) {
        safe = current;
        safeStats = curStats;
      }
      return jdChampionPack(
        safe,
        jdChampionNote(safe, current, "current"),
        "current",
        true,
        curStats,
        safeStats
      );
    }
    if (candidate === current) {
      return jdChampionPack(current, JD_NOTE_CLEAN, source, source !== "plain", curStats, curStats);
    }
    shown = jdStructureStats(candidate);
    return jdChampionPack(candidate, jdChampionNote(candidate, current, source), source, false, curStats, shown);
  }

  function installJdView() {
    if (typeof document === "undefined" || !document.documentElement) return;
    if (root.__jhJdViewInstalled) return;
    root.__jhJdViewInstalled = true;

    var mode = "current";
    var plainById = Object.create(null);
    var htmlById = Object.create(null);
    var kindById = Object.create(null);
    var sourceById = Object.create(null);
    var rawPromise = Object.create(null);
    var baseHtml = typeof WeakMap === "function" ? new WeakMap() : null;
    var bases = [];
    var paintGen = 0;

    var style = document.createElement("style");
    style.setAttribute("data-jd-view-style", "1");
    style.textContent = [
      ".jd-view{display:inline-flex;align-items:center;flex-wrap:wrap;margin:0 4px 0 0;border:1px solid var(--blue-edge,#2a4a6a);border-radius:4px;overflow:hidden;vertical-align:middle}",
      ".jd-view-btn{appearance:none;background:transparent;color:var(--text-dim,#9aa);border:0;border-right:1px solid var(--blue-edge,#2a4a6a);font:600 10px/1.2 system-ui,sans-serif;padding:3px 6px;cursor:pointer;white-space:nowrap}",
      ".jd-view-btn:last-child{border-right:0}",
      ".jd-view-btn[aria-checked=true]{color:var(--text,#e8eaed);background:var(--blue-dim,rgba(80,140,255,.18))}",
      ".jd-raw{white-space:pre-wrap;font:12px/1.45 ui-monospace,monospace;margin:0}",
      ".jd-view-note{margin:0 0 8px;font-size:11px;line-height:1.35;color:var(--text-dim,#9aa)}",
      ".jd-body h2.jd-section,.jd-body h3.jd-section,.jd-body h4.jd-section,.jd-body .jd-heading.jd-section{font-family:var(--sans,system-ui,sans-serif);font-size:14px;font-weight:700;color:var(--text,#e8eaed);line-height:1.3;letter-spacing:0.01em;margin:14px 0 6px;padding:1px 0 1px 8px;border-left:3px solid var(--blue,#3b9eff);background:transparent}",
      ".jd-body h2.jd-section:first-child,.jd-body .jd-ident+h2.jd-section,.jd-body .jd-ident+.jd-heading.jd-section{margin-top:0}"
    ].join("");
    (document.head || document.documentElement).appendChild(style);

    function parseDescUrl(url) {
      var s = String(url || "");
      var m;
      if (s.indexOf("/description/raw") >= 0) return null;
      m = s.match(/\/api\/u\/jobs\/([^/?#]+)\/description(?:\?|#|$)/);
      if (m) return { id: decodeURIComponent(m[1]), kind: "portal" };
      m = s.match(/\/api\/jobs\/([^/?#]+)\/description(?:\?|#|$)/);
      if (m) return { id: decodeURIComponent(m[1]), kind: "ops" };
      return null;
    }

    if (typeof window !== "undefined" && typeof window.fetch === "function" && !window.__jhJdFetchWrapped) {
      window.__jhJdFetchWrapped = true;
      var origFetch = window.fetch;
      window.fetch = function (input, init) {
        var url = "";
        var pending;
        var parsed;
        try {
          url = typeof input === "string" ? input : (input && input.url) || "";
        } catch (err) {
          url = "";
        }
        pending = origFetch.call(window, input, init);
        parsed = parseDescUrl(url);
        if (!parsed) return pending;
        return pending.then(function (res) {
          try {
            if (res && res.ok && typeof res.clone === "function") {
              res.clone().json().then(function (data) {
                if (!data || typeof data !== "object") return;
                plainById[parsed.id] = {
                  text: typeof data.job_description === "string" ? data.job_description : "",
                  source: data.source ? String(data.source) : ""
                };
                if (typeof data.description_html === "string") htmlById[parsed.id] = data.description_html;
                kindById[parsed.id] = parsed.kind;
                if (sourceById[parsed.id] && !sourceById[parsed.id].untouched) {
                  delete sourceById[parsed.id];
                  delete rawPromise[parsed.id];
                }
                if (mode !== "current") schedule();
              }).catch(function () {});
            }
          } catch (err2) {}
          return res;
        });
      };
    }

    function kindFor(id) {
      if (kindById[id]) return kindById[id];
      if (document.getElementById("portal-app") || document.getElementById("portal-jd-box")) return "portal";
      return "ops";
    }

    function rememberBase(box, html) {
      if (baseHtml) baseHtml.set(box, html);
      else bases.push([box, html]);
    }

    function readBase(box) {
      var i;
      if (baseHtml) return baseHtml.get(box);
      for (i = bases.length - 1; i >= 0; i--) {
        if (bases[i][0] === box) return bases[i][1];
      }
      return undefined;
    }

    function jobIdFromBar(bar) {
      var copy = bar.querySelector("#jd-copy-btn, [data-act='copy-jd']");
      var id;
      var oc;
      var m;
      if (!copy) return "";
      id = copy.getAttribute("data-job-id") || "";
      if (id) return id;
      oc = copy.getAttribute("onclick") || "";
      m = oc.match(/copyJobDescription\('((?:\\'|[^'])*)'\)/);
      if (!m) m = oc.match(/copyJobDescription\("((?:\\"|[^"])*)"\)/);
      if (!m) return "";
      return m[1].replace(/\\'/g, "'").replace(/\\"/g, '"').replace(/\\\\/g, "\\");
    }

    function jobIdNear(box) {
      var scope = box.closest ? (box.closest("section") || box.parentElement) : box.parentElement;
      var bar = scope && scope.querySelector ? scope.querySelector(".jd-toolbar") : null;
      var rootEl;
      if (!bar) {
        rootEl = box.closest ? (box.closest("#dossier") || document) : document;
        bar = rootEl.querySelector(".jd-toolbar");
      }
      return bar ? jobIdFromBar(bar) : "";
    }

    function identHtml(saved) {
      var wrap;
      var ident;
      if (!saved) return "";
      wrap = document.createElement("div");
      wrap.innerHTML = saved;
      ident = wrap.querySelector(".jd-ident");
      return ident ? ident.outerHTML : "";
    }

    function srcKey(info, id) {
      var htmlLen = id && htmlById[id] ? String(htmlById[id].length) : "0";
      if (!info || info.missing) return "missing:h" + htmlLen;
      return (info.untouched ? "raw" : "plain") + ":" + String((info.text || "").length) + ":h" + htmlLen;
    }

    function noteFor(which, info) {
      var blank = info && !String(info.text || "").trim();
      if (which === "raw") {
        if (!info || info.missing) {
          if (info && info.settled) return "Super original — no stored text for this job.";
          return "Super original — loading stored text…";
        }
        if (blank) return "Super original — no stored text for this job.";
        if (info.untouched) {
          return "Super original — untouched stored text"
            + (info.source ? " (" + info.source + ")" : "")
            + ", before formatting. Not the HTML sidecar.";
        }
        return "Super original — plain description before formatting. Not the HTML sidecar.";
      }
      if (!info || info.missing) {
        if (info && info.settled) return "Champion — no stored text for this job.";
        return "Champion — loading stored text for this job…";
      }
      if (blank) return "Champion — no stored text for this job.";
      return "Champion — entity decode, format, and dash or equals lines restored for this job.";
    }

    function noteHtml(which, info, note, id) {
      return '<p class="jd-view-note" data-jd-rendered="' + which + '" data-jd-src="'
        + escapeHtml(srcKey(info, id)) + '">' + escapeHtml(note || noteFor(which, info)) + "</p>";
    }

    function bodyFor(which, info) {
      var raw;
      var safe;
      if (!info || info.missing) return "";
      if (which === "raw") {
        raw = info.text || "";
        if (/<a\b[^>]*\bhref\s*=/i.test(raw)) {
          safe = sanitizeJdHtml(raw);
          if (safe && /<a\b/i.test(safe)) return '<div class="jd-raw jd-raw-html">' + safe + "</div>";
        }
        return '<pre class="jd-raw">' + escapeHtml(raw) + "</pre>";
      }
      return "";
    }

    function ensureSource(id) {
      var kind;
      var url;
      if (!id) return Promise.resolve({ text: "", source: "", untouched: false, missing: true });
      if (sourceById[id]) return Promise.resolve(sourceById[id]);
      if (rawPromise[id]) return rawPromise[id];
      kind = kindFor(id);
      url = (kind === "portal" ? "/api/u/jobs/" : "/api/jobs/") + encodeURIComponent(id) + "/description/raw";
      rawPromise[id] = window.fetch(url, { credentials: "same-origin" }).then(function (res) {
        if (!res || !res.ok) throw new Error("raw");
        return res.json();
      }).then(function (data) {
        var info = {
          text: data && typeof data.raw === "string" ? data.raw : "",
          source: data && data.source ? String(data.source) : "",
          untouched: true,
          missing: false
        };
        sourceById[id] = info;
        return info;
      }).catch(function () {
        var plain = plainById[id];
        var info = plain
          ? { text: plain.text || "", source: plain.source || "", untouched: false, missing: false, settled: true }
          : { text: "", source: "", untouched: false, missing: true, settled: true };
        sourceById[id] = info;
        return info;
      });
      return rawPromise[id];
    }

    function paintBox(box) {
      var id = jobIdNear(box);
      var gen = ++paintGen;
      var saved = readBase(box);
      if (saved == null) {
        rememberBase(box, box.innerHTML);
        saved = box.innerHTML;
      }
      function render(info) {
        var base;
        var savedBase;
        var body;
        var note;
        var choice;
        if (gen !== paintGen || mode === "current") return;
        base = readBase(box);
        savedBase = base == null ? saved : base;
        if (mode === "raw") {
          body = bodyFor("raw", info);
          note = noteFor("raw", info);
        } else if (!info || info.missing) {
          body = "";
          note = noteFor("champion", info);
        } else {
          choice = selectJdChampion({
            plain: info.text || "",
            html: htmlById[id] || "",
            currentHtml: savedBase
          });
          body = choice.html;
          note = choice.note;
        }
        box.innerHTML = identHtml(savedBase) + noteHtml(mode, info, note, id) + body;
      }
      if (sourceById[id]) {
        render(sourceById[id]);
        return;
      }
      box.innerHTML = identHtml(saved) + noteHtml(mode, { missing: true });
      ensureSource(id).then(render);
    }

    function syncBox(box) {
      var marker = box.querySelector("[data-jd-rendered]");
      var id;
      var cached;
      if (box.closest && box.closest(".jd-editor")) return;
      if (!marker) rememberBase(box, box.innerHTML);
      if (mode === "current") {
        if (marker) box.innerHTML = readBase(box) || "";
        return;
      }
      id = jobIdNear(box);
      cached = sourceById[id];
      if (
        marker
        && cached
        && marker.getAttribute("data-jd-rendered") === mode
        && marker.getAttribute("data-jd-src") === srcKey(cached, id)
      ) return;
      if (!cached && rawPromise[id]) return;
      paintBox(box);
    }

    function syncButtons() {
      var buttons = document.querySelectorAll(".jd-view-btn");
      var i;
      var on;
      for (i = 0; i < buttons.length; i++) {
        on = buttons[i].getAttribute("data-jd-view") === mode;
        buttons[i].setAttribute("aria-checked", on ? "true" : "false");
      }
    }

    function controlNode() {
      var wrap = document.createElement("div");
      var labels = [
        ["raw", "Super original", "Raw stored description before formatting"],
        ["current", "Current", "Description shown today"],
        ["champion", "Champion", "Patch the current description. Rebuild from plain text only when it is a wall"]
      ];
      var i;
      var b;
      wrap.className = "jd-view";
      wrap.setAttribute("role", "radiogroup");
      wrap.setAttribute("aria-label", "Job description view");
      for (i = 0; i < labels.length; i++) {
        b = document.createElement("button");
        b.type = "button";
        b.className = "jd-view-btn";
        b.setAttribute("data-jd-view", labels[i][0]);
        b.setAttribute("role", "radio");
        b.setAttribute("title", labels[i][2]);
        b.textContent = labels[i][1];
        wrap.appendChild(b);
      }
      return wrap;
    }

    function mount(bar) {
      var copy;
      if (bar.querySelector(".jd-view")) return;
      copy = bar.querySelector("#jd-copy-btn, [data-act='copy-jd']");
      if (!copy || !copy.parentNode) return;
      copy.parentNode.insertBefore(controlNode(), copy);
    }

    function scan() {
      var bars = document.querySelectorAll(".jd-toolbar");
      var boxes = document.querySelectorAll(".evidence.jd-body");
      var i;
      for (i = 0; i < bars.length; i++) mount(bars[i]);
      for (i = 0; i < boxes.length; i++) syncBox(boxes[i]);
      syncButtons();
    }

    var scheduled = 0;
    function schedule() {
      if (scheduled) return;
      scheduled = 1;
      var run = function () {
        scheduled = 0;
        scan();
      };
      if (typeof requestAnimationFrame === "function") requestAnimationFrame(run);
      else setTimeout(run, 16);
    }

    document.addEventListener("click", function (ev) {
      var btn = ev.target && ev.target.closest ? ev.target.closest(".jd-view-btn") : null;
      var next;
      if (!btn) return;
      ev.preventDefault();
      ev.stopPropagation();
      next = btn.getAttribute("data-jd-view") || "current";
      if (next !== "raw" && next !== "current" && next !== "champion") return;
      mode = next;
      syncButtons();
      scan();
    }, true);

    function mutationTouchesJd(mutations) {
      var i;
      var j;
      var node;
      var added;
      var el;
      for (i = 0; i < mutations.length; i++) {
        node = mutations[i].target;
        if (node && node.closest && node.closest(".jd-toolbar, .evidence.jd-body, #dossier")) return true;
        added = mutations[i].addedNodes || [];
        for (j = 0; j < added.length; j++) {
          el = added[j];
          if (!el || el.nodeType !== 1) continue;
          if (el.matches && el.matches(".jd-toolbar, .evidence.jd-body, #dossier")) return true;
          if (el.querySelector && el.querySelector(".jd-toolbar, .evidence.jd-body")) return true;
        }
      }
      return false;
    }

    var obsTarget = document.body || document.documentElement;
    if (typeof MutationObserver === "function" && obsTarget) {
      var obs = new MutationObserver(function (mutations) {
        if (mutationTouchesJd(mutations)) schedule();
      });
      obs.observe(obsTarget, { childList: true, subtree: true });
    }
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", scan);
    } else {
      scan();
    }
  }

  function paintJdBody(el) {
    if (!el || el.nodeType !== 1 || typeof document === "undefined") return;
    var unmarked = el.querySelectorAll("mark.jd-prune-hit:not([class*='jd-hl-'])");
    var sig = String(el.textContent || "").length + ":" + unmarked.length;
    if (el.getAttribute("data-jd-hl-sig") === sig && unmarked.length === 0) return;
    var labels = skillLabelsIn(el.textContent || "");
    if (labels.length) {
      var nodes = [];
      var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, {
        acceptNode: function (node) {
          if (!node.nodeValue || !/\S/.test(node.nodeValue)) return NodeFilter.FILTER_REJECT;
          var parent = node.parentElement;
          if (!parent || !parent.closest) return NodeFilter.FILTER_REJECT;
          if (parent.closest("mark, script, style, textarea, button")) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        }
      });
      while (walker.nextNode()) nodes.push(walker.currentNode);
      for (var n = 0; n < nodes.length; n++) {
        var text = nodes[n].nodeValue;
        var occupied = [];
        var ranges = [];
        var i;
        var found;
        var r;
        for (i = 0; i < labels.length; i++) {
          found = findLabelRanges(text, labels[i].label, occupied);
          for (r = 0; r < found.length; r++) {
            occupied.push(found[r]);
            ranges.push([found[r][0], found[r][1], labels[i].cls]);
          }
        }
        if (!ranges.length) continue;
        ranges.sort(function (a, b) { return a[0] - b[0]; });
        var frag = document.createDocumentFragment();
        var cursor = 0;
        var k;
        var start;
        var end;
        var mark;
        for (k = 0; k < ranges.length; k++) {
          start = ranges[k][0];
          end = ranges[k][1];
          if (start < cursor) continue;
          if (start > cursor) frag.appendChild(document.createTextNode(text.slice(cursor, start)));
          mark = document.createElement("mark");
          mark.className = "jd-hl jd-hl-skill";
          mark.textContent = text.slice(start, end);
          frag.appendChild(mark);
          cursor = end;
        }
        if (cursor < text.length) frag.appendChild(document.createTextNode(text.slice(cursor)));
        if (nodes[n].parentNode) nodes[n].parentNode.replaceChild(frag, nodes[n]);
      }
    }
    var marks = el.querySelectorAll("mark.jd-prune-hit");
    var m;
    for (m = 0; m < marks.length; m++) {
      if (marks[m].className.indexOf("jd-hl-") >= 0) continue;
      marks[m].classList.add(classifyJdHighlightKind(marks[m].textContent || ""));
    }
    var left = el.querySelectorAll("mark.jd-prune-hit:not([class*='jd-hl-'])").length;
    var next = String(el.textContent || "").length + ":" + left;
    if (el.getAttribute("data-jd-hl-sig") !== next) el.setAttribute("data-jd-hl-sig", next);
  }

  function installJdHighlightColors() {
    if (typeof document === "undefined" || !document.documentElement) return;
    if (root.__jhJdHlInstalled) return;
    root.__jhJdHlInstalled = true;
    if (!document.getElementById("jd-hl-colors")) {
      var style = document.createElement("style");
      style.id = "jd-hl-colors";
      style.textContent = JD_HL_CSS;
      (document.head || document.documentElement).appendChild(style);
    }
    var painting = false;
    function paintAll() {
      if (painting) return;
      painting = true;
      try {
        var bodies = document.querySelectorAll(".jd-body");
        var i;
        for (i = 0; i < bodies.length; i++) paintJdBody(bodies[i]);
      } finally {
        painting = false;
      }
    }
    function schedule() {
      if (painting) return;
      var raf = root.requestAnimationFrame || function (fn) { setTimeout(fn, 16); };
      raf(paintAll);
    }
    if (typeof MutationObserver === "function") {
      var obs = new MutationObserver(function (records) {
        if (painting) return;
        var i;
        var rec;
        var target;
        var added;
        var a;
        var node;
        for (i = 0; i < records.length; i++) {
          rec = records[i];
          if (rec.target && rec.target.id === "jd-hl-colors") continue;
          target = rec.target && rec.target.nodeType === 3 ? rec.target.parentElement : rec.target;
          if (target && target.closest && target.closest(".jd-body")) {
            schedule();
            return;
          }
          added = rec.addedNodes || [];
          for (a = 0; a < added.length; a++) {
            node = added[a];
            if (!node || node.nodeType !== 1) continue;
            if ((node.classList && node.classList.contains("jd-body")) || (node.querySelector && node.querySelector(".jd-body"))) {
              schedule();
              return;
            }
          }
        }
      });
      obs.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
    }
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", paintAll);
    else paintAll();
  }

  root.formatJdHtml = formatJdHtml;
  root.highlightJdPlain = highlightJdPlain;
  root.sanitizeJdHtml = sanitizeJdHtml;
  root.renderStoredJdHtml = renderStoredJdHtml;
  root.decodeJdEntities = decodeJdEntities;
  root.restoreJdRuleLines = restoreJdRuleLines;
  root.formatJdChampionHtml = formatJdChampionHtml;
  root.selectJdChampion = selectJdChampion;
  root.classifyJdHighlightKind = classifyJdHighlightKind;
  root.decorateJdHighlightHtml = decorateJdHighlightHtml;
  root.collectSkillRangeGroups = collectSkillRangeGroups;
  root.jdHighlightColorCss = JD_HL_CSS;
  root.paintJdBody = paintJdBody;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = {
      formatJdHtml: formatJdHtml,
      highlightJdPlain: highlightJdPlain,
      sanitizeJdHtml: sanitizeJdHtml,
      renderStoredJdHtml: renderStoredJdHtml,
      decodeJdEntities: decodeJdEntities,
      restoreJdRuleLines: restoreJdRuleLines,
      formatJdChampionHtml: formatJdChampionHtml,
      selectJdChampion: selectJdChampion,
      classifyJdHighlightKind: classifyJdHighlightKind,
      decorateJdHighlightHtml: decorateJdHighlightHtml,
      collectSkillRangeGroups: collectSkillRangeGroups,
      jdHighlightColorCss: JD_HL_CSS,
      paintJdBody: paintJdBody
    };
  }
  try { installJdView(); } catch (err) {}
  try { installJdHighlightColors(); } catch (errHl) {}
})(typeof globalThis !== "undefined" ? globalThis : this);
