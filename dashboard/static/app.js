const STAGES = ["discovered", "tailoring", "navigating", "filling", "ready_for_review", "applied"];
// temporary UI override — remove when user says undo
const TEMP_APPLIED_COUNT_OVERRIDE = null;
const STATUS_COLORS = {
  discovered: "#7a828c",
  tailoring: "#e8913a",
  navigating: "#e8913a",
  filling: "#e8913a",
  resuming: "#e8913a",
  resume_ready: "#5cb8a8",
  stuck: "#e8913a",
  blocked_captcha: "#e8913a",
  ready_for_review: "#3dbf8a",
  applied: "#3dbf8a",
  cancelled: "#7a828c",
  skipped_manual: "#7a828c",
  skipped_duplicate: "#7a828c",
  skipped_contract: "#7a828c",
  skipped_easy_apply: "#7a828c",
  deleted: "#e05555",
};
/** Soft-delete reason codes → short (list/group) + long (dossier) labels. */
const DELETED_REASON_LABELS = {
  excessive_yoe: { short: "Excessive YOE", long: "Excessive experience / YOE too high" },
  citizenship_or_greencard: { short: "Citizenship / GC", long: "Citizenship / green card required" },
  clearance: { short: "Clearance", long: "Security clearance" },
  clearance_or_intel: { short: "Clearance", long: "Security clearance" },
  management_track: { short: "Management / seniority", long: "Management / seniority" },
  seniority: { short: "Management / seniority", long: "Management / seniority" },
  not_relevant: { short: "Not AI/ML/data", long: "Title / JD not AI, ML, data science, or data engineering" },
  irrelevant_title: { short: "Irrelevant title", long: "Title is clearly outside AI / ML / data roles" },
  non_us: { short: "Non-US location", long: "Non-US location" },
  non_us_location: { short: "Non-US location", long: "Non-US location" },
  staffing: { short: "Staffing agency", long: "Staffing / recruiting agency" },
  stale_listing: { short: "Stale listing", long: "Listing posted more than 15 days ago" },
  user: { short: "Skipped / deleted by you", long: "Skipped or deleted by you" },
  manual: { short: "Skipped / deleted by you", long: "Skipped or deleted by you" },
  skipped_manual: { short: "Skipped by you", long: "Skipped by you" },
  duplicate: { short: "Duplicate (merged)", long: "Duplicate — merged into another listing" },
  contract: { short: "Contract / C2C", long: "Contract / C2C" },
  easy_apply: { short: "Easy apply", long: "Easy apply / aggregator apply" },
  unresolved_apply_url: { short: "Unresolved URL", long: "Apply URL still LinkedIn / aggregator after resolve" },
  apply_resolve_failed: { short: "Unresolved URL", long: "Apply URL still LinkedIn / aggregator after resolve" },
  // Concrete dead-link reasons (link_liveness) — prefer these over vague generics.
  "dead/404": { short: "dead/404", long: "Apply/listing URL HTTP 404 — posting not found" },
  "dead/410": { short: "dead/410", long: "Apply/listing URL HTTP 410 — posting gone" },
  "closed/lever": { short: "closed/lever", long: "Lever closed posting (couldn't find / posting closed)" },
  "closed/greenhouse": { short: "closed/greenhouse", long: "Greenhouse job posting no longer available" },
  "closed/workday": { short: "closed/workday", long: "Workday job no longer available / not found" },
  "closed/ashby": { short: "closed/ashby", long: "Ashby job posting no longer available" },
  "closed/smartrecruiters": { short: "closed/smartrecruiters", long: "SmartRecruiters job posting closed / not found" },
  "closed/workable": { short: "closed/workable", long: "Workable job posting closed / not found" },
  "closed/bamboo": { short: "closed/bamboo", long: "BambooHR job posting closed / not found" },
  "closed/jazzhr": { short: "closed/jazzhr", long: "JazzHR / applytojob posting closed / not found" },
  "closed/pinpoint": { short: "closed/pinpoint", long: "Pinpoint job posting closed / not found" },
  "closed/ats": { short: "closed/ats", long: "ATS posting closed / no longer available" },
  closed_posting: { short: "closed posting", long: "Apply URL closed or dead (see status detail)" },
  dead_apply_url: { short: "dead/404", long: "Apply URL closed or dead" },
  dead_link: { short: "Dead link", long: "Dead or broken link" },
};
/** Canonical order for Deleted reason groups (empty key = No reason, last). */
const DELETED_REASON_ORDER = [
  "excessive_yoe",
  "citizenship_or_greencard",
  "clearance_or_intel",
  "management_track",
  "not_relevant",
  "irrelevant_title",
  "non_us_location",
  "staffing",
  "stale_listing",
  "contract",
  "easy_apply",
  "unresolved_apply_url",
  "duplicate",
  "repost",
  "closed_posting",
  "skipped_manual",
  "user",
  "",
];
/** Permanent always-on prune reasons hidden from Deleted UI (rematch still blocks).
 *  Keep in sync with discovery_complete.HIDDEN_FROM_DELETED_UI_REASONS — not YOE. */
const HIDDEN_FROM_DELETED_UI_REASONS = new Set([
  "management_track",
  "non_us_location",
  "stale_listing",
]);
const TERMINAL = ["applied"];
// Most urgent first - used to pick the single indicator dot a collapsed
// company group shows, and to decide which groups float to the top of
// the list (see groupPriorityStatus/render()).
const PRIORITY_ORDER = [
  "stuck", "blocked_captcha", "filling", "navigating", "tailoring", "resuming",
  "resume_ready", "ready_for_review", "discovered", "applied",
];
const ACTIVE_PROGRESS_STATUSES = new Set(["tailoring", "navigating", "filling", "resuming"]);
const IN_PROGRESS_OR_NEEDS_ATTENTION = [
  "tailoring", "navigating", "filling", "resuming", "resume_ready",
  "stuck", "blocked_captcha",
];
// Management-track / above-senior + clearly non-US locations + clearance /
// intel-agency roles — hidden from a fresh, never-touched "discovered"
// listing. New discoveries are already blocked at the source (see
// scripts/discovery_filters.py via dedup_listings.py); this catches
// anything already sitting in jobs.json from before those rules existed.
// Keep patterns in sync with discovery_filters.py. Scoped to
// status === "discovered" only — once you've engaged with a job, it must
// never disappear just because of title/location/clearance heuristics
// (real example: "Sr. Lead Machine Learning Engineer (IC)" matches "lead"
// but had real completed work behind it).
// Keep in sync with scripts/discovery_filters.py (single source of policy).
// People-managers / execs plus staff / principal / lead / architect /
// MTS / fellow / distinguished. Word-boundary "staff" does not match
// "staffing". Office of the CTO is stripped first so it is not a false
// C-level hit. Member of Technical Staff / MTS prune.
// Precision: principal ≠ "principal component"; lead ≠ "lead gen(eration)".
// OFFICE_OF_CXO_RE, SENIORITY_EXCLUDE_RE, NON_US_LOCATION_RE,
// US_LOCATION_* , CA_PROVINCE_ABBREV_RE, US_STATE_ABBREVS, NON_US_ISO2_CODES
// load from /filters_snapshot.js (generated from scripts/discovery_filters.py).
// India region heuristics — keep in sync with scripts/discovery_filters.py
// (INDIA_LOCATION_RE / INDIA_REMOTE_RE). Used for the region-aware hide of
// untouched discovered jobs and the Ops Region filter.
const INDIA_LOCATION_RE = /\b(india|bharat|karnataka|telangana|maharashtra|tamil\s+nadu|kerala|gujarat|haryana|uttar\s+pradesh|west\s+bengal|andhra\s+pradesh|rajasthan|madhya\s+pradesh|odisha|assam|jharkhand|punjab|bihar|chhattisgarh|uttarakhand|goa|bangalore|bengaluru|mumbai|bombay|delhi|new\s+delhi|hyderabad|pune|chennai|madras|kolkata|calcutta|gurgaon|gurugram|noida|ghaziabad|ahmedabad|jaipur|coimbatore|kochi|cochin|thiruvananthapuram|trivandrum|indore|bhubaneswar|vadodara|nagpur|mysuru|mysore|visakhapatnam|vizag|lucknow|chandigarh|surat|nashik|thane|\bncr\b)\b/i;
const INDIA_REMOTE_RE = /(remote[,\s/\-]*india|india[,\s/\-]*remote|india\s*\(\s*remote\s*\)|remote\s*\(\s*india\s*\)|(?:wfh|work\s+from\s+home)[,\s/\-]*india|anywhere\s+in\s+india|pan[\s\-]*india|across\s+india)/i;
const GEORGIA_COUNTRY_CITY_RE = /\b(?:tbilisi|batumi)\b/i;
// Clearance requirement language — not bare "security" / "secret" alone.
const CLEARANCE_REQUIREMENT_RE = /(\bts[\s_\/.\-]*sci\b|\btop[\s\-]*secret\b|(?<!employee\s)\bpolygraph\b|\b(?:ci|full[\s\-]*scope)[\s\-]*poly(?:graph)?\b|\b(?:q|l)[\s\-]*clearance\b|\bdoe[\s\-]*(?:q|l)\b|\bdod[\s\-]*(?:secret|top[\s\-]*secret|ts|clearance)\b|\bsecret[\s\-]*clearance\b|\bsecurity[\s\-]*clearance\b|\bactive[\s\-]*(?:ts|sci|secret|top[\s\-]*secret|security)?[\s\-]*clearance\b|\b(?:ts|secret|top[\s\-]*secret)[\s\-]*cleared\b|\bcleared[\s\-]*(?:candidate|personnel|position|role|engineer|scientist)\b|\bclearance[\s\-]*(?:required|mandatory|needed|necessary|eligibility|level|requirements?)\b|\b(?:must|require[ds]?|required|need(?:s|ed)?|possess(?:es|ing)?|hold(?:s|ing)?|obtain(?:able|ing)?|eligible\s+for|ability\s+to\s+obtain|able\s+to\s+obtain|currently\s+(?:hold|have)|have\s+an?\s+active).{0,48}clearance\b|\bclearance(?![\s:\-|*]*\bnot\b).{0,24}(?:required|mandatory|needed)\b|\bclassified\s+(?:information|environment|program|material|data|systems?|networks?|work|facility|facilities)\b|\b(?:handle|access|process|work\s+(?:with|on))\s+classified\b|\bsci[\s\-]*clearance\b|\bsap(?:\/sar)?\s+clearance\b|\bclearance\s*:\s*(?:secret|top[\s\-]*secret|ts(?:[\s_\/.\-]*sci)?|sci|public\s+trust|(?:doe[\s\-]*)?[ql]|active)\b|\bclearance\s*:.{0,48}(?:obtain|eligible|public\s+trust|secret|ts[\s_\/.\-]*sci|polygraph)\b|\bclearance[\s\-]*(?:type|level)\s*:\s*(?:secret|top[\s\-]*secret|ts(?:[\s_\/.\-]*sci)?|sci|public\s+trust|(?:doe[\s\-]*)?[ql]|active|confidential)\b|\bclearance(?:[\s\-]*(?:required(?:\s+for\s+start)?|type|level))?\s*:?\s*(?:\u2026|\.\.\.)\s*\[\s*full\s+text\b|\(\s*public\s+trust\s*\)|\bpublic\s+trust\s+clearance\b|\b(?:must|require[ds]?|required|need(?:s|ed)?|possess(?:es|ing)?|hold(?:s|ing)?|obtain(?:able|ing)?|eligible\s+for|ability\s+to\s+obtain|able\s+to\s+obtain|currently\s+(?:hold|have)|have\s+an?\s+active|maintain(?:ing)?).{0,48}public\s+trust\b|\bpublic\s+trust(?:\s+clearance)?[\s\-]*(?:required|mandatory|needed)\b)/i;
// ATS "Clearance required: No/None" / "Clearance Not Required" — stripped first.
const CLEARANCE_EXPLICITLY_NOT_REQUIRED_RE = /(\bclearance[\s\-]*(?:required|preferred|mandatory|needed)(?:\s+for\s+start)?[\s:\-|*]*(?:no|none|n\/?a)\b|\bno\s+(?:security\s+)?clearance(?:\s+is)?\s+required\b|\bdoes\s+not\s+require\s+(?:an?\s+)?(?:security\s+)?clearance\b|\b(?:an?\s+)?(?:security\s+)?clearance\s+is\s+not\s+required\b|\b(?:(?:an?\s+|the\s+)?(?:security\s+)?)?clearance[\s:\-|*]*not[\s\-]+(?:required|needed|mandatory|necessary)\b)/i;
const CLEARANCE_PREFERRED_ONLY_RE = /(\b(?:an?\s+)?(?:active\s+)?(?:secret|top[\s\-]*secret|ts(?:[\s_\/.\-]*sci)?|security)?[\s\-]*clearance\s+is\s+preferred\b|\b(?:active\s+)?(?:secret|top[\s\-]*secret|security)[\s\-]*clearance\s+preferred\b|\bclearance[\s\-]*preferred\b|\bpreferred[\s:]+(?:an?\s+)?(?:active\s+)?(?:secret|top[\s\-]*secret|ts|security)?[\s\-]*clearance\b|\b(?:a\s+plus|nice\s+to\s+have|bonus)[\s:]+(?:an?\s+)?(?:active\s+)?(?:secret|top[\s\-]*secret|security)?[\s\-]*clearance\b|\b(?:secret|top[\s\-]*secret|security)?[\s\-]*clearance\s+(?:is\s+)?(?:a\s+plus|nice\s+to\s+have|bonus)\b|\bsecurity[\s\-]*clearance\s+verification\b|\bclearance\s+verification\b)/gi;
const CLEARANCE_PUBLIC_TRUST_ONLY_RE = /(\bclearance\s*:.{0,80}?public\s+trust\b|\(\s*public\s+trust\s*\)|\bpublic\s+trust(?:\s+clearance)?\b)/gi;
const INTEL_AGENCY_COMPANY_RE = /(national\s+security\s+agency|\bnsa\b|central\s+intelligence(?:\s+agency)?|\bcia\b|defense\s+intelligence(?:\s+agency)?|\bdia\b|national\s+geospatial(?:[\s\-]+intelligence)?(?:\s+agency)?|\bnga\b|national\s+reconnaissance\s+office|\bnro\b|office\s+of\s+the\s+director\s+of\s+national\s+intelligence|\bodni\b|national\s+counterterrorism\s+center|\bnctc\b|defense\s+counterintelligence\s+and\s+security\s+agency|\bdcsa\b|intelligence\s+community\s+agency|u\.?s\.?\s+intelligence\s+community|\bic\s+agency\b)/i;
const INTEL_AGENCY_URL_RE = /(intelligencecareers\.gov|(?:^|[\.\/])nsa\.gov|(?:^|[\.\/])cia\.gov|(?:^|[\.\/])dia\.mil|(?:^|[\.\/])nga\.mil|(?:^|[\.\/])nro\.gov|(?:^|[\.\/])dni\.gov|(?:^|[\.\/])dcsa\.mil)/i;
// Canonical Open age cap. Keep in sync with scripts/discovery_filters.py
// STALE_LISTING_MAX_AGE_DAYS. Exact date_posted only; ~ fallback never counts.
const STALE_LISTING_MAX_AGE_DAYS = 15;

// Keep in sync with scripts/discovery_filters.py — YOE / citizenship / work mode.
// Inclusive keep ceiling: ymin > 5 means 6+ YOE prunes (5 stays).
const MAX_ACCEPTABLE_MIN_YOE = 5;
// Optional adjective(s) between "years of" and "experience" — keep in sync
// with scripts/discovery_filters.py (_YOE_OF_EXP).
const YOE_OF_EXP = "(?:of\\s+)?(?:\\w+\\s+){0,3}(?:experience|exp\\.?|yoe)";
const YOE_PLUS = "(?:\\\\?\\+)";
const YOE_MIN_PLUS_RE = new RegExp(
  String.raw`\b(?:minimum(?:\s+of)?|min(?:imum)?\.?|at\s+least|requires?(?:\s+a)?|must\s+have|seeking|looking\s+for|with)\s+(\d{1,2})\s*${YOE_PLUS}\s*(?:years?|yrs?\.?)\s*(?:${YOE_OF_EXP})?\b`,
  "gi"
);
const YOE_YEARS_PLUS_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}\s*(?:years?|yrs?\.?)\s*${YOE_OF_EXP}\b`,
  "gi"
);
const YOE_YEARS_EXPERIENCE_RE = new RegExp(
  String.raw`\b(?:minimum(?:\s+of)?|min(?:imum)?\.?|at\s+least|requires?(?:\s+a)?|must\s+have|seeking|with)\s+(\d{1,2})\s*(?:years?|yrs?\.?)\s*${YOE_OF_EXP}\b`,
  "gi"
);
const YOE_PLAIN_YEARS_EXP_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*(?:years?|yrs?\.?)\s*${YOE_OF_EXP}\b`,
  "gi"
);
const YOE_RANGE_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*(?:\\?[-–—]|to)\s*(\d{1,2})\s*(?:\+)?\s*(?:years?|yrs?\.?)\s*(?:${YOE_OF_EXP})?\b`,
  "gi"
);
// "3+2 years" / "5+2 years of experience" — min+span or min+max. Floor only.
const YOE_PLUS_ADDEND_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}\s*\d{1,2}\s*(?:years?|yrs?\.?)\s*(?:${YOE_OF_EXP})?\b`,
  "gi"
);
const YOE_LABEL_RE = /\b(?:yoe|years?\s+of\s+experience|years?\s+experience)\s*[:=]\s*(\d{1,2})\s*\+?/gi;
const YOE_TENURE_BEFORE_RE = /(?:(?:more|over)\s+than|(?:nearly|almost|approximately|around|about)|(?:for|with)\s+(?:over|more\s+than)|(?:founded|established|celebrating)|(?:company|holding|firm|business|organization|leader|provider)(?:\s+\w+){0,4}\s+with|(?:our\s+team\s+has|we\s+have)|(?:preferred\s+qualifications?|nice\s+to\s+have)\s*:)\s*$/i;
const YOE_SOFT_BEFORE_RE = /(?:~|\b(?:preferred|desired|ideally|optional|bonus)\b|\bideal(?:ly)?(?:\s+candidate)?\b|\bnice\s+to\s+have\b|\ba\s+plus\b|\bexcited\s+if\s+you\s+have\b|\bwe(?:['’]re|\s+are)\s+excited\s+if\b)[\s\S]{0,100}$/i;
const YOE_SOFT_AFTER_RE = /^\s*(?:is\s+)?(?:preferred|desired|a\s+plus|nice\s+to\s+have|bonus)\b/i;
// Tier-2 YOE display fallback — prefer recall; keep in sync with discovery_filters.py
const YOE_FB_WORD = String.raw`[\w/+&.,'-]+`;
const YOE_FB_EXP = "(?:experience|exper(?:ience)?|exp\\.?|yoe)";
const YOE_FB_CTX = "(?:experience|exper(?:ience)?|exp\\.?|yoe|engineering|software|development|industry|professional|relevant|work(?:ing)?|ml|ai|data)";
const YOE_FALLBACK_YEARS_OF_WORDS_EXP_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}?\s*(?:years?|yrs?\.?)\s+(?:of\s+)?(?:${YOE_FB_WORD}\s+){0,8}${YOE_FB_EXP}\b`,
  "gi"
);
const YOE_FALLBACK_YEARS_APOS_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}?\s*years?'\s*(?:of\s+)?${YOE_FB_EXP}\b`,
  "gi"
);
const YOE_FALLBACK_YEARS_NEAR_EXP_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}?\s*(?:years?|yrs?\.?)\b(?:(?!\b(?:years?|yrs?\.?)\b)[\s\S]){0,80}?\b${YOE_FB_EXP}\b`,
  "gi"
);
const YOE_FALLBACK_YEARS_PLUS_CTX_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}\s*(?:years?|yrs?\.?)\b(?:(?!\b(?:years?|yrs?\.?)\b)[\s\S]){0,60}?\b${YOE_FB_CTX}\b`,
  "gi"
);
const YOE_FALLBACK_AT_LEAST_RE = new RegExp(
  String.raw`\b(?:minimum(?:\s+of)?|min(?:imum)?\.?|at\s+least)\s+(\d{1,2})\s*${YOE_PLUS}?\s*(?:years?|yrs?\.?)\s+(?:of\s+)?(?:${YOE_FB_WORD}\s+){0,8}${YOE_FB_CTX}\b`,
  "gi"
);
const YOE_FALLBACK_YEARS_MINIMUM_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}?\s*(?:years?|yrs?\.?)\s+minimum\b(?!\s+age\b)(?:\s+(?:of\s+)?${YOE_FB_CTX})?`,
  "gi"
);
const YOE_FALLBACK_EXP_LABEL_RE = new RegExp(
  String.raw`\b${YOE_FB_EXP}\s*(?:required)?\s*[:=]\s*(\d{1,2})\s*${YOE_PLUS}?\s*(?:years?|yrs?\.?|yoe)?\b`,
  "gi"
);
const YOE_FALLBACK_YOE_ABBREV_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}?\s*yoe\b`,
  "gi"
);
const YOE_FALLBACK_RANGE_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*(?:\\?[-–—]|to)\s*(\d{1,2})\s*(?:\+)?\s*(?:years?|yrs?\.?)\s+(?:of\s+)?(?:${YOE_FB_WORD}\s+){0,8}${YOE_FB_EXP}\b`,
  "gi"
);
const YOE_FALLBACK_IN_ROLE_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}\s*(?:years?|yrs?\.?)\s+(?:in|as)\s+(?:an?\s+|the\s+)?(?:${YOE_FB_WORD}\s+){0,8}(?:role|position|capacity|job|engineer|scientist|analyst)\b`,
  "gi"
);
const YOE_FALLBACK_WORKING_AS_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}\s*(?:years?|yrs?\.?)\s+(?:working\s+)?(?:as|as\s+an?)\s+`,
  "gi"
);
const YOE_FALLBACK_YEARS_IN_FIELD_RE = new RegExp(
  String.raw`\b(\d{1,2})\s*${YOE_PLUS}\s*(?:years?|yrs?\.?)\s+in\s+(?:${YOE_FB_WORD}\s+){0,6}(?:engineering|science|analytics|development|software|data|ml|ai)\b`,
  "gi"
);
const CITIZENSHIP_OR_GC_REQUIREMENT_RE = /(\b(?:u\.?s\.?|us|united\s+states)\s+citizens?\s+only\b|\bonly\s+(?:u\.?s\.?|us|united\s+states)\s+citizens?\b|\b(?:u\.?s\.?|us|united\s+states)\s+citizenship\s+required\b|\bmust\s+be\s+(?:a\s+)?(?:u\.?s\.?|us|united\s+states)\s+citizen\b|\brequire[sd]?\s+(?:u\.?s\.?|us|united\s+states)\s+citizenship\b|\bcitizenship\s*(?:requirement|:)\s*(?:u\.?s\.?|us|united\s+states)\b|\bgreen\s*card\s+required\b|\bmust\s+(?:have|hold|possess)\s+(?:a\s+)?green\s*card\b|\brequire[sd]?\s+(?:a\s+)?green\s*card\b|\bmust\s+be\s+(?:a\s+)?(?:permanent\s+resident|lawful\s+permanent\s+resident)\b|\b(?:permanent\s+resident|lawful\s+permanent\s+resident)\s+(?:status\s+)?required\b|\bonly\s+(?:u\.?s\.?|us)\s+(?:citizens?|permanent\s+residents?)\b|\bgreen\s*card\s+holders?\s+only\b|\bonly\s+green\s*card\s+holders?\b|\bgreen\s*cards?\s+only\b|\b(?:u\.?s\.?|us|united\s+states)\s+citizens?\s+(?:and|or)\s+(?:green\s*card(?:\s+holders?)?|permanent\s+residents?|gc)\s+only\b|\busc\s*(?:and|&|\/)\s*gc\s+only\b(?!\s+(?:is\s+)?preferred)|\bgc\s*(?:and|&|\/)\s*usc\s+only\b(?!\s+(?:is\s+)?preferred)|\busc\s*\/\s*gc\s+only\b(?!\s+(?:is\s+)?preferred)|\bgc\s*\/\s*usc\s+only\b(?!\s+(?:is\s+)?preferred)|\busc\s*(?:and|&|\/)\s*gc\b(?!\s+(?:is\s+)?preferred)(?!\s+(?:or|\/)\s*(?:h-?1b|ead|opt|tn|sponsor))|\bgc\s*(?:and|&|\/)\s*usc\b(?!\s+(?:is\s+)?preferred)(?!\s+(?:or|\/)\s*(?:h-?1b|ead|opt|tn|sponsor))|\busc\s*\/\s*gc\b(?!\s+(?:is\s+)?preferred)(?!\s+(?:or|\/)\s*(?:h-?1b|ead|opt|tn|sponsor))|\bgc\s*\/\s*usc\b(?!\s+(?:is\s+)?preferred)(?!\s+(?:or|\/)\s*(?:h-?1b|ead|opt|tn|sponsor))|\bvisa\s*:\s*usc(?:\s*(?:and|&|\/)\s*gc)?\s+only\b(?!\s+(?:is\s+)?preferred))/i;
const NO_VISA_SPONSORSHIP_RE = /(\bno\s+(?:visa\s+|h-?1b\s+|immigration\s+)?sponsorship\b|\bno\s+sponsorship\s+for\s+work\s+auth(?:orization)?\b|\bwithout\s+(?:(?:the\s+)?(?:need\s+for\s+)?)?(?:employer\s+|company\s+)?(?:visa\s+|h-?1b\s+|immigration\s+)?sponsorship\b|\b(?:does|do|will|can)\s+not\s+sponsor\b|\b(?:does|do)\s+not\s+provide\s+(?:visa\s+|h-?1b\s+|immigration\s+)?sponsorship\b|\b(?:will|does|do)\s+not\s+provide\s+support\s+for\s+or\s+sponsor\b|\b(?:will|does|do)\s+not\s+(?:provide\s+)?(?:support\s+for\s+)?sponsor(?:ing)?\s+work\s+auth(?:orization)?\b|\bunable\s+to\s+sponsor\b|\bcannot\s+sponsor\b|\bnot\s+(?:able|willing)\s+to\s+sponsor\b|\bno\s+(?:visa\s+)?sponsor(?:ship)?\s+(?:available|provided|offered)\b|\bsponsorship\s+(?:is\s+)?(?:not\s+available|unavailable)\b)/i;
const SPONSORS_VISA_RE = /(\bwe\s+(?:do\s+)?sponsor(?:s)?\s+(?:h-?1b|visas?|work\s+visas?)?\b|\b(?:company|employer)\s+sponsors?\s+(?:h-?1b|visas?)\b|\b(?:visa|h-?1b|immigration)\s+sponsorship\s+(?:is\s+)?(?:available|provided|offered|ok|okay)\b|\bh-?1b\s+sponsorship\b|\b(?:will|can|may)\s+sponsor(?:\s+(?:h-?1b|visas?|work\s+visas?))?\b|\bsponsorship\s+(?:is\s+)?(?:available|provided|offered)\b|\bopen\s+to\s+(?:visa|h-?1b|immigration)\s+sponsorship\b|\bprovides?\s+(?:visa|h-?1b)\s+sponsorship\b)/i;
const US_PERSON_PREFERRED_ONLY_RE = /(\b(?:u\.?s\.?|us)\s+persons?(?:\s+status)?\s+(?:is\s+)?preferred\b|\bpreferred[\s:]+(?:a\s+)?(?:u\.?s\.?|us)\s+person(?:\s+status)?\b)/gi;
const US_PERSON_IF_EXPORT_BOILERPLATE_RE = /\bif\s+access\s+to\s+export[\s\-]?controlled\b[\s\S]{0,280}?\bis\s+required\b/gi;
const US_PERSON_REQUIRED_RE = /(\b(?:u\.?s\.?|us)\s+persons?(?:\s+status)?\s+(?:is\s+)?required\b|\brequire[sd]?\s+(?:a\s+)?(?:u\.?s\.?|us)\s+person(?:\s+status)?\b|\bmust\s+be\s+(?:a\s+)?(?:u\.?s\.?|us)\s+person\b|\bonly\s+(?:u\.?s\.?|us)\s+persons?\b|\b(?:u\.?s\.?|us)\s+persons?\s+only\b|\b(?:u\.?s\.?|us)\s+person(?:\s+status)?\s*,?\s*and\s*\/?\s*or\s+citizenship\s+status\b|\bcontingent\s+upon\b.{0,160}?\b(?:u\.?s\.?|us)\s+person(?:\s+status)?\b|\bverif(?:y|ying|ication\s+of)\b.{0,100}?\b(?:u\.?s\.?|us)\s+person(?:\s+status)?\b|\bitar\s+requirements?\b|\bitar[\s\-]controlled\b|\bsubject\s+to\s+itar\b|\bitar\b.{0,48}(?:required|restricted|compliance)\b|\b(?:requires?|requiring|needs?|needing|must\s+have)\s+access\s+to\s+(?:u\.?s\.?\s+)?export[\s\-]?controlled\b|\baccess(?:es|ing)?(?:\s+to)?\s+export[\s\-]?controlled\s+(?:data|information|items?|material|technology|source)\b)/i;
/** Visibility-only visa/work-auth phrases (does not prune). */
const JD_VISA_VISIBILITY_RE = /(\b(?:h-?1-?b|h1b)s?\b|\b(?:stem\s+)?opt\b|\bcpt\b|\bead\b|\btn(?:\s+visa)?\b|\bl-?1(?:[ab])?\b|\bo-?1\b|\busc\b|\bgc\b|\bgreen\s*cards?\b|\b(?:u\.?s\.?|us|united\s+states)\s+citizens?\b|\b(?:u\.?s\.?|us)\s+persons?\b|\bitar\b|\bexport[\s\-]?controlled\b|\btop[\s\-]*secret\b|\bts[\s_\/.\-]*sci\b|\bcitizens?\s+only\b|\bcitizenship\b|\bvisas?\b|\b(?:visa\s+|h-?1b\s+|immigration\s+)?sponsorship\b|\bsponsors?(?:\s+(?:h-?1b|visas?|work\s+visas?))?\b|\bwork[\s-]?auth(?:orization)?\b|\bwork[\s-]?visas?\b|\bpermanent\s+residents?\b)/i;
const WORK_MODE_HYBRID_RE = /(\bhybrid\b|#?\s*LI[\s\-]?Hybrid\b|\bremote\s+and\s+(?:in[\s\-]?office|on[\s\-]?site|onsite)\b|\b(?:in[\s\-]?office|on[\s\-]?site|onsite)\s+and\s+remote\b|\b\d+\s*(?:days?|x)\s+(?:a|per)\s+week\s+in\s+(?:the\s+)?(?:office|on[\s\-]?site)\b|\b(?:partially|part[\s\-]?time)\s+remote\b)/i;
const WORK_MODE_REMOTE_RE = /(\bfully\s+remote\b|\bremote[\s\-]?first\b|\bwork\s+from\s+home\b|\bwfh\b|#?\s*LI[\s\-]?Remote\b|\bremote\b)/i;
const WORK_MODE_ONSITE_RE = /(\bon[\s\-]?site\b|\bonsite\b|\bin[\s\-]?person\b|\bin[\s\-]?office\b|\bmust\s+relocate\b|\brelocation\s+required\b|\bon[\s\-]?campus\b|#?\s*LI[\s\-]?Onsite\b)/i;
const WORK_MODE_FALLBACK_HYBRID_RE = /(\bhybrid[\s\-]?(?:preferred|ok|okay|available|possible|friendly|role|position)\b|\bopen\s+to\s+hybrid\b|\bflexible\s+(?:work\s+)?(?:arrangement|location|schedule)\b|\bflex(?:ible)?\s+work\b|\bmix\s+of\s+(?:remote|office|on[\s\-]?site|onsite|in[\s\-]?office)\b|\b\d+\s*(?:[-–—]\s*\d+\s+)?days?\s+(?:a|per)\s+week\s+(?:in|at|from)\s+(?:the\s+)?(?:office|hq|headquarters)\b)/i;
const WORK_MODE_FALLBACK_REMOTE_RE = /(\bopen\s+to\s+remote\b|\bremote[\s\-]?(?:ok|okay|friendly|preferred|available|possible|optional)\b|\boptional(?:ly)?\s+remote\b|\bwork\s+remotely\b|\bcan\s+be\s+remote\b|\bdistributed\s+team\b|\bwork\s+from\s+anywhere\b|\btelecommute\b|\btelework\b|\bremotely\b|\banywhere\s+in\s+(?:the\s+)?(?:u\.?s\.?|united\s+states)\b)/i;
const WORK_MODE_FALLBACK_ONSITE_RE = /(\boffice[\s\-]?based\b|\bheadquarters[\s\-]?based\b|\bhq[\s\-]?based\b|\bcome\s+into\s+(?:the\s+)?office\b|\bin\s+our\s+(?:offices?|hq|headquarters)\b|\bnot\s+remote\b|\bno\s+remote\b|\bon[\s\-]?site\s+only\b|\breport(?:ing)?\s+to\s+(?:the\s+)?(?:office|hq)\b|\boffice\s+presence\s+required\b)/i;

// Salary (UI only) — keep in sync with scripts/discovery_filters.py
const SAL_NUM_COMMA = String.raw`\d{1,3}(?:,\d{3})+`;
const SAL_NUM_K = String.raw`\d{2,3}(?:\.\d{1,2})?\s*[kK]`;
const SAL_NUM_PLAIN = String.raw`\d{5,7}`;
const SAL_NUM = `(?:${SAL_NUM_COMMA}|${SAL_NUM_K}|${SAL_NUM_PLAIN})`;
const SAL_CUR = String.raw`(?:\$|USD\s+)`;
const SAL_AMOUNT = `(?:${SAL_CUR}\\s*)?${SAL_NUM}`;
const SAL_SEP = String.raw`(?:\s*[-–—]\s*|\s+to\s+)`;
const SALARY_KW = String.raw`(?:salary|compensation|compensat(?:ed|ion)?|base(?:\s+pay|\s+salary)?|pay|ote|total\s+comp(?:ensation)?|\btc\b|remuneration|wages?)`;
const SALARY_RANGE_RE = new RegExp(`(${SAL_AMOUNT})${SAL_SEP}(${SAL_AMOUNT})`, "gi");
const SALARY_LABEL_RE = new RegExp(
  String.raw`\b${SALARY_KW}\s*(?:range|band|expectation)?\s*[:=]?\s*(${SAL_AMOUNT})(?:${SAL_SEP}(${SAL_AMOUNT}))?`,
  "gi"
);
const SALARY_DOLLAR_SINGLE_RE = new RegExp(`(?:${SAL_CUR}\\s*)(${SAL_NUM})\\b`, "gi");
const SALARY_FALLBACK_UP_TO_RE = new RegExp(
  String.raw`\b(?:up\s+to|as\s+high\s+as|capped\s+at|max(?:imum)?(?:\s+of)?)\s+(${SAL_AMOUNT})\b`,
  "gi"
);
const SALARY_FALLBACK_FROM_RE = new RegExp(
  String.raw`\b(?:starting\s+at|from|at\s+least|minimum(?:\s+of)?)\s+(${SAL_AMOUNT})\b`,
  "gi"
);
const SALARY_FALLBACK_NEAR_KW_RE = new RegExp(
  `(?:${SALARY_KW})[\\s\\S]{0,48}?(${SAL_AMOUNT})(?:${SAL_SEP}(${SAL_AMOUNT}))?|(${SAL_AMOUNT})(?:${SAL_SEP}(${SAL_AMOUNT}))?[\\s\\S]{0,48}?(?:${SALARY_KW})`,
  "gi"
);
const SALARY_FALLBACK_BARE_K_RANGE_RE = new RegExp(
  String.raw`\b(\d{2,3}(?:\.\d{1,2})?\s*[kK])${SAL_SEP}(\d{2,3}(?:\.\d{1,2})?\s*[kK])\b`,
  "gi"
);
const SALARY_HOURLY_AFTER_RE = /^\s*(?:\/|\s)*(?:hr|hrs|hour|hours|hourly)\b|^\s*per\s+hour\b|^\s*an\s+hour\b|^\s*p\/?h\b/i;
const SALARY_HOURLY_BEFORE_RE = /(?:hourly|per[\s\-]?hour|\/hr|\/hour)\s*$/i;
const SALARY_FUNDING_AMOUNT_RE = /(?:\$|USD\s*)?\s*\d+(?:\.\d+)?\s*[mMbB]\b|(?:\$|USD\s*)?\s*\d[\d,]*(?:\.\d+)?\s*(?:million|billion)\b/i;
const SALARY_FUNDING_CTX_RE = /\b(?:series\s+[a-z]|raised|funding\s+round|valuation|seed\s+round|venture|invest(?:ed|ment)|arr\b|revenue\s+of)\b/i;
const SALARY_MIN_ANNUAL = 20000;
const SALARY_MAX_ANNUAL = 1000000;

function parseSalaryAmount(raw) {
  let s = String(raw || "").trim();
  if (!s) return null;
  s = s.replace(/^(?:\$|USD)\s*/i, "").replace(/,/g, "").replace(/\s+/g, "");
  if (!s) return null;
  if (/[kK]$/.test(s)) {
    const n = parseFloat(s.slice(0, -1));
    return Number.isFinite(n) ? Math.round(n * 1000) : null;
  }
  if (/[mMbB]$/.test(s)) return null;
  const n = parseFloat(s);
  return Number.isFinite(n) ? Math.round(n) : null;
}

function salarySane(n) {
  return n != null && n >= SALARY_MIN_ANNUAL && n <= SALARY_MAX_ANNUAL;
}

function salaryIsHourly(blob, start, end) {
  const pre = blob.slice(Math.max(0, start - 24), start);
  const post = blob.slice(end, Math.min(blob.length, end + 24));
  return SALARY_HOURLY_BEFORE_RE.test(pre) || SALARY_HOURLY_AFTER_RE.test(post);
}

function salaryIsFundingNoise(blob, start, end) {
  const window = blob.slice(Math.max(0, start - 40), Math.min(blob.length, end + 40));
  return SALARY_FUNDING_AMOUNT_RE.test(window) || SALARY_FUNDING_CTX_RE.test(window);
}

function salaryPairFromAmounts(aRaw, bRaw) {
  const a = aRaw ? parseSalaryAmount(aRaw) : null;
  const b = bRaw ? parseSalaryAmount(bRaw) : null;
  if (!salarySane(a) && !salarySane(b)) return null;
  if (salarySane(a) && salarySane(b)) {
    return { min: Math.min(a, b), max: Math.max(a, b), period: "year" };
  }
  return { min: salarySane(a) ? a : b, max: null, period: "year" };
}

function salaryBlob(text, title, description) {
  return [text, title, description].filter(Boolean).map(x => String(x || "")).join(" ");
}

// Shared scanner for the strict + fallback salary extractors. Each spec runs
// one regex over `blob` and, for every match that survives the shared
// hourly/funding-noise filters, builds a {min,max,period} pair via
// `amounts(m)` → salaryPairFromAmounts. Per-spec knobs preserve the small
// behavioral differences between the two extractors:
//   - gate(m): extra guard run *before* the noise filters (strict range only)
//   - skipInSpan: skip matches that fall inside an already-recorded range span
//   - trackSpan: "always" | "ifMax" — record this match's span (used to
//     suppress overlapping single-dollar matches after ranges).
// Candidate ordering is preserved, so the ranged-first result is identical.
function extractSalaryScan(blob, specs) {
  if (!blob.trim()) return null;
  const candidates = [];
  const rangeSpans = [];
  let m;
  for (const { re, amounts, gate, skipInSpan, trackSpan } of specs) {
    re.lastIndex = 0;
    while ((m = re.exec(blob)) !== null) {
      const start = m.index;
      const end = m.index + m[0].length;
      if (skipInSpan && rangeSpans.some(([rs, rEnd]) => rs <= start && start < rEnd)) continue;
      if (gate && !gate(m)) continue;
      if (salaryIsHourly(blob, start, end)) continue;
      if (salaryIsFundingNoise(blob, start, end)) continue;
      const [aRaw, bRaw] = amounts(m);
      const pair = salaryPairFromAmounts(aRaw, bRaw);
      if (pair) {
        candidates.push(pair);
        if (trackSpan === "always" || (trackSpan === "ifMax" && bRaw)) {
          rangeSpans.push([start, end]);
        }
      }
    }
  }
  if (!candidates.length) return null;
  const ranged = candidates.filter(c => c.max != null);
  return ranged.length ? ranged[0] : candidates[0];
}

function extractSalary(text, title, description) {
  return extractSalaryScan(salaryBlob(text, title, description), [
    { re: SALARY_LABEL_RE, amounts: (m) => [m[1], m[2]], trackSpan: "ifMax" },
    {
      re: SALARY_RANGE_RE,
      amounts: (m) => [m[1], m[2]],
      trackSpan: "always",
      gate: (m) => {
        const aRaw = m[1];
        const bRaw = m[2];
        const hasCur = /(?:\$|USD)/i.test(aRaw) || /(?:\$|USD)/i.test(bRaw);
        const bothKOrPlain = /(?:[kK]|\d{5,7})/.test(aRaw) && /(?:[kK]|\d{5,7})/.test(bRaw);
        return hasCur || bothKOrPlain;
      },
    },
    { re: SALARY_DOLLAR_SINGLE_RE, amounts: (m) => [m[1], null], skipInSpan: true },
  ]);
}

function extractSalaryFallback(text, title, description) {
  if (extractSalary(text, title, description) != null) return null;
  return extractSalaryScan(salaryBlob(text, title, description), [
    { re: SALARY_FALLBACK_NEAR_KW_RE, amounts: (m) => [m[1] || m[3], m[2] || m[4]] },
    { re: SALARY_FALLBACK_UP_TO_RE, amounts: (m) => [m[1], null] },
    { re: SALARY_FALLBACK_FROM_RE, amounts: (m) => [m[1], null] },
    { re: SALARY_FALLBACK_BARE_K_RANGE_RE, amounts: (m) => [m[1], m[2]] },
  ]);
}

function foldAccents(s) {
  try {
    return String(s).normalize("NFKD").replace(/\p{M}/gu, "");
  } catch {
    return String(s);
  }
}

function isExcludedTitle(title) {
  const t = String(title || "").replace(OFFICE_OF_CXO_RE, " ");
  return SENIORITY_EXCLUDE_RE.test(t);
}

function indiaAdminCodeLocation(loc) {
  const codes = typeof INDIA_ADMIN_CODES !== "undefined" ? INDIA_ADMIN_CODES : null;
  if (!codes) return false;
  const parts = String(loc || "").split(",").map((p) => p.trim()).filter(Boolean);
  if (parts.length < 2 || !/^[A-Za-z]{2}$/.test(parts[parts.length - 1])) return false;
  if (parts[parts.length - 1].toUpperCase() !== "IN") return false;
  // Any 2-letter code plus IN ("KA, IN", "UL, IN"), not "Indianapolis, IN".
  void codes;
  return parts.slice(0, -1).every((h) => /^[A-Za-z]{2}$/.test(h));
}

function workmodeInTail(loc) {
  const parts = String(loc || "").split(",").map((p) => p.trim()).filter(Boolean);
  if (parts.length !== 2 || !/^[A-Za-z]{2}$/.test(parts[1])) return false;
  if (parts[1].toUpperCase() !== "IN") return false;
  return /^(?:remote(?:\s+job)?|hybrid|on[\s-]?site|onsite|in[\s-]?person|in[\s-]?office|wfh|work\s+from\s+home)$/i.test(parts[0]);
}

function isClearlyNonUsLocation(location) {
  const loc = foldAccents(location || "").trim();
  if (!loc) return false; // undetermined — keep
  if (GEORGIA_COUNTRY_CITY_RE.test(loc)
      && !/\b(?:GA|USA|US|U\.S\.A?\.?|United\s+States)\b/i.test(loc)) return true;
  const parts = loc.split(",").map((p) => p.trim());
  const tail = parts.length >= 2 && /^[A-Za-z]{2}$/.test(parts[parts.length - 1])
    ? parts[parts.length - 1]
    : null;
  if (tail) {
    const code = tail.toLowerCase();
    if (["us", "pr", "vi", "gu"].includes(code)) return false;
    if (NON_US_ISO2_CODES.has(code)) {
      const head = parts.slice(0, -1).join(", ");
      const collidesWithState = US_STATE_ABBREVS.has(tail.toUpperCase());
      // Unambiguous codes (my, gb, sg, …) decide alone; codes that double as
      // state abbreviations need the lowercase ATS spelling plus corroboration,
      // so "Dublin, CA" and "Indianapolis, IN" stay US.
      let decisive = !collidesWithState || (
        tail === code
        && (parts.length >= 3 || NON_US_LOCATION_RE.test(head))
      );
      // ATS dumps often append uppercase ISO-2 "CA" after spelling out
      // Canada ("Markham, Ontario, Canada, CA"). Not ambiguous Markham, CA.
      if (!decisive && code === "ca" && /\bcanada\b/i.test(head)) {
        decisive = true;
      }
      if (decisive && !US_LOCATION_STRONG_RE.test(head)) return true;
    }
  }
  if (isIndiaLocation(loc) && !US_LOCATION_STRONG_RE.test(loc)) return true;
  if (workmodeInTail(loc)) return false;
  if (US_LOCATION_RE.test(loc)) return false;
  // Canadian province abbrevs after US state check (Hamilton OH stays US).
  if (CA_PROVINCE_ABBREV_RE.test(loc) && !US_LOCATION_STRONG_RE.test(loc)) return true;
  return NON_US_LOCATION_RE.test(loc);
}

// True when the location clearly indicates India or remote-India. Mirrors
// scripts/discovery_filters.py is_india_location.
function isIndiaLocation(location) {
  const loc = foldAccents(location || "").trim();
  if (!loc) return false;
  if (indiaAdminCodeLocation(loc)) return true;
  const parts = loc.split(",").map((p) => p.trim());
  const tail = parts.length >= 2 && /^[A-Za-z]{2}$/.test(parts[parts.length - 1])
    ? parts[parts.length - 1]
    : null;
  if (tail && tail.toLowerCase() === "in") {
    const head = parts.slice(0, -1).join(", ");
    const decisive = tail === "in" && (
      parts.length >= 3
      || NON_US_LOCATION_RE.test(head)
      || INDIA_LOCATION_RE.test(head)
    );
    if (decisive && !US_LOCATION_STRONG_RE.test(head)) return true;
  }
  if (INDIA_REMOTE_RE.test(loc)) return true;
  return INDIA_LOCATION_RE.test(loc);
}

// True when a location is kept under the enabled regions (["us"], ["india"],
// or both). Mirrors scripts/discovery_filters.py location_matches_regions.
function locationMatchesRegions(location, regions) {
  const regs = Array.isArray(regions) ? regions : ["us"];
  if (!regs.length) return false;
  if (regs.includes("us") && !isClearlyNonUsLocation(location)) return true;
  if (regs.includes("india") && isIndiaLocation(location)) return true;
  return false;
}

// Best-effort region tag for a location: "india" | "us" | "unknown".
function regionForLocation(location) {
  if (isIndiaLocation(location)) return "india";
  const loc = (location || "").trim();
  if (!loc) return "unknown";
  if (workmodeInTail(loc)) return "unknown";
  if (!isClearlyNonUsLocation(location) && US_LOCATION_RE.test(foldAccents(loc))) {
    return "us";
  }
  return "unknown";
}

// Enabled discovery regions (US default, India opt-in). Populated from the
// discovery settings fetch; defaults to US-only so behavior matches today
// until settings load.
let enabledRegions = ["us"];
function getEnabledRegions() {
  return Array.isArray(enabledRegions) && enabledRegions.length
    ? enabledRegions
    : ["us"];
}

// Sync enabledRegions from a discovery-status/settings payload
// (discover_us / discover_india). Defaults to US-only when unknown. Returns
// true when the effective region set changed (so callers can re-render).
function updateEnabledRegionsFromDiscovery(disc) {
  const us = disc ? disc.discover_us !== false : true;
  const india = disc ? disc.discover_india === true : false;
  const regs = [];
  if (us) regs.push("us");
  if (india) regs.push("india");
  const next = regs.length ? regs : ["us"];
  const changed = next.join(",") !== getEnabledRegions().join(",");
  enabledRegions = next;
  return changed;
}

// Region filter for the active list only: "" (All) | "us" | "india".
// Prefers the stamped job.region, else derives from location. Kept in sync
// with scripts/discovery_filters.py region_for_location.
// Open: US-only when India discovery is off; All regions when discover_india is on.
function defaultOpenRegionFilter() {
  // Fresh load is no filter unless a saved favorite says otherwise.
  return "";
}

let regionFilter = defaultOpenRegionFilter();
let hideClearanceFilter = false;
let hideYoe6Filter = false;
let hideCitizenshipFilter = false;
let hideManagementFilter = false;
let hideNonUsFilter = false;
let hideNonFtFilter = false;
let hideAppliedCoFilter = false;

function fitFlag(v) {
  return v === true || v === 1 || v === "1" || v === "true" || v === "on";
}

function appliedCompanyMap() {
  const map = {};
  const list = typeof jobs !== "undefined" && Array.isArray(jobs) ? jobs : [];
  for (const job of list) {
    if (!job || job.status !== "applied") continue;
    const key = typeof FitFilters !== "undefined"
      ? FitFilters.normCo(job.company)
      : String(job.company || "").trim().toLowerCase();
    if (key) map[key] = true;
  }
  return map;
}

/** True when a stamped/tag value is marked approximate with a leading ~. */
function stampedApproxPrefix(v) {
  return typeof v === "string" && v.trim().startsWith("~");
}

/** Criterion filters keep missing and ~approx metrics; explicit mismatches fail.
 *  Exception: work-mode is categorical (see jobMatchesWorkModeFilter). */
function listFilterUnsurePasses(unknown, approx) {
  return !!(unknown || approx);
}

function jobMatchesRegion(j) {
  if (!regionFilter) return true;
  const stamped = j && j.region != null ? String(j.region).trim() : "";
  const loc = j && j.location != null ? String(j.location).trim() : "";
  if (stampedApproxPrefix(stamped) || stampedApproxPrefix(loc)) return true;
  if (typeof jobMatchesCatalogRegion === "function") {
    return jobMatchesCatalogRegion(j, regionFilter);
  }
  if (stamped === "us" || stamped === "india") return stamped === regionFilter;
  if (!loc) return true;
  const r = regionForLocation(loc);
  if (r === regionFilter) return true;
  if (r === "us" || r === "india") return false;
  if (regionFilter === "us") return !isClearlyNonUsLocation(loc);
  if (regionFilter === "india") return isIndiaLocation(loc) || !isClearlyNonUsLocation(loc);
  return false;
}

function isIntelAgencyEmployer(company, url) {
  const co = (company || "").trim();
  if (co && INTEL_AGENCY_COMPANY_RE.test(co)) return true;
  const u = (url || "").trim();
  if (u && INTEL_AGENCY_URL_RE.test(u)) return true;
  return false;
}

function requiresSecurityClearance({ title, company, location, description, url } = {}) {
  if (isIntelAgencyEmployer(company, url)) return true;
  const blob = [title, company, location, description].map(x => x || "").join(" ");
  if (!blob.trim()) return false;
  const cleaned = blob
    .replace(CLEARANCE_EXPLICITLY_NOT_REQUIRED_RE, " ")
    .replace(CLEARANCE_PREFERRED_ONLY_RE, " ")
    .replace(CLEARANCE_PUBLIC_TRUST_ONLY_RE, " ");
  return CLEARANCE_REQUIREMENT_RE.test(cleaned);
}

function jobRequiresClearance(job) {
  return requiresSecurityClearance({
    title: job.title,
    company: job.company,
    location: job.location,
    description: job.job_description,
    url: job.apply_url || job.job_url || "",
  });
}

// Shared body for the strict + fallback YOE extractors: identical logic that
// differs only by the range regex and the single-value regex set. `rangeRe`
// seeds min-years-from-ranges (and their spans); each regex in `singleRes` is
// then scanned for a single min value outside those spans. Tenure phrases are
// always skipped. Kept in lock-step with the Python policy module.
function extractMinRequiredYoeWith(text, title, description, rangeRe, singleRes) {
  let blob = [text, title, description].filter(Boolean).map(x => String(x || "")).join(" ");
  if (!blob.trim()) return null;
  blob = blob.replace(/\\\+/g, "+").replace(/\\-/g, "-");
  const isSoft = (start, end) => {
    if (YOE_TENURE_BEFORE_RE.test(blob.slice(Math.max(0, start - 64), start))) return true;
    if (YOE_SOFT_BEFORE_RE.test(blob.slice(Math.max(0, start - 100), start))) return true;
    if (end != null && YOE_SOFT_AFTER_RE.test(blob.slice(end, end + 48))) return true;
    if (yoeMatchIsEducationEquivalent(blob, start, end)) return true;
    return false;
  };
  const mins = [];
  const rangeSpans = [];
  let m;
  rangeRe.lastIndex = 0;
  while ((m = rangeRe.exec(blob)) !== null) {
    if (isSoft(m.index, m.index + m[0].length)) continue;
    const lo = parseInt(m[1], 10);
    const hi = parseInt(m[2], 10);
    mins.push(Math.min(lo, hi));
    rangeSpans.push([m.index, m.index + m[0].length]);
  }
  const inRangeSpan = (start) => rangeSpans.some(([rs, re]) => rs <= start && start < re);
  if (typeof YOE_PLUS_ADDEND_RE !== "undefined") {
    YOE_PLUS_ADDEND_RE.lastIndex = 0;
    while ((m = YOE_PLUS_ADDEND_RE.exec(blob)) !== null) {
      const start = m.index;
      const end = start + m[0].length;
      if (inRangeSpan(start)) continue;
      rangeSpans.push([start, end]);
      if (isSoft(start, end)) continue;
      mins.push(parseInt(m[1], 10));
    }
  }
  for (const rx of singleRes) {
    rx.lastIndex = 0;
    while ((m = rx.exec(blob)) !== null) {
      if (inRangeSpan(m.index)) continue;
      if (isSoft(m.index, m.index + m[0].length)) continue;
      mins.push(parseInt(m[1], 10));
    }
  }
  if (!mins.length) return null;
  const sane = mins.filter(n => n > 0 && n <= 40);
  return sane.length ? Math.max(...sane) : null;
}

function extractMinRequiredYoe(text, title, description) {
  const fromDesc = extractMinRequiredYoeWith(text, "", description, YOE_RANGE_RE, [
    YOE_MIN_PLUS_RE, YOE_YEARS_PLUS_RE, YOE_YEARS_EXPERIENCE_RE, YOE_LABEL_RE, YOE_PLAIN_YEARS_EXP_RE,
  ]);
  if (fromDesc != null) return fromDesc;
  return extractMinRequiredYoeWith("", title, "", YOE_RANGE_RE, [
    YOE_MIN_PLUS_RE, YOE_YEARS_PLUS_RE, YOE_YEARS_EXPERIENCE_RE, YOE_LABEL_RE, YOE_PLAIN_YEARS_EXP_RE,
  ]);
}

function extractMinRequiredYoeFallback(text, title, description) {
  if (extractMinRequiredYoe(text, title, description) != null) return null;
  const fromDesc = extractMinRequiredYoeWith(text, "", description, YOE_FALLBACK_RANGE_RE, [
    YOE_FALLBACK_YEARS_OF_WORDS_EXP_RE,
    YOE_FALLBACK_YEARS_APOS_RE,
    YOE_FALLBACK_YEARS_NEAR_EXP_RE,
    YOE_FALLBACK_YEARS_PLUS_CTX_RE,
    YOE_FALLBACK_AT_LEAST_RE,
    YOE_FALLBACK_YEARS_MINIMUM_RE,
    YOE_FALLBACK_EXP_LABEL_RE,
    YOE_FALLBACK_YOE_ABBREV_RE,
    YOE_FALLBACK_IN_ROLE_RE,
    YOE_FALLBACK_WORKING_AS_RE,
    YOE_FALLBACK_YEARS_IN_FIELD_RE,
  ]);
  if (fromDesc != null) return fromDesc;
  return extractMinRequiredYoeWith("", title, "", YOE_FALLBACK_RANGE_RE, [
    YOE_FALLBACK_YEARS_OF_WORDS_EXP_RE,
    YOE_FALLBACK_YEARS_APOS_RE,
    YOE_FALLBACK_YEARS_NEAR_EXP_RE,
    YOE_FALLBACK_YEARS_PLUS_CTX_RE,
    YOE_FALLBACK_AT_LEAST_RE,
    YOE_FALLBACK_YEARS_MINIMUM_RE,
    YOE_FALLBACK_EXP_LABEL_RE,
    YOE_FALLBACK_YOE_ABBREV_RE,
    YOE_FALLBACK_IN_ROLE_RE,
    YOE_FALLBACK_WORKING_AS_RE,
    YOE_FALLBACK_YEARS_IN_FIELD_RE,
  ]);
}

function requiresUsPerson({ title, description, text } = {}) {
  const blob = [text, title, description].filter(Boolean).map(x => String(x || "")).join(" ");
  if (!blob.trim()) return false;
  const cleaned = blob
    .replace(US_PERSON_PREFERRED_ONLY_RE, " ")
    .replace(US_PERSON_IF_EXPORT_BOILERPLATE_RE, " ");
  return US_PERSON_REQUIRED_RE.test(cleaned);
}

// Keep in sync with scripts/discovery_filters.py (looks_like_staffing / looks_like_c2c).
// Bare recruiter(s) removed — agency-shaped names only (Recruiter Inc / … Recruiters).
const STAFFING_COMPANY_TOKEN_RE = /\b(staffing|randstad|adecco|manpower|kforce)\b/i;
const STAFFING_RECRUITER_AGENCY_RE = /\b(recruiters?\s+(?:inc\.?|llc|ltd\.?|group|agency|services|partners|solutions|firm)|(?:the\s+)?recruiters?\s*$|,\s*recruiters?\b)/i;
const STAFFING_COMPANY_PHRASE_RE = /(beacon hill|tek systems|teksystems|apex systems|motion recruitment|collabera|aerotek|kelly services|robert half|insight global|experis|staffing solutions|staffing group|staffing services|recruiting agency)/i;
const STAFFING_JD_RE = /\b(for our client(?:s)?|for one of our clients|on behalf of our client|staffing (?:agency|firm|company)|recruiting (?:agency|firm|company))\b/i;
const STAFFING_JD_DENY_RE = /do not accept (?:submissions from )?staffing|not accept (?:submissions from )?(?:third.?party )?staffing|no (?:third.?party|staffing agency)/i;
const C2C_CORP_RE = /\b(corp[\s-]?to[\s-]?corp|corp2corp|corpcorp)\b/i;
const C2C_BARE_RE = /\bc2c\b/i;
const C2C_NOISE_RE = /(customer[\s\-]?to[\s\-]?customer|consumer[\s\-]?to[\s\-]?consumer|c2c\s+messaging|peer[\s\-]?to[\s\-]?peer|business[\s\-]?to[\s\-]?consumer|microservices?)/i;
const C2C_JOB_TYPES = new Set(["contract", "contractor", "c2c", "corpcorp", "corp2corp"]);

function looksLikeStaffing(company, description, title) {
  const blob = String(company || "").toLowerCase();
  if (blob) {
    if (STAFFING_COMPANY_TOKEN_RE.test(blob)) return true;
    if (STAFFING_COMPANY_PHRASE_RE.test(blob)) return true;
    if (STAFFING_RECRUITER_AGENCY_RE.test(blob)) return true;
  }
  const jd = [description, title].filter(Boolean).join(" ");
  if (!jd.trim()) return false;
  if (STAFFING_JD_DENY_RE.test(jd)) return false;
  return STAFFING_JD_RE.test(jd);
}

function looksLikeC2c(jobType, title, description) {
  const jt = String(jobType || "").toLowerCase().replace(/[\s_\-]+/g, "");
  if (C2C_JOB_TYPES.has(jt)) return true;
  const blob = [title, description].filter(Boolean).join(" ");
  if (!blob.trim()) return false;
  if (C2C_CORP_RE.test(blob)) return true;
  if (!C2C_BARE_RE.test(blob)) return false;
  if (C2C_NOISE_RE.test(blob)) return false;
  return true;
}

function requiresUsCitizenOrGreencard({ title, description, text } = {}) {
  const blob = [text, title, description].filter(Boolean).map(x => String(x || "")).join(" ");
  if (!blob.trim()) return false;
  if (CITIZENSHIP_OR_GC_REQUIREMENT_RE.test(blob)) return true;
  return requiresUsPerson({ title, description, text });
}

// Shared body for the strict + fallback work-mode detectors: only the regex
// set differs between the two. Kept in lock-step with the Python policy module.
function detectWorkModeWith({ title, location, description } = {}, { hybridRe, remoteRe, onsiteRe }) {
  let blob = [title, location, description].map(x => x || "").join(" ");
  if (!blob.trim()) return "unknown";
  // "Non-Remote" must not match \\bremote\\b (hyphen is a word boundary).
  blob = blob.replace(/\bnon[\s\-]?remote\b/gi, " ");
  if (hybridRe.test(blob)) return "hybrid";
  const remote = remoteRe.test(blob);
  const onsite = onsiteRe.test(blob);
  if (remote && onsite) return "unknown";
  if (remote) return "remote";
  if (onsite) return "onsite";
  return "unknown";
}

function detectWorkMode(args = {}) {
  return detectWorkModeWith(args, {
    hybridRe: WORK_MODE_HYBRID_RE,
    remoteRe: WORK_MODE_REMOTE_RE,
    onsiteRe: WORK_MODE_ONSITE_RE,
  });
}

function detectWorkModeFallback(args = {}) {
  if (detectWorkMode(args) !== "unknown") return "unknown";
  return detectWorkModeWith(args, {
    hybridRe: WORK_MODE_FALLBACK_HYBRID_RE,
    remoteRe: WORK_MODE_FALLBACK_REMOTE_RE,
    onsiteRe: WORK_MODE_FALLBACK_ONSITE_RE,
  });
}

/** Prefer expanded full JD from /description when cached; else preview. */
function jobDescriptionText(job) {
  if (!job) return "";
  const cached = typeof jdCache !== "undefined" ? jdCache.get(job.id) : null;
  if (cached && cached.text) return cached.text;
  return job.job_description || "";
}

/** Strict YOE only — prune / hide / excessive checks. */
function jobMinYoe(job) {
  if (job && job.min_yoe != null && job.min_yoe !== "") {
    const n = Number(job.min_yoe);
    if (!Number.isNaN(n)) return n;
  }
  // Stamped null/empty means backfill looked and found nothing — don't
  // re-parse title ("Engineer (10+ years)") for list filters.
  if (job && Object.prototype.hasOwnProperty.call(job, "min_yoe")) {
    return null;
  }
  return extractMinRequiredYoe(null, job && job.title, jobDescriptionText(job));
}

/** Display YOE: strict first, else fallback. approx=true → prefix ~. */
function jobMinYoeDisplay(job) {
  if (job && Object.prototype.hasOwnProperty.call(job, "min_yoe")) {
    if (job.min_yoe != null && job.min_yoe !== "") {
      const n = Number(job.min_yoe);
      if (!Number.isNaN(n)) return { n, approx: false };
    }
    if (job.min_yoe_fallback != null && job.min_yoe_fallback !== "") {
      const n = Number(job.min_yoe_fallback);
      if (!Number.isNaN(n)) return { n, approx: true };
    }
    return { n: null, approx: false };
  }
  const live = extractMinRequiredYoe(null, job && job.title, jobDescriptionText(job));
  if (live != null) return { n: live, approx: false };
  if (job && job.min_yoe_fallback != null && job.min_yoe_fallback !== "") {
    const n = Number(job.min_yoe_fallback);
    if (!Number.isNaN(n)) return { n, approx: true };
  }
  const fb = extractMinRequiredYoeFallback(null, job && job.title, jobDescriptionText(job));
  if (fb != null) return { n: fb, approx: true };
  return { n: null, approx: false };
}

/** Display work mode: strict first, else fallback. approx=true → prefix ~. */
function jobWorkModeDisplay(job) {
  const raw = job && job.work_mode;
  if (raw === "remote" || raw === "hybrid" || raw === "onsite") {
    return { mode: raw, approx: false };
  }
  // Stamped work_mode (including "unknown") must not re-detect from a
  // location like "Remote, US" — that flooded the Remote filter.
  if (job && Object.prototype.hasOwnProperty.call(job, "work_mode")) {
    const stampedFb = job.work_mode_fallback;
    if (stampedFb === "remote" || stampedFb === "hybrid" || stampedFb === "onsite") {
      return { mode: stampedFb, approx: true };
    }
    const cachedJd = typeof jdCache !== "undefined" ? jdCache.get(job.id) : null;
    const cachedText = cachedJd && cachedJd.text;
    if (cachedText && typeof detectWorkMode === "function") {
      const body = detectWorkMode({ title: job.title, location: "", description: cachedText });
      if (body === "remote" || body === "hybrid" || body === "onsite") {
        return { mode: body, approx: false };
      }
      if (typeof detectWorkModeFallback === "function") {
        const fb = detectWorkModeFallback({ title: job.title, location: "", description: cachedText });
        if (fb === "remote" || fb === "hybrid" || fb === "onsite") {
          return { mode: fb, approx: true };
        }
      }
    }
    return { mode: "unknown", approx: false };
  }
  const args = {
    title: job && job.title,
    location: job && job.location,
    description: jobDescriptionText(job),
  };
  const strict = resolveListWorkMode(args, { fallback: false });
  if (strict !== "unknown") return { mode: strict, approx: false };
  const stampedFb = job && job.work_mode_fallback;
  if (stampedFb === "remote" || stampedFb === "hybrid" || stampedFb === "onsite") {
    return { mode: stampedFb, approx: true };
  }
  const fb = resolveListWorkMode(args, { fallback: true });
  if (fb !== "unknown") return { mode: fb, approx: true };
  return { mode: "unknown", approx: false };
}

/** Display-only: never re-parse YOE/salary/work_mode from JD on the list.
 *  Trust server stamps. Other chips stay display-only too (no prune). */
function stampListTagsFromCachedJd(jobId) {
  if (!jobId) return false;
  const job = jobs.find(j => j.id === jobId);
  if (!job) return false;
  const cached = jdCache.get(jobId);
  const text = cached && cached.text;
  if (!text) return false;
  let changed = false;
  const title = job.title;
  const location = job.location;
  const args = { title, location, description: text };

  // Upgrade undetermined list chips from full JD (preview often truncates
  // #LI-Remote / YOE / pay). Never downgrade a determined stamp.
  if (typeof isDeterminedWorkMode === "function"
      && !isDeterminedWorkMode(job.work_mode)) {
    const strict = typeof detectWorkMode === "function"
      ? detectWorkMode(args) : "unknown";
    if (isDeterminedWorkMode(strict)) {
      job.work_mode = strict;
      job.work_mode_fallback = null;
      changed = true;
    } else if (!isDeterminedWorkMode(job.work_mode_fallback)
        && typeof detectWorkModeFallback === "function") {
      const fb = detectWorkModeFallback(args);
      if (isDeterminedWorkMode(fb)) {
        job.work_mode_fallback = fb;
        changed = true;
      }
    }
  }
  if ((job.min_yoe == null || job.min_yoe === "")
      && typeof extractMinRequiredYoe === "function") {
    const live = extractMinRequiredYoe(null, title, text);
    if (live != null) {
      job.min_yoe = live;
      changed = true;
    } else if ((job.min_yoe_fallback == null || job.min_yoe_fallback === "")
        && typeof extractMinRequiredYoeFallback === "function") {
      const fb = extractMinRequiredYoeFallback(null, title, text);
      if (fb != null) {
        job.min_yoe_fallback = fb;
        changed = true;
      }
    }
  }
  if ((job.salary_min == null || job.salary_min === "")
      && typeof extractSalary === "function") {
    const sal = extractSalary(null, title, text);
    if (sal && sal.min != null) {
      job.salary_min = sal.min;
      job.salary_max = sal.max != null ? sal.max : null;
      changed = true;
    } else if ((job.salary_min_fallback == null || job.salary_min_fallback === "")
        && typeof extractSalaryFallback === "function") {
      const fb = extractSalaryFallback(null, title, text);
      if (fb && fb.min != null) {
        job.salary_min_fallback = fb.min;
        job.salary_max_fallback = fb.max != null ? fb.max : null;
        changed = true;
      }
    }
  }

  if (!job.clearance) {
    if (requiresSecurityClearance({
      title,
      company: job.company,
      location: job.location,
      description: text,
      url: job.apply_url || job.job_url || "",
    })) {
      job.clearance = true;
      changed = true;
    }
  }
  if (!job.us_person) {
    if (requiresUsPerson({ title, description: text })) {
      job.us_person = true;
      changed = true;
    }
  }
  if (!job.staffing_agency) {
    if (looksLikeStaffing(job.company, text, title)) {
      job.staffing_agency = true;
      changed = true;
    }
  }
  if (job.visa_sponsorship !== "no" && job.visa_sponsorship !== "yes") {
    const vs = detectVisaSponsorship({ title, description: text });
    if (vs === "no" || vs === "yes") {
      job.visa_sponsorship = vs;
      changed = true;
    }
  }
  if (!job.c2c) {
    if (looksLikeC2c(job.job_type, title, text)) {
      job.c2c = true;
      changed = true;
    }
  }
  // Reconcile incompleteness from cached full JD (not the list preview).
  if (typeof looksTruncatedJd === "function") {
    const incomplete = looksTruncatedJd(text);
    if (job.jd_incomplete !== incomplete) {
      job.jd_incomplete = incomplete;
      changed = true;
    }
    if (!incomplete && job.has_description !== true) {
      job.has_description = true;
      changed = true;
    }
  }
  return changed;
}

function bindJobListRow(row) {
  if (!row) return;
  const id = row.getAttribute("data-id");
  if (!id) return;
  row.addEventListener("click", e => {
    if (e.target.closest("a")) return;
    e.stopPropagation();
    selectJob(id, { appliedFocus: true });
  });
  row.addEventListener("keydown", e => {
    if (e.key === "Enter") selectJob(id, { appliedFocus: true });
  });
}

/** Re-apply list-chip stamps for every id already in jdCache (after poll merge). */
function restampAllFromJdCache() {
  if (typeof jdCache === "undefined" || !jdCache || typeof jdCache.keys !== "function") {
    return;
  }
  for (const id of jdCache.keys()) {
    stampListTagsFromCachedJd(id);
  }
}

/** True when work_mode is a displayable enum. */
function isDeterminedWorkMode(mode) {
  return mode === "remote" || mode === "hybrid" || mode === "onsite";
}

/**
 * Merge /api/jobs payload with local chip stamps so a poll cannot wipe
 * tags that were stamped from jd_full (or a prior slim response) when the
 * incoming row still has unknown/null for that field.
 */
function mergeJobsPreservingListTags(incoming) {
  const prevById = new Map((jobs || []).map(j => [j && j.id, j]));
  return (incoming || []).map(j => {
    if (!j || !j.id) return j;
    const prev = prevById.get(j.id);
    if (!prev) return j;
    const out = j;
    if (!isDeterminedWorkMode(out.work_mode) && isDeterminedWorkMode(prev.work_mode)) {
      out.work_mode = prev.work_mode;
    }
    if (!isDeterminedWorkMode(out.work_mode_fallback)
      && isDeterminedWorkMode(prev.work_mode_fallback)) {
      out.work_mode_fallback = prev.work_mode_fallback;
    }
    if ((out.salary_min == null || out.salary_min === "")
      && prev.salary_min != null && prev.salary_min !== "") {
      out.salary_min = prev.salary_min;
      if (out.salary_max == null || out.salary_max === "") {
        out.salary_max = prev.salary_max;
      }
    }
    if ((out.salary_min_fallback == null || out.salary_min_fallback === "")
      && prev.salary_min_fallback != null && prev.salary_min_fallback !== "") {
      out.salary_min_fallback = prev.salary_min_fallback;
      if (out.salary_max_fallback == null || out.salary_max_fallback === "") {
        out.salary_max_fallback = prev.salary_max_fallback;
      }
    }
    if ((out.min_yoe == null || out.min_yoe === "")
      && prev.min_yoe != null && prev.min_yoe !== "") {
      out.min_yoe = prev.min_yoe;
    }
    if ((out.min_yoe_fallback == null || out.min_yoe_fallback === "")
      && prev.min_yoe_fallback != null && prev.min_yoe_fallback !== "") {
      out.min_yoe_fallback = prev.min_yoe_fallback;
    }
    if (!out.clearance && prev.clearance) out.clearance = true;
    if (!out.us_person && prev.us_person) out.us_person = true;
    if (!out.staffing_agency && prev.staffing_agency) out.staffing_agency = true;
    if ((out.visa_sponsorship !== "no" && out.visa_sponsorship !== "yes")
      && (prev.visa_sponsorship === "no" || prev.visa_sponsorship === "yes")) {
      out.visa_sponsorship = prev.visa_sponsorship;
    }
    if (!out.c2c && prev.c2c) out.c2c = true;
    const prevRegion = prev.region != null ? String(prev.region).trim() : "";
    const outRegion = out.region != null ? String(out.region).trim() : "";
    if (
      (outRegion === "" || outRegion === "unknown")
      && (prevRegion === "us" || prevRegion === "india")
    ) {
      out.region = prev.region;
    }
    return out;
  });
}

/** Re-render one list row after tags stamp — do not wait for a later select. */
function refreshJobListRow(jobId) {
  if (!jobId) return;
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  const list = document.getElementById("job-list");
  if (!list) return;
  let row = null;
  list.querySelectorAll(".job-row[data-id]").forEach(el => {
    if (el.getAttribute("data-id") === jobId) row = el;
  });
  const nested = row ? row.classList.contains("nested") : false;
  const showCompany = row ? !!row.querySelector(".co") : true;
  const opts = { nested, showCompany };
  if (_listRowPlan && _listRowPlan.length) {
    for (const planRow of _listRowPlan) {
      if (planRow && planRow.kind === "job"
        && (planRow.jobId === jobId || (planRow.job && planRow.job.id === jobId))) {
        const rowOpts = planRow.opts || opts;
        planRow.html = renderJobRow(planRow.job || job, rowOpts);
      }
    }
  }
  if (!row) return;
  const wrap = document.createElement("div");
  wrap.innerHTML = renderJobRow(job, opts);
  const fresh = wrap.firstElementChild;
  if (!fresh) return;
  row.replaceWith(fresh);
  bindJobListRow(fresh);
  if (typeof syncListSelection === "function") syncListSelection();
}

/** Display salary: server stamp only on the list path (including null). */
function jobSalaryDisplay(job) {
  if (job && Object.prototype.hasOwnProperty.call(job, "salary_min")) {
    const stampedMin = job.salary_min;
    if (stampedMin != null && stampedMin !== "") {
      const n = Number(stampedMin);
      if (!Number.isNaN(n)) {
        const hi = job.salary_max != null && job.salary_max !== ""
          ? Number(job.salary_max) : null;
        return {
          min: n,
          max: hi != null && !Number.isNaN(hi) ? hi : null,
          approx: false,
        };
      }
    }
    const fbMin = job.salary_min_fallback;
    if (fbMin != null && fbMin !== "") {
      const n = Number(fbMin);
      if (!Number.isNaN(n)) {
        const hi = job.salary_max_fallback != null && job.salary_max_fallback !== ""
          ? Number(job.salary_max_fallback) : null;
        return {
          min: n,
          max: hi != null && !Number.isNaN(hi) ? hi : null,
          approx: true,
        };
      }
    }
    return { min: null, max: null, approx: false };
  }
  const live = extractSalary(null, job && job.title, jobDescriptionText(job));
  if (live) return { min: live.min, max: live.max ?? null, approx: false };
  const fb = extractSalaryFallback(null, job && job.title, jobDescriptionText(job));
  if (fb) return { min: fb.min, max: fb.max ?? null, approx: true };
  return { min: null, max: null, approx: false };
}

function jobRequiresExcessiveYoe(job) {
  const { n: ymin } = jobMinYoeDisplay(job);
  return ymin != null && ymin > MAX_ACCEPTABLE_MIN_YOE;
}

function detectVisaSponsorship({ title, description, text } = {}) {
  const blob = [text, title, description].filter(Boolean).join(" ");
  if (!blob.trim()) return null;
  if (NO_VISA_SPONSORSHIP_RE.test(blob)) return "no";
  if (SPONSORS_VISA_RE.test(blob)) return "yes";
  return null;
}

function jobRequiresCitizenOrGc(job) {
  return requiresUsCitizenOrGreencard({
    title: job.title,
    description: job.job_description,
  });
}

function formatYoeLabel(n, approx = false, compact = false) {
  if (n == null || n === "") return "";
  const num = Number(n);
  if (Number.isNaN(num)) return "";
  return `${approx ? "~" : ""}${num}+${compact ? "" : " years"}`;
}

function formatCompactSalaryK(n) {
  const num = Number(n);
  if (!Number.isFinite(num)) return "";
  const k = num / 1000;
  const nearest = Math.round(k);
  if (Math.abs(k - nearest) < 0.05) return `${nearest}K`;
  const oneDec = Math.round(k * 10) / 10;
  if (Math.abs(oneDec - Math.round(oneDec)) < 0.05) return `${Math.round(oneDec)}K`;
  return `${oneDec}K`;
}

/** Format salary for tags / dossier. Always K-style when compact (default). */
function formatSalaryLabel(min, max, { approx = false, compact = true } = {}) {
  const lo = min != null && min !== "" ? Number(min) : null;
  const hi = max != null && max !== "" ? Number(max) : null;
  const loOk = lo != null && !Number.isNaN(lo);
  const hiOk = hi != null && !Number.isNaN(hi);
  if (!loOk && !hiOk) return "";
  const fmt = (n) => {
    if (compact) return `$${formatCompactSalaryK(n)}`;
    return `$${Math.round(n).toLocaleString("en-US")}`;
  };
  let body;
  if (loOk && hiOk && lo !== hi) body = `${fmt(lo)}–${fmt(hi)}`;
  else body = fmt(loOk ? lo : hi);
  return `${approx ? "~" : ""}${body}`;
}

/** Display labels: sentence case only (Remote / Hybrid / In-person). Enums stay lowercase. */
function formatWorkMode(mode, approx = false) {
  const m = String(mode || "").toLowerCase();
  let label = "";
  if (m === "remote") label = "Remote";
  else if (m === "hybrid") label = "Hybrid";
  else if (m === "onsite" || m === "on-site" || m === "in-person" || m === "in person") {
    label = "In-person";
  } else return "—";
  return `${approx ? "~" : ""}${label}`;
}

/**
 * Resolve work mode for list/dossier chips.
 * Prefer combined title+location+JD; if unknown, prefer JD body over a
 * conflicting aggregator location (e.g. location "Remote" vs onsite JD).
 */
function resolveListWorkMode({ title, location, description } = {}, { fallback = false } = {}) {
  const detect = fallback ? detectWorkModeFallback : detectWorkMode;
  const modes = new Set(["remote", "hybrid", "onsite"]);
  const combined = detect({ title, location, description });
  if (modes.has(combined)) return combined;
  if (description && String(description).trim()) {
    const body = detect({ title, location: "", description });
    if (modes.has(body)) return body;
  }
  if (location && String(location).trim()) {
    const locOnly = detect({ title, location, description: "" });
    if (modes.has(locOnly)) return locOnly;
  }
  return "unknown";
}

const LIVE_ATS_BOARD_SOURCES = {
  greenhouse: 1, lever: 1, ashby: 1, recruitee: 1, personio: 1,
  smartrecruiters: 1, workable: 1, rippling: 1, breezy: 1, bamboohr: 1,
  teamtailor: 1, jazzhr: 1, pinpoint: 1,
};
const LIVE_ATS_HOST_MARKS = [
  "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com",
  "workable.com", "bamboohr.com", "recruitee.com", "personio.de",
  "personio.com", "rippling.com", "teamtailor.com", "pinpointhq.com",
  "breezy.hr", "applytojob.com",
];

function listingIsLiveAtsBoard(job) {
  // Keep in sync with scripts/discovery_filters.py listing_is_live_ats_board.
  // The board only returns roles that are still open, so posted age is not a close.
  const src = String((job && job.source) || "").toLowerCase();
  const site = String((job && job.site) || "").toLowerCase();
  if (LIVE_ATS_BOARD_SOURCES[src] || LIVE_ATS_BOARD_SOURCES[site]) return true;
  const names = Array.isArray(job && job.source_names) ? job.source_names : [];
  if (names.some((name) => LIVE_ATS_BOARD_SOURCES[String(name || "").toLowerCase()])) {
    return true;
  }
  const url = String((job && (job.job_url || job.apply_url || "")) || "").toLowerCase();
  return LIVE_ATS_HOST_MARKS.some((mark) => url.includes(mark));
}

function staleMaxAgeDays(job) {
  // Live ATS boards are not age-pruned. Built In keeps the past month.
  // Feeds and scouts stay at 15.
  if (listingIsLiveAtsBoard(job)) return null;
  const src = String((job && job.source) || "").toLowerCase();
  const site = String((job && job.site) || "").toLowerCase();
  const url = String((job && (job.job_url || job.apply_url || "")) || "").toLowerCase();
  const names = Array.isArray(job && job.source_names)
    ? job.source_names.join(" ").toLowerCase()
    : "";
  if (src === "builtin" || site === "builtin" || url.includes("builtin.com") || /(^|[\s,])builtin([\s,]|$)/.test(names)) {
    return 31;
  }
  return STALE_LISTING_MAX_AGE_DAYS;
}

function isStaleListing(job) {
  // Exact date_posted, or the ~ approx fallback when no exact day. Never created_at.
  const cap = staleMaxAgeDays(job);
  if (cap == null) return false;
  const { time } = jobPostedDisplay(job);
  if (time == null) return false;
  const days = typeof postedAgeDays === "function" ? postedAgeDays(job) : null;
  if (days == null) return false;
  return days >= cap;
}

function isNeedsUrlListing(job) {
  // Recovered resume-dir stubs (or explicit needs_url) have no apply URL yet.
  // Keep them in All / Deleted / Applied; only keep them out of Open counts.
  if (!job) return false;
  if (job.needs_url === true) return true;
  const src = String(job.source || "").toLowerCase();
  return src === "recovered" && !applicationHref(job);
}

function jobMatchesEnabledRegions(job) {
  const regs = getEnabledRegions();
  if (!regs.length) return false;
  const stamped = job && job.region != null ? String(job.region).trim() : "";
  if (stampedApproxPrefix(stamped)) return true;
  if (stamped === "us" || stamped === "india") return regs.includes(stamped);
  return locationMatchesRegions(job && job.location, regs);
}

function isHiddenUntouchedListing(job) {
  // Hard age only. Clearance, YOE, citizenship, title, and region are filters.
  // URL-less recovered stubs stay in isNeedsUrlListing (Open queue only).
  return job.status === "discovered" && isStaleListing(job);
}

function statusPriorityIndex(status) {
  const idx = PRIORITY_ORDER.indexOf(status);
  return idx === -1 ? PRIORITY_ORDER.length : idx;
}


let jobs = [];
let selectedId = null;
let activityEvents = [];
/** Map capped at max entries; inserting past the cap evicts the oldest entry. */
function createLruMap(max) {
  const limit = Math.max(1, Number(max) || 100);
  const map = new Map();
  const evict = () => {
    while (map.size > limit) map.delete(map.keys().next().value);
  };
  return {
    get: (k) => map.get(k),
    set(k, v) { map.set(k, v); evict(); return map; },
    has: (k) => map.has(k),
    delete: (k) => map.delete(k),
    clear: () => map.clear(),
    get size() { return map.size; },
    keys: () => map.keys(),
  };
}

/** Lazy-loaded cleaned JDs: jobId -> { loading, text, error, source } */
const jdCache = createLruMap(200);
/** In-flight GET /description promises — dedupe click + prefetch. */
const jdInflight = new Map();
/** Descriptions load when a job is opened, plus one neighbor. No viewport prefetch. */
const JD_PREFETCH_MAX = 1;
const JD_PREFETCH_CHUNK = 1;
/** One row ahead of the opened job. Behind stays 0 so scroll does not pull JDs. */
const JD_PREFETCH_AHEAD = 1;
const JD_PREFETCH_BEHIND = 0;
/** Page size for GET /api/jobs — one status tab, not the full 11k store. */
const JOBS_PAGE_SIZE = 80;
/** Virtualize sidebar list once a stamp page is full (~4k OPEN). */
const LIST_VIRTUAL_THRESHOLD = 80;
const LIST_ROW_EST_JOB = 52;
const LIST_ROW_EST_GROUP = 56;
const LIST_ROW_EST_REASON = 48;
const LIST_VIRTUAL_OVERSCAN = 10;
const JD_RECENT_MAX = 12;
let _jdPrefetchGen = 0;
let _jdPrefetchIdleHandle = null;
/** Recently opened dossier ids (ring) — warm these first. */
const _jdRecentlyViewed = [];
/** Job id whose JD copy button is showing the transient "copied" checkmark. */
let jdCopyFlashJobId = null;
let jdCopyFlashTimer = null;
let jdEditJobId = null;
let jdEditDraft = "";
let jdEditSaving = false;
let queue = "open"; // stuck | ready | progress | open | dupes | applied | deleted | all

/** Client-only Dupes tab. The stamp list still uses the Open queue. */
function stampQueueTab(tab) {
  const t = tab != null ? tab : queue;
  return t === "dupes" ? "open" : t;
}
let nearDuplicateOpen = null;
let nearDuplicateOpenDupes = null;
let nearDupMemberJobs = [];
let _nearDupFullInFlight = false;
let _nearDupFullRevision = null;
/** Session role from GET /api/session: owner | guest. Localhost → owner. */
let dashboardRole = "owner";
function isGuestRole() {
  return dashboardRole === "guest"
    || document.body?.classList?.contains("role-guest");
}
/** Company key when "Same company" siblings panel is open in the dossier. */
let siblingsPanelCompany = null;
/** Job id when the Resume expand-below preview panel is open. */
let resumePanelJobId = null;
/** Job id when the inline LaTeX editor below the action row is open. */
let resumeLatexPanelJobId = null;
/** Job id when the Fast copy panel below the action row is open. */
let copyKitPanelJobId = null;
/** jobId -> { loading, error, kit, testMode } */
const copyKitCache = createLruMap(100);
let copyKitCopiedKey = null;
let copyKitCopiedTimer = null;
/** Job id when the keyword-gap panel is open (dummy fixture only). */
let keywordGapPanelJobId = null;
const keywordGapCache = createLruMap(100);
/** Unsaved editor state survives normal dashboard poll re-renders. */
const resumeLatexDrafts = createLruMap(100);
/** Session + localStorage: treat job as having a resume (skip tailor UX only). */
const TREAT_RESUME_STORAGE_KEY = "jobHunterTreatResumeOnFile";
function loadTreatResumeOnFile() {
  try {
    const raw = localStorage.getItem(TREAT_RESUME_STORAGE_KEY);
    if (!raw) return new Set();
    const arr = JSON.parse(raw);
    return new Set(Array.isArray(arr) ? arr.filter((x) => typeof x === "string") : []);
  } catch (_) {
    return new Set();
  }
}
function saveTreatResumeOnFile() {
  try {
    localStorage.setItem(TREAT_RESUME_STORAGE_KEY, JSON.stringify([...treatResumeOnFile]));
  } catch (_) { /* ignore */ }
}
const treatResumeOnFile = loadTreatResumeOnFile();
/** Session + localStorage: jobs whose dossier was opened (sidebar "seen" label). */
const SEEN_JOBS_STORAGE_KEY = "jobHunterSeenJobs";
function loadSeenJobs() {
  try {
    const raw = localStorage.getItem(SEEN_JOBS_STORAGE_KEY);
    if (!raw) return new Set();
    const arr = JSON.parse(raw);
    return new Set(Array.isArray(arr) ? arr.filter((x) => typeof x === "string") : []);
  } catch (_) {
    return new Set();
  }
}
function saveSeenJobs() {
  try {
    localStorage.setItem(SEEN_JOBS_STORAGE_KEY, JSON.stringify([...seenJobs]));
  } catch (_) { /* ignore */ }
}
const seenJobs = loadSeenJobs();
function isJobSeen(jobId) {
  return !!(jobId && seenJobs.has(jobId));
}
function markJobSeen(jobId) {
  if (!jobId || seenJobs.has(jobId)) return;
  seenJobs.add(jobId);
  saveSeenJobs();
}
/** Per-job Fill popover selection: "with-resume" | "tailor". */
const selectedFillModeByJob = new Map();
/** Server: headed fill/CAPTCHA/Ready hold still live (UI-008). */
let fillHoldActive = false;
let searchText = "";
/** Map token → Set(jobId) from GET /api/jobs/search (JD body hits). */
let jdSearchTokenHits = null;
let jdSearchGen = 0;
let sourceFilter = "";
let groupBy = "none"; // none | company | source
let sortBy = "pulled"; // pulled | date | company | status | yoe | salary | salary_asc | multi_opening
let workModeFilter = ""; // "" | remote | hybrid | onsite | unknown
let yoeFilter = ""; // "" | lt5 | le3 | le5 | le6 | has | unknown
let dateFilter = ""; // "" | 1d | 2d | 3d | 7d | 14d | 30d | older
let salaryFilter = ""; // "" | has | unknown | ge100 | ge150 | ge200 | le120
/** Legacy extras key; migrated to applyFilter / flagsFilter. */
let extrasFilter = "";
/** Apply URL / resolve state. */
let applyFilter = ""; // unresolved_url | resolved_ats | aggregator_url | easy_apply | needs_url | has_url | missing_url
/** Posted date stamp quality (pairs with date window). */
let postedAccuracyFilter = ""; // exact | approx | unknown
/** Listing health / content flags. */
let flagsFilter = ""; // stale | closed_dead | clearance | us_person | staffing_agency | c2c | no_visa | yes_visa | has_jd | no_jd | multi_opening | multi_source
/** Deleted queue prune/skip reason (normalized code). */
let deletedReasonFilter = "";
let expandedGroups = new Set();
/** Deleted sidebar: which reason-category headers are expanded (multi-open). */
let expandedDeletedReasons = new Set();
/** Last category the user opened — its page is fetched before older expanded ones. */
let deletedCategoryFocus = "";
/** Header key whose first page is about to load (so expand is not a blank chevron). */
let deletedCategoryPending = "";
/** Category key that deletedCategoryNeedsMoreFetch wants fetched (or null). */
let _deletedCategoryFetchKey = null;
/** In-flight Deleted-category fetch key, or "". `var` so a render read cannot throw ReferenceError. */
var _deletedCategoryFetchInFlight = "";
/** Server offset already consumed per category (not the unfiltered stamp offset). */
let deletedReasonServerOffset = Object.create(null);
/** Category key → true once its filtered page reported no further rows (or failed). */
let deletedReasonCategoryDone = Object.create(null);
/**
 * Per-queue sidebar/dossier view (session-only): selected job, job-list scrollTop,
 * and expanded company/source / deleted-reason group keys. Restored when switching
 * Open / Applied / In Progress / Stuck / Deleted so the list does not jump to the
 * top or drop selection.
 */
const queueViewStateByQueue = Object.create(null);
/** Last-good stamp page per sidebar tab (rows + ETag + total). */
const jobsByQueue = Object.create(null);
let appliedSortKey = "date";
let appliedSortDir = "desc";
let editingAppliedId = null;
let editingApplyUrlId = null;
let scrollToAppliedDetail = false;
/** Applied queue: hide center tracking table when a sidebar job is selected (session-only). */
let appliedTableHidden = false;
let lastPollAt = null;

/** Per-family list-filter map in localStorage. Survives tabs, refresh, sessions. */
const FILTER_STATE_KEY = "opsFilterState";
/** Bump to force Open sort → Pulled after sidebar age lock regressions (v3: pull-first crumb). */
const SIDEBAR_AGE_LOCK_V = 3;
const SIDEBAR_AGE_LOCK_KEY = "opsSidebarAgeLockV";
/** Legacy per-queue map (sessionStorage); migrated into FILTER_STATE_KEY. */
const FILTER_STATE_BY_QUEUE_KEY = "opsFilterStateByQueue";
/** Storage families: Open, Applied, pipeline (Stuck/Ready/In progress), Deleted. */
const FILTER_FAMILY_KEYS = ["open", "applied", "pipeline", "deleted"];
/** Old sidebar queues that shared one pipeline family before unification. */
const LEGACY_PIPELINE_QUEUE_KEYS = ["stuck", "ready", "progress"];
const TL_KEY = "ops-timeline-collapsed";
/** Auto-collapse after the user expands the timeline (ms). */
const TL_AUTO_COLLAPSE_MS = 10000;
/** Always start closed; expanded state is temporary (timer / focus-loss). */
let timelineCollapsed = true;
let _timelineAutoCollapseTimer = null;
try {
  // Prefer stored preference only when it says collapsed; never boot expanded.
  if (localStorage.getItem(TL_KEY) === "0") {
    /* ignore — start closed every session */
  }
  localStorage.setItem(TL_KEY, "1");
} catch (_) { /* private mode / storage blocked */ }

/** Phone layout breakpoint — must match CSS `@media (max-width: 900px)`. */
const MOBILE_LAYOUT_MQ = "(max-width: 900px)";
const MOBILE_LIST_SS_KEY = "omnidex-mobile-list-open";
const MOBILE_ACTIONS_SS_KEY = "omnidex-mobile-actions-open";

function isMobileLayout() {
  try {
    return window.matchMedia(MOBILE_LAYOUT_MQ).matches;
  } catch (_) {
    return false;
  }
}

/** Desktop keeps the fielded hint. Phone leaves the box blank — the only
 *  hint is the placeholder attribute, which cannot show once the user has
 *  typed, and there is no suggestion dropdown to reveal. */
function syncSearchPlaceholder() {
  const el = document.getElementById("search");
  if (!el) return;
  if (isMobileLayout()) {
    el.placeholder = "";
    return;
  }
  const desktop = (typeof SEARCH_PLACEHOLDER === "string" && SEARCH_PLACEHOLDER)
    ? SEARCH_PLACEHOLDER
    : "Search… or company: x jd: y";
  el.placeholder = desktop;
}

function syncMobileListJobUnder() {
  const jobUnder = typeof selectedId !== "undefined" && !!selectedId;
  document.body.classList.toggle("has-selected-job", jobUnder);
  const btn = document.getElementById("mobile-list-toggle");
  if (!btn || !isMobileLayout()) return;
  const on = document.body.classList.contains("mobile-list-open");
  const back = on && jobUnder;
  btn.title = back ? "Back to job" : "Job list";
  btn.setAttribute("aria-label", back ? "Back to job" : "Job list");
}

function setMobileListOpen(open) {
  // Desktop: never leave phone drawer classes / aria on the classic layout.
  if (!isMobileLayout()) {
    document.body.classList.remove("mobile-list-open");
    const btn = document.getElementById("mobile-list-toggle");
    if (btn) {
      btn.setAttribute("aria-expanded", "false");
      btn.title = "Job list";
      btn.setAttribute("aria-label", "Job list");
    }
    syncMobileListJobUnder();
    return;
  }
  const on = !!open;
  document.body.classList.toggle("mobile-list-open", on);
  const btn = document.getElementById("mobile-list-toggle");
  if (btn) btn.setAttribute("aria-expanded", on ? "true" : "false");
  syncMobileListJobUnder();
  if (!on && typeof setFiltersPopoverOpen === "function") {
    try { setFiltersPopoverOpen(false); } catch (_) {}
  }
  try {
    sessionStorage.setItem(MOBILE_LIST_SS_KEY, on ? "1" : "0");
  } catch (_) {}
}

function setMobileActionsOpen(open) {
  // Desktop: classic header icons stay in-flow; never pin the phone action sheet.
  if (!isMobileLayout()) {
    document.getElementById("header-actions")?.classList.remove("mobile-actions-open");
    const btn = document.getElementById("mobile-actions-toggle");
    if (btn) btn.setAttribute("aria-expanded", "false");
    return;
  }
  const on = !!open && !isGuestRole();
  document.getElementById("header-actions")?.classList.toggle("mobile-actions-open", on);
  const btn = document.getElementById("mobile-actions-toggle");
  if (btn) btn.setAttribute("aria-expanded", on ? "true" : "false");
  if (!on) {
    document.getElementById("add-job-wrap")?.classList.remove("open");
    document.getElementById("test-mode-wrap")?.classList.remove("open");
  }
  try {
    sessionStorage.setItem(MOBILE_ACTIONS_SS_KEY, on ? "1" : "0");
  } catch (_) {}
}

function bindMobileChrome() {
  document.getElementById("mobile-list-toggle")?.addEventListener("click", e => {
    e.stopPropagation();
    if (!isMobileLayout()) return;
    const next = !document.body.classList.contains("mobile-list-open");
    setMobileListOpen(next);
    if (next) setMobileActionsOpen(false);
  });
  document.getElementById("mobile-actions-toggle")?.addEventListener("click", e => {
    e.stopPropagation();
    if (!isMobileLayout() || isGuestRole()) return;
    const wrap = document.getElementById("header-actions");
    const next = !wrap?.classList.contains("mobile-actions-open");
    setMobileActionsOpen(next);
    if (next) setMobileListOpen(false);
  });
  document.getElementById("mobile-list-backdrop")?.addEventListener("click", e => {
    e.preventDefault();
    setMobileListOpen(false);
  });
  document.getElementById("mobile-actions-backdrop")?.addEventListener("click", e => {
    e.preventDefault();
    e.stopPropagation();
    setMobileActionsOpen(false);
  });

  // Soft keyboard: keep focused fields visible above the keyboard on phones.
  document.addEventListener("focusin", e => {
    if (!isMobileLayout()) return;
    const t = e.target;
    if (!(t instanceof HTMLElement)) return;
    if (!t.matches("input, textarea, select")) return;
    const scroll = () => {
      try {
        t.scrollIntoView({ block: "center", inline: "nearest", behavior: "smooth" });
      } catch (_) {
        try { t.scrollIntoView(true); } catch (__) {}
      }
    };
    requestAnimationFrame(() => setTimeout(scroll, 120));
  });

  let listOpen = false;
  let actionsOpen = false;
  try {
    const savedList = sessionStorage.getItem(MOBILE_LIST_SS_KEY);
    const savedActions = sessionStorage.getItem(MOBILE_ACTIONS_SS_KEY);
    if (savedList === "1") listOpen = true;
    else if (savedList === "0") listOpen = false;
    else listOpen = !selectedId;
    actionsOpen = savedActions === "1" && !isGuestRole();
  } catch (_) {
    listOpen = !selectedId;
  }
  if (isMobileLayout()) {
    setMobileListOpen(listOpen);
    setMobileActionsOpen(actionsOpen);
  } else {
    document.body.classList.remove("mobile-list-open");
    document.getElementById("header-actions")?.classList.remove("mobile-actions-open");
  }

  syncSearchPlaceholder();

  let mq;
  try { mq = window.matchMedia(MOBILE_LAYOUT_MQ); } catch (_) { mq = null; }
  const onMq = () => {
    syncSearchPlaceholder();
    if (typeof updateFiltersChrome === "function") updateFiltersChrome();
    if (typeof updateDiscoveryChip === "function") updateDiscoveryChip();
    if (typeof syncQueueChipFade === "function") syncQueueChipFade();
    if (typeof syncMobileListJobUnder === "function") syncMobileListJobUnder();
    if (!isMobileLayout()) {
      document.body.classList.remove("mobile-list-open");
      document.getElementById("header-actions")?.classList.remove("mobile-actions-open");
      document.getElementById("add-job-wrap")?.classList.remove("open");
      document.getElementById("test-mode-wrap")?.classList.remove("open");
      if (typeof closeDiscoveryPrunePanel === "function") closeDiscoveryPrunePanel();
      document.getElementById("mobile-list-toggle")?.setAttribute("aria-expanded", "false");
      document.getElementById("mobile-actions-toggle")?.setAttribute("aria-expanded", "false");
      if (typeof setFiltersPopoverOpen === "function") {
        try { setFiltersPopoverOpen(false); } catch (_) {}
      }
    }
  };
  if (mq?.addEventListener) mq.addEventListener("change", onMq);
  else if (mq?.addListener) mq.addListener(onMq);
}

function migrateExtrasFromLegacy(s) {
  if (typeof s.apply === "string" && s.apply) return { apply: s.apply, flags: s.flags || "" };
  if (typeof s.flags === "string" && s.flags) return { apply: s.apply || "", flags: s.flags };
  if (typeof s.extras === "string" && s.extras) {
    const v = s.extras;
    if (v === "has_url" || v === "missing_url" || v === "unresolved_url"
      || v === "resolved_ats" || v === "aggregator_url" || v === "easy_apply"
      || v === "needs_url") {
      return { apply: v, flags: "" };
    }
    return { apply: "", flags: v };
  }
  if (s.applyUrl === "has") return { apply: "has_url", flags: "" };
  if (s.applyUrl === "missing") return { apply: "missing_url", flags: "" };
  if (s.multi === "multi_opening" || s.multi === "multi_source") {
    return { apply: "", flags: s.multi };
  }
  return { apply: "", flags: "" };
}

/** Every filter global as one plain object (the stored / snapshot shape). */
function captureFilterState() {
  return {
    search: searchText,
    source: sourceFilter,
    group: groupBy,
    sort: sortBy,
    mode: workModeFilter,
    yoe: yoeFilter,
    date: dateFilter,
    salary: salaryFilter,
    extras: extrasFilter,
    apply: applyFilter,
    postedAccuracy: postedAccuracyFilter,
    flags: flagsFilter,
    deletedReason: deletedReasonFilter,
    region: regionFilter,
    hide_clearance: hideClearanceFilter ? "1" : "",
    hide_yoe6: hideYoe6Filter ? "1" : "",
    hide_citizenship: hideCitizenshipFilter ? "1" : "",
    hide_management: hideManagementFilter ? "1" : "",
    hide_non_us: hideNonUsFilter ? "1" : "",
    hide_non_ft: hideNonFtFilter ? "1" : "",
    hide_applied_co: hideAppliedCoFilter ? "1" : "",
  };
}

/** Family-specific defaults when a stored blob omits a key (Open → region default). */
function defaultFilterStateForFamily(family) {
  if (family === "open") return { region: defaultOpenRegionFilter() };
  return {};
}

/** Inverse of captureFilterState(); a missing/partial object means defaults. */
function applyFilterState(state, family = null) {
  const fam = family != null ? family : filterFamilyForQueue(queue);
  const defaults = defaultFilterStateForFamily(fam);
  const s = { ...defaults, ...(state && typeof state === "object" ? state : {}) };
  const str = (v) => (typeof v === "string" ? v : "");
  // Distinguish omitted region (use family default) from explicit All ("").
  const regionExplicit = state && typeof state === "object" && "region" in state;
  searchText = str(s.search);
  sourceFilter = str(s.source);
  groupBy = str(s.group) || "none";
  sortBy = str(s.sort) || "pulled";
  workModeFilter = str(s.mode);
  yoeFilter = str(s.yoe);
  dateFilter = str(s.date);
  salaryFilter = str(s.salary);
  const migrated = migrateExtrasFromLegacy(s);
  applyFilter = str(s.apply) || migrated.apply || "";
  flagsFilter = str(s.flags) || migrated.flags || "";
  extrasFilter = str(s.extras);
  postedAccuracyFilter = str(s.postedAccuracy);
  deletedReasonFilter = str(s.deletedReason);
  if (typeof isClosedPostingReasonKey === "function"
      && isClosedPostingReasonKey(deletedReasonFilter)) {
    deletedReasonFilter = "closed_posting";
  }
  if (regionExplicit) regionFilter = str(state.region);
  else regionFilter = str(s.region);
  hideClearanceFilter = fitFlag(s.hide_clearance);
  hideYoe6Filter = fitFlag(s.hide_yoe6);
  hideCitizenshipFilter = fitFlag(s.hide_citizenship);
  hideManagementFilter = fitFlag(s.hide_management);
  hideNonUsFilter = fitFlag(s.hide_non_us);
  hideNonFtFilter = fitFlag(s.hide_non_ft);
  hideAppliedCoFilter = fitFlag(s.hide_applied_co);
}

/** Screenshot Today preset: US + ≤5 YOE + posted last 2 days; other dropdowns default. */
const TODAY_FILTER_PRESET = {
  source: "",
  group: "none",
  // Pulled — sidebar crumb is pull-first; keep sort aligned (never force Posted→0d).
  sort: "pulled",
  mode: "",
  yoe: "le5",
  date: "2d",
  salary: "",
  extras: "",
  apply: "",
  postedAccuracy: "",
  flags: "",
  deletedReason: "",
  region: "us",
};

/** In-memory map: family key -> captureFilterState() blob. */
let filterStateByFamily = {};

function filterFamilyForQueue(q) {
  if (q === "applied") return "applied";
  if (q === "deleted") return "deleted";
  if (LEGACY_PIPELINE_QUEUE_KEYS.includes(q)) return "pipeline";
  return "open";
}

function parseStoredObject(raw) {
  if (!raw) return null;
  try {
    const s = JSON.parse(raw);
    return s && typeof s === "object" && !Array.isArray(s) ? s : null;
  } catch (_) {
    return null;
  }
}

/** True when `s` is a { open: {...}, pipeline: {...} } per-family map. */
function isPerFamilyFilterMap(s) {
  if (!s || typeof s !== "object" || Array.isArray(s)) return false;
  const keys = [...FILTER_FAMILY_KEYS, ...LEGACY_PIPELINE_QUEUE_KEYS, "deleted"];
  return keys.some(
    q => s[q] && typeof s[q] === "object" && !Array.isArray(s[q]),
  );
}

/** Flat blob from the old one-global-filter era (search/source/sort at top level). */
function isFlatFilterBlob(s) {
  if (!s || typeof s !== "object" || Array.isArray(s)) return false;
  if (isPerFamilyFilterMap(s)) return false;
  return (
    "search" in s || "source" in s || "sort" in s || "mode" in s
    || "yoe" in s || "date" in s || "salary" in s || "region" in s
    || "apply" in s || "postedAccuracy" in s || "flags" in s || "deletedReason" in s
  );
}

/** Merge legacy stuck/ready/progress keys into one pipeline family. */
function normalizeStoredFilterMap(raw) {
  const out = {};
  if (!raw || typeof raw !== "object") return out;
  for (const k of FILTER_FAMILY_KEYS) {
    if (raw[k] && typeof raw[k] === "object" && !Array.isArray(raw[k])) {
      out[k] = raw[k];
    }
  }
  let bestPipeline = out.pipeline || null;
  let bestN = bestPipeline ? filterStateActivity(bestPipeline) : -1;
  for (const k of LEGACY_PIPELINE_QUEUE_KEYS) {
    const s = raw[k];
    if (!s || typeof s !== "object" || Array.isArray(s)) continue;
    const n = filterStateActivity(s);
    if (n > bestN) {
      bestN = n;
      bestPipeline = s;
    }
  }
  if (bestPipeline) out.pipeline = bestPipeline;
  return out;
}

function filterStateActivity(s) {
  if (!s || typeof s !== "object") return 0;
  let n = 0;
  if (s.search) n++;
  if (s.source) n++;
  if (s.group && s.group !== "none") n++;
  if (s.sort && s.sort !== "pulled") n++;
  if (s.mode) n++;
  if (s.yoe) n++;
  if (s.date) n++;
  if (s.salary) n++;
  if (s.extras || s.apply) n++;
  if (s.flags) n++;
  if (s.postedAccuracy) n++;
  if (s.deletedReason) n++;
  if (s.region) n++;
  if (s.hide_clearance) n++;
  if (s.hide_yoe6) n++;
  if (s.hide_citizenship) n++;
  if (s.hide_management) n++;
  if (s.hide_non_us) n++;
  if (s.hide_non_ft) n++;
  if (s.hide_applied_co) n++;
  return n;
}

function readStoredFilterMap() {
  const local = parseStoredObject(storageGet(FILTER_STATE_KEY));
  if (isPerFamilyFilterMap(local)) {
    return { map: normalizeStoredFilterMap(local), persist: false };
  }
  if (isFlatFilterBlob(local)) {
    return { map: { open: { ...local } }, persist: true };
  }
  const localByQueue = parseStoredObject(storageGet(FILTER_STATE_BY_QUEUE_KEY));
  if (isPerFamilyFilterMap(localByQueue)) {
    return { map: normalizeStoredFilterMap(localByQueue), persist: true };
  }
  const sessMap = parseStoredObject(
    storageGet(FILTER_STATE_BY_QUEUE_KEY, sessionStorage),
  );
  if (isPerFamilyFilterMap(sessMap)) {
    return { map: normalizeStoredFilterMap(sessMap), persist: true };
  }
  const sessFlat = parseStoredObject(storageGet(FILTER_STATE_KEY, sessionStorage));
  if (isFlatFilterBlob(sessFlat)) {
    return { map: { open: { ...sessFlat } }, persist: true };
  }
  if (isPerFamilyFilterMap(sessFlat)) {
    return { map: normalizeStoredFilterMap(sessFlat), persist: true };
  }
  return { map: {}, persist: false };
}

function persistFilterMap() {
  storageSet(FILTER_STATE_KEY, JSON.stringify(filterStateByFamily));
}

/** One-shot: rewrite persisted sort=date/posted → pulled when age-lock version bumps. */
function migrateSidebarAgeLockSort(map) {
  let v = 0;
  try {
    v = parseInt(String(storageGet(SIDEBAR_AGE_LOCK_KEY) || "0"), 10) || 0;
  } catch (_) {
    v = 0;
  }
  if (v >= SIDEBAR_AGE_LOCK_V) return { map, changed: false };
  const out = { ...(map && typeof map === "object" ? map : {}) };
  let changed = false;
  for (const fam of Object.keys(out)) {
    const blob = out[fam];
    if (!blob || typeof blob !== "object" || Array.isArray(blob)) continue;
    if (blob.sort === "date" || blob.sort === "posted") {
      out[fam] = { ...blob, sort: "pulled" };
      changed = true;
    }
  }
  try {
    storageSet(SIDEBAR_AGE_LOCK_KEY, String(SIDEBAR_AGE_LOCK_V));
  } catch (_) {}
  return { map: out, changed };
}

function loadFilterState() {
  // Fresh load applies no filter. A saved default favorite is applied once
  // the preset store loads (OpsFilterPresets onReady).
  filterStateByFamily = {};
  applyFilterState({}, filterFamilyForQueue(queue));
}

function saveFilterState() {
  filterStateByFamily[filterFamilyForQueue(queue)] = captureFilterState();
  persistFilterMap();
}

/** Save current family's filters and restore the target family's on queue switch. */
function swapQueueFilterState(nextQueue) {
  const curFamily = filterFamilyForQueue(queue);
  const nextFamily = filterFamilyForQueue(nextQueue);
  filterStateByFamily[curFamily] = captureFilterState();
  if (curFamily !== nextFamily) {
    applyFilterState(filterStateByFamily[nextFamily] || {}, nextFamily);
    syncFilterControlsFromState();
    scheduleJdSearch();
  }
}

/** Clears list filters back to the family default (Open region from discovery toggles). */
function clearListFilters() {
  applyFilterState(defaultFilterStateForFamily(filterFamilyForQueue(queue)));
  const searchEl = document.getElementById("search");
  if (searchEl) searchEl.value = "";
  jdSearchTokenHits = null;
  jdSearchGen++;
  syncFilterControlsFromState();
  saveFilterState();
  updateFiltersChrome();
  render();
  if (typeof refetchJobsForListFilters === "function") refetchJobsForListFilters();
}

function applyTodayFilterPreset() {
  applyFilterState({ ...TODAY_FILTER_PRESET, search: searchText });
  syncFilterControlsFromState();
  saveFilterState();
  updateFiltersChrome();
  render();
  scheduleJdSearch();
  if (typeof refetchJobsForListFilters === "function") refetchJobsForListFilters();
}

function syncFilterControlsFromState() {
  const set = (id, val) => {
    const el = document.getElementById(id);
    if (el) el.value = val;
  };
  if (typeof window.__jhSearchSetQuery === "function") window.__jhSearchSetQuery(searchText || "");
  else set("search", searchText);
  set("source-filter", sourceFilter);
  set("group-by", groupBy);
  set("sort-by", sortBy);
  set("work-mode-filter", workModeFilter);
  set("yoe-filter", yoeFilter);
  set("date-filter", dateFilter);
  set("salary-filter", salaryFilter);
  set("apply-filter", applyFilter);
  set("posted-accuracy-filter", postedAccuracyFilter);
  set("flags-filter", flagsFilter);
  set("deleted-reason-filter", deletedReasonFilter);
  set("region-filter", regionFilter);
  const check = (id, on) => {
    const el = document.getElementById(id);
    if (el) el.checked = !!on;
  };
  check("hide-clearance", hideClearanceFilter);
  check("hide-yoe6", hideYoe6Filter);
  check("hide-citizenship", hideCitizenshipFilter);
  check("hide-management", hideManagementFilter);
  check("hide-non-us", hideNonUsFilter);
  check("hide-non-ft", hideNonFtFilter);
  check("hide-applied-co", hideAppliedCoFilter);
}

function filtersAreActive() {
  return activeFilterCount() > 0;
}

function activeFilterCount() {
  let n = 0;
  if (searchText) n++;
  if (sourceFilter) n++;
  if (groupBy !== "none") n++;
  if (sortBy !== "pulled") n++;
  if (workModeFilter) n++;
  if (yoeFilter) n++;
  if (dateFilter) n++;
  if (salaryFilter) n++;
  if (applyFilter || extrasFilter) n++;
  if (postedAccuracyFilter) n++;
  if (flagsFilter) n++;
  if (deletedReasonFilter) n++;
  if (hideClearanceFilter) n++;
  if (hideYoe6Filter) n++;
  if (hideCitizenshipFilter) n++;
  if (hideManagementFilter) n++;
  if (hideNonUsFilter) n++;
  if (hideNonFtFilter) n++;
  if (hideAppliedCoFilter) n++;
  // Default Open Region=US is the tab default, not an extra FILTERS chip.
  // Same rule as listFiltersNarrowBeyondTabDefault.
  const fam = typeof filterFamilyForQueue === "function"
    ? filterFamilyForQueue(queue)
    : "open";
  const def = typeof defaultFilterStateForFamily === "function"
    ? defaultFilterStateForFamily(fam)
    : {};
  const defRegion = def.region != null ? String(def.region) : "";
  if (regionFilter && regionFilter !== defRegion) n++;
  return n;
}

function filtersToggleChrome(active, visible) {
  // Phone keeps the filter phrase only. Job total stays in aria-label/title.
  let phone = false;
  try {
    phone = typeof isMobileLayout === "function" && isMobileLayout();
  } catch (_) {
    phone = false;
  }
  const n = Number(active) || 0;
  const vis = Number(visible);
  const visSafe = Number.isFinite(vis) ? vis : 0;
  const jobs = visSafe === 1 ? "1 job" : `${visSafe} jobs`;
  const head = n === 1 ? "1 filter" : (n > 1 ? `${n} filters` : "FILTERS");
  return {
    word: phone ? head : `${head} · ${jobs}`,
    badge: "",
    count: "",
  };
}

function filtersToggleLabel(active, visible) {
  return filtersToggleChrome(active, visible).word;
}

function filtersToggleTitle(active, visible) {
  const jobPart = `${visible} ${visible === 1 ? "job" : "jobs"} in this list`;
  if (active <= 0) return jobPart;
  const filterPart = `${active} ${active === 1 ? "filter" : "filters"}`;
  return `${filterPart} · ${jobPart}`;
}

/** True when client list filters can shrink rows below the tab/API total.
 *  Used to keep pulling stamp pages when a heavy filter leaves a short list
 *  (search/JD). Match-count chrome uses /api/jobs ``total`` instead. */
function listFiltersNarrowBeyondTabDefault() {
  if (typeof searchText === "string" && searchText.trim()) return true;
  if (sourceFilter) return true;
  if (workModeFilter) return true;
  if (yoeFilter) return true;
  if (dateFilter) return true;
  if (salaryFilter) return true;
  if (applyFilter || extrasFilter) return true;
  if (postedAccuracyFilter) return true;
  if (flagsFilter) return true;
  if (deletedReasonFilter) return true;
  if (hideClearanceFilter || hideYoe6Filter || hideCitizenshipFilter
    || hideManagementFilter || hideNonUsFilter || hideNonFtFilter
    || hideAppliedCoFilter) return true;
  const fam = typeof filterFamilyForQueue === "function"
    ? filterFamilyForQueue(queue)
    : "open";
  const def = typeof defaultFilterStateForFamily === "function"
    ? defaultFilterStateForFamily(fam)
    : {};
  const defRegion = def.region != null ? String(def.region) : "";
  // Region only narrows when it differs from the family default
  // (Open default "us" → not "short list" for fetch-more).
  if (regionFilter && regionFilter !== defRegion) return true;
  return false;
}

/** Match total for the Filters result count (`N jobs`).
 *  Always /api/jobs ``total`` for the current queue+filter query — never
 *  jobs.length / visibleJobs().length (those grow on scroll). Sidebar
 *  ``counts[queue]`` is the unfiltered tab badge fallback only. */
function listFilterMatchTotal(loadedVisible) {
  const loaded = loadedVisible == null
    ? (typeof visibleJobs === "function" ? visibleJobs().length : 0)
    : loadedVisible;
  if (typeof jobsListTotal === "number" && Number.isFinite(jobsListTotal)) {
    return jobsListTotal;
  }
  const bucket = (typeof queue === "string" && queue && queue !== "all") ? queue : "";
  if (bucket && jobsListCounts && typeof jobsListCounts[bucket] === "number") {
    return jobsListCounts[bucket];
  }
  return loaded;
}


/** True when list filters match the Today preset (US · ≤5 YOE · posted ≤2d).
 *  The Today button is a one-shot preset, not its own filter dim — pressed
 *  state follows whether those dims are currently active. */
function todayPresetActive() {
  const p = TODAY_FILTER_PRESET;
  return regionFilter === (p.region || "us")
    && yoeFilter === (p.yoe || "")
    && dateFilter === (p.date || "")
    && (workModeFilter || "") === (p.mode || "")
    && (sourceFilter || "") === (p.source || "")
    && (salaryFilter || "") === (p.salary || "")
    && (applyFilter || "") === (p.apply || "")
    && (extrasFilter || "") === (p.extras || "")
    && (postedAccuracyFilter || "") === (p.postedAccuracy || "")
    && (flagsFilter || "") === (p.flags || "")
    && (groupBy || "none") === (p.group || "none")
    && (sortBy || "pulled") === (p.sort || "pulled");
}

function updateFiltersChrome(visibleCount) {
  const n = activeFilterCount();
  const vis = listFilterMatchTotal(visibleCount);
  const label = document.getElementById("filters-toggle-label");
  const toggle = document.getElementById("filters-toggle");
  const popClear = document.getElementById("filters-popover-clear");
  const todayBtn = document.getElementById("filters-today");
  const title = filtersToggleTitle(n, vis);
  const chrome = filtersToggleChrome(n, vis);
  const word = document.getElementById("filters-toggle-word");
  const badge = document.getElementById("filters-active-badge");
  const count = document.getElementById("filters-match-count");
  if (word) word.textContent = chrome.word;
  if (badge) {
    badge.hidden = chrome.badge === "";
    badge.textContent = chrome.badge;
  }
  if (count) {
    count.hidden = chrome.count === "";
    count.textContent = chrome.count;
  }
  if (label && !word) label.textContent = filtersToggleLabel(n, vis);
  if (toggle) {
    toggle.classList.toggle("has-active", n > 0);
    toggle.title = title;
    toggle.setAttribute("aria-label", title);
  }
  if (popClear) popClear.disabled = n === 0;
  if (todayBtn && typeof todayPresetActive === "function") {
    const on = todayPresetActive();
    todayBtn.classList.toggle("is-active", on);
    todayBtn.setAttribute("aria-pressed", on ? "true" : "false");
  }
}

const FILTERS_HOVER_OPEN_MS = 667;
let filtersHoverOpenTimer = null;

function clearFiltersHoverOpenTimer() {
  if (filtersHoverOpenTimer == null) return;
  clearTimeout(filtersHoverOpenTimer);
  filtersHoverOpenTimer = null;
}

function setFiltersPopoverOpen(open) {
  const wrap = document.getElementById("list-filters");
  const toggle = document.getElementById("filters-toggle");
  if (!wrap || !toggle) return;
  clearFiltersHoverOpenTimer();
  wrap.classList.toggle("open", !!open);
  toggle.setAttribute("aria-expanded", open ? "true" : "false");
  if (!open) {
    const ae = document.activeElement;
    if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
  }
}

function filtersPopoverIsVisible() {
  const wrap = document.getElementById("list-filters");
  return !!(wrap && wrap.classList.contains("open"));
}

function setAddJobPopoverOpen(open) {
  const wrap = document.getElementById("add-job-wrap");
  const btn = document.getElementById("add-job-btn");
  if (!wrap || !btn) return;
  wrap.classList.toggle("open", !!open);
  btn.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {
    requestAnimationFrame(() => document.getElementById("add-job-url")?.focus());
  } else {
    const ae = document.activeElement;
    if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
  }
}

function addJobPopoverIsVisible() {
  const wrap = document.getElementById("add-job-wrap");
  if (!wrap) return false;
  if (wrap.classList.contains("open")) return true;
  try {
    return wrap.matches(":hover") || wrap.matches(":focus-within");
  } catch (_) {
    return false;
  }
}

const DOSSIER_ACTION_POPOVER_IDS = ["fill-wrap", "resume-wrap"];

function setDossierActionPopoverOpen(wrapId, open) {
  const wrap = document.getElementById(wrapId);
  if (!wrap) return;
  wrap.classList.toggle("open", !!open);
  const menuBtn = wrap.querySelector(".fill-menu-btn, .resume-menu-btn");
  if (menuBtn) menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
  if (!open) {
    const ae = document.activeElement;
    if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
  }
}

function closeDossierActionPopovers() {
  for (const id of DOSSIER_ACTION_POPOVER_IDS) {
    setDossierActionPopoverOpen(id, false);
  }
}

loadFilterState();

const TEST_MODE_STORAGE_KEY = "jobHunterTestMode";
const PARTYROCK_STORAGE_KEY = "jobHunterPartyRock";
// Catalog SSOT: dashboard/static/filters_snapshot.js (from discovery_sources.py).
// `var`, not `const`: the snapshot already var-declares this name on the shared
// classic-script global. A second `const` is a SyntaxError, so app.js never runs.
var DISCOVERY_SOURCE_CATALOG = Array.isArray(window.DISCOVERY_SOURCE_CATALOG)
  ? window.DISCOVERY_SOURCE_CATALOG
  : [];
const INDIA_ONLY_SOURCE_IDS = DISCOVERY_SOURCE_CATALOG
  .filter(c => c && c.india_only)
  .map(c => c.id);
function isIndiaOnlySource(id) {
  return INDIA_ONLY_SOURCE_IDS.includes(id)
    || DISCOVERY_SOURCE_CATALOG.some(c => c.id === id && c.india_only);
}

/** Always the full wired catalog; never let a short API/run list shrink Settings. */
function mergedDiscoverySourceCatalog(disc) {
  const base = Array.isArray(DISCOVERY_SOURCE_CATALOG) ? DISCOVERY_SOURCE_CATALOG : [];
  const extra = (disc && Array.isArray(disc.source_catalog)) ? disc.source_catalog : [];
  const byId = {};
  for (const row of base) {
    if (row && row.id) byId[row.id] = { ...row };
  }
  for (const row of extra) {
    if (!row || !row.id) continue;
    byId[row.id] = { ...(byId[row.id] || {}), ...row };
  }
  const ordered = [];
  const seen = new Set();
  for (const row of base) {
    if (!row || !row.id || seen.has(row.id)) continue;
    ordered.push(byId[row.id]);
    seen.add(row.id);
  }
  for (const row of extra) {
    if (!row || !row.id || seen.has(row.id)) continue;
    ordered.push(byId[row.id]);
    seen.add(row.id);
  }
  return ordered;
}
const DISCOVERY_SOURCES_STORAGE_KEY = "jobHunterDiscoverySources";
const SOURCE_DAYS_MIN = 1;
const SOURCE_DAYS_MAX = 10;

const STUCK_STATUSES = new Set(["stuck", "blocked_captcha"]);
const READY_STATUSES = new Set(["ready_for_review"]);
const PROGRESS_STATUSES = new Set([...ACTIVE_PROGRESS_STATUSES, "resume_ready"]);
/** Ready / CAPTCHA hold blocks Fill while browser still held (UI-002/008). */
const HOLD_BUSY_STATUSES = new Set(["ready_for_review", "blocked_captcha"]);
const OPEN_STATUSES = new Set(["discovered"]);
/** Legacy holding-pen statuses — treated as Deleted until/after migration. */
const LEGACY_SKIPPED_STATUSES = new Set([
  "skipped_manual", "skipped_duplicate", "skipped_contract", "skipped_easy_apply",
]);

function storageGet(key, storage = localStorage) {
  try { return storage.getItem(key); } catch (_) { return null; }
}

function storageSet(key, value, storage = localStorage) {
  try { storage.setItem(key, value); } catch (_) { /* quota / blocked */ }
}

function loadTestModeSetting() {
  const raw = storageGet(TEST_MODE_STORAGE_KEY);
  if (raw === null) return true;
  return raw !== "0" && raw !== "false";
}

function saveTestModeSetting(on) {
  storageSet(TEST_MODE_STORAGE_KEY, on ? "1" : "0");
}

function loadPartyRockSetting() {
  const raw = storageGet(PARTYROCK_STORAGE_KEY);
  if (raw === null) return true;
  return raw !== "0" && raw !== "false";
}

function savePartyRockSetting(on) {
  storageSet(PARTYROCK_STORAGE_KEY, on ? "1" : "0");
}

function defaultDiscoverySourceMap() {
  const m = {};
  // India-only sources default OFF (India region is opt-in); the rest default ON.
  for (const s of DISCOVERY_SOURCE_CATALOG) m[s.id] = !s.india_only;
  return m;
}

/** In-memory source map; server is source of truth after first sync. */
let _discoverySourceMap = null;
let _discoverySourcesServerSynced = false;
let _discoverySourcesSeedInFlight = false;

function sourceMapFromServer(disc) {
  const raw = disc && disc.discover_sources;
  if (!raw || typeof raw !== "object") return null;
  const defaults = defaultDiscoverySourceMap();
  for (const s of DISCOVERY_SOURCE_CATALOG) {
    if (Object.prototype.hasOwnProperty.call(raw, s.id)) {
      defaults[s.id] = !!raw[s.id];
    }
  }
  return defaults;
}

function loadDiscoverySourceSettingsLocal() {
  const defaults = defaultDiscoverySourceMap();
  try {
    const raw = localStorage.getItem(DISCOVERY_SOURCES_STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return defaults;
    for (const s of DISCOVERY_SOURCE_CATALOG) {
      if (Object.prototype.hasOwnProperty.call(parsed, s.id)) {
        defaults[s.id] = !!parsed[s.id];
      }
    }
    return defaults;
  } catch (e) {
    return defaults;
  }
}

function loadDiscoverySourceSettings() {
  if (_discoverySourceMap) return { ..._discoverySourceMap };
  // Prefer last server payload already on discoveryState.
  const fromServer = sourceMapFromServer(discoveryState);
  if (fromServer) {
    _discoverySourceMap = fromServer;
    _discoverySourcesServerSynced = true;
    return { ...fromServer };
  }
  const local = loadDiscoverySourceSettingsLocal();
  _discoverySourceMap = local;
  return { ...local };
}

function saveDiscoverySourceSettingsLocal(map) {
  const out = defaultDiscoverySourceMap();
  if (map && typeof map === "object") {
    for (const s of DISCOVERY_SOURCE_CATALOG) {
      if (Object.prototype.hasOwnProperty.call(map, s.id)) out[s.id] = !!map[s.id];
    }
  }
  try {
    localStorage.setItem(DISCOVERY_SOURCES_STORAGE_KEY, JSON.stringify(out));
  } catch (_) { /* ignore quota */ }
  return out;
}

function saveDiscoverySourceSettings(map) {
  const out = defaultDiscoverySourceMap();
  if (map && typeof map === "object") {
    for (const s of DISCOVERY_SOURCE_CATALOG) {
      if (Object.prototype.hasOwnProperty.call(map, s.id)) out[s.id] = !!map[s.id];
    }
  }
  _discoverySourceMap = out;
  saveDiscoverySourceSettingsLocal(out);
  return out;
}

/**
 * Apply server discover_sources when present; once-seed from localStorage if
 * the server has never saved source toggles.
 */
async function syncDiscoverySourcesFromStatus(disc) {
  if (!disc) return;
  if (isGuestRole()) return;
  const fromServer = sourceMapFromServer(disc);
  if (fromServer) {
    _discoverySourceMap = fromServer;
    _discoverySourcesServerSynced = true;
    saveDiscoverySourceSettingsLocal(fromServer);
    return;
  }
  if (_discoverySourcesServerSynced || _discoverySourcesSeedInFlight) return;
  if (disc.discover_sources_set) return;
  // Server empty — seed once from localStorage (or defaults).
  const seed = loadDiscoverySourceSettingsLocal();
  _discoverySourcesSeedInFlight = true;
  try {
    const { ok, data } = await apiPost("/api/discover/settings", {
      discover_sources: seed,
    }, { alertOnError: false });
    if (ok && data && data.discover_sources) {
      const mapped = sourceMapFromServer(data) || seed;
      _discoverySourceMap = mapped;
      _discoverySourcesServerSynced = true;
      saveDiscoverySourceSettingsLocal(mapped);
      if (discoveryState) {
        discoveryState = {
          ...discoveryState,
          discover_sources: data.discover_sources,
          discover_sources_set: true,
        };
      }
    }
  } catch (_) { /* ignore */ }
  finally {
    _discoverySourcesSeedInFlight = false;
  }
}

function enabledDiscoverySourceIds() {
  const map = loadDiscoverySourceSettings();
  return DISCOVERY_SOURCE_CATALOG.map(s => s.id).filter(id => map[id] !== false);
}

function sourceSupportsRecency(source) {
  if (source && typeof source.recency === "boolean") return source.recency;
  const id = typeof source === "string" ? source : source?.id;
  return DISCOVERY_SOURCE_CATALOG.some(s => s.id === id && s.recency);
}

function sourceDaysMax(sourceId) {
  return sourceId === "builtin" ? 30 : SOURCE_DAYS_MAX;
}

function clampSourceDays(value, fallback = 7, max = SOURCE_DAYS_MAX) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(SOURCE_DAYS_MIN, Math.min(max, Math.round(n)));
}

function lastDaysOptionLabel(d) {
  return d === 1 ? "last 1 day" : `last ${d} days`;
}

function sourceDaysSelectOptions(selectedVal, { includeAuto = false, autoLabel = "Auto" } = {}) {
  const parts = [];
  if (includeAuto) {
    parts.push(`<option value="auto" ${selectedVal === "auto" ? "selected" : ""}>${escapeHtml(autoLabel)}</option>`);
  }
  for (let d = SOURCE_DAYS_MIN; d <= SOURCE_DAYS_MAX; d++) {
    const sel = selectedVal === d ? "selected" : "";
    parts.push(`<option value="${d}" ${sel}>${escapeHtml(lastDaysOptionLabel(d))}</option>`);
  }
  return parts.join("");
}

function effectiveSourceDays(sourceId, disc) {
  const max = sourceDaysMax(sourceId);
  const fallback = sourceId === "builtin" ? 30 : 7;
  const pinned = disc?.source_days?.[sourceId];
  if (pinned != null && pinned !== "") return clampSourceDays(pinned, fallback, max);
  if (sourceId === "builtin") return 30;
  const blanket = disc?.default_days;
  if (blanket != null && blanket !== "") return clampSourceDays(blanket);
  const adaptive = Number(disc?.adaptive_recency_days || disc?.builtin_days_since_updated || fallback);
  return clampSourceDays(adaptive, fallback, max);
}

function isSourceDaysPinned(sourceId, disc) {
  const pinned = disc?.source_days?.[sourceId];
  return pinned != null && pinned !== "";
}

async function saveDefaultDaysSetting(value, { clearOverrides = true } = {}) {
  const payload = value === "auto" || value === "" || value == null
    ? { default_days: null, clear_source_day_overrides: !!clearOverrides }
    : { default_days: Number(value), clear_source_day_overrides: !!clearOverrides };
  if (payload.default_days != null) {
    if (payload.default_days < SOURCE_DAYS_MIN || payload.default_days > SOURCE_DAYS_MAX) return;
  }
  const { ok, data } = await apiPost("/api/discover/settings", payload, {
    onError: (err) => {
      alert(err.error || "Could not save lookback period.");
      renderDiscoverPopover(discoveryState);
    },
  });
  if (!ok) return;
  discoveryState = {
    ...(discoveryState || {}),
    default_days: data.default_days ?? null,
    source_days: data.source_days || {},
    builtin_days_since_updated: data.builtin_days_since_updated,
  };
  renderDiscoverPopover(discoveryState);
}

async function saveSourceDaysSetting(sourceId, value) {
  const clear = value === "auto" || value === "" || value == null;
  const days = clear ? null : Number(value);
  const max = sourceDaysMax(sourceId);
  if (!clear && (days < SOURCE_DAYS_MIN || days > max)) return;
  const { ok, data } = await apiPost("/api/discover/settings", {
    source_days: { [sourceId]: clear ? null : days },
  }, {
    onError: (err) => {
      alert(err.error || "Could not save lookback period.");
      renderDiscoverPopover(discoveryState);
    },
  });
  if (!ok) return;
  discoveryState = {
    ...(discoveryState || {}),
    source_days: data.source_days || {},
    default_days: data.default_days ?? ((discoveryState || {}).default_days ?? null),
    builtin_days_since_updated: data.builtin_days_since_updated,
  };
  renderDiscoverPopover(discoveryState);
}

async function toggleDiscoverySource(sourceId, checked) {
  const map = loadDiscoverySourceSettings();
  map[sourceId] = !!checked;
  // Keep at least one source on — re-check if user turned the last one off.
  if (!Object.values(map).some(Boolean)) {
    map[sourceId] = true;
    alert("Enable at least one discovery source.");
  }
  saveDiscoverySourceSettings(map);
  const { ok, data } = await apiPost("/api/discover/settings", {
    discover_sources: map,
  }, {
    onError: (err) => {
      alert(err.error || "Could not save discovery sources.");
      renderDiscoverPopover(discoveryState);
    },
  });
  if (!ok) return;
  _discoverySourcesServerSynced = true;
  if (data && data.discover_sources) {
    const mapped = sourceMapFromServer(data) || map;
    _discoverySourceMap = mapped;
    discoveryState = {
      ...(discoveryState || {}),
      discover_sources: data.discover_sources,
      discover_sources_set: true,
    };
  }
  renderDiscoverPopover(discoveryState);
}

async function saveAtsFetchMode(mode) {
  const normalized = mode === "full" ? "full" : "hot";
  const { ok, data } = await apiPost("/api/discover/settings", {
    ats_fetch_mode: normalized,
  }, {
    onError: (err) => {
      alert(err.error || "Could not save ATS mode.");
      renderDiscoverPopover(discoveryState);
    },
  });
  if (!ok) return;
  discoveryState = {
    ...(discoveryState || {}),
    ats_fetch_mode: data.ats_fetch_mode || normalized,
    ats_hot_mode: (data.ats_fetch_mode || normalized) === "hot",
  };
  renderDiscoverPopover(discoveryState);
}

// Discover popover US/India region toggles. PATCHes /api/discover/settings and
// updates local state. When India turns on the first time, auto-enable the
// India-only sources so a following Discover run actually uses them.
async function toggleDiscoverRegion(region, checked) {
  const regs = getEnabledRegions();
  let us = regs.includes("us");
  let india = regs.includes("india");
  if (region === "us") us = !!checked;
  else if (region === "india") india = !!checked;
  if (!us && !india) {
    // Never allow zero regions — snap the just-cleared one back on.
    if (region === "us") us = true; else india = true;
    alert("Keep at least one region on.");
  }
  if (region === "india" && india) {
    const map = loadDiscoverySourceSettings();
    for (const id of INDIA_ONLY_SOURCE_IDS) map[id] = true;
    saveDiscoverySourceSettings(map);
  }
  const { ok, data } = await apiPost("/api/discover/settings", {
    discover_us: us,
    discover_india: india,
    ...(region === "india" && india
      ? { discover_sources: loadDiscoverySourceSettings() }
      : {}),
  }, {
    onError: (d) => {
      alert(d.error || "Could not save region settings.");
      renderDiscoverPopover(discoveryState);
    },
  });
  if (!ok) return;
  discoveryState = {
    ...(discoveryState || {}),
    discover_us: data.discover_us !== undefined ? data.discover_us : us,
    discover_india: data.discover_india !== undefined ? data.discover_india : india,
  };
  updateEnabledRegionsFromDiscovery(discoveryState);
  renderDiscoverPopover(discoveryState);
  render();
}

let testModeEnabled = loadTestModeSetting();
let partyRockEnabled = loadPartyRockSetting();

function statusLabel(s) {
  return (s || "unknown").replaceAll("_", " ");
}

function queueBucket(status) {
  if (status === "deleted" || LEGACY_SKIPPED_STATUSES.has(status)) return "deleted";
  if (STUCK_STATUSES.has(status)) return "stuck";
  if (READY_STATUSES.has(status)) return "ready";
  if (PROGRESS_STATUSES.has(status)) return "progress";
  if (OPEN_STATUSES.has(status)) return "open";
  // Leftover cancelled statuses migrate to Open server-side.
  if (status === "cancelled") return "open";
  if (status === "applied") return "applied";
  return "open";
}

/** Sidebar square + banner pulse: live pipeline vs parked waiting-on-you.
 *  active/orange: tailoring, navigating, filling, resuming
 *  ready/green:   resume_ready, ready_for_review, blocked_captcha
 *  none:          Open/applied/stuck/deleted — keep queueBucket rail color
 */
function jobActivityDot(job) {
  const status = (job && job.status) || "";
  if (ACTIVE_PROGRESS_STATUSES.has(status)) return "active";
  if (status === "resume_ready" || HOLD_BUSY_STATUSES.has(status)) return "ready";
  return "";
}

/** Normalize aliases so clearance / clearance_or_intel share one group, etc. */
function normalizeDeletedReasonCode(code) {
  const key = String(code || "").trim().toLowerCase();
  if (!key) return "";
  if (key === "clearance") return "clearance_or_intel";
  if (key === "seniority") return "management_track";
  if (key === "non_us") return "non_us_location";
  if (key === "manual") return "user";
  if (key === "apply_resolve_failed") return "unresolved_apply_url";
  if (key === "dead_apply_url") return "closed_posting";
  return key;
}

/** True for prune/empty umbrella codes and concrete link_liveness stamps. */
function isClosedPostingReasonKey(key) {
  const k = String(key || "").trim().toLowerCase();
  if (!k) return false;
  if (k === "closed_posting" || k === "dead_apply_url" || k === "dead_link") return true;
  return /^(dead|closed)\//i.test(k);
}

function deletedReasonCodes(job) {
  const raw = job?.deleted_reason ?? job?.deleted_reasons;
  if (raw == null || raw === "") return [];
  const parts = Array.isArray(raw)
    ? raw.map(c => String(c).trim()).filter(Boolean)
    : String(raw).split(/[,|;]+/).map(s => s.trim()).filter(Boolean);
  const seen = new Set();
  const out = [];
  for (const p of parts) {
    const n = normalizeDeletedReasonCode(p);
    if (!n || seen.has(n)) continue;
    seen.add(n);
    out.push(n);
  }
  return out;
}

function deletedReasonLabel(code, { short = false } = {}) {
  if (!code) return short ? "No reason" : "";
  const key = normalizeDeletedReasonCode(code);
  const entry = DELETED_REASON_LABELS[key] || DELETED_REASON_LABELS[String(code).trim().toLowerCase()];
  if (entry) return short ? entry.short : entry.long;
  // Keep concrete dead/404 and closed/lever codes readable as-is.
  const raw = String(code).trim();
  if (/^(dead|closed)\//i.test(raw)) {
    return short ? raw.toLowerCase() : raw.toLowerCase();
  }
  const human = raw.replaceAll("_", " ");
  if (!human) return short ? "No reason" : "";
  return short ? human.replace(/\b\w/g, c => c.toUpperCase()) : human;
}

/** Human-readable reason(s); null when none (omit in compact UI). */
function formatDeletedReasons(job, { short = false } = {}) {
  const codes = deletedReasonCodes(job);
  if (!codes.length) return null;
  return codes.map(c => deletedReasonLabel(c, { short })).join(" · ");
}

function deletedReasonGroupKey(job) {
  const codes = deletedReasonCodes(job);
  if (codes.length) {
    const first = codes[0];
    if (isClosedPostingReasonKey(first)) return "closed_posting";
    return first;
  }
  if (job && job.closed_posting) return "closed_posting";
  return "";
}

function isHiddenFromDeletedUi(job) {
  if (!job) return false;
  const status = String(job.status || "");
  if (status !== "deleted" && !LEGACY_SKIPPED_STATUSES.has(status)) return false;
  return HIDDEN_FROM_DELETED_UI_REASONS.has(deletedReasonGroupKey(job));
}

function deletedReasonGroupTotal(key) {
  const k = key == null ? "" : String(key);
  // Non-null object = server GROUP BY totals. Missing key is 0, never
  // the virtual-list loaded length (that number grows as you scroll).
  if (deletedReasonCounts && typeof deletedReasonCounts === "object") {
    const n = Number(deletedReasonCounts[k]);
    if (Number.isFinite(n)) return Math.max(0, n);
    return 0;
  }
  return null;
}

/** Jobs already in memory for one sidebar category (hidden prune reasons excluded). */
function countLoadedDeletedReason(key) {
  const k = key == null ? "" : String(key);
  let n = 0;
  for (const j of jobs || []) {
    if (!j) continue;
    if (typeof isHiddenFromDeletedUi === "function" && isHiddenFromDeletedUi(j)) continue;
    const gk = typeof deletedReasonGroupKey === "function" ? deletedReasonGroupKey(j) : "";
    if (typeof HIDDEN_FROM_DELETED_UI_REASONS !== "undefined"
      && HIDDEN_FROM_DELETED_UI_REASONS.has(gk)) {
      continue;
    }
    if (gk === k) n++;
  }
  return n;
}

/**
 * Fold server count keys through the same aliases as row grouping.
 * Otherwise a header keyed ``clearance`` has a count and zero children
 * (rows land under ``clearance_or_intel``).
 */
function canonicalizeDeletedReasonCounts(raw) {
  const out = Object.create(null);
  if (!raw || typeof raw !== "object") return out;
  for (const [rawKey, rawN] of Object.entries(raw)) {
    const n = Number(rawN);
    if (!Number.isFinite(n) || n <= 0) continue;
    let key = rawKey == null ? "" : String(rawKey);
    if (key === "__none__") key = "";
    if (typeof isClosedPostingReasonKey === "function" && isClosedPostingReasonKey(key)) {
      key = "closed_posting";
    } else if (typeof normalizeDeletedReasonCode === "function") {
      key = normalizeDeletedReasonCode(key);
    }
    out[key] = (out[key] || 0) + Math.max(0, n);
  }
  return out;
}

function deletedReasonGroupLabel(key) {
  return deletedReasonLabel(key, { short: true }) || "No reason";
}

function deletedReasonGroupSortIndex(key) {
  const idx = DELETED_REASON_ORDER.indexOf(key);
  if (idx !== -1) return idx;
  return key ? DELETED_REASON_ORDER.length - 1.5 : DELETED_REASON_ORDER.length;
}

function normalizeCompanyName(name) {
  // Keep in lockstep with scripts/text_normalize.py normalize_company().
  let s = String(name || "").toLowerCase();
  s = s.replace(/\b(inc|llc|corp|corporation|ltd|co|company|group|technologies|technology)\b\.?/g, "");
  s = s.replace(/[^a-z0-9]+/g, "");
  return s;
}

function companyKey(job) {
  const persisted = String((job && job.company_key) || "").trim();
  if (persisted) return persisted;
  return normalizeCompanyName(job && job.company) || "(unknown)";
}

// The age column is a *posted* age: postedAgeDays / postedAgeLabel come from
// job_sort.js, so the label and the Posted sort always read the same resolved
// date. It must never fall back to created_at - an undated row that labels
// itself "0d" while sorting to the bottom is exactly what made Posted look
// unsorted.

function fillOutcome(job, { full = false } = {}) {
  const d = (job.status_detail || "").trim();
  if (!d) return null;
  const bucket = queueBucket(job.status);
  if (bucket === "stuck" || bucket === "ready" || bucket === "progress") {
    const one = d.split(/[\n\r]/)[0].trim();
    // List rows stay compact; dossier identity band shows the full status_detail.
    if (full) return one;
    return one.length > 120 ? one.slice(0, 117) + "…" : one;
  }
  return null;
}

/** Ashby anti-spam flag guidance when fill status_detail mentions it. */
function ashbySpamHintHtml(job) {
  const d = (job.status_detail || "").toLowerCase();
  if (
    !d.includes("ashby spam")
    && !d.includes("possible spam")
    && !d.includes("ashby_spam")
  ) {
    return "";
  }
  return `<div class="fill-outcome" style="border-color:#e8913a;color:#fcd9b6">`
    + `Ashby flagged this browser session as possible spam. `
    + `Close the fill window → Start again (fresh session), or submit from `
    + `Chrome incognito with the apply URL. Reloading the same tab usually `
    + `does not clear the flag.</div>`;
}

/** companyKey -> count of jobs with status applied (rebuilt each render). */
let companyAppliedCounts = new Map();

function rebuildCompanyAppliedCounts() {
  const counts = new Map();
  for (const j of jobs) {
    if (j.status !== "applied") continue;
    const key = companyKey(j);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  companyAppliedCounts = counts;
}

function companyApplyCountLookup(companyOrJob) {
  const key = companyOrJob && typeof companyOrJob === "object"
    ? companyKey(companyOrJob)
    : (normalizeCompanyName(companyOrJob) || "(unknown)");
  return companyAppliedCounts.get(key) || 0;
}

function companyApplyCountBadgeHtml(companyOrJob) {
  const n = companyApplyCountLookup(companyOrJob);
  if (!n) return "";
  const title = n === 1 ? "Applied 1 time to this company" : `Applied ${n} times to this company`;
  return `<span class="tag applied-count" title="${escapeAttr(title)}">${n}x</span>`;
}

function companyAppliedInfo(company) {
  const key = normalizeCompanyName(company);
  if (!key) return null;
  const count = companyApplyCountLookup(key);
  if (!count) return null;
  const applied = jobs.filter(j => j.status === "applied" && companyKey(j) === key);
  let latest = 0;
  for (const j of applied) {
    const t = Date.parse(j.updated_at || j.created_at || "") || 0;
    if (t > latest) latest = t;
  }
  const lastDays = latest ? Math.max(0, Math.floor((Date.now() - latest) / 86400000)) : null;
  return { count, lastDays };
}

/** Other non-skipped listings at the same company (excludes `job`).
 * Applies the same title / non-US / clearance / YOE / citizen-GC filters
 * as discovery — per sibling only (not stale). Senior/junior/mid stay;
 * civilian Security Engineer without clearance language stays.
 */
function companySiblings(job) {
  const key = companyKey(job);
  return jobs.filter(j => {
    if (j.id === job.id) return false;
    if (companyKey(j) !== key) return false;
    if (LEGACY_SKIPPED_STATUSES.has(j.status) || j.status === "deleted") return false;
    if (isExcludedTitle(j.title)) return false;
    if (!locationMatchesRegions(j.location, getEnabledRegions())) return false;
    if (jobRequiresClearance(j)) return false;
    if (jobRequiresExcessiveYoe(j)) return false;
    if (jobRequiresCitizenOrGc(j)) return false;
    return true;
  });
}

function jobMatchesQueue(j) {
  const b = queueBucket(j.status);
  switch (queue) {
    case "stuck": return b === "stuck";
    case "ready": return b === "ready";
    case "progress": return b === "progress";
    case "open": return b === "open" && !isNeedsUrlListing(j);
    case "skipped": return false; // Skipped holding pen removed — use Deleted
    case "applied": return b === "applied";
    case "deleted": return b === "deleted";
    case "all": return b !== "applied" && b !== "deleted";
    default: return true;
  }
}

function jobMatchesWorkModeFilter(j) {
  if (!workModeFilter) return true;
  // Categorical mode: require Remote/~Remote (etc.). Unlike YOE/pay/date,
  // unknown and other modes do not pass — Remote must not flood with
  // unstamped or clearly Hybrid/In-person rows.
  if (stampedApproxPrefix(j && j.work_mode)) {
    const raw = String(j.work_mode).trim().replace(/^~+/, "").toLowerCase();
    if (workModeFilter === "unknown") return false;
    return raw === workModeFilter;
  }
  const { mode } = jobWorkModeDisplay(j);
  if (workModeFilter === "unknown") return mode === "unknown";
  return mode === workModeFilter;
}

function jobMatchesYoeFilter(j) {
  if (!yoeFilter) return true;
  const { n: ymin, approx } = jobMinYoeDisplay(j);
  if (yoeFilter === "has") return ymin != null;
  if (yoeFilter === "unknown") return ymin == null;
  if (listFilterUnsurePasses(ymin == null, approx)) return true;
  if (yoeFilter === "le3") return ymin <= 3;
  if (yoeFilter === "lt5") return ymin < 5;
  if (yoeFilter === "le5") return ymin <= 5;
  if (yoeFilter === "le6") return ymin <= 6;
  return true;
}

function jobMatchesPostedAccuracyFilter(j) {
  if (!postedAccuracyFilter) return true;
  const posted = typeof jobPostedDisplay === "function"
    ? jobPostedDisplay(j)
    : { time: null, approx: false };
  if (postedAccuracyFilter === "exact") return posted.time != null && !posted.approx;
  if (postedAccuracyFilter === "approx") return posted.time != null && !!posted.approx;
  if (postedAccuracyFilter === "unknown") return posted.time == null;
  return true;
}

function jobIsUnresolvedApplyUrl(job) {
  if (!job) return false;
  const href = (typeof applicationHref === "function" ? applicationHref(job) : "")
    || job.apply_url || "";
  if (href && typeof isAcceptedApplyHopDestination === "function"
      && isAcceptedApplyHopDestination(href)) {
    return false;
  }
  return !!(job.unresolved_apply_url || applyUrlNeedsResolution(job));
}

function jobHasDirectListingUrl(job) {
  // True for Greenhouse (including grnh.se), Lever, Ashby, Workday, other
  // non-aggregator http(s) apply/listing URLs. Aggregators stay false so a
  // LinkedIn/Indeed/Dice stamp can still show Unresolved URL.
  if (!job) return false;
  const urls = [job.apply_url, job.job_url, job.source_url];
  if (Array.isArray(job.alternate_urls)) {
    for (const item of job.alternate_urls) {
      urls.push(typeof item === "string" ? item : item && (item.url || item.href));
    }
  }
  const resolution = job.apply_url_resolution;
  if (resolution && resolution.url) urls.push(resolution.url);
  return urls.some((raw) => {
    const href = String(raw || "").trim();
    if (!/^https?:\/\//i.test(href)) return false;
    if (typeof isAggregatorHost === "function" && isAggregatorHost(href)) return false;
    if (/\.(png|jpe?g|gif|webp|svg|css|js|mjs|woff2?|ttf|eot|ico)(\?|$)/i.test(href)) return false;
    try {
      const host = new URL(href).hostname.replace(/^www\./, "").toLowerCase();
      if (!host || host.includes("appcast.io") || host.includes("adzuna.")) return false;
      return true;
    } catch (_) {
      return false;
    }
  });
}

function jobShowsUnresolvedUrlBadge(job) {
  // Badge predicate: hide when a direct ATS/company URL is already present,
  // even if unresolved_apply_url is still stamped. Otherwise keep the stamp
  // or the existing aggregator check (Dice/Jobright filter behavior is separate).
  if (!job || jobHasDirectListingUrl(job)) return false;
  return !!(
    job.unresolved_apply_url
    || (typeof jobIsUnresolvedApplyUrl === "function" && jobIsUnresolvedApplyUrl(job))
  );
}

function jobHasResolvedAtsUrl(job) {
  if (!job || isEasyApplyJob(job)) return false;
  const href = applicationHref(job);
  return !!href && !isAggregatorHost(href);
}

function jobHasAggregatorApplyUrl(job) {
  if (!job || isEasyApplyJob(job)) return false;
  const href = applicationHref(job);
  return !!href && isAggregatorHost(href);
}

function jobIsClosedOrDead(job) {
  if (!job) return false;
  if (job.closed_posting) return true;
  for (const code of deletedReasonCodes(job)) {
    if (code === "closed_posting" || /^(dead|closed)\//i.test(code)) return true;
  }
  return /^(dead|closed)\//i.test(String(job.deleted_reason || ""));
}

function jobMatchesApplyFilter(j) {
  const key = applyFilter || extrasFilter;
  if (!key) return true;
  if (key === "has_url") return !!applicationHref(j);
  if (key === "missing_url") return !applicationHref(j);
  if (key === "unresolved_url") return jobIsUnresolvedApplyUrl(j);
  if (key === "resolved_ats") return jobHasResolvedAtsUrl(j);
  if (key === "aggregator_url") return jobHasAggregatorApplyUrl(j);
  if (key === "easy_apply") return isEasyApplyJob(j);
  if (key === "needs_url") return isNeedsUrlListing(j);
  return true;
}

function jobMatchesFlagsFilter(j) {
  const key = flagsFilter || extrasFilter;
  if (!key) return true;
  if (key === "multi_opening") return !!j.multi_opening;
  if (key === "multi_source") return jobSourceNames(j).length > 1;
  if (key === "no_jd") return jobIsIncompleteOrMissingJd(j);
  if (key === "has_jd") return jobHasDescription(j) && !jobIsIncompleteOrMissingJd(j);
  if (key === "stale") return isStaleListing(j);
  if (key === "closed_dead") return jobIsClosedOrDead(j);
  if (key === "clearance") return !!j.clearance;
  if (key === "us_person") return !!j.us_person;
  if (key === "staffing_agency") return !!j.staffing_agency;
  if (key === "no_visa") return j.visa_sponsorship === "no";
  if (key === "yes_visa") return j.visa_sponsorship === "yes";
  if (key === "c2c") return !!j.c2c;
  return true;
}

function jobMatchesDeletedReasonFilter(j) {
  if (!deletedReasonFilter) return true;
  const codes = deletedReasonCodes(j);
  if (deletedReasonFilter === "__none__") {
    return codes.length === 0 && !(j && j.closed_posting);
  }
  const want = normalizeDeletedReasonCode(deletedReasonFilter);
  // Umbrella: closed_posting (and concrete dead/404, closed/lever, …) match
  // the same Deleted sidebar group — never zero results for one ATS code.
  if (isClosedPostingReasonKey(want) || isClosedPostingReasonKey(deletedReasonFilter)) {
    return jobIsClosedOrDead(j);
  }
  return codes.includes(want);
}

function jobMatchesDateFilter(j) {
  if (!dateFilter) return true;
  const posted = typeof jobPostedDisplay === "function"
    ? jobPostedDisplay(j)
    : { time: datePostedTime(j), approx: false };
  const t = posted.time;
  const unknown = t == null;
  const approx = !!posted.approx;
  if (listFilterUnsurePasses(unknown, approx)) return true;
  // Same calendar-day age as the Posted column / export Nd filters.
  const ageDays = typeof postedAgeDays === "function"
    ? postedAgeDays(j)
    : (Date.now() - t) / 86400000;
  if (ageDays == null) return true;
  if (dateFilter === "older") return ageDays > 30;
  const windowMatch = /^(\d+)d$/.exec(dateFilter);
  if (windowMatch) return ageDays <= Number(windowMatch[1]);
  return true;
}

function jobMatchesSalaryFilter(j) {
  if (!salaryFilter) return true;
  const { min, approx } = jobSalaryDisplay(j);
  if (salaryFilter === "has") return min != null;
  if (salaryFilter === "unknown") return min == null;
  if (listFilterUnsurePasses(min == null, approx)) return true;
  if (salaryFilter === "ge100") return min >= 100000;
  if (salaryFilter === "ge150") return min >= 150000;
  if (salaryFilter === "ge200") return min >= 200000;
  if (salaryFilter === "le120") return min <= 120000;
  return true;
}

/** List rows omit JD bodies; prefer has_description, then cache, then preview. */
function jobHasDescription(job) {
  if (!job) return false;
  try {
    if (typeof jdCache !== "undefined" && jdCache && job.id) {
      const cached = jdCache.get(job.id);
      if (cached && String(cached.text || "").trim()) return true;
    }
  } catch (_) { /* node tests / no cache */ }
  if (job.has_description === true) return true;
  return String(job.job_description || "").trim().length > 0;
}

/**
 * Match Flags → "No / incomplete JD". Same predicate as the Incomplete JD
 * sidebar chip. Prefer server ``jd_incomplete`` (from jd_full); fall back to
 * missing description. Never infer incompleteness from the trimmed list preview.
 */
function jobIsIncompleteOrMissingJd(job) {
  if (!job) return true;
  if (job.jd_incomplete === true) return true;
  if (job.jd_incomplete === false) return false;
  return !jobHasDescription(job);
}

/** Keep in sync with scripts/jd_quality.looks_truncated_jd (full body only). */
function looksTruncatedJd(text) {
  let t = String(text || "").replace(
    /\s*… \[full text in resumes\/<id>\/jd_full\.txt\]\s*$/,
    "",
  ).trim();
  if (!t) return true;
  if (t.length < 200) return true;
  if (t.length >= 1800) return false;
  const hasSection = /(?:^|\n)[ \t>#*\-]{0,4}(?:\d+[.)]\s*)?(responsibilit\w*|requirements?|qualifications?|what you.?ll do|what we.?re looking|about the role|duties|must have|preferred|desired skills?|position requirements?|minimum qualifications?|how to apply|benefits)\b/im.test(t);
  if (!hasSection) return true;
  const endsMid = !/[.!?\"')\]]$/.test(t);
  if (t.length < 1200 && endsMid) return true;
  return false;
}

function jobMatchesExtrasFilter(j) {
  return jobMatchesApplyFilter(j) && jobMatchesFlagsFilter(j);
}

function jobMatchesSourceFilter(j) {
  if (!sourceFilter) return true;
  const names = jobSourceNames(j);
  // No source → cannot match a specific source (was: pass-all, false positives).
  if (!names.length) return false;
  if (names.some(n => stampedApproxPrefix(n))) return true;
  const want = sourceFilter.toLowerCase();
  return names.some(n => String(n).toLowerCase() === want)
    || String(j.source || "").toLowerCase() === want;
}

/** Placeholder hint for fielded search (kept in sync with index.html). */
const SEARCH_PLACEHOLDER = "Search… or company: x jd: y";

const SEARCH_FIELD_ALIAS = {
  jd: "jd",
  description: "jd",
  title: "title",
  company: "company",
  id: "id",
  source: "source",
  location: "location",
  tag: "tag",
  mode: "tag",
};

/** Tokenize search input; quoted segments stay intact (commas literal). */
function tokenizeSearchInput(raw) {
  const s = String(raw || "");
  const out = [];
  let i = 0;
  while (i < s.length) {
    while (i < s.length && /\s/.test(s[i])) i++;
    if (i >= s.length) break;
    if (s[i] === '"') {
      i++;
      let buf = "";
      while (i < s.length && s[i] !== '"') buf += s[i++];
      if (i < s.length && s[i] === '"') i++;
      out.push({ quoted: true, text: buf });
      continue;
    }
    let buf = "";
    while (i < s.length && !/\s/.test(s[i]) && s[i] !== '"') buf += s[i++];
    if (buf) out.push({ quoted: false, text: buf });
  }
  return out;
}

/**
 * Parse list search.
 * - Bare tokens (whitespace): AND across combined haystack. Commas in bare ≈ whitespace (still AND).
 * - field: values — prefixes combinable with AND; comma-separated values within one field = OR.
 * - Optional quotes: company: "foo, bar" is one literal needle.
 */
function parseSearchQuery(raw) {
  const tokens = tokenizeSearchInput(raw);
  const fields = {};
  const bare = [];
  const fieldRe = /^(jd|description|title|company|id|source|location|tag|mode):(.*)$/i;

  const addFieldAlts = (key, alts) => {
    const canon = SEARCH_FIELD_ALIAS[String(key || "").toLowerCase()];
    if (!canon) return;
    if (!fields[canon]) fields[canon] = [];
    for (const alt of alts) {
      const v = String(alt || "").trim().toLowerCase();
      if (v && !fields[canon].includes(v)) fields[canon].push(v);
    }
  };

  const isFieldTok = (tok) => !!(tok && !tok.quoted && fieldRe.test(tok.text));

  const pushUnquotedAlts = (s, alts) => {
    for (const part of String(s || "").split(",")) {
      const v = part.trim();
      if (v) alts.push(v);
    }
  };

  let i = 0;
  while (i < tokens.length) {
    const tok = tokens[i];
    if (!tok.quoted) {
      const m = tok.text.match(fieldRe);
      if (m) {
        const alts = [];
        if (m[2]) pushUnquotedAlts(m[2], alts);
        i++;
        while (i < tokens.length && !isFieldTok(tokens[i])) {
          const n = tokens[i];
          if (n.quoted) alts.push(n.text);
          else pushUnquotedAlts(n.text, alts);
          i++;
        }
        addFieldAlts(m[1], alts);
        continue;
      }
    }
    if (tok.quoted) {
      const v = String(tok.text || "").trim().toLowerCase();
      if (v) bare.push(v);
    } else {
      pushUnquotedAlts(tok.text, bare);
    }
    i++;
  }

  // Dedupe bare while preserving order (pushUnquoted may re-add)
  const bareOut = [];
  for (const t of bare) {
    const v = String(t || "").trim().toLowerCase();
    if (v && !bareOut.includes(v)) bareOut.push(v);
  }
  return { fields, bare: bareOut };
}

/** Slim list fields + chip/tag text (no JD body). */
function jobSearchSlimHaystack(job) {
  if (!job) return "";
  const parts = [
    job.company,
    job.title,
    job.id,
    job.location,
  ];
  try {
    if (typeof jobSourceNames === "function") {
      for (const n of jobSourceNames(job)) parts.push(n);
    }
  } catch (_) { /* tests */ }
  try {
    const wm = typeof jobWorkModeDisplay === "function"
      ? jobWorkModeDisplay(job)
      : { mode: job.work_mode, approx: false };
    if (wm && wm.mode && wm.mode !== "unknown") {
      parts.push(wm.mode);
      if (typeof formatWorkMode === "function") {
        parts.push(formatWorkMode(wm.mode, !!wm.approx));
      }
    }
  } catch (_) { /* ignore */ }
  try {
    const y = typeof jobMinYoeDisplay === "function"
      ? jobMinYoeDisplay(job)
      : { n: job.min_yoe, approx: false };
    if (y && y.n != null && typeof formatYoeLabel === "function") {
      parts.push(formatYoeLabel(y.n, !!y.approx, true));
    }
  } catch (_) { /* ignore */ }
  try {
    const s = typeof jobSalaryDisplay === "function"
      ? jobSalaryDisplay(job)
      : { min: null, max: null, approx: false };
    if (s && (s.min != null || s.max != null) && typeof formatSalaryLabel === "function") {
      parts.push(formatSalaryLabel(s.min, s.max, { approx: !!s.approx, compact: true }));
    }
  } catch (_) { /* ignore */ }
  if (job.clearance) parts.push("clearance");
  if (job.us_person) parts.push("us person", "us_person");
  if (job.staffing_agency) parts.push("staffing agency", "staffing_agency");
  if (job.visa_sponsorship === "no") parts.push("no visa", "visa_sponsorship");
  if (job.visa_sponsorship === "yes") parts.push("yes visa", "visa_sponsorship");
  if (job.c2c) parts.push("c2c", "contract");
  if (job.unresolved_apply_url) parts.push("unresolved url", "unresolved_apply_url");
  if (job.closed_posting || job.closed_posting_label) {
    parts.push("closed posting", "closed_posting", String(job.closed_posting_label || job.deleted_reason || ""));
  }
  if (job.multi_opening) parts.push("multi");
  const incompleteJd = typeof jobIsIncompleteOrMissingJd === "function"
    ? jobIsIncompleteOrMissingJd(job)
    : !!(job && job.jd_incomplete);
  if (incompleteJd) {
    parts.push("incomplete", "incomplete jd", "no jd");
  }
  return parts.filter(Boolean).join(" ").toLowerCase();
}

/** JD text available without a server round-trip (cache and/or preview). */
function jobSearchLocalJd(job) {
  if (!job) return "";
  const parts = [];
  try {
    if (typeof jdCache !== "undefined" && jdCache && job.id) {
      const cached = jdCache.get(job.id);
      if (cached && cached.text) parts.push(String(cached.text));
    }
  } catch (_) { /* node tests */ }
  if (job.job_description) parts.push(String(job.job_description));
  return parts.join("\n").toLowerCase();
}

function searchFieldOrMatch(haystack, alts) {
  if (!alts || !alts.length) return true;
  const h = String(haystack || "");
  return alts.some(a => h.includes(a));
}

function searchTokenInJd(job, token, hits) {
  const t = String(token || "").toLowerCase();
  if (!t) return true;
  if (jobSearchLocalJd(job).includes(t)) return true;
  if (hits && typeof hits.get === "function") {
    const set = hits.get(t);
    if (set && typeof set.has === "function" && job && set.has(job.id)) return true;
  }
  return false;
}

/** Tokens that may need server-side jd_full grep (jd: + bare). */
function searchTokensNeedingJd(parsed) {
  const out = [];
  const add = (t) => {
    const v = String(t || "").trim().toLowerCase();
    if (v && !out.includes(v)) out.push(v);
  };
  if (!parsed) return out;
  for (const t of (parsed.fields && parsed.fields.jd) || []) add(t);
  for (const t of parsed.bare || []) add(t);
  return out;
}

/**
 * Match one job against a parsed query.
 * hits: Map<token, Set<jobId>> from GET /api/jobs/search (optional).
 */
function jobMatchesSearchQuery(job, parsed, hits) {
  if (!parsed) return true;
  const fields = parsed.fields || {};
  const bare = parsed.bare || [];
  if (!Object.keys(fields).length && !bare.length) return true;

  const slim = jobSearchSlimHaystack(job);
  const company = String(job && job.company || "").toLowerCase();
  const title = String(job && job.title || "").toLowerCase();
  const id = String(job && job.id || "").toLowerCase();
  const location = String(job && job.location || "").toLowerCase();
  let source = "";
  try {
    source = (typeof jobSourceNames === "function" ? jobSourceNames(job) : [])
      .join(" ").toLowerCase();
  } catch (_) {
    source = String(job && job.source || "").toLowerCase();
  }

  if (fields.company && !searchFieldOrMatch(company, fields.company)) return false;
  if (fields.title && !searchFieldOrMatch(title, fields.title)) return false;
  if (fields.id && !searchFieldOrMatch(id, fields.id)) return false;
  if (fields.location && !searchFieldOrMatch(location, fields.location)) return false;
  if (fields.source && !searchFieldOrMatch(source, fields.source)) return false;
  if (fields.tag && !searchFieldOrMatch(slim, fields.tag)) return false;
  if (fields.jd) {
    if (!fields.jd.some(t => searchTokenInJd(job, t, hits))) return false;
  }
  for (const t of bare) {
    if (slim.includes(t) || searchTokenInJd(job, t, hits)) continue;
    return false;
  }
  return true;
}

function scheduleJdSearch() {
  const parsed = parseSearchQuery(searchText);
  const tokens = searchTokensNeedingJd(parsed);
  const gen = ++jdSearchGen;
  if (!tokens.length) {
    jdSearchTokenHits = null;
    return;
  }
  const q = tokens.join(" ");
  // Cap ids so the default search stays small. The server index is complete;
  // a caller can still pass a higher limit.
  fetch(`/api/jobs/search?q=${encodeURIComponent(q)}&limit=400&timeout=1.5`)
    .then(res => (res.ok ? res.json() : null))
    .then(data => {
      if (gen !== jdSearchGen) return;
      if (!data || !data.hits) return;
      const map = new Map();
      for (const [tok, ids] of Object.entries(data.hits)) {
        map.set(String(tok).toLowerCase(), new Set(Array.isArray(ids) ? ids : []));
      }
      jdSearchTokenHits = map;
      try { render(); } catch (_) { /* boot */ }
    })
    .catch(() => { /* keep prior hits */ });
}

function jobMatchesSearch(j) {
  if (!searchText || !String(searchText).trim()) return true;
  const parsed = parseSearchQuery(searchText);
  return jobMatchesSearchQuery(j, parsed, jdSearchTokenHits);
}

/** Sidebar list filters (not the KPI tab / queue). Shared by list + KPI counts. */
function jobMatchesFitHides(j) {
  if (typeof FitFilters === "undefined") return true;
  const spec = {
    hide_clearance: hideClearanceFilter ? "1" : "",
    hide_yoe6: hideYoe6Filter ? "1" : "",
    hide_citizenship: hideCitizenshipFilter ? "1" : "",
    hide_management: hideManagementFilter ? "1" : "",
    hide_non_us: hideNonUsFilter ? "1" : "",
    hide_non_ft: hideNonFtFilter ? "1" : "",
    hide_applied_co: hideAppliedCoFilter ? "1" : "",
    appliedCompanies: hideAppliedCoFilter ? appliedCompanyMap() : null,
  };
  return !FitFilters.hiddenByFit(j, spec);
}

function jobMatchesListFilters(j) {
  return jobMatchesFitHides(j)
    && jobMatchesWorkModeFilter(j)
    && jobMatchesYoeFilter(j)
    && jobMatchesDateFilter(j)
    && jobMatchesPostedAccuracyFilter(j)
    && jobMatchesSalaryFilter(j)
    && jobMatchesApplyFilter(j)
    && jobMatchesFlagsFilter(j)
    && jobMatchesDeletedReasonFilter(j)
    && jobMatchesRegion(j)
    && jobMatchesSourceFilter(j)
    && jobMatchesSearch(j);
}

function filterFamilyForBucket(bucket) {
  if (bucket === "applied") return "applied";
  if (bucket === "deleted") return "deleted";
  if (bucket === "open") return "open";
  return "pipeline";
}

/** Saved filters for a family; active family uses live globals (search debounce, etc.). */
function filterStateForFamily(family) {
  if (family === filterFamilyForQueue(queue)) return captureFilterState();
  return filterStateByFamily[family] || {};
}

/** Evaluate list filters from a snapshot without mutating globals. */
function jobMatchesListFiltersForState(state, j, family = null) {
  const saved = captureFilterState();
  const savedFam = filterFamilyForQueue(queue);
  applyFilterState(state, family != null ? family : savedFam);
  const ok = jobMatchesListFilters(j);
  applyFilterState(saved, savedFam);
  return ok;
}

function jobMatchesListFiltersForFamily(family, j) {
  return jobMatchesListFiltersForState(filterStateForFamily(family), j, family);
}

function dupeGroupStorageKey(g) {
  const ck = String((g && g.company_key) || "").trim().toLowerCase();
  const tk = String((g && g.title_key) || "").trim().toLowerCase();
  return `dupe:${ck}\x1e${tk}`;
}

function normalizeNearDuplicateSummary(raw) {
  const out = { groups_total: 0, jobs_total: 0, truncated: false, pending: false, groups: [] };
  if (!raw || typeof raw !== "object") return out;
  out.pending = !!raw.pending;
  const groupsRaw = Array.isArray(raw.groups) ? raw.groups : [];
  out.groups = groupsRaw.map((g) => {
    const count = Number(g && g.count);
    if (!Number.isFinite(count) || count < 2) return null;
    const company = String((g && g.company) || "").trim();
    const title = String((g && g.title) || "").trim();
    if (!company || !title) return null;
    const jobIds = Array.isArray(g && g.job_ids)
      ? g.job_ids.map((id) => String(id || "").trim()).filter(Boolean)
      : [];
    const members = Array.isArray(g && g.members)
      ? g.members.map((m) => {
        if (!m || typeof m !== "object") return null;
        const id = String(m.id || "").trim();
        if (!id) return null;
        return {
          id,
          company: String(m.company || company).trim(),
          title: String(m.title || title).trim(),
          apply_url: String(m.apply_url || "").trim(),
          source: String(m.source || "").trim(),
        };
      }).filter(Boolean)
      : [];
    return {
      company, title, count: Math.trunc(count),
      company_key: String((g && g.company_key) || "").trim(),
      title_key: String((g && g.title_key) || "").trim(),
      confidence: String((g && g.confidence) || "ambiguous").trim() || "ambiguous",
      job_ids: jobIds, members,
      members_truncated: !!(g && g.members_truncated),
    };
  }).filter(Boolean);
  const groupsTotalRaw = Number(raw.groups_total);
  const jobsTotalRaw = Number(raw.jobs_total);
  out.groups_total = Number.isFinite(groupsTotalRaw)
    ? Math.max(out.groups.length, Math.trunc(groupsTotalRaw))
    : out.groups.length;
  const jobsFromGroups = out.groups.reduce((sum, g) => sum + g.count, 0);
  out.jobs_total = Number.isFinite(jobsTotalRaw)
    ? Math.max(jobsFromGroups, Math.trunc(jobsTotalRaw))
    : jobsFromGroups;
  out.truncated = !!raw.truncated || out.groups_total > out.groups.length;
  if (out.groups.length || out.groups_total > 0) out.pending = false;
  return out;
}

function activeNearDuplicateSummary() {
  const raw = (queue === "dupes" && nearDuplicateOpenDupes)
    ? nearDuplicateOpenDupes
    : nearDuplicateOpen;
  return normalizeNearDuplicateSummary(raw);
}

function isDupesGroupExpanded(key) {
  if (expandedGroups.has(`dupe-collapsed:${key}`)) return false;
  return expandedGroups.has(key) || queue === "dupes";
}

function toggleDupesGroup(key) {
  if (isDupesGroupExpanded(key)) expandedGroups.add(`dupe-collapsed:${key}`);
  else expandedGroups.delete(`dupe-collapsed:${key}`);
  render();
}

function jobInNearDupGroup(job, group) {
  if (!job || !group) return false;
  const ids = Array.isArray(group.job_ids) ? group.job_ids : [];
  if (job.id && ids.includes(job.id)) return true;
  const members = Array.isArray(group.members) ? group.members : [];
  return members.some((m) => m && m.id === job.id);
}

function dupeGroupJobs(group) {
  if (!group) return [];
  const loaded = new Map();
  for (const job of jobs) {
    if (job && job.id) loaded.set(job.id, job);
  }
  const ids = (group.job_ids && group.job_ids.length)
    ? group.job_ids
    : (group.members || []).map((m) => m && m.id).filter(Boolean);
  const out = [];
  for (const id of ids) {
    let job = loaded.get(id);
    if (!job) {
      const member = (group.members || []).find((m) => m && m.id === id);
      if (!member) continue;
      job = {
        id: member.id,
        company: member.company,
        title: member.title,
        apply_url: member.apply_url,
        source: member.source,
        status: "discovered",
      };
    }
    if (queueBucket(job.status) !== "open") continue;
    if (isNeedsUrlListing(job)) continue;
    if (!jobMatchesListFilters(job)) continue;
    out.push(job);
  }
  return out;
}

function visibleDupesJobs() {
  const summary = activeNearDuplicateSummary();
  const seen = new Set();
  const out = [];
  for (const group of summary.groups) {
    for (const job of dupeGroupJobs(group)) {
      if (!job.id || seen.has(job.id)) continue;
      seen.add(job.id);
      out.push(job);
    }
  }
  return out;
}

async function hideDupeGroupExtras(groupKey) {
  if (isGuestRole()) return;
  const summary = activeNearDuplicateSummary();
  const group = summary.groups.find((g) => dupeGroupStorageKey(g) === groupKey) || null;
  if (!group || String(group.confidence) !== "same_apply_url") return;
  const groupJobs = dupeGroupJobs(group);
  if (groupJobs.length < 2) return;
  let keeper = groupJobs.find((j) => j.id === selectedId) || groupJobs[0];
  const losers = groupJobs.filter((j) => j.id !== keeper.id);
  const msg = (
    `Hide ${losers.length} listing(s) with the same normalized apply URL?\n\n`
    + `Keeps: ${keeper.company || group.company} — ${keeper.title || group.title} (${keeper.id})\n\n`
    + "Others move to Deleted. Different-URL groups are never bulk-cleaned."
  );
  if (!confirm(msg)) return;
  let failed = 0;
  let moved = 0;
  for (const j of losers) {
    const wasDeleted = j.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(j.status);
    const { ok } = await apiPost(
      `/api/jobs/${encodeURIComponent(j.id)}`,
      undefined,
      { method: "DELETE", failLabel: "Delete", alertOnError: false },
    );
    if (!ok) failed += 1;
    else if (!wasDeleted) moved += 1;
  }
  if (failed && typeof showToast === "function") {
    showToast(`${failed} delete(s) failed — list will refresh.`, { title: "Hide extras" });
  }
  if (moved && typeof adjustJobsListDeletedCount === "function") adjustJobsListDeletedCount(moved);
  if (typeof invalidateJobsListCache === "function") invalidateJobsListCache();
  nearDuplicateOpenDupes = null;
  _nearDupFullRevision = null;
  await ensureNearDuplicatesFull({ force: true, merge: true });
  if (typeof poll === "function") poll();
}

async function ensureNearDuplicatesFull({ force = false, merge = false } = {}) {
  const rev = typeof lastJobsRevision === "number" ? lastJobsRevision : null;
  if (!force && nearDuplicateOpenDupes && _nearDupFullRevision != null && rev != null
      && _nearDupFullRevision === rev) {
    if (merge && queue === "dupes" && nearDupMemberJobs.length) {
      applyJobsPage(nearDupMemberJobs, { reset: false });
      render();
    }
    return;
  }
  if (_nearDupFullInFlight) return;
  _nearDupFullInFlight = true;
  const fillGen = _jobsFillGen;
  try {
    const res = await fetch("/api/jobs/near-duplicates", { credentials: "same-origin" });
    if (!res.ok) return;
    const data = await res.json();
    if (fillGen !== _jobsFillGen) return;
    if (data && data.near_duplicate_open) {
      const summary = normalizeNearDuplicateSummary(data.near_duplicate_open);
      nearDuplicateOpen = summary;
      nearDuplicateOpenDupes = summary;
      const got = Number(data.revision);
      _nearDupFullRevision = Number.isFinite(got) ? got : (rev != null ? rev : -1);
    }
    nearDupMemberJobs = Array.isArray(data.jobs) ? data.jobs : [];
    if (merge && queue === "dupes" && nearDupMemberJobs.length) {
      applyJobsPage(nearDupMemberJobs, { reset: false });
    }
    if (typeof renderDupesQueueChip === "function") renderDupesQueueChip();
    if (merge || queue === "dupes") render();
  } catch (_) { /* chip stays at the last summary */ }
  finally {
    _nearDupFullInFlight = false;
  }
}

function scheduleNearDupChip() {
  if (nearDuplicateOpen && _nearDupFullRevision != null
      && _nearDupFullRevision === lastJobsRevision) return;
  ensureNearDuplicatesFull({ force: false, merge: queue === "dupes" });
}

function visibleJobs() {
  if (queue === "dupes") return visibleDupesJobs();
  let list = jobs.filter(j => {
    if (queue === "deleted") {
      if (!(j.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(j.status))) return false;
      return !isHiddenFromDeletedUi(j);
    }
    if (j.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(j.status)) return false;
    return !isHiddenUntouchedListing(j);
  });
  if (queue !== "deleted") {
    list = list.filter(jobMatchesQueue);
  }
  return list.filter(jobMatchesListFilters);
}

function groupPriorityStatus(items) {
  let best = null, bestIdx = Infinity;
  for (const j of items) {
    const idx = PRIORITY_ORDER.indexOf(j.status);
    const effIdx = idx === -1 ? PRIORITY_ORDER.length : idx;
    if (effIdx < bestIdx) { bestIdx = effIdx; best = j.status; }
  }
  return best;
}

function sortItems(items, key) {
  if (key === "company") items.sort((a, b) => (a.company || "").localeCompare(b.company || ""));
  else if (key === "status") items.sort((a, b) => statusPriorityIndex(a.status) - statusPriorityIndex(b.status));
  else if (key === "yoe") {
    items.sort((a, b) => {
      const ay = jobMinYoeDisplay(a).n;
      const by = jobMinYoeDisplay(b).n;
      const aUnk = ay == null;
      const bUnk = by == null;
      if (aUnk !== bUnk) return aUnk ? 1 : -1;
      if (ay !== by) return ay - by;
      return compareByPulled(a, b);
    });
  } else if (key === "salary" || key === "salary_asc") {
    const asc = key === "salary_asc";
    items.sort((a, b) => {
      const am = jobSalaryDisplay(a).min;
      const bm = jobSalaryDisplay(b).min;
      const aUnk = am == null;
      const bUnk = bm == null;
      if (aUnk !== bUnk) return aUnk ? 1 : -1;
      if (am !== bm) return asc ? am - bm : bm - am;
      return compareByPulled(a, b);
    });
  } else if (key === "multi_opening") {
    items.sort((a, b) => {
      const aM = !!a.multi_opening;
      const bM = !!b.multi_opening;
      if (aM !== bM) return aM ? -1 : 1;
      return compareByPulled(a, b);
    });
  } else if (key === "date") {
    items.sort(compareByPosted);
  } else {
    // Default / "pulled": newest pull/seen first (matches list age crumb).
    items.sort(typeof compareByPulled === "function" ? compareByPulled : compareByPosted);
  }
  return items;
}

/** Wired Discover sources for the list Source filter — catalog SSOT, not loaded jobs. */
function discoverySourceFilterEntries() {
  const catalog = Array.isArray(DISCOVERY_SOURCE_CATALOG) ? DISCOVERY_SOURCE_CATALOG : [];
  return catalog
    .filter(c => c && c.id)
    .map(c => ({ id: String(c.id), label: String(c.label || c.id) }));
}

/**
 * Sidebar / Filters `#source-filter` options.
 * Always the full wired catalog (filters_snapshot / discovery_sources), never a
 * unique-set of currently loaded stamp rows — otherwise the list grows as
 * infinite-scroll pages accumulate.
 * Loaded-job hits may annotate labels as counts only; they must not add/remove rows.
 */
function populateSourceFilter() {
  const sel = document.getElementById("source-filter");
  if (!sel) return;
  const current = sourceFilter;
  const entries = discoverySourceFilterEntries();
  const counts = Object.create(null);
  for (const j of (Array.isArray(jobs) ? jobs : [])) {
    const names = typeof jobSourceNames === "function" ? jobSourceNames(j) : [];
    for (const n of names) {
      const key = String(n || "").trim().toLowerCase();
      if (!key) continue;
      counts[key] = (counts[key] || 0) + 1;
    }
  }
  const idSet = new Set(entries.map(e => e.id.toLowerCase()));
  sel.innerHTML = '<option value="">All sources</option>' +
    entries.map(e => {
      const n = counts[e.id.toLowerCase()] || 0;
      const label = n > 0 ? `${e.label} (${n})` : e.label;
      return `<option value="${escapeHtml(e.id)}">${escapeHtml(label)}</option>`;
    }).join("");
  // Sticky orphan selection (legacy / non-catalog id) — keep selectable, do not grow from jobs.
  if (current && !idSet.has(String(current).toLowerCase())) {
    sel.insertAdjacentHTML(
      "beforeend",
      `<option value="${escapeHtml(current)}">${escapeHtml(current)}</option>`
    );
  }
  sel.value = current || "";
  sel.dataset.catalogCount = String(entries.length);
}

function populateDeletedReasonFilter() {
  const sel = document.getElementById("deleted-reason-filter");
  if (!sel) return;
  // Collapse concrete dead/closed/* stamps into the unified closed_posting group.
  if (isClosedPostingReasonKey(deletedReasonFilter)) {
    deletedReasonFilter = "closed_posting";
  }
  const current = deletedReasonFilter;
  const reasonSet = new Set();
  if (deletedReasonCounts && typeof deletedReasonCounts === "object") {
    for (const key of Object.keys(deletedReasonCounts)) {
      if (HIDDEN_FROM_DELETED_UI_REASONS.has(key)) continue;
      if (Number(deletedReasonCounts[key]) > 0) {
        // "" is the "No reason" group — never emit value="" (that's All reasons).
        if (key === "" || key === "__none__") continue;
        reasonSet.add(key);
      }
    }
  }
  for (const j of jobs) {
    if (j.status !== "deleted" && !LEGACY_SKIPPED_STATUSES.has(j.status)) continue;
    if (isHiddenFromDeletedUi(j)) continue;
    for (const code of deletedReasonCodes(j)) {
      const key = isClosedPostingReasonKey(code) ? "closed_posting" : code;
      if (HIDDEN_FROM_DELETED_UI_REASONS.has(key)) continue;
      reasonSet.add(key);
    }
    if (j.closed_posting) reasonSet.add("closed_posting");
  }
  const reasons = Array.from(reasonSet);
  reasons.sort((a, b) => {
    const ai = deletedReasonGroupSortIndex(a);
    const bi = deletedReasonGroupSortIndex(b);
    if (ai !== bi) return ai - bi;
    return deletedReasonGroupLabel(a).localeCompare(deletedReasonGroupLabel(b));
  });
  sel.innerHTML = '<option value="">All reasons</option>'
    + '<option value="__none__">No reason</option>'
    + reasons.map(r =>
      `<option value="${escapeHtml(r)}">${escapeHtml(deletedReasonGroupLabel(r))}</option>`
    ).join("");
  if (current && current !== "__none__" && !reasons.includes(current)) {
    sel.insertAdjacentHTML(
      "beforeend",
      `<option value="${escapeHtml(current)}">${escapeHtml(deletedReasonGroupLabel(current))}</option>`
    );
  }
  sel.value = current || "";
  const group = sel.closest(".list-filter-group");
  if (group) group.classList.toggle("visible", queue === "deleted");
}

function toggleGroup(key) {
  if (expandedGroups.has(key)) expandedGroups.delete(key);
  else expandedGroups.add(key);
  render();
}

/** True when a Deleted reason category should show its nested jobs. */
function isDeletedReasonExpanded(key) {
  const k = key == null ? "" : String(key);
  if (expandedDeletedReasons.has(k)) return true;
  // Dropdown filter focuses one category — keep it open without mutating the set.
  if (!deletedReasonFilter) return false;
  if (deletedReasonFilter === "__none__") return k === "";
  return deletedReasonFilter === k;
}

function toggleDeletedReason(key) {
  const k = key == null ? "" : String(key);
  const opening = !expandedDeletedReasons.has(k);
  if (opening) expandedDeletedReasons.add(k);
  else expandedDeletedReasons.delete(k);
  if (opening) {
    deletedCategoryFocus = k;
    deletedCategoryPending = k;
    if (deletedReasonCategoryDone) delete deletedReasonCategoryDone[k];
    // A previous miss left the cursor mid-list while this header is still empty.
    if (countLoadedDeletedReason(k) === 0 && deletedReasonServerOffset) {
      delete deletedReasonServerOffset[k];
    }
  }
  render();
  if (typeof scrollOpenDeletedCategoryIntoView === "function") {
    scrollOpenDeletedCategoryIntoView();
  }
  if (typeof maybeFetchMoreQueue === "function") maybeFetchMoreQueue();
}

/** Last category (No reason) expands below the fold; pin its header so rows are visible. */
function scrollOpenDeletedCategoryIntoView() {
  if (queue !== "deleted") return;
  if (typeof deletedCategoryFocus !== "string") return;
  if (typeof isDeletedReasonExpanded === "function"
      && !isDeletedReasonExpanded(deletedCategoryFocus)) {
    return;
  }
  const list = document.getElementById("job-list");
  if (!list) return;
  const want = deletedCategoryFocus;
  let header = null;
  list.querySelectorAll(".job-row.reason-header[data-reason-key]").forEach(el => {
    if (header) return;
    if ((el.getAttribute("data-reason-key") || "") === want) header = el;
  });
  if (!header) return;
  const top = header.offsetTop;
  const viewBottom = list.scrollTop + (list.clientHeight || 0);
  if (top < list.scrollTop + 2 || top > viewBottom - 96) {
    list.scrollTop = Math.max(0, top);
  }
}

/** Group key for the current groupBy mode (null when ungrouped). */
function jobGroupKey(job) {
  if (!job || groupBy === "none") return null;
  if (groupBy === "source") return job.source || "(unknown source)";
  return companyKey(job);
}

/**
 * Single source of truth for list tint classes after any render/expand/select.
 * Job row: selected iff id === selectedId.
 * Group header: selected (darker orange) iff expanded OR contains selectedId.
 * Deleted reason header: selected iff expanded OR contains selectedId.
 */
function syncListSelection() {
  const list = document.getElementById("job-list");
  if (!list) return;
  list.querySelectorAll(".job-row[data-id]").forEach(row => {
    row.classList.toggle("selected", row.getAttribute("data-id") === selectedId);
  });
  const selectedKey = selectedId ? jobGroupKey(jobs.find(j => j.id === selectedId)) : null;
  list.querySelectorAll(".job-row.group-header[data-group]").forEach(header => {
    const key = header.getAttribute("data-group");
    header.classList.toggle("selected", expandedGroups.has(key) || (selectedKey != null && key === selectedKey));
  });
  const selectedReason = selectedId && queue === "deleted"
    ? deletedReasonGroupKey(jobs.find(j => j.id === selectedId) || {})
    : null;
  list.querySelectorAll(".job-row.reason-header[data-reason-key]").forEach(header => {
    const key = header.getAttribute("data-reason-key") || "";
    const open = isDeletedReasonExpanded(key);
    header.classList.toggle("selected", open || (selectedReason != null && key === selectedReason));
    header.setAttribute("aria-expanded", open ? "true" : "false");
    const icon = header.querySelector(".expand-icon");
    if (icon) icon.textContent = open ? "▾" : "▸";
  });
}

// datePostedSortKey / compareByPosted are provided by job_sort.js so Posted
// ordering stays consistent, kept in parity with scripts/discovery_filters.py.

function jsStringEscape(s) {
  return String(s).replace(/\\/g, "\\\\").replace(/'/g, "\\'");
}

/** Escape for double-quoted HTML attribute values (e.g. onclick="..."). */
function escapeAttr(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;");
}

function escapeHtml(s) {
  // Quotes are escaped too: output is interpolated into double-quoted
  // attributes (href=/value=/title=/data-*) fed with scraped data.
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** Private-use sentinels so prune wraps survive escapeHtml + markdown. */
const JD_PRUNE_MARK_OPEN = "\uE000";
const JD_PRUNE_MARK_CLOSE = "\uE001";
/** Search-hit sentinels (distinct from prune so both can nest). */
const SEARCH_MARK_OPEN = "\uE002";
const SEARCH_MARK_CLOSE = "\uE003";

/**
 * Needles for a rendered surface from a parsed query.
 * Fielded prefixes only hit their surface; bare terms hit every surface.
 * Returns lowercase needle strings (not the "company:" / "jd:" prefix).
 */
function searchNeedlesForSurface(parsed, surface) {
  if (!parsed) return [];
  const out = [];
  const add = (alts) => {
    for (const a of alts || []) {
      const v = String(a || "").trim().toLowerCase();
      if (v && !out.includes(v)) out.push(v);
    }
  };
  add(parsed.bare);
  const fields = parsed.fields || {};
  const surf = String(surface || "").toLowerCase();
  if (surf === "company") add(fields.company);
  else if (surf === "title") add(fields.title);
  else if (surf === "jd") add(fields.jd);
  else if (surf === "location") add(fields.location);
  else if (surf === "source") add(fields.source);
  else if (surf === "tag") add(fields.tag);
  else if (surf === "id") add(fields.id);
  return out;
}

/** Active search needles for a surface (empty search → []). */
function activeSearchNeedles(surface) {
  try {
    if (typeof searchText === "undefined" || !String(searchText || "").trim()) return [];
    return searchNeedlesForSurface(parseSearchQuery(searchText), surface);
  } catch (_) {
    return [];
  }
}

/** Case-insensitive substring ranges for needles; merged overlapping spans. */
function collectSearchMatchRanges(text, needles) {
  const s = String(text || "");
  if (!s || !needles || !needles.length) return [];
  const lower = s.toLowerCase();
  const ranges = [];
  for (const needle of needles) {
    const n = String(needle || "").toLowerCase();
    if (!n) continue;
    let from = 0;
    while (from < lower.length) {
      const idx = lower.indexOf(n, from);
      if (idx === -1) break;
      ranges.push([idx, idx + n.length]);
      from = idx + Math.max(1, n.length);
    }
  }
  return mergePruneMatchRanges(ranges);
}

function applySearchHighlightMarks(raw, ranges) {
  let s = String(raw == null ? "" : raw);
  if (!ranges || !ranges.length) return s;
  for (let i = ranges.length - 1; i >= 0; i--) {
    const start = Math.max(0, ranges[i][0]);
    const end = Math.min(s.length, ranges[i][1]);
    if (end <= start) continue;
    s = s.slice(0, start) + SEARCH_MARK_OPEN + s.slice(start, end) + SEARCH_MARK_CLOSE + s.slice(end);
  }
  return s;
}

function finalizeSearchHighlightHtml(html) {
  return String(html)
    .replaceAll(SEARCH_MARK_OPEN, '<mark class="search-hit">')
    .replaceAll(SEARCH_MARK_CLOSE, "</mark>");
}

/**
 * Layered private-use marks on raw text. layers[0] is outermost.
 * Overlap: prune outer + search inner (nested marks) — prune orange stays visible.
 */
function applyLayeredHighlightMarks(raw, layers) {
  const s = String(raw == null ? "" : raw);
  if (!layers || !layers.length) return s;
  const n = s.length;
  const opens = Array.from({ length: n + 1 }, () => []);
  const closes = Array.from({ length: n + 1 }, () => []);
  for (const layer of layers) {
    if (!layer || !layer.ranges || !layer.ranges.length) continue;
    for (const pair of layer.ranges) {
      const start = Math.max(0, pair[0]);
      const end = Math.min(n, pair[1]);
      if (end <= start) continue;
      opens[start].push(layer.open);
      closes[end].push(layer.close);
    }
  }
  let out = "";
  for (let i = 0; i < n; i++) {
    if (closes[i].length) {
      for (let j = closes[i].length - 1; j >= 0; j--) out += closes[i][j];
    }
    for (const o of opens[i]) out += o;
    out += s[i];
  }
  if (closes[n].length) {
    for (let j = closes[n].length - 1; j >= 0; j--) out += closes[n][j];
  }
  return out;
}

/** Escape + green search marks for a list/meta surface (company, title, …). */
function highlightSearchInText(text, surface) {
  const raw = text == null ? "" : String(text);
  if (!raw) return "";
  const needles = activeSearchNeedles(surface);
  if (!needles.length) return escapeHtml(raw);
  const ranges = collectSearchMatchRanges(raw, needles);
  if (!ranges.length) return escapeHtml(raw);
  return finalizeSearchHighlightHtml(escapeHtml(applySearchHighlightMarks(raw, ranges)));
}

function mergePruneMatchRanges(ranges) {
  if (!ranges.length) return [];
  const sorted = ranges.slice().sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const out = [[sorted[0][0], sorted[0][1]]];
  for (let i = 1; i < sorted.length; i++) {
    const [start, end] = sorted[i];
    const last = out[out.length - 1];
    if (start <= last[1]) last[1] = Math.max(last[1], end);
    else out.push([start, end]);
  }
  return out;
}

function yoePruneMatchOk(match) {
  const nums = [];
  for (let i = 1; i < match.length; i++) {
    const raw = match[i];
    if (raw == null || raw === "") continue;
    if (!/^\d{1,2}$/.test(String(raw))) continue;
    nums.push(parseInt(raw, 10));
  }
  if (!nums.length) return false;
  return Math.min(...nums) > MAX_ACCEPTABLE_MIN_YOE;
}

function isYoePruneHighlightRegex(rx) {
  return (
    rx === YOE_RANGE_RE ||
    rx === YOE_PLUS_ADDEND_RE ||
    rx === YOE_MIN_PLUS_RE ||
    rx === YOE_YEARS_PLUS_RE ||
    rx === YOE_YEARS_EXPERIENCE_RE ||
    rx === YOE_LABEL_RE ||
    rx === YOE_PLAIN_YEARS_EXP_RE
  );
}

function isYoeTagHighlightRegex(rx) {
  return isYoePruneHighlightRegex(rx) || (
    rx === YOE_FALLBACK_YEARS_OF_WORDS_EXP_RE ||
    rx === YOE_FALLBACK_YEARS_APOS_RE ||
    rx === YOE_FALLBACK_YEARS_NEAR_EXP_RE ||
    rx === YOE_FALLBACK_YEARS_PLUS_CTX_RE ||
    rx === YOE_FALLBACK_AT_LEAST_RE ||
    rx === YOE_FALLBACK_YEARS_MINIMUM_RE ||
    rx === YOE_FALLBACK_EXP_LABEL_RE ||
    rx === YOE_FALLBACK_YOE_ABBREV_RE ||
    rx === YOE_FALLBACK_RANGE_RE ||
    rx === YOE_FALLBACK_IN_ROLE_RE ||
    rx === YOE_FALLBACK_WORKING_AS_RE ||
    rx === YOE_FALLBACK_YEARS_IN_FIELD_RE
  );
}

function yoeMatchIsEducationEquivalent(blob, start, end) {
  const s = String(blob || "");
  const windowEnd = end == null ? s.length : Math.min(s.length, end + 48);
  if (!/\bequivalent\b/i.test(s.slice(start, windowEnd))) return false;
  return /\bor\s+$/i.test(s.slice(Math.max(0, start - 24), start));
}

function yoeMatchIsSoft(blob, start, end) {
  const s = String(blob || "");
  if (YOE_TENURE_BEFORE_RE.test(s.slice(Math.max(0, start - 64), start))) return true;
  if (YOE_SOFT_BEFORE_RE.test(s.slice(Math.max(0, start - 100), start))) return true;
  if (end != null && YOE_SOFT_AFTER_RE.test(s.slice(end, end + 48))) return true;
  if (yoeMatchIsEducationEquivalent(s, start, end)) return true;
  return false;
}

/** Pay / YOE / work-mode / visa substrings — always-on JD orange, not prune. */
function jdTagHighlightRegexes() {
  return [
    YOE_RANGE_RE,
    YOE_PLUS_ADDEND_RE,
    YOE_MIN_PLUS_RE,
    YOE_YEARS_PLUS_RE,
    YOE_YEARS_EXPERIENCE_RE,
    YOE_LABEL_RE,
    YOE_PLAIN_YEARS_EXP_RE,
    YOE_FALLBACK_YEARS_OF_WORDS_EXP_RE,
    YOE_FALLBACK_YEARS_APOS_RE,
    YOE_FALLBACK_YEARS_NEAR_EXP_RE,
    YOE_FALLBACK_YEARS_PLUS_CTX_RE,
    YOE_FALLBACK_AT_LEAST_RE,
    YOE_FALLBACK_YEARS_MINIMUM_RE,
    YOE_FALLBACK_EXP_LABEL_RE,
    YOE_FALLBACK_YOE_ABBREV_RE,
    YOE_FALLBACK_RANGE_RE,
    YOE_FALLBACK_IN_ROLE_RE,
    YOE_FALLBACK_WORKING_AS_RE,
    YOE_FALLBACK_YEARS_IN_FIELD_RE,
    WORK_MODE_HYBRID_RE,
    WORK_MODE_REMOTE_RE,
    WORK_MODE_ONSITE_RE,
    WORK_MODE_FALLBACK_HYBRID_RE,
    WORK_MODE_FALLBACK_REMOTE_RE,
    WORK_MODE_FALLBACK_ONSITE_RE,
    CITIZENSHIP_OR_GC_REQUIREMENT_RE,
    NO_VISA_SPONSORSHIP_RE,
    SPONSORS_VISA_RE,
    US_PERSON_REQUIRED_RE,
    JD_VISA_VISIBILITY_RE,
    CLEARANCE_REQUIREMENT_RE,
  ];
}

function salaryRangeHighlightGate(m) {
  const aRaw = m[1];
  const bRaw = m[2];
  const hasCur = /(?:\$|USD)/i.test(aRaw) || /(?:\$|USD)/i.test(bRaw);
  const bothKOrPlain = /(?:[kK]|\d{5,7})/.test(aRaw) && /(?:[kK]|\d{5,7})/.test(bRaw);
  return hasCur || bothKOrPlain;
}

function collectSalaryHighlightRanges(text) {
  const blob = String(text || "");
  if (!blob.trim()) return [];
  const ranges = [];
  const rangeSpans = [];
  const specs = [
    { re: SALARY_LABEL_RE, amounts: (m) => [m[1], m[2]] },
    { re: SALARY_RANGE_RE, amounts: (m) => [m[1], m[2]], gate: salaryRangeHighlightGate },
    { re: SALARY_DOLLAR_SINGLE_RE, amounts: (m) => [m[1], null], skipInSpan: true },
    { re: SALARY_FALLBACK_NEAR_KW_RE, amounts: (m) => [m[1] || m[3], m[2] || m[4]] },
    { re: SALARY_FALLBACK_UP_TO_RE, amounts: (m) => [m[1], null] },
    { re: SALARY_FALLBACK_FROM_RE, amounts: (m) => [m[1], null] },
    { re: SALARY_FALLBACK_BARE_K_RANGE_RE, amounts: (m) => [m[1], m[2]] },
  ];
  for (const { re, amounts, gate, skipInSpan } of specs) {
    if (!re || !re.source) continue;
    const sticky = new RegExp(re.source, `${String(re.flags || "").replace(/[gy]/g, "")}y`);
    for (let i = 0; i < blob.length; i++) {
      sticky.lastIndex = i;
      const match = sticky.exec(blob);
      if (!match || !match[0]) continue;
      const start = i;
      const end = i + match[0].length;
      if (skipInSpan && rangeSpans.some(([rs, rEnd]) => rs <= start && start < rEnd)) continue;
      if (gate && !gate(match)) continue;
      if (salaryIsHourly(blob, start, end)) continue;
      if (salaryIsFundingNoise(blob, start, end)) continue;
      const [aRaw, bRaw] = amounts(match);
      if (!salaryPairFromAmounts(aRaw, bRaw)) continue;
      ranges.push([start, end]);
      if (bRaw) rangeSpans.push([start, end]);
    }
  }
  return mergePruneMatchRanges(ranges);
}

function collectRegexMatchRanges(text, regexes, opts) {
  const s = String(text || "");
  const yoePruneOnly = !!(opts && opts.yoePruneOnly);
  if (!s || !regexes || !regexes.length) return [];
  const ranges = [];
  const n = s.length;
  for (const rx of regexes) {
    if (!rx || !rx.source) continue;
    const sticky = new RegExp(rx.source, `${String(rx.flags || "").replace(/[gy]/g, "")}y`);
    const tagSoft = isYoeTagHighlightRegex(rx);
    const pruneGate = yoePruneOnly && isYoePruneHighlightRegex(rx);
    // One left-to-right pass per regex. Rejected matches advance one char so
    // gate context is re-tested inside them, as the old per-char scan did.
    let pos = 0;
    while (pos < n) {
      sticky.lastIndex = pos;
      const match = sticky.exec(s);
      if (!match || !match[0]) { pos += 1; continue; }
      const start = match.index;
      const end = start + match[0].length;
      if ((tagSoft && yoeMatchIsSoft(s, start, end))
        || (pruneGate && !yoePruneMatchOk(match))) {
        pos += 1;
        continue;
      }
      ranges.push([start, end]);
      pos = end;
    }
  }
  return mergePruneMatchRanges(ranges);
}

function collectJdHighlightRanges(text, extraRegexes) {
  return mergePruneMatchRanges([
    ...collectSalaryHighlightRanges(text),
    ...collectRegexMatchRanges(text, jdTagHighlightRegexes(), { yoePruneOnly: false }),
    ...collectPruneMatchRanges(text, extraRegexes),
  ]);
}

/** Map a prune/delete reason code to the discovery regexes that produced it. */
function pruneHighlightRegexesForReason(code) {
  const key = normalizeDeletedReasonCode(code);
  if (key === "citizenship_or_greencard") {
    return [CITIZENSHIP_OR_GC_REQUIREMENT_RE, US_PERSON_REQUIRED_RE];
  }
  if (key === "clearance_or_intel") {
    return [CLEARANCE_REQUIREMENT_RE, INTEL_AGENCY_COMPANY_RE];
  }
  if (key === "excessive_yoe") {
    return [
      YOE_RANGE_RE,
      YOE_PLUS_ADDEND_RE,
      YOE_MIN_PLUS_RE,
      YOE_YEARS_PLUS_RE,
      YOE_YEARS_EXPERIENCE_RE,
      YOE_LABEL_RE,
      YOE_PLAIN_YEARS_EXP_RE,
      YOE_FALLBACK_YEARS_OF_WORDS_EXP_RE,
      YOE_FALLBACK_YEARS_APOS_RE,
      YOE_FALLBACK_YEARS_NEAR_EXP_RE,
      YOE_FALLBACK_YEARS_PLUS_CTX_RE,
      YOE_FALLBACK_AT_LEAST_RE,
      YOE_FALLBACK_YEARS_MINIMUM_RE,
      YOE_FALLBACK_EXP_LABEL_RE,
      YOE_FALLBACK_YOE_ABBREV_RE,
      YOE_FALLBACK_RANGE_RE,
      YOE_FALLBACK_IN_ROLE_RE,
      YOE_FALLBACK_WORKING_AS_RE,
      YOE_FALLBACK_YEARS_IN_FIELD_RE,
    ];
  }
  if (key === "management_track") return [SENIORITY_EXCLUDE_RE];
  if (key === "non_us_location") {
    return [NON_US_LOCATION_RE, INDIA_LOCATION_RE, INDIA_REMOTE_RE];
  }
  return [];
}

function jobPruneHighlightRegexes(job) {
  if (!job || job.status !== "deleted") return [];
  const codes = deletedReasonCodes(job);
  const seen = new Set();
  const out = [];
  for (const code of codes) {
    for (const rx of pruneHighlightRegexesForReason(code)) {
      if (!rx || seen.has(rx)) continue;
      seen.add(rx);
      out.push(rx);
    }
  }
  return out;
}

function collectPruneMatchRanges(text, regexes) {
  return collectRegexMatchRanges(text, regexes, { yoePruneOnly: true });
}

function finalizePruneHighlightHtml(html) {
  return String(html)
    .replaceAll(JD_PRUNE_MARK_OPEN, '<mark class="jd-prune-hit">')
    .replaceAll(JD_PRUNE_MARK_CLOSE, "</mark>");
}

/**
 * Inline **bold** / *italic* on already-classified line text (escaped).
 * searchSurface: field-aware needles (default "jd" for body; identity uses title/company/location).
 */
function formatJdInline(raw, pruneRanges, searchSurface) {
  const surface = searchSurface == null ? "jd" : searchSurface;
  const prune = Array.isArray(pruneRanges) ? pruneRanges : [];
  const searchRanges = collectSearchMatchRanges(raw, activeSearchNeedles(surface));
  const layers = [];
  if (prune.length) {
    layers.push({ open: JD_PRUNE_MARK_OPEN, close: JD_PRUNE_MARK_CLOSE, ranges: prune });
  }
  if (searchRanges.length) {
    layers.push({ open: SEARCH_MARK_OPEN, close: SEARCH_MARK_CLOSE, ranges: searchRanges });
  }
  const source = layers.length
    ? applyLayeredHighlightMarks(raw, layers)
    : (raw == null ? "" : String(raw));
  let s = escapeHtml(source);
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong class="jd-strong">$1</strong>');
  s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, '$1<em class="jd-em">$2</em>');
  return finalizeSearchHighlightHtml(finalizePruneHighlightHtml(s));
}

/**
 * Classify a JD line for the Evidence panel subset renderer.
 * Returns { type: 'blank'|'heading'|'bullet'|'text', text?: string }.
 */
function classifyJdLine(line) {
  const t = String(line || "").trim();
  if (!t) return { type: "blank" };

  let m = t.match(/^(#{1,3})\s+(.+?)\s*#*\s*$/);
  if (m) return { type: "heading", text: m[2].trim() };

  m = t.match(/^\*\*(.+?)\*\*\s*:?\s*$/);
  if (m) return { type: "heading", text: m[1].trim() };

  m = t.match(/^([*\-•★●◦])\s+(.+)$/);
  if (m) {
    const rest = m[2].trim();
    // "* Must-haves:" / "* REQUIRED" → section heading, not a bullet
    if (/^.{1,60}:\s*$/.test(rest)) {
      return { type: "heading", text: rest.replace(/\s+$/, "") };
    }
    if (
      rest.length >= 3 &&
      rest.length <= 60 &&
      /^[A-Z0-9][A-Z0-9 &/\-',.:()]+$/.test(rest) &&
      /[A-Z]{3,}/.test(rest) &&
      !/[.!?]$/.test(rest)
    ) {
      return { type: "heading", text: rest };
    }
    return { type: "bullet", text: rest };
  }

  // ALL CAPS short labels: WHAT WE'RE LOOKING FOR
  if (
    t.length >= 3 &&
    t.length <= 60 &&
    /^[A-Z0-9][A-Z0-9 &/\-',.:()]+$/.test(t) &&
    /[A-Z]{3,}/.test(t) &&
    !/[.!?]$/.test(t.replace(/:\s*$/, ""))
  ) {
    return { type: "heading", text: t };
  }

  // Short label ending with colon: Required: / Must-haves:
  if (
    t.length <= 60 &&
    /:\s*$/.test(t) &&
    t.split(/\s+/).length <= 8 &&
    !/^[*\-•★]/.test(t)
  ) {
    return { type: "heading", text: t };
  }

  return { type: "text", text: t };
}

/**
 * Safe structured HTML for JD text (escape + tiny markdown/ATS subset).
 * No raw HTML passthrough — only tags we emit after escaping.
 */
function formatJobDescriptionHtml(text, pruneRegexes) {
  if (typeof formatJdHtml === "function") {
    if (text == null || text === "") return "";
    const extra = Array.isArray(pruneRegexes) ? pruneRegexes : [];
    const raw = String(text);
    const prune = collectJdHighlightRanges(raw, extra);
    const searchRanges = collectSearchMatchRanges(raw, activeSearchNeedles("jd"));
    const layers = [];
    if (prune.length) {
      layers.push({ open: JD_PRUNE_MARK_OPEN, close: JD_PRUNE_MARK_CLOSE, ranges: prune });
    }
    if (searchRanges.length) {
      layers.push({ open: SEARCH_MARK_OPEN, close: SEARCH_MARK_CLOSE, ranges: searchRanges });
    }
    const marked = layers.length ? applyLayeredHighlightMarks(raw, layers) : raw;
    return finalizeSearchHighlightHtml(finalizePruneHighlightHtml(formatJdHtml(marked)));
  }
  if (text == null || text === "") return "";
  const extra = Array.isArray(pruneRegexes) ? pruneRegexes : [];
  const inline = (piece) => formatJdInline(
    piece,
    collectJdHighlightRanges(piece, extra),
  );
  const lines = String(text).replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n");
  const out = [];
  let paraLines = [];
  let bullets = [];

  const flushPara = () => {
    if (!paraLines.length) return;
    const body = paraLines.map(inline).join("<br>");
    out.push(`<p class="jd-p">${body}</p>`);
    paraLines = [];
  };
  const flushList = () => {
    if (!bullets.length) return;
    const items = bullets.map(b => `<li>${inline(b)}</li>`).join("");
    out.push(`<ul class="jd-list">${items}</ul>`);
    bullets = [];
  };

  for (const line of lines) {
    const c = classifyJdLine(line);
    if (c.type === "blank") {
      flushList();
      flushPara();
      continue;
    }
    if (c.type === "heading") {
      flushList();
      flushPara();
      out.push(`<div class="jd-heading">${inline(c.text)}</div>`);
      continue;
    }
    if (c.type === "bullet") {
      flushPara();
      bullets.push(c.text);
      continue;
    }
    flushList();
    paraLines.push(c.text);
  }
  flushList();
  flushPara();
  return out.join("");
}

/** Snapshot current queue's selection, sidebar scroll, and expanded groups. */
function saveQueueViewState(q) {
  if (!q) return;
  const list = document.getElementById("job-list");
  queueViewStateByQueue[q] = {
    selectedId: selectedId || null,
    scrollTop: list ? list.scrollTop : 0,
    expandedGroups: [...expandedGroups],
    expandedDeletedReasons: [...expandedDeletedReasons],
  };
}

/**
 * Restore view for `q` (must already be the active `queue`).
 * Returns scrollTop to apply after render, or null when there was no saved state.
 */
function applyQueueViewState(q) {
  const st = queueViewStateByQueue[q];
  if (!st) {
    // First visit to this bucket: keep selection only if it still belongs here.
    if (selectedId) {
      const job = jobs.find(j => j.id === selectedId);
      if (!job || !jobMatchesQueue(job)) {
        selectedId = null;
        activityEvents = [];
      }
    }
    // Leave expanded sets alone — do not force-collapse on first visit.
    return null;
  }
  expandedGroups = new Set(
    Array.isArray(st.expandedGroups)
      ? st.expandedGroups.filter((k) => typeof k === "string")
      : [],
  );
  expandedDeletedReasons = new Set(
    Array.isArray(st.expandedDeletedReasons)
      ? st.expandedDeletedReasons.filter((k) => typeof k === "string")
      : [],
  );
  let nextId = null;
  if (st.selectedId) {
    const job = jobs.find(j => j.id === st.selectedId);
    if (job && jobMatchesQueue(job)) nextId = st.selectedId;
  }
  selectedId = nextId;
  const job = nextId ? jobs.find(j => j.id === nextId) : null;
  activityEvents = job && typeof synthesizeTimelineFromJob === "function"
    ? synthesizeTimelineFromJob(job)
    : [];
  return typeof st.scrollTop === "number" ? st.scrollTop : 0;
}

/** Re-apply sidebar scroll after list re-render (innerHTML resets scrollTop). */
function restoreJobListScrollTop(scrollTop) {
  if (scrollTop == null || !Number.isFinite(scrollTop)) return;
  const apply = () => {
    const list = document.getElementById("job-list");
    if (list) list.scrollTop = scrollTop;
  };
  if (typeof requestAnimationFrame === "function") {
    requestAnimationFrame(() => {
      apply();
      setTimeout(apply, 0);
    });
  } else {
    setTimeout(apply, 0);
  }
}

function rememberQueueJobs(tab) {
  if (!tab) return;
  jobsByQueue[tab] = {
    jobs: Array.isArray(jobs) ? jobs.slice() : [],
    etag: lastJobsEtag,
    revision: lastJobsRevision,
    total: jobsListTotal,
    hasMore: _queueHasMore,
    pagesComplete: _jobsPagesComplete,
    json: lastJobsJSON,
    fillHold: fillHoldActive,
    counts: jobsListCounts,
    deletedReasonCounts,
  };
}

function restoreQueueJobs(tab) {
  const snap = jobsByQueue[tab];
  if (!snap) {
    jobs = [];
    lastJobsJSON = null;
    lastJobsEtag = null;
    lastJobsRevision = null;
    _jobsPagesComplete = false;
    _queueHasMore = false;
    // Keep FILTERS on the tab badge (e.g. Deleted 2798) instead of Open's total.
    if (jobsListCounts && typeof jobsListCounts[tab] === "number") {
      jobsListTotal = jobsListCounts[tab];
    } else {
      jobsListTotal = null;
    }
    return false;
  }
  jobs = Array.isArray(snap.jobs) ? snap.jobs.slice() : [];
  lastJobsEtag = snap.etag;
  lastJobsRevision = snap.revision;
  if (typeof snap.total === "number" && Number.isFinite(snap.total)) {
    jobsListTotal = snap.total;
  }
  _queueHasMore = !!snap.hasMore;
  _jobsPagesComplete = !!snap.pagesComplete;
  lastJobsJSON = snap.json;
  fillHoldActive = !!snap.fillHold;
  if (snap.counts) jobsListCounts = snap.counts;
  if (snap.deletedReasonCounts) deletedReasonCounts = snap.deletedReasonCounts;
  return true;
}

function setQueue(next) {
  if (isGuestRole() && next !== "open") {
    next = "open";
  }
  let pendingScrollTop = null;
  let restoredFromSaved = false;
  const queueChanged = next !== queue;
  if (queueChanged) {
    saveQueueViewState(queue);
    rememberQueueJobs(queue);
    swapQueueFilterState(next);
    queue = next;
    restoreQueueJobs(next);
    restoredFromSaved = Object.prototype.hasOwnProperty.call(queueViewStateByQueue, next);
    pendingScrollTop = applyQueueViewState(next);
    _jobsFillGen += 1;
    if (_jobsPollAbort) {
      try { _jobsPollAbort.abort(); } catch (_) { /* ignore */ }
    }
    poll();
  } else {
    queue = next;
  }
  if (next === "applied") appliedTableHidden = false;
  document.getElementById("queue-pane")?.classList.toggle("deleted-theme", queue === "deleted");
  document.getElementById("queue-pane")?.classList.toggle("dupes-queue-mode", queue === "dupes");
  const emptyBtn = document.getElementById("empty-deleted-btn");
  if (emptyBtn) emptyBtn.classList.toggle("visible", queue === "deleted");
  const trashBtn = document.getElementById("trash-btn");
  if (trashBtn) trashBtn.classList.toggle("active", queue === "deleted");
  // Phone: queue chips live above the dossier — always reveal the list drawer
  // so switching Open → In Progress does not look like a blank screen when
  // the prior selection is not in the destination bucket.
  if (isMobileLayout()) {
    setMobileListOpen(true);
    setMobileActionsOpen(false);
  }
  render();
  if (pendingScrollTop != null) restoreJobListScrollTop(pendingScrollTop);
  if (next === "dupes") {
    ensureNearDuplicatesFull({ force: !restoredFromSaved || !nearDuplicateOpenDupes, merge: true });
  }
  // Refresh dossier extras for a restored selection without re-running selectJob
  // (avoids re-marking seen / flipping applied-table focus).
  if (restoredFromSaved && selectedId) {
    try { loadActivity(); } catch (_) { /* boot order */ }
    try { loadJobDescription(selectedId); } catch (_) { /* boot order */ }
  }
}

function toggleDeletedView() {
  setQueue(queue === "deleted" ? "open" : "deleted");
}

function toggleCompanySiblings(company) {
  const key = normalizeCompanyName(company) || null;
  if (!key) return;
  siblingsPanelCompany = siblingsPanelCompany === key ? null : key;
  renderDossier();
}

function collapseCompanySiblings() {
  siblingsPanelCompany = null;
  renderDossier();
}

function collapseResumePanel() {
  resumePanelJobId = null;
  revokeResumePreviewBlob();
  document.body.classList.remove("resume-sheet-open");
  renderDossier();
}

function viewResumeFromLatex(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job || !jobHasDiskResume(job)) {
    alert("No resume PDF on disk yet — compile LaTeX first.");
    return;
  }
  snapshotResumeLatexDraft();
  resumeLatexPanelJobId = null;
  copyKitPanelJobId = null;
  resumePanelJobId = jobId;
  renderDossier();
}

function snapshotResumeLatexDraft() {
  const editor = document.getElementById("resume-latex-editor");
  if (!editor || !resumeLatexPanelJobId) return;
  const draft = resumeLatexDrafts.get(resumeLatexPanelJobId);
  if (!draft || draft.loading || draft.saving) return;
  const val = editor.value;
  // Poll/re-render can run after fetch fills draft.source but before the
  // textarea is replaced — never copy that empty placeholder over the body.
  if (!draft.dirty && val !== draft.source) return;
  draft.source = val;
}

function closeResumeLatexEditor() {
  snapshotResumeLatexDraft();
  resumeLatexPanelJobId = null;
  renderDossier();
}

async function openResumeLatexEditor(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  if (ACTIVE_PROGRESS_STATUSES.has(job.status)) {
    alert("Resume editing is blocked while fill/tailor is running. Cancel first.");
    return;
  }
  resumePanelJobId = null;
  revokeResumePreviewBlob();
  document.body.classList.remove("resume-sheet-open");
  copyKitPanelJobId = null;
  resumeLatexPanelJobId = jobId;
  setDossierActionPopoverOpen("resume-wrap", false);
  resumeLatexDrafts.set(jobId, {
    source: "",
    isSample: false,
    isWorkspaceMaster: false,
    sourceLabel: "",
    loadedFor: "",
    loading: true,
    saving: false,
    dirty: false,
    error: "",
    status: "Loading resume.tex…",
  });
  renderDossier();
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/resume-latex`);
    const data = await res.json().catch(() => ({}));
    const draft = resumeLatexDrafts.get(jobId);
    if (!draft) return;
    draft.loading = false;
    const latest = jobs.find(j => j.id === jobId) || job;
    const latex = typeof data.latex === "string" ? data.latex : "";
    const missingTex = !!(data.missing_tex || data.ok === false);
    if (!res.ok || missingTex) {
      draft.error = data.error || `Could not load LaTeX (${res.status})`;
      draft.source = latex;
      draft.isSample = false;
      draft.isWorkspaceMaster = false;
      draft.sourceLabel = data.source_label || data.path || "";
      draft.status = draft.error;
      draft.loadedFor = resumePreviewIdentity(latest);
    } else if (!latex.trim() && !data.is_sample) {
      draft.error = data.error || "LaTeX source was empty.";
      draft.source = "";
      draft.status = draft.error;
      draft.loadedFor = resumePreviewIdentity(latest);
    } else {
      draft.source = latex;
      draft.isSample = !!data.is_sample;
      draft.isWorkspaceMaster = !!data.is_workspace_master;
      draft.sourceLabel = data.source_label || data.path || "";
      draft.error = "";
      draft.loadedFor = resumePreviewIdentity(latest);
      if (data.is_sample) {
        draft.status = "Sample starter loaded — replace the dummy details and sections.";
      } else if (data.is_workspace_master) {
        draft.status = "Loaded workspace resume.tex (not a job-specific tailored file).";
      } else {
        draft.status = "Loaded " + (draft.sourceLabel || ("resumes/" + jobId + "/resume.tex"));
      }
    }
  } catch (e) {
    const draft = resumeLatexDrafts.get(jobId);
    if (draft) {
      draft.loading = false;
      draft.error = `Could not load LaTeX: ${e}`;
    }
  }
  if (resumeLatexPanelJobId === jobId && selectedId === jobId) {
    renderDossier();
    requestAnimationFrame(() => document.getElementById("resume-latex-editor")?.focus());
  }
}

async function saveResumeLatex(jobId) {
  snapshotResumeLatexDraft();
  const draft = resumeLatexDrafts.get(jobId);
  if (!draft || draft.loading || draft.saving) return;
  if (!draft.source.trim()) {
    draft.error = "Paste or enter LaTeX before compiling.";
    renderDossier();
    return;
  }
  draft.saving = true;
  draft.error = "";
  draft.status = "Running tectonic and the two-page layout fit…";
  renderDossier();
  try {
    const { data, ok } = await apiPost(
      `/api/jobs/${encodeURIComponent(jobId)}/resume-latex`,
      { latex: draft.source },
      { alertOnError: false },
    );
    if (!ok) {
      draft.error = data.error || "Resume compile failed.";
      draft.status = "Nothing was replaced. Fix the LaTeX and try again.";
    } else {
      if (data.job) {
        const job = jobs.find(j => j.id === jobId);
        if (job) Object.assign(job, data.job);
      }
      draft.source = typeof data.latex === "string" && data.latex ? data.latex : draft.source;
      draft.isSample = false;
      draft.isWorkspaceMaster = false;
      draft.sourceLabel = data.source_label || data.path || ("resumes/" + jobId + "/resume.tex");
      draft.dirty = false;
      draft.error = "";
      draft.loadedFor = resumePreviewIdentity(jobs.find(j => j.id === jobId) || { id: jobId, resume_path: data.resume_path });
      if (data.warning) {
        draft.status = "Saved resume.tex + resume.pdf · fit was best-effort.";
        draft.error = data.warning;
      } else {
        draft.status = "Saved resume.tex + resume.pdf · fitted to two pages.";
      }
      treatResumeOnFile.delete(jobId);
      saveTreatResumeOnFile();
      setSelectedFillMode(jobId, "with-resume");
    }
  } catch (e) {
    draft.error = `Resume compile failed: ${e}`;
    draft.status = "Nothing was replaced. Fix the LaTeX and try again.";
  } finally {
    draft.saving = false;
  }
  if (resumeLatexPanelJobId === jobId && selectedId === jobId) renderDossier();
  await poll();
}

function clearTimelineAutoCollapse() {
  if (_timelineAutoCollapseTimer != null) {
    clearTimeout(_timelineAutoCollapseTimer);
    _timelineAutoCollapseTimer = null;
  }
}

/** True while the pointer or focus is still in the timeline (don't auto-collapse). */
function timelineHasUserAttention() {
  const pane = document.getElementById("timeline-pane");
  if (!pane || timelineCollapsed) return false;
  try {
    return pane.matches(":hover") || pane.matches(":focus-within");
  } catch (_) {
    return false;
  }
}

function scheduleTimelineAutoCollapse() {
  clearTimelineAutoCollapse();
  _timelineAutoCollapseTimer = setTimeout(() => {
    _timelineAutoCollapseTimer = null;
    if (timelineCollapsed) return;
    // Still scrolling / hovering / focusing the list — defer, don't race-collapse.
    if (timelineHasUserAttention()) {
      scheduleTimelineAutoCollapse();
      return;
    }
    setTimelineCollapsed(true);
  }, TL_AUTO_COLLAPSE_MS);
}

function setTimelineCollapsed(collapsed) {
  timelineCollapsed = collapsed;
  try {
    localStorage.setItem(TL_KEY, collapsed ? "1" : "0");
  } catch (_) { /* private mode / storage blocked */ }
  document.getElementById("ops-body")?.classList.toggle("tl-collapsed", collapsed);
  document.getElementById("timeline-pane")?.classList.toggle("collapsed", collapsed);
  const btn = document.getElementById("tl-toggle");
  if (btn) {
    btn.textContent = collapsed ? "▶" : "◀";
    btn.title = collapsed ? "Expand timeline" : "Collapse timeline";
  }
  if (collapsed) {
    clearTimelineAutoCollapse();
  } else {
    scheduleTimelineAutoCollapse();
  }
}

/** True when the event target is inside the timeline pane (or the pane itself). */
function eventInsideTimeline(target) {
  const pane = document.getElementById("timeline-pane");
  if (!pane || !(target instanceof Node)) return false;
  return pane === target || pane.contains(target);
}

/** Re-arm the 10s auto-collapse while the user is still using the timeline. */
function armTimelineAutoCollapseOnInteraction() {
  if (!timelineCollapsed) scheduleTimelineAutoCollapse();
}

function countBucket(bucket, applyFilters = true) {
  const family = filterFamilyForBucket(bucket);
  // Store-wide /api/jobs `counts` — never the loaded ~80-row page. Open's
  // default Region=US is filter activity, so gating on !familyFiltered made
  // the Open badge show page length instead of the full-store total.
  if (jobsListCounts && typeof jobsListCounts[bucket] === "number") {
    return jobsListCounts[bucket];
  }
  return jobs.filter(j =>
    j.status !== "deleted"
    && !LEGACY_SKIPPED_STATUSES.has(j.status)
    && !isHiddenUntouchedListing(j)
    && !(bucket === "open" && isNeedsUrlListing(j))
    && queueBucket(j.status) === bucket
    && (!applyFilters || jobMatchesListFiltersForFamily(family, j))
  ).length;
}

function deletedQueueCount() {
  if (jobsListCounts && typeof jobsListCounts.deleted === "number") {
    return jobsListCounts.deleted;
  }
  return jobs.filter(j =>
    (j.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(j.status))
    && !isHiddenFromDeletedUi(j)
  ).length;
}

function adjustJobsListDeletedCount(delta) {
  const d = Number(delta);
  if (!Number.isFinite(d) || d === 0) return;
  const cur = (jobsListCounts && typeof jobsListCounts.deleted === "number")
    ? jobsListCounts.deleted
    : 0;
  jobsListCounts = { ...(jobsListCounts || {}), deleted: Math.max(0, cur + d) };
}

function renderDeletedQueueHead() {
  const head = document.getElementById("deleted-queue-head");
  const countEl = document.getElementById("deleted-tombstones-count");
  if (!head || !countEl) return;
  if (queue !== "deleted") return;
  const n = deletedQueueCount();
  countEl.textContent = _pollEverSucceeded ? String(n) : "—";
}

function renderDupesQueueChip() {
  const summary = normalizeNearDuplicateSummary(nearDuplicateOpen);
  const chipN = document.getElementById("stat-dupes");
  const wrap = document.querySelector('#mission-stats .mstat[data-queue="dupes"]');
  if (!chipN) return;
  if (!summary.groups_total && !nearDuplicateOpen) {
    chipN.textContent = "—";
    return;
  }
  chipN.textContent = String(summary.groups_total);
  if (wrap) {
    wrap.classList.toggle("alert", summary.groups_total > 0);
    wrap.title = summary.groups_total > 0
      ? `Near-duplicate Open jobs: ${summary.groups_total} group(s), ${summary.jobs_total} job(s)`
      : "Near-duplicate Open jobs";
  }
}

function renderStats() {
  if (!_pollEverSucceeded) {
    renderDeletedQueueHead();
    return;
  }
  const stuck = countBucket("stuck");
  const ready = countBucket("ready");
  const progress = countBucket("progress");
  const open = countBucket("open");
  const applied = TEMP_APPLIED_COUNT_OVERRIDE != null
    ? TEMP_APPLIED_COUNT_OVERRIDE
    : countBucket("applied");
  const deletedN = deletedQueueCount();
  const set = (id, n, queueKey, label) => {
    const el = document.getElementById(id);
    if (el) el.textContent = String(n);
    const wrap = document.querySelector(`#mission-stats .mstat[data-queue="${queueKey}"]`);
    if (!wrap) return;
    const familyState = filterStateForFamily(filterFamilyForBucket(queueKey));
    const familyFiltered = filterStateActivity(familyState) > 0;
    if (familyFiltered) {
      const total = countBucket(queueKey, false);
      wrap.title = total !== n ? `${label}: ${n} of ${total} match filters` : label;
    } else {
      wrap.title = label;
    }
  };
  set("stat-stuck", stuck, "stuck", "Stuck / CAPTCHA");
  set("stat-ready", ready, "ready", "Ready for review");
  set("stat-progress", progress, "progress", "In progress");
  set("stat-open", open, "open", "Open / discovered");
  set("stat-applied", applied, "applied", "Applied tracking");
  renderDupesQueueChip();
  updateDiscoveryChip();

  try { pushDiscoveryPipelineStatus(); } catch (_) { /* defined later; ignore on early boot */ }

  document.querySelectorAll("#mission-stats .mstat").forEach(el => {
    const isDiscovery = el.getAttribute("data-main-view") === "discovery";
    const on = isDiscovery
      ? (typeof mainView !== "undefined" && mainView === "discovery")
      : (typeof mainView === "undefined" || mainView === "cases")
        && el.getAttribute("data-queue") === queue;
    el.classList.toggle("active", on);
    if (isDiscovery) el.setAttribute("aria-pressed", on ? "true" : "false");
  });

  const trashBadge = document.getElementById("trash-badge");
  if (trashBadge) {
    trashBadge.dataset.n = String(deletedN);
    trashBadge.textContent = deletedN ? String(deletedN) : "";
  }
  const trashBtn = document.getElementById("trash-btn");
  if (trashBtn) trashBtn.classList.toggle("active", queue === "deleted");
  document.getElementById("queue-pane")?.classList.toggle("deleted-theme", queue === "deleted");
  const emptyBtn = document.getElementById("empty-deleted-btn");
  if (emptyBtn) emptyBtn.classList.toggle("visible", queue === "deleted");
  renderDeletedQueueHead();

  if (lastPollAt) {
    updateSyncAgeIndicator();
  }
}

let _syncState = "live";
let _pollInFlight = false;
let _pollFailCount = 0;
/** True after the first successful /api/jobs. First paint must not look like an outage. */
let _pollEverSucceeded = false;
/** Date.now() of the first poll() attempt (grace clock). */
let _pollWatchStartedAt = 0;
let _bannerGraceTimer = null;
/** True when the current poll AbortController fired due to timeout (not a supersede). */
let _jobsPollTimedOut = false;
const STALE_SYNC_SEC_IDLE = 15;
const STALE_SYNC_SEC_ACTIVE = 30;
/** After first success: this many real consecutive failures → red banner. */
const POLL_FAILS_BEFORE_BANNER = 3;
/** First login / Tailscale: never flash red until this long with zero successes. */
const POLL_BANNER_GRACE_MS = 5000;

/** Recompute amber stale from last successful poll; never downgrade error or in-flight polls. */
function updateSyncAgeIndicator() {
  if (_syncState === "error" || _pollInFlight) return;
  if (!lastPollAt) return;
  const ago = Math.max(0, Math.floor((Date.now() - lastPollAt) / 1000));
  const active = hasActivePipelineJobs(jobs) || !!(discoveryState && discoveryState.running);
  const threshold = active ? STALE_SYNC_SEC_ACTIVE : STALE_SYNC_SEC_IDLE;
  applySyncDotUI(ago < threshold ? "live" : "stale");
}

/** Header sync dot: green when polling is healthy, amber when stale, red on failure. */
function setSyncState(state) {
  _syncState = state;
  applySyncDotUI(state);
}

function applySyncDotUI(state) {
  const dot = document.getElementById("sync-dot");
  if (!dot) return;
  dot.classList.toggle("warn", state === "stale");
  dot.classList.toggle("err", state === "error");
  dot.title = state === "error"
    ? "Sync error"
    : state === "stale"
      ? "Sync stale"
      : _pollInFlight
        ? "Syncing…"
        : "Sync live";
  showConnectionBanner(state === "error");
}

function _bannerGraceActive() {
  if (_pollEverSucceeded) return false;
  if (!_pollWatchStartedAt) return true;
  return (Date.now() - _pollWatchStartedAt) < POLL_BANNER_GRACE_MS;
}

function _clearBannerGraceTimer() {
  if (_bannerGraceTimer != null) {
    clearTimeout(_bannerGraceTimer);
    _bannerGraceTimer = null;
  }
}

function _armUnreachableGrace() {
  if (_pollEverSucceeded || _syncState === "error") return;
  if (!_pollWatchStartedAt) _pollWatchStartedAt = Date.now();
  if (_bannerGraceTimer != null) return;
  const wait = Math.max(0, POLL_BANNER_GRACE_MS - (Date.now() - _pollWatchStartedAt));
  _bannerGraceTimer = setTimeout(() => {
    _bannerGraceTimer = null;
    // In-flight or aborted boot is not an outage. Banner only after real fails.
    if (_pollEverSucceeded || _pollInFlight) return;
    if (_pollFailCount >= POLL_FAILS_BEFORE_BANNER) {
      setSyncState("error");
    }
  }, wait);
}

function _notePollSuccess() {
  const first = !_pollEverSucceeded;
  _pollEverSucceeded = true;
  _pollFailCount = 0;
  _clearBannerGraceTimer();
  setSyncState("live");
  try { refreshOpenEmployerPanel(first); } catch (_) { /* boot */ }
  if (first) {
    try { render(); } catch (_) { /* boot */ }
    // Activity parses poll JSONL on the server GIL — never start it before
    // the first /api/jobs success (reload used to wait minutes on /activity).
    try { loadContinuousPollActivity(); } catch (_) { /* boot */ }
    try {
      ensureContinuousPollActivityPolling(
        !!(continuousPollState && continuousPollState.running),
      );
    } catch (_) { /* boot */ }
  }
}

function _isSupersededPollAbort(err) {
  if (!err || err.name !== "AbortError") return false;
  return !_jobsPollTimedOut;
}

let _healthProbeInFlight = null;
let _dashboardBootAbort = null;
let _dashboardUnloading = false;

/** True when /api/health answers. A slow /api/jobs must not look like a dead server. */
async function _healthLooksReachable() {
  if (_healthProbeInFlight) return _healthProbeInFlight;
  const ctrl = new AbortController();
  const timer = setTimeout(() => {
    try { ctrl.abort(); } catch (_) { /* ignore */ }
  }, 2000);
  const probe = (async () => {
    try {
      const res = await fetch("/api/health", {
        cache: "no-store",
        credentials: "same-origin",
        signal: ctrl.signal,
      });
      return !!(res && res.ok);
    } catch (_) {
      return false;
    } finally {
      clearTimeout(timer);
    }
  })();
  _healthProbeInFlight = probe;
  try {
    return await probe;
  } finally {
    if (_healthProbeInFlight === probe) _healthProbeInFlight = null;
  }
}

/**
 * Count a jobs-list failure toward the red banner only if /api/health is
 * also down. Abort, 503 busy, and one slow stamp do not.
 */
async function _noteJobsUnreachable() {
  let healthOk = false;
  try {
    healthOk = await _healthLooksReachable();
  } catch (_) {
    healthOk = false;
  }
  if (healthOk) {
    _pollFailCount = 0;
    if (_syncState === "error") {
      setSyncState(_pollEverSucceeded ? "live" : "stale");
    }
    return;
  }
  _pollFailCount = Math.min(_pollFailCount + 1, 6);
  const ready = _pollFailCount >= POLL_FAILS_BEFORE_BANNER
    && !_pollInFlight
    && (_pollEverSucceeded || !_bannerGraceActive());
  if (ready) {
    setSyncState("error");
    return;
  }
  if (_syncState !== "error") applySyncDotUI("stale");
  _armUnreachableGrace();
}

function _schedulePollRecovery() {
  if (_dashboardUnloading) return;
  if (_pollBackoffTimer != null) clearTimeout(_pollBackoffTimer);
  _pollBackoffTimer = setTimeout(() => {
    _pollBackoffTimer = null;
    if (_dashboardUnloading) return;
    poll();
  }, POLL_RECOVERY_MS);
}

/** Cmd+R: cancel this document's boot so the next page is not stuck behind it. */
function cancelInflightDashboardFetches() {
  _dashboardUnloading = true;
  _jobsPollTimedOut = false;
  try { if (_jobsPollAbort) _jobsPollAbort.abort(); } catch (_) { /* ignore */ }
  try { if (_dashboardBootAbort) _dashboardBootAbort.abort(); } catch (_) { /* ignore */ }
}

/** Persistent boot/render failure banner (index.html #boot-error-bar). */
function showBootError(message) {
  const bar = document.getElementById("boot-error-bar");
  if (!bar) return;
  if (!message) {
    bar.textContent = "";
    bar.classList.remove("visible");
    return;
  }
  bar.textContent = message;
  bar.classList.add("visible");
}

/** Visible when /api/jobs is unreachable (server down or stale CfT error tab). */
function showConnectionBanner(visible) {
  // First paint / first in-flight / slow first /api/jobs must not flash red.
  if (visible && _bannerGraceActive()) {
    _armUnreachableGrace();
    visible = false;
  }
  let bar = document.getElementById("connection-error-bar");
  if (!visible) {
    bar?.remove();
    return;
  }
  if (bar) return;
  bar = document.createElement("div");
  bar.id = "connection-error-bar";
  bar.setAttribute("role", "alert");
  bar.style.cssText = [
    "flex-shrink:0",
    "display:flex",
    "align-items:center",
    "justify-content:space-between",
    "gap:12px",
    "padding:8px 14px",
    "border-bottom:1px solid #5a2020",
    "background:#1a0808",
    "color:#e05555",
    "font-size:11px",
    "letter-spacing:0.03em",
  ].join(";");
  bar.innerHTML = `<span>Dashboard can’t reach the server at <code style="font-family:var(--mono)">${escapeHtml(window.location.host || "127.0.0.1:8787")}</code>. Retrying…</span>`
    + `<button type="button" class="act" id="connection-retry-btn">Retry</button>`;
  const header = document.querySelector(".ops-header");
  if (header && header.parentNode) {
    header.parentNode.insertBefore(bar, header.nextSibling);
  } else {
    document.body.prepend(bar);
  }
  document.getElementById("connection-retry-btn")?.addEventListener("click", () => {
    poll();
    pollStatus();
  });
}

function renderSiblingPanel(job) {
  const key = companyKey(job);
  if (siblingsPanelCompany !== key) return "";
  const siblings = companySiblings(job);
  let body;
  if (!siblings.length) {
    body = `<div class="siblings-empty">No other listings at this company</div>`;
  } else {
    const rows = siblings.map(s => {
      const bucket = queueBucket(s.status);
      const age = postedAgeLabel(s);
      const selected = s.id === selectedId ? " selected" : "";
      const { mode, approx: modeApprox } = jobWorkModeDisplay(s);
      const { n: ymin, approx } = jobMinYoeDisplay(s);
      const modeCell = mode && mode !== "unknown" ? formatWorkMode(mode, modeApprox) : "";
      const yoeCell = ymin != null && !Number.isNaN(ymin) ? formatYoeLabel(ymin, approx) : "";
      return `<tr class="sibling-row${selected}" onclick="${escapeAttr(`selectJob('${jsStringEscape(s.id)}')`)}">
        <td class="sib-title">${escapeHtml(s.title) || "(untitled)"}</td>
        <td><span class="status-pill ${bucket}">${escapeHtml(statusLabel(s.status))}</span></td>
        <td class="sib-muted">${escapeHtml(s.location || "—")}</td>
        <td class="sib-muted">${escapeHtml(modeCell || "—")}</td>
        <td class="sib-muted">${escapeHtml(yoeCell || "—")}</td>
        <td class="sib-muted" title="${escapeHtml(formatDate(jobPostedDisplay(s).iso) || "")}">${escapeHtml(age)}</td>
        <td class="sib-muted">${escapeHtml(s.source || "—")}</td>
      </tr>`;
    }).join("");
    body = `<div class="siblings-scroll">
      <table class="siblings-table">
        <thead>
          <tr>
            <th>Title</th>
            <th>Status</th>
            <th>Location</th>
            <th>Mode</th>
            <th>YOE</th>
            <th>Age</th>
            <th>Source</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }
  return `<div class="siblings-panel open">
    <div class="siblings-head">
      <span class="micro">Same company · ${siblings.length} other${siblings.length === 1 ? "" : "s"}</span>
      <button type="button" class="siblings-hide" onclick="collapseCompanySiblings()">Hide</button>
    </div>
    ${body}
  </div>`;
}

function renderResumePanel(job) {
  if (!jobHasDiskResume(job) || resumePanelJobId !== job.id) return "";
  const href = resumePreviewUrl(job.id);
  const downloadHref = resumeDownloadUrl(job.id);
  const name = resumeDisplayName(job) || "Resume";
  const jid = jsStringEscape(job.id);
  // Phone: in-dashboard sheet (not target=_blank-only). Desktop keeps inline panel.
  const phoneSheet = typeof isMobileLayout === "function" && isMobileLayout();
  const openTabLink = phoneSheet
    ? ""
    : `<a class="resume-open-tab resume-open-tab-secondary" href="${escapeHtml(href)}" target="_blank" rel="noopener">Open in new tab</a>`;
  const editLatexBtn = ACTIVE_PROGRESS_STATUSES.has(job.status)
    ? ""
    : `<button type="button" class="resume-hide resume-edit-latex"
        onclick="${escapeAttr(`openResumeLatexEditor('${jid}')`)}">Edit LaTeX</button>`;
  return `<div class="resume-panel${phoneSheet ? " resume-sheet" : ""}" role="dialog" aria-label="Resume preview">
    <div class="resume-head">
      <span class="micro">${escapeHtml(name)} · full preview</span>
      <span class="resume-head-actions">
        ${openTabLink}
        <a class="resume-open-tab" href="${escapeHtml(downloadHref)}" download title="Download PDF">Download</a>
        ${editLatexBtn}
        <button type="button" class="resume-hide" onclick="collapseResumePanel()">Hide</button>
      </span>
    </div>
    <div class="resume-preview-mount" id="resume-preview-mount"></div>
  </div>`;
}

function renderResumeLatexPanel(job) {
  if (resumeLatexPanelJobId !== job.id) return "";
  const draft = resumeLatexDrafts.get(job.id) || {
    source: "",
    loading: true,
    saving: false,
    isSample: false,
    isWorkspaceMaster: false,
    sourceLabel: "",
    error: "",
    status: "Loading resume.tex…",
  };
  const jid = jsStringEscape(job.id);
  const busy = !!(draft.loading || draft.saving || ACTIVE_PROGRESS_STATUSES.has(job.status));
  const viewResumeBtn = jobHasDiskResume(job)
    ? `<button type="button" class="resume-hide resume-view-pdf"
        onclick="${escapeAttr(`viewResumeFromLatex('${jid}')`)}">View resume</button>`
    : "";
  const badge = draft.isSample
    ? `<span class="resume-latex-badge">Sample · dummy details</span>`
    : draft.isWorkspaceMaster
      ? `<span class="resume-latex-badge">Workspace resume.tex</span>`
      : "";
  return `<div class="resume-latex-panel">
    <div class="resume-latex-head">
      <div>
        <span class="micro">Resume · LaTeX editor</span>
        ${badge}
      </div>
      <div class="resume-latex-actions">
        ${viewResumeBtn}
        <button type="button" class="resume-latex-save"
          ${busy ? "disabled" : ""}
          onclick="${escapeAttr(`saveResumeLatex('${jid}')`)}">${
            draft.saving ? "Fitting & compiling…" : "Fit, recompile & save"
          }</button>
        <button type="button" class="resume-hide" onclick="closeResumeLatexEditor()">Hide</button>
      </div>
    </div>
    <div class="resume-latex-copy">
      Complete <code>.tex</code> source · tectonic compile · layout-only fit to 2 pages.
      Saving replaces this job's available resume only after both steps succeed.
    </div>
    <textarea id="resume-latex-editor" class="resume-latex-editor"
      spellcheck="false" ${draft.loading ? "disabled" : ""}
      placeholder="Paste a complete LaTeX document here…">${escapeHtml(draft.source)}</textarea>
    <div class="resume-latex-foot">
      <span class="resume-latex-status">${escapeHtml(draft.status || "")}</span>
      ${draft.error ? `<pre class="resume-latex-error">${escapeHtml(draft.error)}</pre>` : ""}
    </div>
  </div>`;
}

function copyKitRowByKey(kit, key) {
  if (!kit || !key) return null;
  for (const g of kit.groups || []) {
    for (const row of g.rows || []) {
      if (row.key === key) return row;
    }
    for (const role of g.roles || []) {
      for (const row of role.rows || []) {
        if (row.key === key) return row;
      }
    }
    for (const edu of g.education || []) {
      for (const row of edu.rows || []) {
        if (row.key === key) return row;
      }
    }
  }
  return null;
}

function copyKitAllText(kit) {
  if (!kit) return "";
  const lines = [];
  for (const g of kit.groups || []) {
    if (g.label) lines.push(g.label);
    for (const row of g.rows || []) {
      lines.push(`${row.label}: ${row.value}`);
    }
    for (const role of g.roles || []) {
      const head = [role.company, role.title, role.location, role.period].filter(Boolean).join(" · ");
      if (head) lines.push(head);
      for (const row of role.rows || []) {
        lines.push(`${row.label}: ${row.value}`);
      }
      if (role.bulk_bullets) lines.push(role.bulk_bullets);
      lines.push("");
    }
    for (const edu of g.education || []) {
      const head = [edu.school, edu.degree, edu.period].filter(Boolean).join(" · ");
      if (head) lines.push(head);
      for (const row of edu.rows || []) {
        lines.push(`${row.label}: ${row.value}`);
      }
      lines.push("");
    }
    lines.push("");
  }
  return lines.join("\n").trim();
}

function copyKitRowHtml(jobId, row) {
  if (!row) return "";
  const copied = copyKitCopiedKey === row.key;
  const jid = jsStringEscape(jobId);
  const display = row.value || "";
  return `<button type="button" class="copy-kit-row${copied ? " copied" : ""}"
    title="${escapeAttr("Copy " + (row.label || "value"))}"
    onclick="${escapeAttr(`event.stopPropagation(); copyKitCopyRow('${jid}', '${jsStringEscape(row.key)}')`)}">
    <span class="copy-kit-row-label">${escapeHtml(row.label || "")}</span>
    <span class="copy-kit-row-value">${escapeHtml(display)}</span>
    <span class="copy-kit-row-tick" aria-hidden="true">${copied ? JD_COPIED_ICON_SVG : ""}</span>
  </button>`;
}

function copyKitRoleByIndex(kit, roleIndex) {
  if (!kit || roleIndex == null) return null;
  for (const g of kit.groups || []) {
    const roles = g.roles || [];
    if (g.id === "roles" && roles[roleIndex]) return roles[roleIndex];
  }
  return null;
}

function copyKitBulletsHtml(jobId, role, roleIndex) {
  const bullets = (role.bullets || []).map(b => String(b || "").trim()).filter(Boolean);
  if (!bullets.length) return "";
  const key = `role-${roleIndex}-bullets-all`;
  const copied = copyKitCopiedKey === key;
  const jid = jsStringEscape(jobId);
  const items = bullets.map(b => `<li>${escapeHtml(b)}</li>`).join("");
  return `<button type="button" class="copy-kit-bullets${copied ? " copied" : ""}"
    title="Copy bullets"
    onclick="${escapeAttr(`event.stopPropagation(); copyKitCopyRoleBullets('${jid}', ${roleIndex})`)}">
    <span class="copy-kit-row-label">Bullets</span>
    <ul class="copy-kit-bullets-list">${items}</ul>
    <span class="copy-kit-row-tick" aria-hidden="true">${copied ? JD_COPIED_ICON_SVG : ""}</span>
  </button>`;
}

function renderCopyKitPanel(job) {
  if (copyKitPanelJobId !== job.id) return "";
  // Group labels (CONTACT, ADDRESS, LINKS, RESUME FILE, RESUME ROLES, EDUCATION, …) come from /copy-kit.
  const cached = copyKitCache.get(job.id) || { loading: true, error: "", kit: null };
  const jid = jsStringEscape(job.id);
  const kit = cached.kit;
  const dummy = kit ? !!kit.test_mode : !!testModeEnabled;
  const badge = dummy
    ? `<span class="resume-latex-badge">Dummy · Test Mode</span>`
    : `<span class="resume-latex-badge copy-kit-badge-real">Real profile</span>`;
  let body;
  if (cached.loading && !kit) {
    body = `<div class="copy-kit-status">Loading form kit…</div>`;
  } else if (cached.error && !kit) {
    body = `<div class="copy-kit-status copy-kit-error">${escapeHtml(cached.error)}</div>`;
  } else {
    const groups = (kit && kit.groups) || [];
    const addrErr = (kit && kit.address_resolve_error) ? String(kit.address_resolve_error) : "";
    const addrWarn = addrErr
      ? `<div class="copy-kit-status copy-kit-error">Address resolve: ${escapeHtml(addrErr)}</div>`
      : "";
    if (!groups.length) {
      body = `${addrWarn}<div class="copy-kit-status">No copyable values for this job.</div>`;
    } else {
      body = addrWarn + groups.map(g => {
        let rows = (g.rows || []).map(r => copyKitRowHtml(job.id, r)).join("");
        const roles = (g.roles || []).map((role, idx) => {
          const head = [role.company, role.title, role.location, role.period].filter(Boolean).join(" · ") || `Role ${idx + 1}`;
          return `<div class="copy-kit-role">
            <div class="copy-kit-role-head">${escapeHtml(head)}</div>
            ${(role.rows || []).map(r => copyKitRowHtml(job.id, r)).join("")}
            ${copyKitBulletsHtml(job.id, role, idx)}
          </div>`;
        }).join("");
        const education = (g.education || []).map((edu, idx) => {
          const head = [edu.school, edu.degree, edu.period].filter(Boolean).join(" · ") || `Education ${idx + 1}`;
          return `<div class="copy-kit-role">
            <div class="copy-kit-role-head">${escapeHtml(head)}</div>
            ${(edu.rows || []).map(r => copyKitRowHtml(job.id, r)).join("")}
          </div>`;
        }).join("");
        return `<div class="copy-kit-group">
          <div class="copy-kit-group-label">${escapeHtml(g.label || "")}</div>
          ${rows}${roles}${education}
        </div>`;
      }).join("");
    }
  }
  const allBusy = !!(cached.loading && !kit);
  return `<div class="resume-latex-panel copy-kit-panel">
    <div class="resume-latex-head">
      <div>
        <span class="micro">Fast copy · form kit</span>
        ${badge}
      </div>
      <div class="resume-latex-actions">
        <button type="button" class="resume-latex-save" ${allBusy ? "disabled" : ""}
          onclick="${escapeAttr(`copyKitCopyAll('${jid}')`)}">Copy all</button>
        <button type="button" class="resume-hide" onclick="closeCopyKitPanel()" aria-label="Close">✕</button>
      </div>
    </div>
    <div class="resume-latex-copy">Click a row to copy that value, paste into ATS, next row.</div>
    <div class="copy-kit-body">${body}</div>
  </div>`;
}

function closeCopyKitPanel() {
  copyKitPanelJobId = null;
  renderDossier();
}

function keywordGapRowsHtml(gap) {
  const rows = Array.isArray(gap && gap.missing_high_freq_tokens)
    ? gap.missing_high_freq_tokens
    : [];
  if (!rows.length) {
    return `<div class="keyword-gap-status">No missing high-frequency tokens found for this job.</div>`;
  }
  return `<div class="keyword-gap-list">${rows.map((row) => {
    const token = String((row && row.token) || "").trim();
    const count = Number((row && row.count) || 0);
    const sources = Array.isArray(row && row.sources) ? row.sources.filter(Boolean) : [];
    const srcText = sources.length ? sources.join(" + ") : "title/skills";
    return `<div class="keyword-gap-token">
      <span class="keyword-gap-word">${escapeHtml(token || "token")}</span>
      <span class="keyword-gap-meta">freq ${Number.isFinite(count) ? count : 0} · ${escapeHtml(srcText)}</span>
    </div>`;
  }).join("")}</div>`;
}

function renderKeywordGapPanel(job) {
  if (!job || keywordGapPanelJobId !== job.id) return "";
  const cached = keywordGapCache.get(job.id) || { loading: true, error: "", gap: null };
  const gap = cached.gap;
  let body = "";
  if (cached.loading && !gap) {
    body = `<div class="keyword-gap-status">Scanning title + skills tokens…</div>`;
  } else if (cached.error && !gap) {
    body = `<div class="keyword-gap-status keyword-gap-error">${escapeHtml(cached.error)}</div>`;
  } else {
    const minCount = Number((gap && gap.high_freq_min_count) || 1);
    const basis = String((gap && gap.basis) || "");
    body = `<div class="keyword-gap-basis">High-frequency floor: ${Number.isFinite(minCount) ? minCount : 1} · ${escapeHtml(basis)}</div>
      ${keywordGapRowsHtml(gap)}
      <div class="keyword-gap-note">Dummy resume fixture only. Never reads real resumes/.</div>`;
  }
  return `<div class="resume-latex-panel keyword-gap-panel">
    <div class="resume-latex-head">
      <div>
        <span class="micro">Keyword gap · dummy fixture</span>
        <span class="resume-latex-badge keyword-gap-badge">LLM-free</span>
      </div>
      <div class="resume-latex-actions">
        <button type="button" class="resume-hide" onclick="closeKeywordGapPanel()" aria-label="Close">✕</button>
      </div>
    </div>
    <div class="keyword-gap-body">${body}</div>
  </div>`;
}

function closeKeywordGapPanel() {
  keywordGapPanelJobId = null;
  renderDossier();
}

function toggleKeywordGapPanel(jobId) {
  if (!jobId) return;
  if (keywordGapPanelJobId === jobId) {
    keywordGapPanelJobId = null;
    renderDossier();
    return;
  }
  resumePanelJobId = null;
  resumeLatexPanelJobId = null;
  copyKitPanelJobId = null;
  keywordGapPanelJobId = jobId;
  fetchKeywordGap(jobId);
}

async function fetchKeywordGap(jobId) {
  const prev = keywordGapCache.get(jobId);
  keywordGapCache.set(jobId, { loading: true, error: "", gap: prev ? prev.gap : null });
  if (keywordGapPanelJobId === jobId && selectedId === jobId) renderDossier();
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/keyword-gap?top_n=24`);
    const data = await res.json().catch(() => ({}));
    keywordGapCache.set(jobId, res.ok
      ? { loading: false, error: "", gap: data }
      : { loading: false, error: data.error || `Could not load keyword gap (${res.status})`, gap: null });
  } catch (e) {
    keywordGapCache.set(jobId, { loading: false, error: `Could not load keyword gap: ${e}`, gap: null });
  }
  if (keywordGapPanelJobId === jobId && selectedId === jobId) renderDossier();
}

function toggleCopyKitPanel(jobId) {
  if (!jobId) return;
  if (copyKitPanelJobId === jobId) {
    copyKitPanelJobId = null;
    renderDossier();
    return;
  }
  keywordGapPanelJobId = null;
  resumePanelJobId = null;
  resumeLatexPanelJobId = null;
  copyKitPanelJobId = jobId;
  fetchCopyKit(jobId);
}

async function fetchCopyKit(jobId) {
  const prev = copyKitCache.get(jobId);
  copyKitCache.set(jobId, {
    loading: true,
    error: "",
    kit: prev && prev.testMode === testModeEnabled ? prev.kit : null,
    testMode: testModeEnabled,
  });
  if (copyKitPanelJobId === jobId && selectedId === jobId) renderDossier();
  try {
    const res = await fetch(
      `/api/jobs/${encodeURIComponent(jobId)}/copy-kit?test_mode=${testModeEnabled ? "true" : "false"}`
    );
    const data = await res.json().catch(() => ({}));
    const cur = copyKitCache.get(jobId) || {};
    cur.loading = false;
    if (!res.ok) {
      cur.error = data.error || `Could not load form kit (${res.status})`;
    } else {
      cur.kit = data;
      cur.error = "";
      cur.testMode = !!data.test_mode;
    }
    copyKitCache.set(jobId, cur);
  } catch (e) {
    copyKitCache.set(jobId, {
      loading: false,
      error: `Could not load form kit: ${e}`,
      kit: null,
      testMode: testModeEnabled,
    });
  }
  if (copyKitPanelJobId === jobId && selectedId === jobId) renderDossier();
}

async function copyKitCopyRow(jobId, key) {
  const cached = copyKitCache.get(jobId);
  const row = copyKitRowByKey(cached && cached.kit, key);
  if (!row || !row.value) return;
  await copyKitWrite(jobId, key, row.value);
}

async function copyKitCopyRoleBullets(jobId, roleIndex) {
  const cached = copyKitCache.get(jobId);
  const role = copyKitRoleByIndex(cached && cached.kit, roleIndex);
  const text = role && role.bulk_bullets;
  if (!text) return;
  await copyKitWrite(jobId, `role-${roleIndex}-bullets-all`, text);
}

async function copyKitCopyAll(jobId) {
  const cached = copyKitCache.get(jobId);
  const text = copyKitAllText(cached && cached.kit);
  if (!text) return;
  await copyKitWrite(jobId, "__all__", text);
}

async function copyKitWrite(jobId, key, text) {
  const ok = await writeClipboardText(text);
  if (!ok) return;
  if (copyKitCopiedTimer) clearTimeout(copyKitCopiedTimer);
  copyKitCopiedKey = key;
  if (copyKitPanelJobId === jobId && selectedId === jobId) renderDossier();
  copyKitCopiedTimer = setTimeout(() => {
    copyKitCopiedKey = null;
    copyKitCopiedTimer = null;
    if (copyKitPanelJobId === jobId && selectedId === jobId) renderDossier();
  }, 1500);
}

function resumePreviewUrl(jobId) {
  return `/resume/${encodeURIComponent(jobId)}`;
}

/** Force Save As via Content-Disposition: attachment (preview stays inline). */
function resumeDownloadUrl(jobId) {
  return `/resume/${encodeURIComponent(jobId)}?download=1`;
}

/** Blob URL for phone iframe/object preview (revoked on collapse / identity change). */
let resumePreviewBlobUrl = null;

function revokeResumePreviewBlob() {
  if (!resumePreviewBlobUrl) return;
  try { URL.revokeObjectURL(resumePreviewBlobUrl); } catch (_) {}
  resumePreviewBlobUrl = null;
}

function resumePreviewIdentity(job) {
  if (!job || !job.id) return "";
  return `${job.id}::${job.resume_path || ""}`;
}

function canReuseResumePreviewFrame(frame, job) {
  if (!frame || !job || !job.id) return false;
  if (frame.getAttribute("data-job") !== String(job.id)) return false;
  if (frame.getAttribute("data-resume-identity") !== resumePreviewIdentity(job)) return false;
  const have = String(
    frame.getAttribute("src") || frame.src
    || frame.getAttribute("data") || frame.data
    || "",
  );
  if (!have) return false;
  // Phone may use a blob: URL for the same resume identity.
  if (have.startsWith("blob:")) return true;
  return have.split("?")[0] === resumePreviewUrl(job.id);
}

function canReuseResumePreviewCanvas(wrap, job) {
  if (!wrap || !job || !job.id) return false;
  if (wrap.getAttribute("data-job") !== String(job.id)) return false;
  return wrap.getAttribute("data-resume-identity") === resumePreviewIdentity(job);
}

function canReuseResumePreviewMount(mount, job) {
  if (!mount || !job) return false;
  const canvasWrap = mount.querySelector("#resume-pdf-canvas-wrap");
  if (canvasWrap && canReuseResumePreviewCanvas(canvasWrap, job)) return true;
  const frame = mount.querySelector("#resume-preview-frame");
  return !!(frame && canReuseResumePreviewFrame(frame, job));
}

let _pdfJsLoadPromise = null;

function ensurePdfJsLib() {
  if (typeof window !== "undefined" && window.pdfjsLib) {
    return Promise.resolve(window.pdfjsLib);
  }
  if (_pdfJsLoadPromise) return _pdfJsLoadPromise;
  _pdfJsLoadPromise = new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.min.js";
    s.async = true;
    s.onload = () => {
      const lib = window.pdfjsLib;
      if (!lib) {
        reject(new Error("pdf.js failed to load"));
        return;
      }
      lib.GlobalWorkerOptions.workerSrc =
        "https://cdn.jsdelivr.net/npm/pdfjs-dist@3.11.174/build/pdf.worker.min.js";
      resolve(lib);
    };
    s.onerror = () => reject(new Error("pdf.js script failed"));
    document.head.appendChild(s);
  });
  return _pdfJsLoadPromise;
}

/** Mobile: canvas pages (object/iframe often show “Open” fallback on phone browsers). */
async function mountResumePreviewMobileCanvas(job, mount) {
  if (!mount || !jobHasDiskResume(job) || resumePanelJobId !== job.id) return;
  const src = resumePreviewUrl(job.id);
  const identity = resumePreviewIdentity(job);
  const jobId = job.id;
  let wrap = mount.querySelector("#resume-pdf-canvas-wrap");
  if (wrap && canReuseResumePreviewCanvas(wrap, job)) return;
  revokeResumePreviewBlob();
  mount.innerHTML = "";
  wrap = document.createElement("div");
  wrap.id = "resume-pdf-canvas-wrap";
  wrap.className = "resume-pdf-canvas-wrap";
  wrap.setAttribute("data-job", jobId);
  wrap.setAttribute("data-resume-identity", identity);
  wrap.innerHTML = `<div class="resume-pdf-loading">Loading PDF…</div>`;
  mount.appendChild(wrap);
  try {
    const pdfjsLib = await ensurePdfJsLib();
    if (resumePanelJobId !== jobId) return;
    const res = await fetch(src, { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) throw new Error(`resume ${res.status}`);
    const buf = await res.arrayBuffer();
    if (resumePanelJobId !== jobId) return;
    if (wrap.getAttribute("data-resume-identity") !== identity) return;
    const pdf = await pdfjsLib.getDocument({ data: buf }).promise;
    if (resumePanelJobId !== jobId) return;
    wrap.innerHTML = "";
    const scale = Math.min(2, Math.max(1.2, (window.innerWidth || 390) / 420));
    for (let pageNum = 1; pageNum <= pdf.numPages; pageNum += 1) {
      if (resumePanelJobId !== jobId) return;
      const page = await pdf.getPage(pageNum);
      const viewport = page.getViewport({ scale });
      const canvas = document.createElement("canvas");
      canvas.className = "resume-pdf-page";
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      wrap.appendChild(canvas);
      await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
    }
  } catch (e) {
    if (resumePanelJobId !== jobId) return;
    wrap.innerHTML = `<div class="resume-pdf-error">Could not render PDF inline. Use Download.</div>`;
    console.warn("resume mobile canvas preview failed", e);
  }
}

/** Stable slots so poll innerHTML cannot destroy/move the PDF iframe. */
function ensureDossierPreviewShell(root) {
  let main = document.getElementById("dossier-main");
  let host = document.getElementById("resume-preview-host");
  let tail = document.getElementById("dossier-tail");
  if (
    main && host && tail
    && main.parentNode === root
    && host.parentNode === root
    && tail.parentNode === root
  ) {
    return { main, host, tail };
  }
  root.innerHTML = "";
  main = document.createElement("div");
  main.id = "dossier-main";
  host = document.createElement("div");
  host.id = "resume-preview-host";
  tail = document.createElement("div");
  tail.id = "dossier-tail";
  root.appendChild(main);
  root.appendChild(host);
  root.appendChild(tail);
  return { main, host, tail };
}

function paintResumePreview(job, resumeHtml, resumeOpen) {
  const host = document.getElementById("resume-preview-host");
  if (!host) return;
  if (!resumeOpen || !job) {
    revokeResumePreviewBlob();
    document.body.classList.remove("resume-sheet-open");
    if (host.firstChild) host.innerHTML = "";
    return;
  }
  const frame = document.getElementById("resume-preview-frame");
  const mount = document.getElementById("resume-preview-mount");
  if (
    mount
    && host.contains(mount)
    && canReuseResumePreviewMount(mount, job)
  ) {
    document.body.classList.toggle(
      "resume-sheet-open",
      !!(typeof isMobileLayout === "function" && isMobileLayout()),
    );
    return;
  }
  revokeResumePreviewBlob();
  host.innerHTML = resumeHtml || "";
  document.body.classList.toggle(
    "resume-sheet-open",
    !!(typeof isMobileLayout === "function" && isMobileLayout()),
  );
  mountResumePreview(job);
}

/** Keep the PDF viewer across dossier re-renders (poll) so Chrome does not flash white. */
function mountResumePreview(job) {
  const mount = document.getElementById("resume-preview-mount");
  if (!mount || !jobHasDiskResume(job) || resumePanelJobId !== job.id) return;
  const phone = typeof isMobileLayout === "function" && isMobileLayout();
  if (phone) {
    mountResumePreviewMobileCanvas(job, mount);
    return;
  }
  const src = resumePreviewUrl(job.id);
  const identity = resumePreviewIdentity(job);
  let frame = mount.querySelector("#resume-preview-frame");
  if (frame && canReuseResumePreviewFrame(frame, job)) return;
  if (!frame) {
    frame = document.createElement("iframe");
    frame.id = "resume-preview-frame";
    frame.className = "resume-preview-frame";
    frame.title = `${resumeDisplayName(job) || "Resume"} preview`;
    frame.setAttribute("allow", "fullscreen");
    frame.setAttribute("data-job", job.id);
    frame.setAttribute("data-resume-identity", identity);
    mount.innerHTML = "";
    mount.appendChild(frame);
  } else {
    frame.setAttribute("data-job", job.id);
    frame.setAttribute("data-resume-identity", identity);
  }
  assignResumePreviewSrc(frame, job, src, identity, false);
}

/** Desktop iframe src; phone uses canvas renderer instead. */
function assignResumePreviewSrc(frame, job, src, identity, phone) {
  if (!frame || !job || phone) return;
  if (resumePanelJobId !== job.id) return;
  if (frame.getAttribute("data-resume-identity") !== identity) return;
  const have = String(frame.getAttribute("src") || frame.src || "");
  if (have.split("?")[0] === src.split("?")[0]) return;
  frame.src = src;
}

/** Push one list-row chip per visible label (case-insensitive). */
function pushUniqueListTag(tags, seenLabels, label, html) {
  const key = String(label || "").trim().toLowerCase();
  if (!key || seenLabels.has(key)) return false;
  seenLabels.add(key);
  tags.push(html);
  return true;
}

/**
 * Sidebar top-right age crumb — PRODUCT LOCK: always pull/seen clock when
 * present (`28m`, `5h 12m`), never date-only posted `0d` just because sort
 * is Posted. Falls back to posted crumbs only when pull is missing.
 * No seconds, no English "ago", never bare `0m`. Absolute lines = dossier only.
 * SIDEBAR_AGE_LOCK_V (near FILTER_STATE_KEY) forces soft-reload clients off
 * stale sort=Posted so crumb + default sort stay aligned.
 */
function jobDatesTrailingHtml(job) {
  let label = "";
  if (typeof jobListTrailingAgeLabel === "function") {
    label = String(jobListTrailingAgeLabel(job, null) || "");
  }
  // Fallback if job_sort.js failed to load — still pull-first, never englishRelativeAge.
  if (!label && typeof compactRelativeAge === "function") {
    if (typeof jobPulledInstant === "function") {
      const pulled = jobPulledInstant(job);
      if (pulled && pulled.time != null && pulled.iso
          && !(typeof isDateOnlyStamp === "function" && isDateOnlyStamp(pulled.iso))) {
        const rel = compactRelativeAge(pulled.time, { dateOnly: false });
        if (rel) label = rel;
      }
    }
    if (!label && typeof jobPostedDisplay === "function") {
      const posted = jobPostedDisplay(job);
      if (posted && posted.time != null && posted.iso) {
        const dateOnly = typeof isDateOnlyStamp === "function" && isDateOnlyStamp(posted.iso);
        const rel = compactRelativeAge(posted.time, { dateOnly });
        if (rel) label = `${posted.approx ? "~" : ""}${rel}`;
      }
    }
  }
  if (!label) return "";
  return `<span class="job-age-rel" title="${escapeAttr(label)}">${escapeHtml(label)}</span>`;
}

function renderJobRow(job, { nested = false, showCompany = true } = {}) {
  const bucket = queueBucket(job.status);
  const activity = jobActivityDot(job);
  const activityCls = activity ? ` activity-${activity}` : "";
  const outcome = fillOutcome(job);
  const tags = [];
  const seenTagLabels = new Set();
  if (job.multi_opening) {
    pushUniqueListTag(tags, seenTagLabels, "Multi",
      `<span class="tag multi" title="Multiple openings in JD — filter/sort only">Multi</span>`);
  }
  const { mode, approx: modeApprox } = jobWorkModeDisplay(job);
  if (mode && mode !== "unknown") {
    const modeLabel = formatWorkMode(mode, modeApprox);
    pushUniqueListTag(tags, seenTagLabels, modeLabel,
      `<span class="tag work-mode mode-tag ${escapeHtml(mode)}">${highlightSearchInText(modeLabel, "tag")}</span>`);
  }
  const { n: yminTag, approx: yoeApprox } = jobMinYoeDisplay(job);
  if (yminTag != null && !Number.isNaN(Number(yminTag))) {
    const label = formatYoeLabel(yminTag, yoeApprox, true);
    if (label) {
      pushUniqueListTag(tags, seenTagLabels, label,
        `<span class="tag yoe">${highlightSearchInText(label, "tag")}</span>`);
    }
  }
  const { min: salMin, max: salMax, approx: salApprox } = jobSalaryDisplay(job);
  if (salMin != null || salMax != null) {
    const salLabel = formatSalaryLabel(salMin, salMax, { approx: salApprox, compact: true });
    if (salLabel) {
      pushUniqueListTag(tags, seenTagLabels, salLabel,
        `<span class="tag salary">${highlightSearchInText(salLabel, "tag")}</span>`);
    }
  }
  // Prefer dedicated clearance / US Person chips over deleted-reason text.
  if (job.clearance) {
    pushUniqueListTag(tags, seenTagLabels, "Clearance",
      `<span class="tag clearance" title="Security clearance / eligibility to obtain">${highlightSearchInText("Clearance", "tag")}</span>`);
  }
  if (job.us_person) {
    pushUniqueListTag(tags, seenTagLabels, "US Person",
      `<span class="tag us-person" title="U.S. Person / ITAR / export-controlled">${highlightSearchInText("US Person", "tag")}</span>`);
  }
  if (job.staffing_agency) {
    pushUniqueListTag(tags, seenTagLabels, "Staffing agency",
      `<span class="tag staffing-agency" title="Staffing / recruiting agency">${highlightSearchInText("Staffing agency", "tag")}</span>`);
  }
  if (job.visa_sponsorship === "no") {
    pushUniqueListTag(tags, seenTagLabels, "no visa",
      `<span class="tag visa-sponsorship visa-no" title="No visa sponsorship">${highlightSearchInText("no visa", "tag")}</span>`);
  } else if (job.visa_sponsorship === "yes") {
    pushUniqueListTag(tags, seenTagLabels, "yes visa",
      `<span class="tag visa-sponsorship visa-yes" title="Visa sponsorship available">${highlightSearchInText("yes visa", "tag")}</span>`);
  }
  if (job.c2c) {
    pushUniqueListTag(tags, seenTagLabels, "C2C",
      `<span class="tag c2c" title="Contract / C2C employment">${highlightSearchInText("C2C", "tag")}</span>`);
  }
  if (
    (typeof jobIsIncompleteOrMissingJd === "function" && jobIsIncompleteOrMissingJd(job))
    || (typeof jobIsIncompleteOrMissingJd !== "function" && job.jd_incomplete)
  ) {
    pushUniqueListTag(tags, seenTagLabels, "Incomplete JD",
      `<span class="tag incomplete-jd" title="Empty or truncated job description">${highlightSearchInText("Incomplete JD", "tag")}</span>`);
  }
  if (jobShowsUnresolvedUrlBadge(job)) {
    pushUniqueListTag(tags, seenTagLabels, "Unresolved URL",
      `<span class="tag unresolved-url" title="Apply URL still LinkedIn / aggregator after resolve">${highlightSearchInText("Unresolved URL", "tag")}</span>`);
  }
  if (job.closed_posting || (bucket === "deleted" && /^(dead|closed)\//i.test(String(job.deleted_reason || "")))) {
    const closedLabel = String(job.closed_posting_label || job.deleted_reason || "dead/404").trim() || "dead/404";
    pushUniqueListTag(tags, seenTagLabels, closedLabel,
      `<span class="tag closed-posting" title="Apply/listing URL dead or closed posting">${highlightSearchInText(closedLabel, "tag")}</span>`);
  }
  if (bucket === "deleted") {
    const reasonParts = [];
    for (const code of deletedReasonCodes(job)) {
      const label = deletedReasonLabel(code, { short: true });
      const key = String(label || "").trim().toLowerCase();
      if (!key || seenTagLabels.has(key)) continue;
      seenTagLabels.add(key);
      reasonParts.push(label);
    }
    if (reasonParts.length) {
      const reasonText = reasonParts.join(" · ");
      tags.push(`<span class="tag deleted-reason">${highlightSearchInText(reasonText, "tag")}</span>`);
    }
  }
  const srcChips = sourceChipsHtml(job);
  if (srcChips) tags.push(srcChips);
  const selected = job.id === selectedId ? " selected" : "";
  const nestedCls = nested ? " nested" : "";
  const coHtml = showCompany
    ? (job.company
      ? highlightSearchInText(job.company, "company")
      : escapeHtml("(fetching…)"))
    : "";
  return `<div class="job-row${selected}${nestedCls}" role="button" tabindex="0" data-id="${escapeHtml(job.id)}">
    <div class="status-rail ${bucket}${activityCls}" title="${escapeHtml(statusLabel(job.status))}"></div>
    <div>
      ${showCompany ? `<div class="co">${coHtml}${companyApplyCountBadgeHtml(job)}</div>` : ""}
      <div class="ttl">${highlightSearchInText(job.title || "", "title")}</div>
      ${tags.length ? `<div class="meta-line">${tags.join("")}</div>` : ""}
      ${outcome && (bucket === "stuck" || bucket === "ready")
        ? `<div class="outcome">${escapeHtml(outcome)}</div>` : ""}
    </div>
    <div class="row-trailing">
      ${jobDatesTrailingHtml(job)}
      ${isJobSeen(job.id) ? `<span class="seen-label">seen</span>` : ""}
    </div>
  </div>`;
}

function renderDeletedReasonGroups(items) {
  const groups = new Map();
  for (const j of items) {
    if (isHiddenFromDeletedUi(j)) continue;
    const key = deletedReasonGroupKey(j);
    if (HIDDEN_FROM_DELETED_UI_REASONS.has(key)) continue;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(j);
  }
  // Include server-known categories even before their rows are scrolled in.
  if (deletedReasonCounts && typeof deletedReasonCounts === "object") {
    for (const key of Object.keys(deletedReasonCounts)) {
      if (HIDDEN_FROM_DELETED_UI_REASONS.has(key)) continue;
      if (Number(deletedReasonCounts[key]) <= 0) continue;
      if (!groups.has(key)) groups.set(key, []);
    }
  }
  const entries = Array.from(groups.entries()).map(([key, groupItems]) => {
    sortItems(groupItems, sortBy);
    return { key, items: groupItems, label: deletedReasonGroupLabel(key) };
  });
  entries.sort((a, b) => {
    const ai = deletedReasonGroupSortIndex(a.key);
    const bi = deletedReasonGroupSortIndex(b.key);
    if (ai !== bi) return ai - bi;
    return a.label.localeCompare(b.label);
  });
  return entries.map(({ key, items: groupItems, label }) => {
    const reasonAttr = escapeAttr(key);
    const reasonJs = escapeAttr(jsStringEscape(key));
    const total = deletedReasonGroupTotal(key);
    const n = total != null ? total : groupItems.length;
    if (n <= 0) return "";
    const expanded = isDeletedReasonExpanded(key);
    const containsSelected = groupItems.some(j => j.id === selectedId);
    const title = escapeAttr(
      `Permanently remove ${n} deleted job(s) in “${label}”`
    );
    return `
    <div class="job-row reason-header${expanded || containsSelected ? " selected" : ""}" role="button" tabindex="0"
      data-reason-key="${reasonAttr}" aria-expanded="${expanded ? "true" : "false"}"
      title="${escapeAttr(expanded ? `Collapse ${label}` : `Expand ${label}`)}">
      <div class="expand-icon">${expanded ? "▾" : "▸"}</div>
      <div>
        <div class="co">${escapeHtml(label)} <span class="count">${n}</span></div>
      </div>
      <div class="age">
        <button type="button" class="empty-reason-btn"
          title="${title}"
          aria-label="${title}"
          onclick="event.stopPropagation(); emptyDeletedReason('${reasonJs}')">Empty</button>
      </div>
    </div>
    ${expanded ? groupItems.map(job => renderJobRow(job, { nested: true })).join("") : ""}
  `;
  }).join("");
}

/**
 * Group visible jobs by company/source, sort within each group, then order
 * groups. Recency ordering uses the same comparator as ungrouped sort
 * (pulled → compareByPulled, posted → compareByPosted) so single-job companies
 * keep the same tie-breaks — bare day-epoch subtract buried ~0d singles.
 */
function buildSortedGroupEntries(visible, { groupKeyFn, sortBy: sortKey } = {}) {
  const groups = new Map();
  for (const j of visible) {
    const key = groupKeyFn(j);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(j);
  }
  const recencyCmp = (typeof compareByPulled === "function" && sortKey !== "date")
    ? compareByPulled
    : compareByPosted;
  const groupEntries = Array.from(groups.entries()).map(([key, items]) => {
    sortItems(items, sortKey);
    const priorityStatus = groupPriorityStatus(items);
    return {
      key,
      items,
      priorityStatus,
      hasMultiOpening: items.some(j => j.multi_opening),
      inProgress: IN_PROGRESS_OR_NEEDS_ATTENTION.includes(priorityStatus),
    };
  });
  groupEntries.sort((a, b) => {
    if (a.inProgress !== b.inProgress) return a.inProgress ? -1 : 1;
    if (sortKey === "multi_opening") {
      if (a.hasMultiOpening !== b.hasMultiOpening) return a.hasMultiOpening ? -1 : 1;
      return recencyCmp(a.items[0], b.items[0]);
    }
    if (sortKey === "company") return a.key.localeCompare(b.key);
    if (sortKey === "status") {
      return statusPriorityIndex(a.items[0].status) - statusPriorityIndex(b.items[0].status);
    }
    if (sortKey === "yoe") {
      const ay = jobMinYoeDisplay(a.items[0]).n;
      const by = jobMinYoeDisplay(b.items[0]).n;
      const aUnk = ay == null;
      const bUnk = by == null;
      if (aUnk !== bUnk) return aUnk ? 1 : -1;
      if (ay !== by) return ay - by;
      return recencyCmp(a.items[0], b.items[0]);
    }
    if (sortKey === "salary" || sortKey === "salary_asc") {
      const asc = sortKey === "salary_asc";
      const am = jobSalaryDisplay(a.items[0]).min;
      const bm = jobSalaryDisplay(b.items[0]).min;
      const aUnk = am == null;
      const bUnk = bm == null;
      if (aUnk !== bUnk) return aUnk ? 1 : -1;
      if (am !== bm) return asc ? am - bm : bm - am;
      return recencyCmp(a.items[0], b.items[0]);
    }
    return recencyCmp(a.items[0], b.items[0]);
  });
  return groupEntries;
}

let _lastListFilterKey = null;
let _listScrollBound = false;
let _listScrollRaf = 0;
let _listRowPlan = [];
let _listVirtKey = "";

/** Fingerprint list-driving state (selection changes alone must not rebuild 10k rows). */
function listFilterKey() {
  return [
    queue,
    groupBy,
    sortBy,
    searchText,
    sourceFilter,
    workModeFilter,
    yoeFilter,
    dateFilter,
    salaryFilter,
    applyFilter,
    postedAccuracyFilter,
    flagsFilter,
    deletedReasonFilter,
    extrasFilter,
    regionFilter,
    jobs.length,
    lastJobsRevision,
    [...expandedGroups].sort().join("\0"),
    [...expandedDeletedReasons].sort().join("\0"),
    (activeNearDuplicateSummary().groups_total || 0),
  ].join("\x1e");
}

function buildListRowPlan(visible) {
  const rows = [];
  const pushJob = (job, opts = {}) => {
    rows.push({
      kind: "job",
      est: LIST_ROW_EST_JOB,
      jobId: job && job.id,
      job,
      opts,
    });
  };

  if (queue === "dupes") {
    const summary = activeNearDuplicateSummary();
    const groups = summary.groups.slice().sort((a, b) => {
      const ca = String(a.confidence) === "same_apply_url" ? 0 : 1;
      const cb = String(b.confidence) === "same_apply_url" ? 0 : 1;
      if (ca !== cb) return ca - cb;
      return (b.count || 0) - (a.count || 0);
    });
    for (const g of groups) {
      const storageKey = dupeGroupStorageKey(g);
      const groupJobs = dupeGroupJobs(g);
      if (!groupJobs.length) continue;
      sortItems(groupJobs, sortBy);
      const expanded = isDupesGroupExpanded(storageKey);
      const containsSelected = groupJobs.some((j) => j.id === selectedId);
      const conf = String(g.confidence || "ambiguous");
      const confBadge = conf === "same_apply_url"
        ? `<span class="tag dupe-confidence same-url">Same URL</span>`
        : (conf === "similar_title"
          ? `<span class="tag dupe-confidence similar-title">Different URLs</span>`
          : `<span class="tag dupe-confidence ambiguous">Review URLs</span>`);
      const hideExtrasBtn = (!isGuestRole() && conf === "same_apply_url" && groupJobs.length > 1)
        ? `<button type="button" class="dupes-hide-extras-btn" data-dupes-hide="${escapeAttr(storageKey)}">Hide extras</button>`
        : "";
      rows.push({
        kind: "group",
        est: LIST_ROW_EST_GROUP,
        groupKey: storageKey,
        html: `<div class="job-row group-header dupe-group-header${expanded || containsSelected ? " selected" : ""}" role="button" tabindex="0" data-dupes-group="${escapeAttr(storageKey)}">
          <div class="expand-icon">${expanded ? "▾" : "▸"}</div>
          <div>
            <div class="co">${escapeHtml(g.company)} <span class="count">${g.count}</span> ${confBadge}</div>
            <div class="group-meta">${escapeHtml(g.title)}</div>
          </div>
          <div class="age">${hideExtrasBtn}</div>
        </div>`,
      });
      if (expanded) {
        for (const job of groupJobs) pushJob(job, { nested: true, showCompany: true });
      }
    }
    if (summary.truncated) {
      rows.push({
        kind: "dupe-more",
        est: LIST_ROW_EST_REASON,
        html: `<div class="job-row reason-more nested"><div class="ttl">+${summary.groups_total - groups.length} more duplicate groups not shown</div></div>`,
      });
    }
    return rows;
  }

  if (queue === "deleted") {
    const groups = new Map();
    for (const j of visible) {
      if (isHiddenFromDeletedUi(j)) continue;
      const key = deletedReasonGroupKey(j);
      if (HIDDEN_FROM_DELETED_UI_REASONS.has(key)) continue;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(j);
    }
    if (deletedReasonCounts && typeof deletedReasonCounts === "object") {
      for (const key of Object.keys(deletedReasonCounts)) {
        if (HIDDEN_FROM_DELETED_UI_REASONS.has(key)) continue;
        if (Number(deletedReasonCounts[key]) <= 0) continue;
        if (!groups.has(key)) groups.set(key, []);
      }
    }
    const entries = Array.from(groups.entries()).map(([key, groupItems]) => {
      sortItems(groupItems, sortBy);
      return { key, items: groupItems, label: deletedReasonGroupLabel(key) };
    });
    entries.sort((a, b) => {
      const ai = deletedReasonGroupSortIndex(a.key);
      const bi = deletedReasonGroupSortIndex(b.key);
      if (ai !== bi) return ai - bi;
      return a.label.localeCompare(b.label);
    });
    for (const { key, items: groupItems, label } of entries) {
      const reasonAttr = escapeAttr(key);
      const reasonJs = escapeAttr(jsStringEscape(key));
      const total = deletedReasonGroupTotal(key);
      const n = total != null ? total : groupItems.length;
      if (n <= 0) continue;
      const expanded = isDeletedReasonExpanded(key);
      const containsSelected = groupItems.some(j => j.id === selectedId);
      const title = escapeAttr(
        `Permanently remove ${n} deleted job(s) in “${label}”`,
      );
      rows.push({
        kind: "reason",
        est: LIST_ROW_EST_REASON,
        reasonKey: key,
        html: `
    <div class="job-row reason-header${expanded || containsSelected ? " selected" : ""}" role="button" tabindex="0"
      data-reason-key="${reasonAttr}" aria-expanded="${expanded ? "true" : "false"}"
      title="${escapeAttr(expanded ? `Collapse ${label}` : `Expand ${label}`)}">
      <div class="expand-icon">${expanded ? "▾" : "▸"}</div>
      <div>
        <div class="co">${escapeHtml(label)} <span class="count">${n}</span></div>
      </div>
      <div class="age">
        <button type="button" class="empty-reason-btn"
          title="${title}"
          aria-label="${title}"
          onclick="event.stopPropagation(); emptyDeletedReason('${reasonJs}')">Empty</button>
      </div>
    </div>`,
      });
      if (expanded) {
        for (const job of groupItems) pushJob(job, { nested: true });
        if (n > groupItems.length) {
          const fetching = (typeof _deletedCategoryFetchInFlight === "string"
              && _deletedCategoryFetchInFlight === key)
            || (typeof deletedCategoryPending === "string"
              && deletedCategoryPending === key);
          let moreLabel;
          // Loading only while a request is actually in flight. An empty
          // body with no request (or a finished miss) must not spin forever.
          if (groupItems.length === 0 && fetching) {
            moreLabel = `Loading ${label}…`;
          } else if (groupItems.length === 0) {
            moreLabel = `Couldn't load ${label} — retry`;
          } else {
            moreLabel = `Showing ${groupItems.length} of ${n} — load more`;
          }
          rows.push({
            kind: "reason-more",
            est: LIST_ROW_EST_REASON,
            reasonKey: key,
            html: `
    <div class="job-row reason-more nested" role="button" tabindex="0"
      data-reason-more="${reasonAttr}">
      <div class="status-rail deleted"></div>
      <div><div class="ttl">${escapeHtml(moreLabel)}</div></div>
      <div class="age"></div>
    </div>`,
          });
        }
      }
    }
    return rows;
  }

  if (groupBy === "none") {
    const items = visible.slice();
    sortItems(items, sortBy);
    items.sort((a, b) => {
      const aIP = IN_PROGRESS_OR_NEEDS_ATTENTION.includes(a.status);
      const bIP = IN_PROGRESS_OR_NEEDS_ATTENTION.includes(b.status);
      return aIP === bIP ? 0 : (aIP ? -1 : 1);
    });
    for (const job of items) pushJob(job, {});
    return rows;
  }

  const groupKeyFn = groupBy === "source"
    ? (j => j.source || "(unknown source)")
    : (j => companyKey(j));
  const groupEntries = buildSortedGroupEntries(visible, { groupKeyFn, sortBy });
  for (const { key, items, priorityStatus, hasMultiOpening } of groupEntries) {
    if (items.length === 1) {
      pushJob(items[0], {});
      continue;
    }
    const expanded = expandedGroups.has(key);
    const latest = items[0];
    const groupActive = expanded || items.some(j => j.id === selectedId);
    const metaParts = groupBy === "source"
      ? [`${items.length} roles`]
      : [latest.source, jobPostedDisplay(latest).iso
          ? `latest ${jobPostedDisplay(latest).approx ? "~" : ""}${formatDate(jobPostedDisplay(latest).iso)}`
          : ""].filter(Boolean);
    if (hasMultiOpening) metaParts.push("multi");
    const activity = jobActivityDot({ status: priorityStatus });
    const activityCls = activity ? ` activity-${activity}` : "";
    const dotColor = STATUS_COLORS[priorityStatus] || "#7a828c";
    rows.push({
      kind: "group",
      est: LIST_ROW_EST_GROUP,
      groupKey: key,
      html: `
        <div class="job-row group-header${groupActive ? " selected" : ""}" role="button" tabindex="0" data-group="${escapeHtml(key)}">
          <div class="expand-icon">${expanded ? "▾" : "▸"}</div>
          <div>
            <div class="co">
              ${!expanded && priorityStatus
                ? `<span class="status-dot${activityCls}"${activity ? "" : ` style="background:${dotColor}"`} title="${escapeHtml(statusLabel(priorityStatus))}"></span>`
                : ""}
              ${escapeHtml(groupBy === "company" ? (latest.company || key) : key) || "(fetching…)"}${groupBy === "company" ? companyApplyCountBadgeHtml(key) : ""} <span class="count">${items.length} roles</span>
            </div>
            ${metaParts.length ? `<div class="group-meta">${metaParts.map(m => escapeHtml(m)).join(" · ")}</div>` : ""}
          </div>
          <div class="age"></div>
        </div>`,
    });
    if (expanded) {
      for (const job of items) {
        pushJob(job, { nested: true, showCompany: groupBy === "source" });
      }
    }
  }
  return rows;
}

function listVirtualWindow(rows, scrollTop, viewH) {
  const overscanPx = LIST_VIRTUAL_OVERSCAN * LIST_ROW_EST_JOB;
  let topPad = 0;
  let startIdx = 0;
  for (let i = 0; i < rows.length; i++) {
    const h = rows[i].est || LIST_ROW_EST_JOB;
    if (topPad + h >= scrollTop - overscanPx) {
      startIdx = Math.max(0, i - LIST_VIRTUAL_OVERSCAN);
      break;
    }
    topPad += h;
  }
  topPad = 0;
  for (let i = 0; i < startIdx; i++) topPad += rows[i].est || LIST_ROW_EST_JOB;
  let endIdx = startIdx;
  let acc = topPad;
  const bottom = scrollTop + viewH + overscanPx;
  for (let i = startIdx; i < rows.length; i++) {
    endIdx = i + 1;
    acc += rows[i].est || LIST_ROW_EST_JOB;
    if (acc >= bottom) break;
  }
  let bottomPad = 0;
  for (let i = endIdx; i < rows.length; i++) bottomPad += rows[i].est || LIST_ROW_EST_JOB;
  return { startIdx, endIdx, topPad, bottomPad };
}

function listVirtualWindowKey(win, rowCount) {
  return `${win.startIdx}:${win.endIdx}:${rowCount}`;
}

/** Paint HTML only for rows in (or about to enter) the window. */
function rowPlanHtml(row) {
  if (!row) return "";
  if (row.html) return row.html;
  if (row.kind === "job" && row.job) {
    row.html = renderJobRow(row.job, row.opts || {});
    return row.html;
  }
  return "";
}

/** Job ids in the estimated viewport, plus extraAhead rows past the window. */
function listWindowJobIds(rows, scrollTop, viewH, extraAhead = 0, extraBehind = 0) {
  if (!rows || !rows.length) return [];
  const { startIdx, endIdx } = listVirtualWindow(rows, scrollTop, viewH);
  const first = Math.max(0, startIdx - extraBehind);
  const last = Math.min(rows.length, endIdx + extraAhead);
  const ids = [];
  for (let i = first; i < last; i++) {
    const r = rows[i];
    const id = r && (r.jobId || (r.job && r.job.id));
    if (id) ids.push(id);
  }
  return ids;
}

function jdNeighborIds(jobId, orderedIds, { behind = JD_PREFETCH_BEHIND, ahead = JD_PREFETCH_AHEAD } = {}) {
  const idx = orderedIds.indexOf(jobId);
  if (idx < 0) return [];
  const out = [];
  for (let off = -behind; off <= ahead; off++) {
    if (off === 0) continue;
    const id = orderedIds[idx + off];
    if (id) out.push(id);
  }
  return out;
}

function renderListRowHtml(rows, list) {
  const paint = (slice) => slice.map(rowPlanHtml).join("");
  if (rows.length <= LIST_VIRTUAL_THRESHOLD) {
    return paint(rows);
  }
  const scrollTop = list ? list.scrollTop : 0;
  const viewH = list && list.clientHeight ? list.clientHeight : 480;
  const { startIdx, endIdx, topPad, bottomPad } = listVirtualWindow(rows, scrollTop, viewH);
  return `<div class="list-virtual-pad" style="height:${topPad}px" aria-hidden="true"></div>`
    + paint(rows.slice(startIdx, endIdx))
    + `<div class="list-virtual-pad" style="height:${bottomPad}px" aria-hidden="true"></div>`;
}

function paintVirtualListIfNeeded(el) {
  if (!el || _listRowPlan.length <= LIST_VIRTUAL_THRESHOLD) return false;
  const viewH = el.clientHeight || 480;
  const win = listVirtualWindow(_listRowPlan, el.scrollTop, viewH);
  const key = listVirtualWindowKey(win, _listRowPlan.length);
  if (key === _listVirtKey && el.querySelector(".list-virtual-pad")) return false;
  _listVirtKey = key;
  const savedScroll = el.scrollTop;
  el.innerHTML = renderListRowHtml(_listRowPlan, el);
  el.scrollTop = savedScroll;
  bindJobListRows(el);
  if (typeof syncListSelection === "function") syncListSelection();
  return true;
}

function bindJobListRows(list) {
  list.querySelectorAll(".job-row[data-id]").forEach(bindJobListRow);
  list.querySelectorAll(".job-row.dupe-group-header[data-dupes-group]").forEach(row => {
    const key = row.getAttribute("data-dupes-group") || "";
    const onToggle = (e) => {
      if (e && e.target && e.target.closest(".dupes-hide-extras-btn")) return;
      toggleDupesGroup(key);
    };
    row.addEventListener("click", onToggle);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        if (e.target.closest(".dupes-hide-extras-btn")) return;
        e.preventDefault();
        toggleDupesGroup(key);
      }
    });
  });
  list.querySelectorAll(".dupes-hide-extras-btn[data-dupes-hide]").forEach(btn => {
    const key = btn.getAttribute("data-dupes-hide") || "";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      hideDupeGroupExtras(key);
    });
  });
  list.querySelectorAll(".job-row.group-header[data-group]").forEach(row => {
    const key = row.getAttribute("data-group");
    row.addEventListener("click", () => toggleGroup(key));
    row.addEventListener("keydown", e => {
      if (e.key === "Enter") toggleGroup(key);
    });
  });
  // Clicking a Deleted reason header expands/collapses that category (multi-open).
  // Use the Deleted reason filter dropdown to server-filter a single category.
  list.querySelectorAll(".job-row.reason-header[data-reason-key]").forEach(row => {
    const key = row.getAttribute("data-reason-key") || "";
    row.addEventListener("click", (e) => {
      if (e.target.closest(".empty-reason-btn")) return;
      if (queue !== "deleted") return;
      toggleDeletedReason(key);
    });
    row.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (e.target.closest(".empty-reason-btn")) return;
      e.preventDefault();
      if (queue !== "deleted") return;
      toggleDeletedReason(key);
    });
  });
  list.querySelectorAll(".job-row.reason-more[data-reason-more]").forEach(row => {
    const key = row.getAttribute("data-reason-more") || "";
    const load = (e) => {
      if (e) {
        e.preventDefault();
        e.stopPropagation();
      }
      if (typeof loadMoreDeletedReason === "function") loadMoreDeletedReason(key);
    };
    row.addEventListener("click", load);
    row.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      load(e);
    });
  });
}

function bindJobListScroll() {
  if (_listScrollBound) return;
  const list = document.getElementById("job-list");
  if (!list) return;
  _listScrollBound = true;
  list.addEventListener("scroll", () => {
    maybeFetchMoreQueue();
    if (_listScrollRaf) cancelAnimationFrame(_listScrollRaf);
    _listScrollRaf = requestAnimationFrame(() => {
      _listScrollRaf = 0;
      const el = document.getElementById("job-list");
      if (!el) return;
      if (_listRowPlan.length > LIST_VIRTUAL_THRESHOLD) {
        paintVirtualListIfNeeded(el);
        maybeFetchMoreQueue();
      }
      // Viewport + next-N JD warm on idle — never fetch a JD on the scroll rAF.
      scheduleJdCacheWarm();
    });
  }, { passive: true });
}

/** True when the sidebar is empty only because this tab's page-0 has not arrived.
 *  Open->Deleted used to flash "No jobs yet" (jobs=[] while chips still show 2798). */
function queueListStillLoading() {
  if (jobs.length) return false;
  if (!_pollEverSucceeded) return true;
  if (lastJobsJSON != null) return false;
  const bucket = (typeof queue === "string" && queue && queue !== "all") ? queue : "";
  if (bucket === "deleted") {
    const n = jobsListCounts && typeof jobsListCounts.deleted === "number"
      ? jobsListCounts.deleted
      : 0;
    return n > 0;
  }
  if (bucket && jobsListCounts && typeof jobsListCounts[bucket] === "number") {
    return jobsListCounts[bucket] > 0;
  }
  return false;
}

function syncOmniMap(list) {
  if (!window.JobsMap || !JobsMap.isOpen()) return;
  JobsMap.setJobs(list || [], {
    onSelect: function (id) {
      if (window.JobsMap) JobsMap.close();
      selectJob(id);
    },
  });
}

function renderList() {
  const list = document.getElementById("job-list");
  if (!list) return;
  if (typeof queueListStillLoading === "function" ? queueListStillLoading() : (!_pollEverSucceeded && !jobs.length)) {
    document.getElementById("filter-empty")?.classList.remove("visible");
    list.innerHTML = `<div class="list-boot-msg" id="list-boot-msg">Loading jobs…</div>`;
    syncOmniMap([]);
    return;
  }
  document.getElementById("list-boot-msg")?.remove();
  populateSourceFilter();
  populateDeletedReasonFilter();
  const visible = visibleJobs();
  updateFiltersChrome(visible.length);
  // Client filters can leave a short list with more stamp pages pending.
  if (typeof maybeFetchMoreQueue === "function") maybeFetchMoreQueue();
  const emptyEl = document.getElementById("filter-empty");
  if (!visible.length) {
    _listRowPlan = [];
    _listVirtKey = "";
    list.innerHTML = "";
    if (emptyEl) {
      emptyEl.classList.add("visible");
      const msg = emptyEl.querySelector("span");
      if (msg) {
        msg.textContent = filtersAreActive()
          ? "No matches — clear filters"
          : (jobs.length ? "No cases in this queue" : "No jobs yet");
      }
      const clearBtn = document.getElementById("clear-filters-btn");
      if (clearBtn) clearBtn.style.display = filtersAreActive() ? "" : "none";
    }
    syncOmniMap([]);
    return;
  }
  if (emptyEl) emptyEl.classList.remove("visible");

  const savedScroll = list.scrollTop;
  _listRowPlan = buildListRowPlan(visible);
  _listVirtKey = "";
  list.innerHTML = renderListRowHtml(_listRowPlan, list);
  if (savedScroll > 0) list.scrollTop = savedScroll;
  bindJobListScroll();
  bindJobListRows(list);
  syncListSelection();
  // After first paint: idle-warm JDs for the viewport + next N (never blocks /api/jobs).
  scheduleJdCacheWarm();
  syncOmniMap(visible);
}

function selectJob(id, opts = {}) {
  selectedId = id;
  const job = jobs.find(j => j.id === id);
  if (job) {
    const key = jobGroupKey(job);
    if (key) expandedGroups.add(key);
    if (queue === "deleted") {
      const reasonKey = deletedReasonGroupKey(job);
      if (reasonKey != null) expandedDeletedReasons.add(reasonKey);
    }
    if (siblingsPanelCompany && companyKey(job) !== siblingsPanelCompany) {
      siblingsPanelCompany = null;
    }
    if (resumePanelJobId && resumePanelJobId !== job.id) {
      resumePanelJobId = null;
    }
    if (queue === "applied") {
      // Sidebar pick → dossier-only focus; tracking-table row keeps table visible.
      if (opts.appliedFocus) appliedTableHidden = true;
      // Scroll so action buttons (Fill / Resume / Fast copy) stay in view.
      scrollToAppliedDetail = true;
    }
  }
  // Phone: picking a job closes the list drawer so the dossier is full-width.
  if (typeof isMobileLayout === "function" && isMobileLayout()) {
    setMobileListOpen(false);
  }
  activityEvents = synthesizeTimelineFromJob(job);
  rememberJdViewed(id);
  markJobSeen(id);
  render();
  loadActivity();
  loadJobDescription(id);
  prefetchJdNeighbors(id);
  // Re-check disk stamp on dossier open — do not wait for Generate.
  refreshJobResumeFromServer(id);
}

// Keep in sync with scripts/apply_urls.py AGGREGATOR_HOST_HINTS (+ intermediate boards).
const AGGREGATOR_HOST_HINTS = [
  "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "simplyhired.com",
  "monster.com", "dice.com", "careerbuilder.com", "builtin.com", "wellfound.com", "angel.co",
  "jooble.org", "snagajob.com", "talent.com", "remoteok.com", "remotive.com", "jobicy.com",
  "adzuna.com", "adzuna.in", "weworkremotely.com", "authenticjobs.com", "jobspresso.co",
  "workingnomads.com", "workingnomads.co", "tryjeremy.com", "theladders.com", "opentalent.in",
  "opentalent.com", "himalayas.app", "shine.com", "jobright.ai", "tealhq.com", "jobleads.com",
  "pulsjob.com", "nodeflair.com", "gamesjobsdirect.com", "agenticcareers.com", "agenticcareers.io",
  "sterlingapply.com", "apply.sterling",
];

function isAggregatorHost(url) {
  if (!url) return false;
  try {
    const h = new URL(url).hostname.replace(/^www\./, "").toLowerCase();
    return AGGREGATOR_HOST_HINTS.some((hint) => h.includes(hint));
  } catch (_) {
    return false;
  }
}

/** Offsite Apply hop: company / ATS / Dice / Jobright / Indeed / … — not LinkedIn. */
function isAcceptedApplyHopDestination(url) {
  if (!url) return false;
  try {
    const u = new URL(String(url));
    if (!/^https?:$/.test(u.protocol)) return false;
    const path = u.pathname || "";
    if (/\.(png|jpe?g|gif|webp|svg|css|js|mjs|woff2?|ttf|eot|ico)(\?|$)/i.test(path)) return false;
    const h = (u.hostname || "").replace(/^www\./, "").toLowerCase();
    if (!h || h.includes("linkedin.com")) return false;
    if (h === "adzuna.com" || h.endsWith(".adzuna.com") || h.startsWith("adzuna.") || h.includes(".adzuna.")) {
      return false;
    }
    const intermediate = [
      "pulsjob.com", "nodeflair.com", "gamesjobsdirect.com",
      "agenticcareers.com", "agenticcareers.io",
      "sterlingapply.com", "apply.sterling",
      "appcast.io", "click.appcast.io",
    ];
    if (intermediate.some((hint) => h.includes(hint))) return false;
    return true;
  } catch (_) {
    return false;
  }
}

/** Only http(s) URLs may become anchors — scraped data can carry javascript:/data:. */
function isSafeHref(u) {
  try {
    return /^https?:$/.test(new URL(String(u), "https://blank.invalid").protocol);
  } catch (_) {
    return false;
  }
}

/**
 * Open apply/application URLs in Brave via local dashboard API.
 * Avoids CfT / default-browser tabs from target=_blank inside the UI app window.
 */
async function openApplyUrlInBrave(url) {
  const href = String(url || "");
  if (!isSafeHref(href)) return;
  try {
    const res = await fetch("/api/open-url", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: href }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok || body.ok === false) {
      console.warn("open-url failed", body.error || res.status);
      window.open(href, "_blank", "noopener");
    }
  } catch (err) {
    console.warn("open-url error", err);
    window.open(href, "_blank", "noopener");
  }
}

/** Anchor for a scraped apply URL; unsafe schemes render as plain text. Opens in Brave. */
function safeExternalAnchor(url, labelHtml, attrs) {
  const href = String(url || "");
  if (!isSafeHref(href)) {
    return `<span class="cell-muted">${labelHtml}</span>`;
  }
  return `<a href="${escapeHtml(href)}"${attrs ? ` ${attrs}` : ""} data-open-brave="1" target="_blank" rel="noopener">${labelHtml}</a>`;
}

// Apply links → Brave (capture so row/list click handlers do not steal the event).
document.addEventListener("click", (e) => {
  const a = e.target && e.target.closest && e.target.closest("a[data-open-brave]");
  if (!a) return;
  e.preventDefault();
  e.stopPropagation();
  openApplyUrlInBrave(a.getAttribute("href") || a.href);
}, true);

function isEasyApplyJob(job) {
  if (!job) return false;
  if (job.easy_apply === true) return true;
  if (job.deleted_reason === "easy_apply") return true;
  if (job.status === "skipped_easy_apply") return true;
  const kind = String(job.apply_kind || "").trim().toLowerCase().replace(/-/g, "_");
  if (kind === "easy_apply") return true;
  const detail = String(job.status_detail || "").toLowerCase();
  if (detail.includes("easy apply") && (job.status === "deleted" || job.status === "skipped_easy_apply")) {
    return true;
  }
  return false;
}

/** True when the visible apply link is still LinkedIn / unwrap-landing (not an accepted hop). */
function applyUrlNeedsResolution(job) {
  if (!job || isEasyApplyJob(job)) return false;
  const href = applicationHref(job);
  if (!href) return false;
  if (typeof isAcceptedApplyHopDestination === "function" && isAcceptedApplyHopDestination(href)) {
    return false;
  }
  if (!isAggregatorHost(href)) return false;
  const res = job.apply_url_resolution;
  if (res && res.confidence === "high" && res.url && !isAggregatorHost(res.url)) return false;
  if (res && res.confidence === "high" && res.url
      && typeof isAcceptedApplyHopDestination === "function"
      && isAcceptedApplyHopDestination(res.url)) {
    return false;
  }
  return true;
}

function applicationHref(job) {
  const candidates = [job.apply_url, job.job_url, job.source_url].filter(Boolean);
  const preferred = candidates.find(u => !isAggregatorHost(u));
  return preferred || candidates[0] || "";
}

function jobSourceNames(job) {
  const names = [];
  const seen = new Set();
  const push = (n) => {
    const s = String(n || "").trim();
    if (!s) return;
    const key = s.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    names.push(s);
  };
  if (Array.isArray(job.source_names)) job.source_names.forEach(push);
  if (Array.isArray(job.sources)) {
    job.sources.forEach(s => push(s && (s.name || s.id)));
  }
  push(job.source);
  return names;
}

function sourceChipsHtml(job) {
  const models = typeof sourceChipModels === "function"
    ? sourceChipModels(job)
    : jobSourceNames(job).map(n => ({ label: n, url: "" }));
  if (!models.length) return "";
  return models.map(c => (
    typeof renderSourceChip === "function"
      ? renderSourceChip(c.label, c.url, "tag source", highlightSearchInText(c.label, "source"))
      : `<span class="tag source dead" title="${escapeHtml("No listing URL for " + c.label)}">${highlightSearchInText(c.label, "source")}</span>`
  )).join("");
}

/** Equality key for apply/alt URLs: lowercased host+path (Ashby org slug twins, etc.). */
function normalizeApplyUrlKey(url) {
  if (!url) return "";
  try {
    const u = new URL(url);
    const host = u.hostname.replace(/^www\./, "").toLowerCase();
    const path = (u.pathname || "").replace(/\/$/, "").toLowerCase();
    // Keep query (indeed jk=, etc.) but drop hash
    return `${u.protocol}//${host}${path}${u.search || ""}`;
  } catch (_) {
    return String(url).replace(/\/$/, "").toLowerCase();
  }
}

function applyUrlHost(url) {
  if (!url) return "";
  try { return new URL(url).hostname.replace(/^www\./, "").toLowerCase(); } catch (_) { return ""; }
}

/** Prefer Ashby /application (and similar) over bare posting URLs when upgrading a chip. */
function preferSecondaryApplyUrl(existing, candidate) {
  if (!existing) return candidate;
  if (!candidate) return existing;
  const score = (u) => {
    const s = String(u || "").toLowerCase();
    let n = 0;
    if (/\/application\/?(\?|$)/.test(s)) n += 2;
    if (/\/apply\/?(\?|$)/.test(s)) n += 1;
    return n;
  };
  return score(candidate) > score(existing) ? candidate : existing;
}

function secondaryApplyLinks(job) {
  const primary = applicationHref(job);
  const primaryKey = normalizeApplyUrlKey(primary);
  const primaryHost = applyUrlHost(primary);
  const links = [];
  const seenUrls = new Set();
  const seenLabels = new Set(); // one chip per display label
  const coveredHosts = new Set(); // collapse same-host spam (incl. primary ATS)
  if (primaryHost) coveredHosts.add(primaryHost);

  const add = (url, explicitLabel) => {
    if (!url) return;
    const key = normalizeApplyUrlKey(url);
    if (!key || key === primaryKey || seenUrls.has(key)) return;
    const hostname = applyUrlHost(url);
    // Same host as primary or an already-shown chip → skip further URL variants
    if (hostname && coveredHosts.has(hostname)) return;

    const label = (explicitLabel && String(explicitLabel).trim())
      || hostname
      || "link";
    const labelKey = label.toLowerCase();
    if (seenLabels.has(labelKey)) {
      // Same label, different URL we somehow didn't host-collapse: upgrade URL if better
      const idx = links.findIndex(l => String(l.label).toLowerCase() === labelKey);
      if (idx >= 0) {
        links[idx].url = preferSecondaryApplyUrl(links[idx].url, url);
        seenUrls.add(key);
      }
      return;
    }

    seenUrls.add(key);
    seenLabels.add(labelKey);
    if (hostname) coveredHosts.add(hostname);
    links.push({ url, label });
  };
  if (Array.isArray(job.sources)) {
    for (const s of job.sources) {
      if (!s) continue;
      add(s.apply_url || s.job_url, s.name || s.id);
    }
  }
  for (const u of [job.job_url, job.source_url, ...(job.alternate_urls || [])]) add(u);
  return links;
}

async function loadJobDescription(jobId, { background = false } = {}) {
  if (!jobId) return;
  const existing = jdCache.get(jobId);
  if (existing && !existing.loading && (existing.text != null || existing.html || existing.error)) {
    if (existing.text && !background) {
      if (stampListTagsFromCachedJd(jobId)) refreshJobListRow(jobId);
    }
    if (!background && selectedId === jobId) renderDossier();
    return;
  }
  if (jdInflight.has(jobId)) {
    if (!background && selectedId === jobId) renderDossier();
    return jdInflight.get(jobId);
  }
  // Keep any prior text while fetching so dossier never blanks on re-entry.
  const priorText = (existing && existing.text) || "";
  jdCache.set(jobId, {
    loading: true,
    text: priorText,
    html: (existing && existing.html) || "",
    error: null,
    source: (existing && existing.source) || null,
  });
  if (!background && selectedId === jobId) renderDossier();

  const promise = (async () => {
    try {
      const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/description`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        jdCache.set(jobId, {
          loading: false,
          text: priorText,
          html: (existing && existing.html) || "",
          error: data.error || `Failed (${res.status})`,
          source: null,
        });
      } else {
        jdCache.set(jobId, {
          loading: false,
          text: data.job_description || "",
          html: data.description_html || "",
          error: null,
          source: data.source || null,
        });
        if (stampListTagsFromCachedJd(jobId)) refreshJobListRow(jobId);
      }
    } catch (e) {
      jdCache.set(jobId, {
        loading: false,
        text: priorText,
        html: (existing && existing.html) || "",
        error: "Failed to load job description",
        source: null,
      });
    } finally {
      jdInflight.delete(jobId);
    }
    if (selectedId === jobId) renderDossier();
  })();
  jdInflight.set(jobId, promise);
  return promise;
}

function rememberJdViewed(jobId) {
  if (!jobId) return;
  const idx = _jdRecentlyViewed.indexOf(jobId);
  if (idx >= 0) _jdRecentlyViewed.splice(idx, 1);
  _jdRecentlyViewed.unshift(jobId);
  while (_jdRecentlyViewed.length > JD_RECENT_MAX) _jdRecentlyViewed.pop();
}

function jdNeedsFetch(jobId) {
  if (!jobId) return false;
  const job = jobs.find(j => j.id === jobId);
  if (!job || !jobHasDescription(job)) return false;
  if (jdInflight.has(jobId)) return false;
  const cached = jdCache.get(jobId);
  if (cached && !cached.loading && (cached.text || cached.error)) return false;
  return true;
}

function scheduleJdCacheWarm() {
  const gen = ++_jdPrefetchGen;
  const kick = () => {
    if (gen !== _jdPrefetchGen) return;
    warmJdCacheForVisible(gen);
  };
  if (_jdPrefetchIdleHandle != null) {
    if (typeof cancelIdleCallback === "function" && typeof _jdPrefetchIdleHandle === "number") {
      try { cancelIdleCallback(_jdPrefetchIdleHandle); } catch (_) { /* ignore */ }
    }
    clearTimeout(_jdPrefetchIdleHandle);
    _jdPrefetchIdleHandle = null;
  }
  if (typeof requestIdleCallback === "function") {
    _jdPrefetchIdleHandle = requestIdleCallback(kick, { timeout: 400 });
  } else {
    _jdPrefetchIdleHandle = setTimeout(kick, 48);
  }
}

async function warmJdCacheForVisible(gen) {
  // Open path loads the selected description. Do not prefetch the viewport.
  if (gen !== _jdPrefetchGen) return;
}

function prefetchJdNeighbors(jobId) {
  const vis = visibleJobs();
  const ordered = vis.map(j => j && j.id).filter(Boolean);
  const neighborIds = jdNeighborIds(jobId, ordered);
  for (const id of neighborIds) {
    if (jdNeedsFetch(id)) loadJobDescription(id, { background: true });
  }
}

const KEYWORD_GAP_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="currentColor" d="M2.25 2.25h1.5v11.5h-1.5zM6.25 6h1.5v7.75h-1.5zM10.25 4h1.5v9.75h-1.5zM13.75 2.25h-1.5v11.5h1.5z"/>
</svg>`;

const JD_COPY_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="currentColor" d="M5.5 1.5A1.5 1.5 0 0 0 4 3v8a1.5 1.5 0 0 0 1.5 1.5h6A1.5 1.5 0 0 0 13 11V5.31a1.5 1.5 0 0 0-.44-1.06l-2.31-2.31a1.5 1.5 0 0 0-1.06-.44H5.5zm0 1.25h3v2.13c0 .48.39.87.87.87h2.38V11a.25.25 0 0 1-.25.25h-6A.25.25 0 0 1 5.25 11V3a.25.25 0 0 1 .25-.25zM3 4.75a.625.625 0 0 0-.625.625V13A1.5 1.5 0 0 0 3.875 14.5H10a.625.625 0 0 0 0-1.25H3.875A.25.25 0 0 1 3.625 13V5.375A.625.625 0 0 0 3 4.75z"/>
</svg>`;

const JD_COPIED_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="currentColor" d="M13.53 4.22a.75.75 0 0 1 0 1.06l-6.5 6.5a.75.75 0 0 1-1.06 0l-3-3a.75.75 0 1 1 1.06-1.06L6.5 10.19l5.97-5.97a.75.75 0 0 1 1.06 0z"/>
</svg>`;

const IN_PROGRESS_CART_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"
    d="M2.1 3.2h1.35l1.05 6.25a1.05 1.05 0 0 0 1.03.87h5.1a1.05 1.05 0 0 0 1.03-.8l.9-3.65H4.25"/>
  <circle cx="6.35" cy="12.85" r="0.95" fill="currentColor" stroke="none"/>
  <circle cx="10.85" cy="12.85" r="0.95" fill="currentColor" stroke="none"/>
</svg>`;

const MARK_APPLIED_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M3.1 8.15 6.45 11.5 12.9 4.4"/>
</svg>`;

const DELETE_ICON_SVG = `<svg class="icon-trash" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="currentColor" d="M5 1.25h6v1.1H5V1.25zM1.75 3.5h12.5v1.35H1.75V3.5zM3.6 5.9h8.8v7.35A1.65 1.65 0 0 1 10.75 14.9h-5.5A1.65 1.65 0 0 1 3.6 13.25V5.9zm2 1.5v5.1h1.35V7.4H5.6zm3.45 0v5.1H10.4V7.4H9.05z"/>
</svg>`;

const CANCEL_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <circle cx="8" cy="8" r="5.75" fill="none" stroke="currentColor" stroke-width="1.65"/>
  <path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" d="M4.75 4.75 11.25 11.25"/>
</svg>`;

const APPLY_URL_EDIT_ICON_SVG = `<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
  <path fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round"
    d="M10.85 2.4 13.6 5.15 5.7 13.05 2.75 13.25l.2-2.95 7.9-7.9z"/>
  <path fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" d="M9.55 3.7 12.3 6.45"/>
</svg>`;

/** Icon-only dossier action button (Fast copy, Mark applied, Delete, Cancel). */
function dossierIconBtnHtml({ id, theme, open, title, ariaLabel, onclick, icon }) {
  const openCls = open ? " open" : "";
  return `<button type="button" class="act btn-icon btn-icon-${theme}${openCls}"
    ${id ? `id="${id}"` : ""}
    title="${escapeAttr(title)}"
    aria-label="${escapeAttr(ariaLabel || title)}"
    onclick="${escapeAttr(onclick)}">${icon}</button>`;
}

/** Raw JD source text (same field the renderer consumes), for clipboard copy. */
function jdCopySourceText(job) {
  if (!job) return "";
  const cached = jdCache.get(job.id);
  if (cached && cached.text) return cached.text;
  return job.job_description || "";
}

/** Title/company/location for the JD header, with junk placeholders dropped. */
function jdIdentityFields(job) {
  const clean = (v) => {
    const s = v == null ? "" : String(v).trim();
    if (!s || s === "—" || s === "-") return "";
    if (/^(none|null|undefined|unknown|n\/a|na)$/i.test(s)) return "";
    return s;
  };
  return {
    title: clean(job && job.title),
    company: clean(job && job.company),
    location: clean(job && job.location),
  };
}

function jdIdentityHtml(job) {
  const { title, company, location } = jdIdentityFields(job);
  if (!title && !company && !location) return "";
  const pruneRx = jobPruneHighlightRegexes(job);
  const identInline = (value, surface) => formatJdInline(
    value,
    collectJdHighlightRanges(value, pruneRx),
    surface,
  );
  const subParts = [];
  if (company) subParts.push(identInline(company, "company"));
  if (location) subParts.push(identInline(location, "location"));
  const sub = subParts.join(`<span class="jd-ident-sep">·</span>`);
  return `<div class="jd-ident">
    ${title ? `<div class="jd-ident-title">${identInline(title, "title")}</div>` : ""}
    ${sub ? `<div class="jd-ident-sub">${sub}</div>` : ""}
  </div>`;
}

/** Plain-text identity header prepended to the copied JD. */
function jdIdentityPlainText(job) {
  const { title, company, location } = jdIdentityFields(job);
  const lines = [];
  if (title) lines.push(title);
  const sub = [company, location].filter(Boolean).join(" — ");
  if (sub) lines.push(sub);
  return lines.join("\n");
}

/** Clipboard payload: identity header (when known) then the JD body. */
function jdCopyText(job) {
  const body = jdCopySourceText(job);
  if (!body) return "";
  const head = jdIdentityPlainText(job);
  return head ? `${head}\n\n${body}` : body;
}

function jdCopyButtonHtml(job) {
  if (!jdCopySourceText(job)) return "";
  const copied = jdCopyFlashJobId === job.id;
  const label = copied ? "Job description copied" : "Copy job description";
  return `<button type="button" class="jd-copy-btn${copied ? " copied" : ""}"
    id="jd-copy-btn"
    title="${escapeAttr(label)}" aria-label="${escapeAttr(label)}"
    onclick="event.stopPropagation(); copyJobDescription('${escapeAttr(jsStringEscape(job.id))}')">
    ${copied ? JD_COPIED_ICON_SVG : JD_COPY_ICON_SVG}
  </button>`;
}

function jdEditButtonHtml(job) {
  if (!job || !job.id) return "";
  const open = jdEditJobId === job.id;
  return `<button type="button" class="jd-edit-btn${open ? " open" : ""}"
    id="jd-edit-btn"
    title="Edit job description" aria-label="Edit job description"
    onclick="event.stopPropagation(); openJdEditor('${escapeAttr(jsStringEscape(job.id))}')">
    ${APPLY_URL_EDIT_ICON_SVG}
  </button>`;
}

function jdToolbarHtml(job) {
  if (isGuestRole()) {
    // Guests: copy JD only (no Fetch JD / edit).
    return `<div class="jd-toolbar">${jdCopyButtonHtml(job)}</div>`;
  }
  return `<div class="jd-toolbar">${jdFetchButtonHtml(job)}${jdCopyButtonHtml(job)}${jdEditButtonHtml(job)}</div>`;
}

const enrichInflight = new Set();
const resolveApplyInflight = new Set();

/** Non-guest jobs with an apply/listing URL can run on-demand Resolve & Fetch. */
function jobCanEnrich(job) {
  if (isGuestRole()) return false;
  if (!job || !job.id) return false;
  if (isEasyApplyJob(job)) return false;
  return !!(job.apply_url || job.job_url || job.source_url);
}

/** @deprecated alias */
function jobCanFetchJd(job) {
  return jobCanEnrich(job);
}

/** True when Incomplete JD chip would show — attention styling for Resolve & Fetch. */
function jobFetchJdNeedsAttention(job) {
  if (!job) return false;
  if (typeof jobIsIncompleteOrMissingJd === "function") {
    return jobIsIncompleteOrMissingJd(job);
  }
  if (job.jd_incomplete === true) return true;
  if (job.jd_incomplete === false) return false;
  return !jobHasDescription(job);
}

/** True when resolve ATS and/or JD fetch would help. */
function jobEnrichNeedsAttention(job) {
  if (!job) return false;
  if (typeof jobResolveNeedsAttention === "function" && jobResolveNeedsAttention(job)) {
    return true;
  }
  return jobFetchJdNeedsAttention(job);
}

/** True when JD is missing/truncated and we have a URL to try (toolbar). */
function jobNeedsJdFetch(job) {
  if (!jobCanFetchJd(job)) return false;
  const cached = jdCache.get(job.id);
  const cachedLen = cached && !cached.loading ? String(cached.text || "").trim().length : 0;
  // Full body already on dossier — no need to fetch again from Evidence toolbar.
  if (cachedLen >= 1200) return false;
  return jobFetchJdNeedsAttention(job);
}

/** Local pipeline orphan (server restart / crashed worker) — not agent-blocked. */
function isOrphanStuckJob(job) {
  if (!job || job.status !== "stuck") return false;
  return String(job.status_detail || "").includes("in-progress status was orphaned");
}

function jdFetchButtonHtml(job, { placement = "toolbar" } = {}) {
  if (!jobCanEnrich(job)) return "";
  const attention = jobEnrichNeedsAttention(job);
  // Evidence toolbar: only when incomplete (action row owns quiet retry).
  if (placement === "toolbar" && !attention) return "";
  if (placement === "toolbar" && !jobNeedsJdFetch(job)) return "";
  const busy = enrichInflight.has(job.id);
  const jid = jsStringEscape(job.id);
  const title = busy
    ? "Resolving ATS URL and fetching job description…"
    : attention
      ? "Resolve company ATS apply URL, then fetch full job description"
      : "Re-run resolve + JD fetch from apply URL (never submits, never CAPTCHA)";
  const label = busy ? "Working…" : "Resolve & Fetch";
  if (placement === "action") {
    const cls = `act enrich-act${attention ? " attention" : " quiet"}${busy ? " busy" : ""}`;
    return `<button type="button" class="${cls}"${busy ? " disabled" : ""}
      title="${escapeAttr(title)}"
      onclick="${escapeAttr(`event.stopPropagation(); enrichJob('${jid}')`)}">${label}</button>`;
  }
  return `<button type="button" class="linkish enrich-btn"${busy ? " disabled" : ""}
    title="${escapeAttr(title)}"
    onclick="${escapeAttr(`event.stopPropagation(); enrichJob('${jid}')`)}">${label}</button>`;
}

const ENRICH_TIMEOUT_MS = 28_000;
/** After Serve-safe 202 accepted, keep polling the worker task (matches enrich budget). */
const ENRICH_POLL_BUDGET_MS = 150_000;

async function pollWorkQueueTask(taskId, budgetMs, signal) {
  const deadline = Date.now() + Math.max(1000, Number(budgetMs) || ENRICH_POLL_BUDGET_MS);
  let last = null;
  while (Date.now() < deadline) {
    if (signal && signal.aborted) {
      const err = new Error("aborted");
      err.name = "AbortError";
      throw err;
    }
    const res = await fetch(`/api/work-queue/${encodeURIComponent(taskId)}`, {
      method: "GET",
      signal,
    });
    if (redirectToLoginIfUnauthorized(res)) {
      return { http_status: 401, body: { ok: false, error: "unauthorized" }, done: true };
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return {
        http_status: res.status,
        body: data || { ok: false, error: `task poll failed (${res.status})` },
        done: true,
      };
    }
    last = data;
    if (data && data.done) {
      return {
        http_status: data.http_status || (data.status === "done" ? 200 : 500),
        body: (data.body && typeof data.body === "object") ? data.body : {},
        done: true,
      };
    }
    await new Promise((r) => setTimeout(r, 800));
  }
  return {
    http_status: 504,
    body: {
      ok: false,
      reason: "timeout",
      error: (last && last.error) || "Resolve & Fetch timed out waiting for worker.",
    },
    done: true,
  };
}

async function enrichJob(jobId) {
  if (enrichInflight.has(jobId)) return;
  enrichInflight.add(jobId);
  if (selectedId === jobId) renderDossier();
  const controller = new AbortController();
  // Soft-wait POST ~18s + poll budget; abort only covers the whole enrich UX.
  const timeoutId = setTimeout(
    () => controller.abort(),
    ENRICH_TIMEOUT_MS + ENRICH_POLL_BUDGET_MS,
  );
  const paintEnrichFailure = (msg) => {
    const existing = (typeof jdCache !== "undefined" && jdCache.get)
      ? jdCache.get(jobId)
      : null;
    jdCache.set(jobId, {
      loading: false,
      text: (existing && existing.text) || "",
      error: msg || "Resolve & Fetch failed.",
      source: (existing && existing.source) || null,
    });
    enrichInflight.delete(jobId);
    if (selectedId === jobId) renderDossier();
  };
  try {
    const localJob = (typeof jobs !== "undefined" && Array.isArray(jobs))
      ? jobs.find(j => j && j.id === jobId)
      : null;
    const force = !!(localJob && !jobFetchJdNeedsAttention(localJob));
    const postController = new AbortController();
    const postTimeoutId = setTimeout(() => postController.abort(), ENRICH_TIMEOUT_MS);
    let res;
    let data;
    try {
      res = await fetch(
        `/api/jobs/${encodeURIComponent(jobId)}/enrich`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ write: true, force }),
          signal: postController.signal,
        },
      );
      if (redirectToLoginIfUnauthorized(res)) return;
      data = await res.json().catch(() => ({}));
    } finally {
      clearTimeout(postTimeoutId);
    }
    // 202 accepted (worker still running): poll task — do not treat as failure.
    if (
      (res.status === 202 || (data && data.queued))
      && data
      && data.task_id
      && (data.pending || data.reason === "accepted")
    ) {
      showToast(
        data.message || "Still working…",
        { title: "Resolve & Fetch", ms: 3200 },
      );
      const polled = await pollWorkQueueTask(
        data.task_id,
        ENRICH_POLL_BUDGET_MS,
        controller.signal,
      );
      res = { ok: (polled.http_status || 500) < 400, status: polled.http_status || 500 };
      data = polled.body || {};
    } else if (res.status === 202 || (data && data.queued)) {
      const msg = (data && (data.message || data.error))
        || "Worker is down — queued; retry when Chrome is attached.";
      paintEnrichFailure(msg);
      showToast(msg, { title: "Resolve & Fetch" });
      return;
    }
    if (!res.ok) {
      const msg = (data && (data.message || data.error)) || `Resolve & Fetch failed (${res.status}).`;
      paintEnrichFailure(msg);
      showToast(msg, { title: "Resolve & Fetch failed" });
      return;
    }
    stampResolveApplyFields(jobId, data);
    const local = (typeof jobs !== "undefined" && Array.isArray(jobs))
      ? jobs.find(j => j && j.id === jobId)
      : null;
    if (local && data.job) Object.assign(local, data.job);
    if (data.job_description) {
      jdCache.set(jobId, {
        loading: false,
        text: data.job_description,
        error: null,
        source: data.source || "jd_full.txt",
      });
      if (local) {
        local.has_description = true;
        if (typeof stampListTagsFromCachedJd === "function") {
          stampListTagsFromCachedJd(jobId);
        }
        if (typeof refreshJobListRow === "function") refreshJobListRow(jobId);
      }
    }
    enrichInflight.delete(jobId);
    if (selectedId === jobId) renderDossier();
    if (data.pruned || data.deleted_reason === "easy_apply" || data.reason === "easy_apply") {
      showToast(
        data.message || "Easy Apply only — pruned.",
        { kind: "ok", title: "Resolve & Fetch", ms: 4200 },
      );
      await poll();
      return;
    }
    if (data.message && !data.resolved && !data.jd_filled) {
      showToast(data.message, { kind: "ok", title: "Resolve & Fetch", ms: 4200 });
      await poll();
      return;
    }
    const parts = [];
    if (data.resolved) {
      let host = data.url || data.apply_url || "";
      try { host = new URL(host).hostname.replace(/^www\./, ""); } catch (_) { /* keep */ }
      parts.push(host ? `ATS → ${host}` : "ATS resolved");
    }
    if (data.jd_filled) {
      parts.push(`JD (${data.chars || (data.job_description || "").length} chars via ${data.jd_method || "extract"})`);
    }
    if (data.error && (data.resolved || data.jd_filled)) {
      parts.push(String(data.error));
    }
    const fb = resolveApplyResultFeedback(data);
    if (!data.resolved && data.error && fb.message && !data.jd_filled) {
      showToast(fb.message, { kind: fb.kind, title: fb.title, ms: fb.kind === "ok" ? 4200 : 6400 });
    } else if (parts.length) {
      showToast(parts.join(" · "), { kind: "ok", title: "Resolve & Fetch", ms: 5200 });
    } else if (data.error) {
      showToast(data.error, { title: "Resolve & Fetch" });
    }
    await poll();
  } catch (e) {
    if (e && e.name === "AbortError") {
      paintEnrichFailure("Timed out — try again or paste the JD manually.");
      showToast("Timed out — try again or paste the JD manually.", { title: "Resolve & Fetch timed out" });
    } else {
      const msg = (e && e.message) || "Resolve & Fetch failed.";
      paintEnrichFailure(msg);
      showToast(msg, { title: "Resolve & Fetch failed" });
    }
  } finally {
    clearTimeout(timeoutId);
    enrichInflight.delete(jobId);
    if (selectedId === jobId) renderDossier();
  }
}

/** @deprecated alias — use enrichJob */
async function fetchJobJd(jobId) {
  return enrichJob(jobId);
}

function snapshotJdEditDraft() {
  const ta = document.getElementById("jd-edit-textarea");
  if (ta && jdEditJobId) jdEditDraft = ta.value;
}

async function openJdEditor(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  let cached = jdCache.get(jobId);
  if (!cached || cached.loading) {
    await loadJobDescription(jobId);
    cached = jdCache.get(jobId);
  }
  jdEditJobId = jobId;
  jdEditDraft = (cached && !cached.error && cached.text) || jdCopySourceText(job) || "";
  renderDossier();
  requestAnimationFrame(() => {
    const ta = document.getElementById("jd-edit-textarea");
    if (ta) {
      ta.focus();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    }
  });
}

function cancelJdEdit() {
  jdEditJobId = null;
  jdEditDraft = "";
  jdEditSaving = false;
  renderDossier();
}

function jdSaveErrorMessage(error, response) {
  const msg = (error && error.message) || "Could not save job description";
  const offline = !navigator.onLine
    || (error && error.name === "TypeError" && /failed to fetch|network|load failed/i.test(msg));
  if (offline || (response && response.status === 0)) {
    return {
      title: "Server unreachable",
      message:
        "Dashboard can't reach the server — JD not saved. Wait for the connection banner to clear, then click Save again (or paste manually).",
    };
  }
  return { title: "Save JD failed", message: msg };
}

async function saveJdEdit(jobId) {
  snapshotJdEditDraft();
  if (jdEditSaving) return;
  const ta = document.getElementById("jd-edit-textarea");
  const text = ta ? ta.value : jdEditDraft;
  const saveBtn = document.getElementById("jd-edit-save");
  jdEditSaving = true;
  if (saveBtn) saveBtn.disabled = true;
  let response = null;
  try {
    response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/jd`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ job_description: text }),
    });
    if (redirectToLoginIfUnauthorized(response)) return;
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Could not save job description");
    const updated = result.job;
    if (updated && updated.id) {
      const idx = jobs.findIndex(j => j.id === updated.id);
      if (idx >= 0) jobs[idx] = { ...jobs[idx], ...updated };
      lastJobsJSON = JSON.stringify(jobs);
    }
    jdCache.set(jobId, {
      loading: false,
      text: result.job_description != null ? result.job_description : text,
      error: null,
      source: result.source || "jd_full.txt",
    });
    jdEditJobId = null;
    jdEditDraft = "";
    invalidateJobsListCache();
    stampListTagsFromCachedJd(jobId);
    refreshJobListRow(jobId);
    renderDossier();
    showToast("Job description saved.", { kind: "ok", title: "Saved", ms: 3200 });
  } catch (error) {
    const { title, message } = jdSaveErrorMessage(error, response);
    showToast(message, { title });
  } finally {
    jdEditSaving = false;
    const btn = document.getElementById("jd-edit-save");
    if (btn) btn.disabled = false;
  }
}

/** Clipboard write with a document.execCommand fallback for non-secure contexts. */
async function writeClipboardText(text) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (_) { /* fall through to legacy path */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-1000px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch (_) {
    return false;
  }
}

async function copyJobDescription(jobId) {
  const job = jobs.find(j => j.id === jobId);
  const text = jdCopyText(job);
  if (!text) return;
  const ok = await writeClipboardText(text);
  if (!ok) return;
  if (jdCopyFlashTimer) clearTimeout(jdCopyFlashTimer);
  jdCopyFlashJobId = jobId;
  const btn = document.getElementById("jd-copy-btn");
  if (btn) {
    btn.classList.add("copied");
    btn.innerHTML = JD_COPIED_ICON_SVG;
    btn.title = "Job description copied";
    btn.setAttribute("aria-label", "Job description copied");
  }
  jdCopyFlashTimer = setTimeout(() => {
    jdCopyFlashJobId = null;
    jdCopyFlashTimer = null;
    if (selectedId === jobId) renderDossier();
  }, 1500);
}

function jdEvidenceHtml(job) {
  if (jdEditJobId === job.id) {
    const jid = jsStringEscape(job.id);
    return `<div class="jd-editor">
      <textarea id="jd-edit-textarea" class="jd-edit-textarea" spellcheck="false"
        aria-label="Edit job description"
        oninput="snapshotJdEditDraft()"
        onkeydown="${escapeAttr(`if (event.key === 'Escape') { event.preventDefault(); cancelJdEdit(); }`)}">${escapeHtml(jdEditDraft)}</textarea>
      <div class="jd-editor-actions">
        <button type="button" class="linkish" id="jd-edit-save"
          ${jdEditSaving ? "disabled" : ""}
          onclick="${escapeAttr(`event.stopPropagation(); saveJdEdit('${jid}')`)}">Save</button>
        <button type="button" class="linkish muted"
          onclick="${escapeAttr(`event.stopPropagation(); cancelJdEdit()`)}">Cancel</button>
      </div>
    </div>`;
  }
  const cached = jdCache.get(job.id);
  const text = (cached && cached.text) || "";
  const storedHtml = (cached && cached.html) || "";
  // Optimistic: show cached/prefetched text immediately (even while a refresh loads).
  if (text || storedHtml) {
    let body = "";
    if (storedHtml && typeof renderStoredJdHtml === "function") {
      body = renderStoredJdHtml(storedHtml);
    }
    if (!body) body = formatJobDescriptionHtml(text, jobPruneHighlightRegexes(job));
    return `<div class="evidence jd-body">${jdIdentityHtml(job)}${body}</div>`;
  }
  const expectJd = job.has_description || (cached && (cached.loading || cached.error));
  if (!expectJd && !cached) {
    return `<div class="evidence jd-empty">No job description on file.</div>`;
  }
  if (cached && cached.error) {
    return `<div class="evidence jd-error">${escapeHtml(cached.error)}</div>`;
  }
  if (!cached || cached.loading) {
    // Short placeholder — prefetch usually fills this before notice is readable.
    return `<div class="evidence jd-loading" aria-busy="true">…</div>`;
  }
  return `<div class="evidence jd-empty">No job description available.</div>`;
}

function formatDate(d) {
  if (!d) return "";
  const t = Date.parse(d);
  if (Number.isNaN(t)) return d;
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function formatDateFull(d) {
  if (!d) return "—";
  const t = Date.parse(d);
  if (Number.isNaN(t)) return escapeHtml(String(d));
  return new Date(t).toLocaleDateString(undefined, {
    month: "short", day: "numeric", year: "numeric",
  });
}

function jobHasDiskResume(job) {
  // Prefer server disk-truth flag; fall back to path when stamp is missing.
  // Never treat an explicit false stamp as "maybe path" — list slim now
  // re-resolves disk so false means verified missing.
  if (!job) return false;
  if (typeof job.resume_on_disk === "boolean") return job.resume_on_disk;
  return !!(job.resume_path);
}

/** Merge resume stamp fields from GET /api/jobs/<id> (repairs stale red Resume). */
async function refreshJobResumeFromServer(jobId) {
  if (!jobId) return;
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
    if (!res.ok) return;
    const data = await res.json();
    if (!data || data.id !== jobId) return;
    const job = jobs.find(j => j.id === jobId);
    if (!job) return;
    for (const [k, v] of Object.entries(data)) {
      if (k === "id") continue;
      job[k] = v;
    }
    if (selectedId === jobId) renderDossier();
  } catch (_) { /* ignore — poll will refresh */ }
}

/** Disk PDF, or Test Mode "treat as on file" (skip tailor UX only). */
function jobHasResumeOnFile(job) {
  if (!job) return false;
  if (jobHasDiskResume(job)) return true;
  return testModeEnabled && treatResumeOnFile.has(job.id);
}

function resumeDisplayName(job) {
  if (!job) return "";
  if (job.resume_display_name && jobHasDiskResume(job)) {
    return String(job.resume_display_name);
  }
  const p = job.resume_by_company_path || "";
  if (p && jobHasDiskResume(job)) {
    const base = p.split(/[/\\]/).pop();
    if (base) return base;
  }
  if (testModeEnabled && treatResumeOnFile.has(job.id)) {
    return "Skip PartyRock (no PDF)";
  }
  return "";
}

function defaultFillMode(job) {
  // Test Mode + PartyRock off → always fill-only (never force tailor).
  if (testModeEnabled && !partyRockEnabled) return "with-resume";
  if (jobHasResumeOnFile(job)) return "with-resume";
  return "tailor";
}

function invalidateFillModeDefaults() {
  selectedFillModeByJob.clear();
}

function getSelectedFillMode(job) {
  if (!job) return "tailor";
  const saved = selectedFillModeByJob.get(job.id);
  if (saved === "with-resume" || saved === "tailor") return saved;
  // Migrate removed "retry" → with-resume (UI-009).
  if (saved === "retry") return "with-resume";
  return defaultFillMode(job);
}

function setSelectedFillMode(jobId, mode) {
  if (mode !== "with-resume" && mode !== "tailor") return;
  selectedFillModeByJob.set(jobId, mode);
}

function fillModeLabel(mode) {
  if (mode === "tailor") return "Tailor + Fill";
  return "Fill";
}

function fillFaceLabel(job) {
  return fillModeLabel(getSelectedFillMode(job));
}

function pathHintHtml(job) {
  if (jobHasDiskResume(job)) {
    const name = resumeDisplayName(job);
    const fileBit = name ? ` (${escapeHtml(name)})` : "";
    if (testModeEnabled) {
      return `<span class="hint-strong">Resume on disk</span>${fileBit} · Fill only (dummy identity; dummy PDF attach)`;
    }
    return `<span class="hint-strong">Resume on file</span>${fileBit} · Fill will use it for apply`;
  }
  if (testModeEnabled && treatResumeOnFile.has(job.id)) {
    return `<span class="hint-strong">Skip PartyRock (no PDF)</span> · Fill only with dummy resume + DUMMY_PROFILE`;
  }
  if (testModeEnabled && !partyRockEnabled) {
    return `<span class="hint-strong">PartyRock off</span> · Fill only (dummy) — no tailor`;
  }
  if (testModeEnabled && partyRockEnabled) {
    return `<span class="hint-strong">No resume on file</span> · Fill will run PartyRock Testing then dummy fill`;
  }
  return `<span class="hint-strong">No resume on file</span> · Fill will run PartyRock then apply`;
}

/** Live LinkedIn resolve session from /api/status (not last job resolve reason). */
let linkedinResolveSession = null;

function linkedinResolveSessionReady() {
  const s = linkedinResolveSession;
  return !!(s && (s.session_ready || s.cdp_li_at || s.cookies_readable));
}

function applyResolveLabel(job) {
  if (!job) return "";
  const status = String(job.apply_resolve_status || "").trim();
  if (!status || status === "ok") return "";
  const reason = String(job.apply_resolve_reason || "").trim();
  // Stale auth failure vs live ChromeLinkedInResolve session.
  if (
    (reason === "not_logged_in" || reason === "authwall")
    && linkedinResolveSessionReady()
  ) {
    return "Resolve: session ready — retry";
  }
  const human = {
    no_external_apply: "no external apply",
    easy_apply: "Easy Apply only",
    not_logged_in: "not logged in",
    authwall: "not logged in",
    blocked_captcha: "CAPTCHA",
    challenge: "bot check",
    site_blocked: "blocked",
    no_ats_host: "no ATS found",
    unfetchable_ats: "Workday/iCIMS",
    browser_error: "browser error",
    http_error: "HTTP error",
    profile_in_use: "profile in use",
    medium_no_overwrite: "medium confidence",
    not_needed: "not needed",
    low_confidence: "low confidence",
  };
  const short = human[reason] || reason.replace(/_/g, " ") || status;
  if (status === "easy_apply") return `Resolve: ${short}`;
  if (status === "no_external") return `Resolve: ${short}`;
  if (status === "skipped") {
    if (reason === "not_needed") return "";
    return `Resolve: ${short}`;
  }
  if (status === "failed") return `Resolve failed: ${short}`;
  return `Resolve: ${short}`;
}

function applyResolveNoteHtml(job) {
  const label = applyResolveLabel(job);
  if (!label) return "";
  const status = String(job.apply_resolve_status || "").trim();
  const reason = String(job.apply_resolve_reason || "").trim();
  let title = String(job.apply_resolve_message || label).trim();
  if (
    (reason === "not_logged_in" || reason === "authwall")
    && linkedinResolveSessionReady()
  ) {
    title = "LinkedIn resolve Chrome is logged in — click Resolve & Fetch to retry";
  }
  const cls = status === "failed" ? "apply-resolve-note failed" : "apply-resolve-note";
  return `<span class="${cls}" title="${escapeHtml(title)}">${escapeHtml(label)}</span>`;
}

function idMetaHtml(job, appHref) {
  const parts = [];
  const push = (html) => { if (html) parts.push(html); };
  const sep = `<span class="sep">·</span>`;

  push(escapeHtml(job.company || "(fetching…)") + companyApplyCountBadgeHtml(job));

  const { mode, approx: modeApprox } = jobWorkModeDisplay(job);
  const modeLabel = (mode && mode !== "unknown") ? formatWorkMode(mode, modeApprox) : "";
  const loc = String(job.location || "").trim();
  const modeWord = modeLabel.replace(/^~/, "").trim().toLowerCase();
  // Location "Remote" and the work-mode tag "Remote" are the same word — show it once.
  const locRepeatsMode = !!(loc && modeWord && loc.toLowerCase() === modeWord);
  if (loc && !locRepeatsMode) push(escapeHtml(loc));
  if (modeLabel) {
    push(`<span class="meta-mode">${escapeHtml(modeLabel)}</span>`);
  }

  const { min, max, approx: salApprox } = jobSalaryDisplay(job);
  const sal = formatSalaryLabel(min, max, { approx: salApprox, compact: true });
  if (sal) push(`<span class="meta-pay">${escapeHtml(sal)}</span>`);

  const { n: ymin, approx: yoeApprox } = jobMinYoeDisplay(job);
  if (ymin != null && !Number.isNaN(Number(ymin))) {
    const yoe = formatYoeLabel(ymin, yoeApprox);
    if (yoe) push(`<span class="meta-yoe">${escapeHtml(yoe)}</span>`);
  }

  const { iso: postedIso, approx: postedApprox } = jobPostedDisplay(job);
  let showedPulled = false;
  const pulledParts = typeof jobPulledDisplayParts === "function"
    ? jobPulledDisplayParts(job)
    : null;
  if (pulledParts && pulledParts.abs) {
    // Compact crumbs only (`2h 14m`) — never English / seconds / "ago".
    const relHtml = pulledParts.rel
      ? ` · <span class="meta-rel">${escapeHtml(pulledParts.rel)}</span>`
      : "";
    push(`<span class="meta-pulled" title="First discovered / pulled into the list">Pulled <span class="meta-abs">${escapeHtml(pulledParts.abs)}</span>${relHtml}</span>`);
    showedPulled = true;
  } else {
    const pulledLine = typeof jobPulledDisplayLine === "function"
      ? jobPulledDisplayLine(job)
      : "";
    if (pulledLine) {
      push(`<span class="meta-pulled" title="First discovered / pulled into the list">${escapeHtml(pulledLine)}</span>`);
      showedPulled = true;
    }
  }

  const postedParts = typeof jobPostedDisplayParts === "function"
    ? jobPostedDisplayParts(job)
    : null;
  if (postedParts && postedParts.abs) {
    const tilde = postedParts.tilde || "";
    const relHtml = postedParts.rel
      ? ` · <span class="meta-rel">${escapeHtml(postedParts.rel)}</span>`
      : "";
    push(`<span class="meta-posted" title="${escapeAttr(
      postedApprox ? "Approximate posted date from source" : "Posted date from source"
    )}">Posted ${escapeHtml(tilde)}<span class="meta-abs">${escapeHtml(postedParts.abs)}</span>${relHtml}</span>`);
  } else {
    const postedLine = typeof jobPostedDisplayLine === "function"
      ? jobPostedDisplayLine(job)
      : "";
    if (postedLine) {
      push(`<span class="meta-posted" title="${escapeAttr(
        postedApprox ? "Approximate posted date from source" : "Posted date from source"
      )}">${escapeHtml(postedLine)}</span>`);
    } else if (postedIso) {
      const posted = formatDate(postedIso);
      if (posted) push(`Posted ${postedApprox ? "~" : ""}${escapeHtml(posted)}`);
    } else if (!showedPulled) {
      const updated = formatDate(job.updated_at);
      if (updated) push(`Updated ${escapeHtml(updated)}`);
    }
  }

  let hostHtml = "";
  if (editingApplyUrlId === job.id) {
    const current = job.apply_url || job.job_url || "";
    hostHtml = `<span class="apply-url-editor">
      <input type="url" id="apply-url-input" class="apply-url-input" value="${escapeHtml(current)}"
        placeholder="https://…" autocomplete="off"
        onkeydown="${escapeAttr(`if (event.key === 'Enter') { event.preventDefault(); saveApplyUrl('${jsStringEscape(job.id)}'); } if (event.key === 'Escape') { event.preventDefault(); cancelApplyUrlEditor(); }`)}">
      <button type="button" class="linkish" onclick="${escapeAttr(`event.stopPropagation(); saveApplyUrl('${jsStringEscape(job.id)}')`)}">Save</button>
      <button type="button" class="linkish muted" onclick="${escapeAttr(`event.stopPropagation(); cancelApplyUrlEditor()`)}">Cancel</button>
    </span>`;
  } else if (appHref) {
    let host = appHref;
    try { host = new URL(appHref).hostname.replace(/^www\./, ""); } catch (_) { /* keep */ }
    const unresolved = applyUrlNeedsResolution(job);
    const hostTitle = unresolved
      ? `${appHref} — company ATS apply link not resolved yet (LinkedIn/aggregator)`
      : appHref;
    const hostCls = unresolved ? "meta-host unresolved" : "meta-host";
    hostHtml = `<span class="apply-url-host">${safeExternalAnchor(appHref, `${escapeHtml(host)}`, `class="${hostCls}" title="${escapeHtml(hostTitle)}"`)}${applyUrlEditBtnHtml(job.id, "Edit apply link")}</span>`;
  } else if (job.id) {
    hostHtml = `<span class="apply-url-host"><span class="apply-url-placeholder">set apply link</span>${applyUrlEditBtnHtml(job.id, "Set apply link")}</span>`;
  }
  if (hostHtml) push(hostHtml);
  const resolveNote = applyResolveNoteHtml(job);
  if (resolveNote) push(resolveNote);

  return parts.join(sep);
}

function applyUrlEditBtnHtml(jobId, label) {
  if (isGuestRole()) return "";
  const title = label || "Edit apply link";
  return `<button type="button" class="apply-url-edit-btn" title="${escapeAttr(title)}" aria-label="${escapeAttr(title)}"
    onclick="${escapeAttr(`event.stopPropagation(); openApplyUrlEditor('${jsStringEscape(jobId)}')`)}">${APPLY_URL_EDIT_ICON_SVG}</button>`;
}

function dossierSourceChipsHtml(job) {
  const chips = [];
  const seen = new Set();
  const add = (label, url) => {
    const s = String(label || "").trim();
    if (!s) return;
    const key = s.toLowerCase();
    if (seen.has(key)) {
      if (url) {
        const existing = chips.find(c => String(c.label || "").toLowerCase() === key);
        if (existing && !existing.url) existing.url = url;
      }
      return;
    }
    seen.add(key);
    chips.push({ label: s, url: url || "" });
  };

  if (Array.isArray(job.sources)) {
    for (const s of job.sources) {
      if (!s) continue;
      add(s.name || s.id, s.apply_url || s.job_url || "");
    }
  }
  for (const l of secondaryApplyLinks(job)) add(l.label, l.url);
  for (const n of jobSourceNames(job)) {
    add(n, typeof sourceUrlForName === "function" ? sourceUrlForName(job, n) : "");
  }

  if (!chips.length) return "";
  return `<div class="source-chips">
    <span class="chip-label">Sources</span>
    ${chips.map(c => (
      typeof renderSourceChip === "function"
        ? renderSourceChip(c.label, c.url, "source-chip", escapeHtml(c.label))
        : `<span class="source-chip dead" title="${escapeHtml("No listing URL for " + c.label)}">${escapeHtml(c.label)}</span>`
    )).join("")}
  </div>`;
}

function renderFillPopover(job) {
  const mode = getSelectedFillMode(job);
  const hasDisk = jobHasDiskResume(job);
  // UI-006: Real Mode without PDF cannot honestly "Fill" (with-resume).
  const withResumeDisabled = !hasDisk && !testModeEnabled;
  const withResumeTitle = withResumeDisabled
    ? "Needs a resume on disk — upload first, or use Tailor + Fill"
    : testModeEnabled
      ? "Skip PartyRock — dummy fill only (never attaches tailored PDF in Test Mode)"
      : "Use on-disk resume; skip PartyRock";
  const tailorTitle = testModeEnabled
    ? (partyRockEnabled
      ? "Force PartyRock Testing, then dummy fill (overrides PartyRock off only for this run)"
      : "Forces PartyRock for this run even though header toggle is off")
    : "Regenerate tailored resume, then fill";
  const fillBlocked = ACTIVE_PROGRESS_STATUSES.has(job.status)
    || HOLD_BUSY_STATUSES.has(job.status)
    || queueBucket(job.status) === "applied"
    || queueBucket(job.status) === "deleted";
  const resumeOnlyBlocked = fillBlocked;
  const jid = jsStringEscape(job.id);
  // Exactly three menu actions — no pin title, radios, or long desc clutter.
  return `<div class="dossier-popover fill-pop-actions" id="fill-pop" role="menu">
    <button type="button" class="pop-btn beta-autofill-menu${mode === "tailor" ? " selected" : ""}" role="menuitem"
      ${fillBlocked ? "disabled" : ""}
      title="${escapeAttr(tailorTitle)}"
      onclick="${escapeAttr(`event.stopPropagation(); executeFillMenuOption('${jid}', 'tailor')`)}">Tailor + Fill</button>
    <button type="button" class="pop-btn beta-autofill-menu${mode === "with-resume" && !withResumeDisabled ? " selected" : ""}" role="menuitem"
      ${fillBlocked || withResumeDisabled ? "disabled" : ""}
      title="${escapeAttr(withResumeTitle)}"
      onclick="${escapeAttr(`event.stopPropagation(); executeFillMenuOption('${jid}', 'with-resume')`)}">Fill</button>
    <button type="button" class="pop-btn" role="menuitem"
      ${resumeOnlyBlocked ? "disabled" : ""}
      title="${jobHasDiskResume(job)
        ? "Resume already on file — confirms before opening PartyRock to regenerate"
        : "PartyRock + compile PDF, then stop — no form fill"}"
      onclick="${escapeAttr(`event.stopPropagation(); executeFillMenuOption('${jid}', 'resume-only')`)}">Generate resume only</button>
  </div>`;
}

function renderResumePopover(job) {
  const onDisk = jobHasDiskResume(job);
  const treatOnly = testModeEnabled && treatResumeOnFile.has(job.id) && !onDisk;
  const onFile = jobHasResumeOnFile(job);
  const name = resumeDisplayName(job);
  const statusCls = onFile ? "on-file" : "missing";
  const statusText = onDisk
    ? (name || "Resume on file")
    : treatOnly
      ? "Skip PartyRock (no PDF)"
      : "No resume on file";
  const jid = jsStringEscape(job.id);
  const midFill = ACTIVE_PROGRESS_STATUSES.has(job.status);
  // UI-011: hide Skip-no-PDF when PartyRock header is already OFF (same outcome).
  const showTreatToggle = testModeEnabled && partyRockEnabled;
  return `<div class="dossier-popover" id="resume-pop" role="menu">
    <div class="pop-title" data-pin-toggle title="Click to pin/unpin this menu">Resume · pin</div>
    <div class="resume-status ${statusCls}" id="resume-status"${onDisk
      ? ` role="button" tabindex="0" title="${escapeAttr(`Preview ${name || "resume"}`)}" onclick="${escapeAttr(`event.stopPropagation(); previewJobResume('${jid}')`)}"`
      : ""}>${escapeHtml(statusText)}</div>
    <div class="pop-actions">
      <label class="pop-btn" style="cursor:pointer${midFill ? ";opacity:.5" : ""}" title="${midFill ? "Blocked while fill/tailor is running" : ""}">
        Upload
        <input type="file" accept=".pdf,.doc,.docx,application/pdf" hidden
          id="resume-upload-input"
          ${midFill ? "disabled" : ""}
          onchange="uploadJobResume('${jid}', this)" />
      </label>
      ${onDisk
        ? `<a class="pop-btn" href="${escapeHtml(resumeDownloadUrl(job.id))}" download title="Download generated PDF">Download</a>`
        : `<button type="button" class="pop-btn" disabled title="No resume on disk">Download</button>`}
      <button type="button" class="pop-btn" ${midFill ? "disabled" : ""}
        onclick="${escapeAttr(`openResumeLatexEditor('${jid}')`)}">Edit LaTeX</button>
      <button type="button" class="pop-btn danger" id="resume-clear-btn"
        ${onDisk && !midFill ? "" : "disabled"}
        onclick="${escapeAttr(`clearJobResume('${jid}')`)}">Clear</button>
    </div>
    ${showTreatToggle ? `<div class="divider"></div>
    <label class="opt" title="Skip PartyRock without a PDF on disk (persists in this browser)">
      <input type="checkbox" id="resume-on-file-toggle"
        ${treatResumeOnFile.has(job.id) ? "checked" : ""}
        onchange="toggleTreatResumeOnFile('${jid}', this.checked)">
      <span>Skip PartyRock (no PDF)<span class="opt-desc">Persisted · Fill defaults to fill-only (dummy)</span></span>
    </label>` : (testModeEnabled && !partyRockEnabled
      ? `<div class="divider"></div><div class="opt-desc" style="padding:6px 2px;color:var(--text-mute)">PartyRock is off — Fill already skips tailor.</div>`
      : "")}
  </div>`;
}

function dossierOpenTagsHtml(job) {
  const tags = [];
  const seen = new Set();
  const regionSlug = typeof catalogRegionForJob === "function" ? catalogRegionForJob(job) : "";
  const regionLabel = regionSlug && typeof catalogRegionLabel === "function"
    ? catalogRegionLabel(regionSlug)
    : "";
  if (regionLabel) {
    pushUniqueListTag(tags, seen, "region:" + regionLabel, `<span class="tag region">${escapeHtml(regionLabel)}</span>`);
  } else {
    const region = String(job.region || "").trim().toLowerCase();
    if (region && region !== "unknown") {
      const label = region === "us" || region === "usa" ? "US" : region === "india" ? "India" : region.toUpperCase();
      pushUniqueListTag(tags, seen, "region:" + label, `<span class="tag region">${escapeHtml(label)}</span>`);
    }
  }
  if (typeof jobWorkModeDisplay === "function") {
    const { mode, approx: modeApprox } = jobWorkModeDisplay(job);
    if (mode && mode !== "unknown") {
      const modeLabel = formatWorkMode(mode, modeApprox);
      pushUniqueListTag(
        tags,
        seen,
        modeLabel,
        `<span class="tag work-mode mode-tag ${escapeHtml(mode)}">${escapeHtml(modeLabel)}</span>`
      );
    }
  }
  if (typeof jobMinYoeDisplay === "function") {
    const { n: yminTag, approx: yoeApprox } = jobMinYoeDisplay(job);
    if (yminTag != null && !Number.isNaN(Number(yminTag))) {
      const label = formatYoeLabel(yminTag, yoeApprox, true);
      if (label) pushUniqueListTag(tags, seen, label, `<span class="tag yoe">${escapeHtml(label)}</span>`);
    }
  }
  if (typeof jobSalaryDisplay === "function") {
    const { min: salMin, max: salMax, approx: salApprox } = jobSalaryDisplay(job);
    if (salMin != null || salMax != null) {
      const salLabel = formatSalaryLabel(salMin, salMax, { approx: salApprox, compact: true });
      if (salLabel) pushUniqueListTag(tags, seen, salLabel, `<span class="tag salary">${escapeHtml(salLabel)}</span>`);
    }
  }
  if (job.clearance) pushUniqueListTag(tags, seen, "Clearance", `<span class="tag clearance">Clearance</span>`);
  if (job.us_person) pushUniqueListTag(tags, seen, "US Person", `<span class="tag us-person">US Person</span>`);
  const detailSources = typeof sourceChipModels === "function"
    ? sourceChipModels(job)
    : jobSourceNames(job).map(n => ({ label: n, url: "" }));
  for (const chipModel of detailSources) {
    const chip = typeof renderSourceChip === "function"
      ? renderSourceChip(chipModel.label, chipModel.url, "tag source", escapeHtml(chipModel.label))
      : `<span class="tag source dead" title="${escapeHtml("No listing URL for " + chipModel.label)}">${escapeHtml(chipModel.label)}</span>`;
    pushUniqueListTag(tags, seen, "src:" + chipModel.label, chip);
  }
  if (!tags.length) return "";
  return `<div class="meta-line detail-tags">${tags.join("")}</div>`;
}

function dossierSkillsHtml(job) {
  if (typeof renderSkillSectionsHtml !== "function" || typeof extractSkillGroups !== "function") return "";
  return renderSkillSectionsHtml(extractSkillGroups({
    title: job.title,
    description: job.job_description || "",
    skill_tags: job.skill_tags,
    skills: job.skills,
    tags: job.tags,
    technologies: job.technologies,
    languages: job.languages,
    tools: job.tools,
  }));
}

function renderDossier() {
  snapshotResumeLatexDraft();
  snapshotJdEditDraft();
  const root = document.getElementById("dossier");
  if (!root) return;

  const showAppliedTable = queue === "applied";
  const job = jobs.find(j => j.id === selectedId);
  const showJobDetail = !!(job && (!showAppliedTable || job.status === "applied"));

  if (!showJobDetail) {
    root.innerHTML = showAppliedTable
      ? renderAppliedTableHtml()
      : `<div class="dossier-empty">SELECT A CASE</div>`;
    return;
  }

  const bucket = queueBucket(job.status);
  const otherN = companySiblings(job).length;
  const siblingsOpen = siblingsPanelCompany === companyKey(job);
  if (resumePanelJobId && (!jobHasDiskResume(job) || resumePanelJobId !== job.id)) {
    resumePanelJobId = null;
  }
  if (resumeLatexPanelJobId && resumeLatexPanelJobId !== job.id) {
    resumeLatexPanelJobId = null;
  }
  if (copyKitPanelJobId && copyKitPanelJobId !== job.id) {
    copyKitPanelJobId = null;
  }
  if (jdEditJobId && jdEditJobId !== job.id) {
    jdEditJobId = null;
    jdEditDraft = "";
    jdEditSaving = false;
  }
  const resumeOpen = !!(jobHasDiskResume(job) && resumePanelJobId === job.id);
  const appliedInfo = companyAppliedInfo(job.company);
  const outcome = fillOutcome(job, { full: true });
  const appHref = applicationHref(job);
  const runInProgress = ACTIVE_PROGRESS_STATUSES.has(job.status);
  const canCancel = bucket === "progress" || bucket === "stuck" || bucket === "ready";
  const holdBusySame = HOLD_BUSY_STATUSES.has(job.status);
  const jid = jsStringEscape(job.id);
  // UI-002: never Fill while Ready/CAPTCHA (hold or not — use Mark applied).
  const canFill = !runInProgress && !holdBusySame
    && bucket !== "applied" && bucket !== "deleted";
  const needsRestore = bucket === "deleted";
  const canMarkApplied = bucket !== "applied" && bucket !== "deleted";
  const canCartToProgress = bucket === "open" && !runInProgress && !holdBusySame;
  const markAppliedTitle = bucket === "ready"
    ? "Finish — mark as applied after you submit on the employer site"
    : runInProgress || STUCK_STATUSES.has(job.status)
      ? "Mark applied — cancels any running fill/tailor for this job"
      : "Shortcut: mark applied even before Ready — confirms first";
  const fillBlockedTitle = holdBusySame
    ? "Ready/CAPTCHA hold — Mark as applied or close the fill browser first"
    : runInProgress
      ? "This job is already running"
      : "Run selected fill option · hover for alternatives · click menu title to pin";

  const appliedAnchorOpen = showAppliedTable && !appliedTableHidden;
  let html = "";
  if (showAppliedTable && !appliedTableHidden) html += renderAppliedTableHtml();
  if (showAppliedTable && appliedTableHidden) {
    html += `<div class="applied-focus-bar">
      <button type="button" class="applied-table-back icon-btn"
        onclick="setAppliedTableHidden(false)"
        title="Show applied tracking table"
        aria-expanded="false">▶ Show applied table</button>
    </div>`;
  }

  const delReasonsLong = bucket === "deleted" ? formatDeletedReasons(job, { short: false }) : null;
  const delReasonsShort = bucket === "deleted" ? formatDeletedReasons(job, { short: true }) : null;
  const statusPillText = bucket === "deleted"
    ? (delReasonsShort ? `Deleted · ${delReasonsShort}` : "Deleted")
    : statusLabel(job.status);

  html += `<header class="id-band"${appliedAnchorOpen ? ' id="job-detail-anchor"' : ""}>
    <div class="id-title-row">
      <h2>${escapeHtml(job.title) || ""}</h2>
      <span class="status-pill ${bucket}">${escapeHtml(statusPillText)}</span>
      ${job.multi_opening ? `<span class="tag multi" title="JD advertises multiple openings — informational tag only; fill/apply path is unchanged">Multi-opening</span>` : ""}
      ${(typeof jobIsIncompleteOrMissingJd === "function" ? jobIsIncompleteOrMissingJd(job) : job.jd_incomplete) ? `<span class="tag incomplete-jd" title="Empty or truncated job description">Incomplete JD</span>` : ""}
      ${jobShowsUnresolvedUrlBadge(job) ? `<span class="tag unresolved-url" title="Apply URL still LinkedIn / aggregator after resolve">Unresolved URL</span>` : ""}
      ${job.staffing_agency ? `<span class="tag staffing-agency" title="Staffing / recruiting agency">Staffing agency</span>` : ""}
      ${job.visa_sponsorship === "no" ? `<span class="tag visa-sponsorship visa-no" title="No visa sponsorship">no visa</span>` : ""}
      ${job.visa_sponsorship === "yes" ? `<span class="tag visa-sponsorship visa-yes" title="Visa sponsorship available">yes visa</span>` : ""}
      ${job.c2c ? `<span class="tag c2c" title="Contract / C2C employment">C2C</span>` : ""}
      ${job.closed_posting || (bucket === "deleted" && /^(dead|closed)\//i.test(String(job.deleted_reason || "")))
        ? `<span class="tag closed-posting" title="Apply/listing URL dead or closed posting">${escapeHtml(String(job.closed_posting_label || job.deleted_reason || "dead/404"))}</span>`
        : ""}
    </div>
    <div class="id-meta">
      ${idMetaHtml(job, appHref)}
      ${appliedInfo ? `<span class="applied-badge">Already applied · ${appliedInfo.count}×${appliedInfo.lastDays != null ? ` · last ${appliedInfo.lastDays}d` : ""}</span>` : ""}
    </div>
    ${dossierOpenTagsHtml(job)}
    ${dossierSourceChipsHtml(job)}
    ${outcome && (bucket === "stuck" || bucket === "ready")
      ? `<div class="fill-outcome${bucket === "ready" ? " ok" : ""}">${escapeHtml(outcome)}</div>` : ""}
    ${ashbySpamHintHtml(job)}
    ${bucket === "ready"
      ? `<div class="ready-exit-hint">Exit Ready: Mark as applied after you submit on the employer site, or close the fill browser when done reviewing (we never auto-submit). Cancel stops the run and keeps this job in Ready.</div>`
      : ""}
    ${bucket === "deleted" && delReasonsLong
      ? `<div class="id-meta" style="margin-top:6px;margin-bottom:0">Deleted reason · ${escapeHtml(delReasonsLong)}${job.deleted_at ? ` · ${escapeHtml(formatDate(job.deleted_at))}` : ""}</div>`
      : ""}
  </header>`;

  if (job.pending_command) {
    html += `<div class="section command-box">
      <div class="sec-head"><span class="micro">Command approval</span></div>
      <pre class="command">${escapeHtml(job.pending_command)}</pre>
      <div class="btn-row">
        <button class="act primary" type="button" onclick="${escapeAttr(`decideCommand('${jid}', true)`)}">Approve &amp; remember</button>
        <button class="act danger" type="button" onclick="${escapeAttr(`decideCommand('${jid}', false)`)}">Deny</button>
      </div>
    </div>`;
  } else if (STUCK_STATUSES.has(job.status) && job.question) {
    const orphanStuck = isOrphanStuckJob(job);
    html += `<div class="section command-box">
      <div class="sec-head"><span class="micro">${orphanStuck ? "Pipeline stalled" : "Agent needs help"}</span></div>
      <div style="margin-bottom:8px">${escapeHtml(job.question)}</div>`;
    if (orphanStuck) {
      html += `<div class="btn-row" style="margin-bottom:8px">
        <button class="act primary" type="button" onclick="${escapeAttr(`submitOrphanAnswer('${jid}', 'retry')`)}">Retry pipeline</button>
        <button class="act" type="button" onclick="${escapeAttr(`submitOrphanAnswer('${jid}', 'skip')`)}">Skip to Open</button>
      </div>
      <div class="micro muted" style="margin-bottom:6px">Or type a custom reply below (agent turn).</div>`;
    }
    html += `<textarea id="answer" rows="3" placeholder="${orphanStuck ? "Optional — e.g. guidance for the agent…" : "Type your answer..."}"></textarea>
      <div class="btn-row"><button class="act primary" type="button" onclick="${escapeAttr(`submitAnswer('${jid}')`)}">Send answer</button></div>
    </div>`;
  }

  const fillLabel = fillFaceLabel(job);
  const resumeOn = jobHasResumeOnFile(job);
  const resumeColorCls = resumeOn ? "resume-on" : "resume-off";
  if (isGuestRole()) {
    // View-only: apply links + JD evidence; no fill/resume/delete/mutate.
    html += `<section class="path-band">
      <div class="path-mode-tag">guest · view only</div>
      <div class="path-hint" id="path-hint">Browse Open jobs — use apply links to open listings.</div>
    </section>`;
  } else {
  html += `<section class="path-band">
    <div class="path-mode-tag">${testModeEnabled ? "test · dummy" : "real profile"}</div>
    <div class="path-hint" id="path-hint">${pathHintHtml(job)}</div>
    <div class="actions-row">
      ${needsRestore
        ? `<button class="act primary" type="button" onclick="${escapeAttr(`restoreJob('${jid}')`)}">Restore</button>`
        : `<div class="hover-pop" id="fill-wrap">
            <button type="button" class="act primary" id="fill-btn"
              ${canFill ? "" : "disabled"}
              title="${escapeAttr(fillBlockedTitle)}"
              onclick="${escapeAttr(`event.stopPropagation(); executeFillFace('${jid}')`)}">
              <span id="fill-label">${escapeHtml(fillLabel)}</span>
            </button>
            <button type="button" class="act fill-menu-btn" id="fill-menu-btn"
              ${canFill ? "" : "disabled"}
              aria-label="Fill options" aria-haspopup="menu"
              title="Fill options — Tailor + Fill, Fill, or generate resume only"
              onclick="toggleFillMenu(event)"><span aria-hidden="true">▾</span></button>
            ${renderFillPopover(job)}
          </div>`}
      <div class="hover-pop" id="resume-wrap">
        <button type="button" class="act ${resumeColorCls}" id="resume-btn"
          title="${resumeOn ? (jobHasDiskResume(job) ? `Preview ${escapeAttr(resumeDisplayName(job) || "resume")}` : "Skip PartyRock (no PDF)") : "No resume · click to upload"}"
          onclick="${escapeAttr(`event.stopPropagation(); executeResumeFace('${jid}')`)}">Resume</button>
        <button type="button" class="act resume-menu-btn" id="resume-menu-btn"
          aria-label="Resume options" aria-haspopup="menu"
          title="Upload, edit LaTeX, or clear resume"
          onclick="toggleResumeMenu(event)"><span aria-hidden="true">▾</span></button>
        ${renderResumePopover(job)}
      </div>
      ${dossierIconBtnHtml({
        id: "copy-kit-btn",
        theme: "fastcopy",
        open: copyKitPanelJobId === job.id,
        title: "Fast copy",
        ariaLabel: "Fast copy",
        onclick: `event.stopPropagation(); toggleCopyKitPanel('${jid}')`,
        icon: JD_COPY_ICON_SVG,
      })}
      ${dossierIconBtnHtml({
        id: "keyword-gap-btn",
        theme: "keyword",
        open: keywordGapPanelJobId === job.id,
        title: "Keyword gap (dummy fixture)",
        ariaLabel: "Keyword gap",
        onclick: `event.stopPropagation(); toggleKeywordGapPanel('${jid}')`,
        icon: KEYWORD_GAP_ICON_SVG,
      })}
      ${canCartToProgress
        ? dossierIconBtnHtml({
          theme: "cart",
          title: "Move to In Progress — work on it later (no fill started)",
          ariaLabel: "Move to In Progress",
          onclick: `cartJobToProgress('${jid}')`,
          icon: IN_PROGRESS_CART_ICON_SVG,
        })
        : ""}
      ${canMarkApplied
        ? dossierIconBtnHtml({
          theme: "applied",
          title: markAppliedTitle,
          ariaLabel: bucket === "ready" ? "Finish — mark as applied" : "Mark as applied",
          onclick: `markSubmitted('${jid}')`,
          icon: MARK_APPLIED_ICON_SVG,
        })
        : ""}
      ${canCancel
        ? dossierIconBtnHtml({
          theme: "danger",
          title: "Cancel",
          ariaLabel: "Cancel",
          onclick: `cancelJob('${jid}')`,
          icon: CANCEL_ICON_SVG,
        })
        : ""}
      ${dossierIconBtnHtml({
        theme: "danger",
        title: bucket === "applied"
          ? "Soft-delete an applied record (asks for confirmation)"
          : "Move to Deleted",
        ariaLabel: "Delete",
        onclick: `deleteJob('${jid}')`,
        icon: DELETE_ICON_SVG,
      })}
      ${jdFetchButtonHtml(job, { placement: "action" })}
    </div>
    ${renderCopyKitPanel(job)}
    ${renderKeywordGapPanel(job)}
    ${renderResumeLatexPanel(job)}
    ${otherN > 0
      ? `<div class="same-co-link">
          <button type="button" class="linkish"
            onclick="${escapeAttr(`toggleCompanySiblings('${jsStringEscape(job.company || "")}')`)}"
            aria-expanded="${siblingsOpen ? "true" : "false"}">
            ${otherN} other role${otherN === 1 ? "" : "s"} at ${escapeHtml(job.company || "company")} →
          </button>
        </div>`
      : `<div class="same-co-link muted">No other roles at ${escapeHtml(job.company || "this company")}.</div>`}
    ${renderSiblingPanel(job)}
  </section>`;
  }

  let afterHtml = `${dossierSkillsHtml(job)}<div class="section" style="border-bottom:0">
    <div class="sec-head">
      <span class="micro">Evidence · JD</span>
      <div class="sec-head-right">
        ${jdToolbarHtml(job)}
      </div>
    </div>
    ${jdEvidenceHtml(job)}
  </div>`;

  if (job.qa_log && job.qa_log.length) {
    afterHtml += `<div class="section"><div class="sec-head"><span class="micro">Q&amp;A history</span></div><div class="qa-log">`;
    for (const qa of job.qa_log) {
      afterHtml += `<div class="item"><div class="q">${escapeHtml(qa.question || "")}</div><div class="a">→ ${escapeHtml(qa.answer)}</div></div>`;
    }
    afterHtml += `</div></div>`;
  }

  const { main, tail } = ensureDossierPreviewShell(root);
  main.innerHTML = html;
  tail.innerHTML = afterHtml;
  if (!isGuestRole()) {
    paintResumePreview(job, renderResumePanel(job), resumeOpen);
  } else {
    paintResumePreview(job, "", false);
  }

  const latexEditor = document.getElementById("resume-latex-editor");
  if (latexEditor) {
    latexEditor.addEventListener("input", () => {
      const draft = resumeLatexDrafts.get(job.id);
      if (!draft) return;
      draft.source = latexEditor.value;
      draft.dirty = true;
      draft.error = "";
    });
  }

  const latexDraft = resumeLatexDrafts.get(job.id);
  const resumeIdent = resumePreviewIdentity(job);
  if (
    resumeLatexPanelJobId === job.id
    && !ACTIVE_PROGRESS_STATUSES.has(job.status)
    && latexDraft
    && !latexDraft.loading
    && !latexDraft.saving
    && !latexDraft.dirty
    && latexDraft.loadedFor
    && latexDraft.loadedFor !== resumeIdent
  ) {
    queueMicrotask(() => {
      if (resumeLatexPanelJobId === job.id) openResumeLatexEditor(job.id);
    });
  }

  bindDossierPopoverHandlers(job);

  if (scrollToAppliedDetail) {
    scrollToAppliedDetail = false;
    requestAnimationFrame(() => {
      const el = document.getElementById("job-detail-anchor")
        || document.querySelector(".path-band")
        || document.getElementById("dossier");
      el?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
}

function bindDossierPopoverHandlers(job) {
  // UI-032: click-pin Fill/Resume menus (like Filters .open).
  // Fill pop is action-only (no pin title); Resume still pins via pop-title.
  for (const wrapId of DOSSIER_ACTION_POPOVER_IDS) {
    const wrap = document.getElementById(wrapId);
    if (!wrap) continue;
    wrap.querySelector("[data-pin-toggle]")?.addEventListener("click", e => {
      e.preventDefault();
      e.stopPropagation();
      setDossierActionPopoverOpen(wrapId, !wrap.classList.contains("open"));
    });
    wrap.querySelector(".dossier-popover")?.addEventListener("mousedown", e => {
      e.stopPropagation();
    });
    wrap.addEventListener("mouseleave", () => {
      // Click-pinned (.open): dismiss via outside mousedown / Escape / menu action only.
      if (wrap.classList.contains("open")) return;
      const ae = document.activeElement;
      if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
    });
    wrap.addEventListener("focusout", (e) => {
      if (!wrap.classList.contains("open")) return;
      // Focus moves between menu btn and popover items — not an outside dismiss.
      if (e.relatedTarget && wrap.contains(e.relatedTarget)) return;
      // Defer so mousedown/click on menu items registers before we hide the popover.
      requestAnimationFrame(() => {
        if (!wrap.classList.contains("open")) return;
        if (wrap.contains(document.activeElement)) return;
        setDossierActionPopoverOpen(wrapId, false);
      });
    });
  }
}

const _fillFaceBusyJobs = new Set();

function executeFillFace(jobId) {
  if (_fillFaceBusyJobs.has(jobId)) return;
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  if (ACTIVE_PROGRESS_STATUSES.has(job.status) || HOLD_BUSY_STATUSES.has(job.status)) {
    alert("Fill blocked — this job is already running or held Ready/CAPTCHA.");
    return;
  }
  const mode = getSelectedFillMode(job);
  _fillFaceBusyJobs.add(jobId);
  Promise.resolve(startJobFillMode(jobId, mode)).finally(() => {
    _fillFaceBusyJobs.delete(jobId);
  });
}

function executeResumeFace(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  // Preview is read-only — never block while fill/tailor is running.
  if (jobHasDiskResume(job)) {
    previewJobResume(jobId);
    return;
  }
  if (ACTIVE_PROGRESS_STATUSES.has(job.status)) {
    alert("Resume upload/clear blocked while fill/tailor is running. Cancel first.");
    return;
  }
  // No PDF — open file picker (hover menu also offers upload / treat-as-on-file).
  document.getElementById("resume-upload-input")?.click();
}

function toggleFillMenu(event) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  const wrap = document.getElementById("fill-wrap");
  if (!wrap) return;
  const open = !wrap.classList.contains("open");
  if (open) setDossierActionPopoverOpen("resume-wrap", false);
  setDossierActionPopoverOpen("fill-wrap", open);
}

function toggleResumeMenu(event) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  const wrap = document.getElementById("resume-wrap");
  if (!wrap) return;
  const open = !wrap.classList.contains("open");
  if (open) setDossierActionPopoverOpen("fill-wrap", false);
  setDossierActionPopoverOpen("resume-wrap", open);
}

/** Menu actions: Tailor + Fill | Fill | Generate resume only. */
function executeFillMenuOption(jobId, mode) {
  setDossierActionPopoverOpen("fill-wrap", false);
  if (mode === "resume-only") {
    executeResumeOnly(jobId);
    return;
  }
  if (mode !== "tailor" && mode !== "with-resume") return;
  setSelectedFillMode(jobId, mode);
  const face = document.getElementById("fill-label");
  if (face) face.textContent = fillModeLabel(mode);
  executeFillFace(jobId);
}

function executeResumeOnly(jobId) {
  if (_fillFaceBusyJobs.has(jobId)) {
    showToast("Generate resume already starting for this job.", { kind: "ok", ms: 3200 });
    return;
  }
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  if (HOLD_BUSY_STATUSES.has(job.status)) {
    alert("Generate resume blocked — this job is already running or held Ready/CAPTCHA.");
    return;
  }
  // filling/resuming is a live apply — do not overlap. leftover
  // tailoring/navigating (web restart / failed Play) is reclaimable;
  // the server 409s if a live pipeline still holds the job.
  if (job.status === "filling" || job.status === "resuming") {
    alert("Generate resume blocked — this job is already running or held Ready/CAPTCHA.");
    return;
  }
  // PDF already on disk — do not open PartyRock unless the user confirms regenerate.
  let forceRegenerate = false;
  if (jobHasDiskResume(job)) {
    if (!confirm("Resume already on file. Regenerate with PartyRock anyway?")) {
      closeDossierActionPopovers();
      previewJobResume(jobId);
      showToast("Using existing resume on file.", { kind: "ok", ms: 3200 });
      return;
    }
    forceRegenerate = true;
  }
  closeDossierActionPopovers();
  _fillFaceBusyJobs.add(jobId);
  Promise.resolve(startJobFillMode(jobId, "resume-only", { forceRegenerate })).finally(() => {
    _fillFaceBusyJobs.delete(jobId);
  });
}

function toggleTreatResumeOnFile(jobId, on) {
  if (!testModeEnabled) {
    treatResumeOnFile.delete(jobId);
    saveTreatResumeOnFile();
    renderDossier();
    return;
  }
  if (on) {
    treatResumeOnFile.add(jobId);
    setSelectedFillMode(jobId, "with-resume");
  } else {
    treatResumeOnFile.delete(jobId);
    const job = jobs.find(j => j.id === jobId);
    if (!jobHasDiskResume(job) && selectedFillModeByJob.get(jobId) === "with-resume") {
      selectedFillModeByJob.delete(jobId);
    }
  }
  saveTreatResumeOnFile();
  renderDossier();
}

function previewJobResume(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!jobHasDiskResume(job)) return;
  resumeLatexPanelJobId = null;
  copyKitPanelJobId = null;
  resumePanelJobId = jobId;
  renderDossier();
}

async function clearJobResume(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (job && ACTIVE_PROGRESS_STATUSES.has(job.status)) {
    alert("Clear resume blocked while fill/tailor is running. Cancel first.");
    return;
  }
  if (!confirm("Clear resume on file for this job?")) return;
  treatResumeOnFile.delete(jobId);
  saveTreatResumeOnFile();
  await apiPost(`/api/jobs/${encodeURIComponent(jobId)}/resume`, undefined, { method: "DELETE", failLabel: "Clear resume" });
  resumePanelJobId = null;
  await poll();
}

async function startJobFillMode(jobId, mode, opts = {}) {
  // with-resume → skip PartyRock only when resume is usable (on disk) or
  // Test Mode can bypass (dummy fill). Real mode without PDF must not claim
  // skip — use Tailor instead (UI-006).
  // tailor → force PartyRock even if a resume is already on disk
  // resume-only → PartyRock + compile/publish, then stop (no form fill)
  //   unless a PDF is already on disk and the user did not confirm regenerate
  let normalized = mode === "tailor" || mode === "with-resume" || mode === "resume-only"
    ? mode
    : "tailor";
  if (normalized === "retry") normalized = "with-resume";
  const job = jobs.find(j => j.id === jobId);
  if (normalized === "resume-only") {
    const hasDisk = jobHasDiskResume(job);
    const forceRegenerate = !!(opts && opts.forceRegenerate);
    await startJob(jobId, {
      skipPartyrock: hasDisk && !forceRegenerate,
      forcePartyrock: !hasDisk || forceRegenerate,
      resumeOnly: true,
    });
    return;
  }
  if (normalized === "with-resume" && !jobHasDiskResume(job) && !testModeEnabled) {
    alert("No resume on disk — upload a PDF or choose Tailor + Fill.");
    return;
  }
  setSelectedFillMode(jobId, normalized);
  const forcePartyrock = normalized === "tailor";
  let skipPartyrock = false;
  if (!forcePartyrock && normalized === "with-resume") {
    skipPartyrock = !!(jobHasDiskResume(job) || testModeEnabled);
  }
  await startJob(jobId, { skipPartyrock, forcePartyrock });
}

function timelineKind(ev) {
  const e = ((ev.event || "") + " " + (ev.detail || "")).toLowerCase();
  if (/error|fail|captcha|abort|denied|blocked/.test(e)) return "err";
  if (/warn|stuck|retry|waiting|reconstructed/.test(e)) return "warn";
  if (/complete|ready|ok|success|uploaded|submitted|approved|applied|discovered|added/.test(e)) return "ok";
  return "";
}

/** Instant lifecycle sketch from job fields while /activity loads (mirrors server synth). */
function synthesizeTimelineFromJob(job) {
  if (!job) return [];
  const events = [];
  const created = job.created_at || "";
  const updated = job.updated_at || "";
  const status = (job.status || "").trim();
  const detail = (job.status_detail || "").trim();
  const source = (job.source || "").trim();
  const clockFromIso = (iso) => {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return "—";
      return d.toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
    } catch (_) {
      return "—";
    }
  };
  if (created) {
    events.push({
      time: clockFromIso(created),
      event: source === "manual" ? "added" : "discovered",
      detail: source === "manual"
        ? "Added manually via dashboard."
        : (source ? `Discovered via ${source}.` : "Discovered."),
      reconstructed: true,
    });
  }
  if (job.resume_path && ["ready_for_review", "applied", "filling", "navigating", "tailoring", "resume_ready", "stuck", "blocked_captcha"].includes(status)) {
    events.push({
      time: "—",
      event: "resume",
      detail: "Resume on file (reconstructed — exact ready/fill start time was not stored).",
      reconstructed: true,
    });
  }
  if (status && status !== "discovered" && updated) {
    events.push({
      time: clockFromIso(updated),
      event: status,
      detail: detail || `Status → ${status}`,
      reconstructed: true,
    });
  }
  return events;
}

function renderTimeline() {
  const root = document.getElementById("timeline");
  if (!root) return;
  root.innerHTML = "";
  if (!selectedId) {
    root.innerHTML = `<div class="dossier-empty" style="padding:16px;height:auto;font-size:10px;">NO CASE</div>`;
    return;
  }
  let events = activityEvents;
  if (!events.length) {
    const job = jobs.find(j => j.id === selectedId);
    events = synthesizeTimelineFromJob(job);
  }
  if (!events.length) {
    root.innerHTML = `<div class="dossier-empty" style="padding:16px;height:auto;font-size:10px;">NO ACTIVITY YET</div>`;
    return;
  }
  const ordered = events.slice().reverse();
  root.innerHTML = ordered.map(ev => {
    const kind = timelineKind(ev);
    const label = ev.reconstructed
      ? `${escapeHtml(ev.event || "")} <span class="micro" style="opacity:.55">(reconstructed)</span>`
      : escapeHtml(ev.event || "");
    return `<div class="tl-item">
      <div class="t">${escapeHtml(ev.time || "")}</div>
      <div class="rail"><div class="node ${kind}"></div></div>
      <div class="body">
        <div class="ev">${label}</div>
        ${ev.detail ? `<div class="detail">${escapeHtml(ev.detail)}</div>` : ""}
      </div>
    </div>`;
  }).join("");
}

function render() {
  try {
    if (typeof refreshRegionFilterOptions === "function") refreshRegionFilterOptions(jobs);
    if (typeof syncMobileListJobUnder === "function") syncMobileListJobUnder();
    rebuildCompanyAppliedCounts();
    renderStats();
    const filterKey = listFilterKey();
    if (filterKey !== _lastListFilterKey) {
      renderList();
      _lastListFilterKey = filterKey;
    } else {
      syncListSelection();
    }
    renderDossier();
    renderTimeline();
    showBootError("");
  } catch (err) {
    console.error("render failed", err);
    showBootError(`Dashboard render failed (${err}). Hard-refresh or restart the server.`);
    // Render bugs use the boot bar, not the unreachable-server banner.
  }
}

function bindOpsChrome() {
  document.getElementById("mission-stats")?.addEventListener("click", e => {
    const m = e.target.closest(".mstat");
    if (!m) return;
    if (m.getAttribute("data-main-view") === "discovery") {
      // Toggle: Discovery chip opens architecture view; click again returns to jobs.
      if (typeof mainView !== "undefined" && mainView === "discovery") {
        setMainView("cases");
      } else {
        setMainView("discovery");
      }
      return;
    }
    const q = m.getAttribute("data-queue");
    if (!q) return;
    if (typeof mainView !== "undefined" && mainView === "discovery") {
      setMainView("cases");
    }
    setQueue(q);
  });
  document.getElementById("mission-stats")?.addEventListener("keydown", e => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const m = e.target.closest(".mstat[data-main-view='discovery']");
    if (!m) return;
    e.preventDefault();
    m.click();
  });
  document.getElementById("mission-stats")?.addEventListener("scroll", () => {
    if (typeof syncQueueChipFade === "function") syncQueueChipFade();
  }, { passive: true });

  bindMobileChrome();

  bindOpenEmployerPopover();

  let searchTimer;
  const searchEl = document.getElementById("search");
  if (searchEl) {
    syncSearchPlaceholder();
    searchEl.value = searchText;
    searchEl.addEventListener("focus", syncSearchPlaceholder);
    searchEl.addEventListener("blur", syncSearchPlaceholder);
    searchEl.addEventListener("input", e => {
      syncSearchPlaceholder();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        searchText = (typeof window.__jhSearchQuery === "function")
          ? (window.__jhSearchQuery() || "")
          : e.target.value;
        saveFilterState();
        updateFiltersChrome();
        render();
        scheduleJdSearch();
        if (typeof refetchJobsForListFilters === "function") refetchJobsForListFilters();
      }, 180);
    });
    searchEl.addEventListener("keydown", e => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      const hasQuery = !!(searchEl.value || (typeof window.__jhSearchQuery === "function" && window.__jhSearchQuery()));
      if (!hasQuery) return;
      if (typeof window.__jhSearchSetQuery === "function") window.__jhSearchSetQuery("");
      else searchEl.value = "";
      searchText = "";
      jdSearchTokenHits = null;
      jdSearchGen++;
      saveFilterState();
      updateFiltersChrome();
      render();
      if (typeof refetchJobsForListFilters === "function") refetchJobsForListFilters();
    });
  }

  const onFilterChange = (id, apply, { refetch = true } = {}) => {
    document.getElementById(id)?.addEventListener("change", e => {
      apply(e.target.value || "");
      saveFilterState();
      updateFiltersChrome();
      render();
      if (refetch && typeof refetchJobsForListFilters === "function") {
        refetchJobsForListFilters();
      }
    });
  };
  onFilterChange("source-filter", v => { sourceFilter = v; });
  onFilterChange("group-by", v => { groupBy = v || "none"; }, { refetch: false });
  onFilterChange("sort-by", v => { sortBy = v || "pulled"; }, { refetch: false });
  onFilterChange("work-mode-filter", v => { workModeFilter = v; });
  onFilterChange("yoe-filter", v => { yoeFilter = v; });
  onFilterChange("date-filter", v => { dateFilter = v; });
  onFilterChange("salary-filter", v => { salaryFilter = v; });
  onFilterChange("apply-filter", v => { applyFilter = v; extrasFilter = ""; });
  onFilterChange("posted-accuracy-filter", v => { postedAccuracyFilter = v; });
  onFilterChange("flags-filter", v => { flagsFilter = v; extrasFilter = ""; });
  onFilterChange("deleted-reason-filter", v => { deletedReasonFilter = v; });
  onFilterChange("extras-filter", v => {
    extrasFilter = v;
    if (v === "has_url" || v === "missing_url" || v === "unresolved_url"
      || v === "resolved_ats" || v === "aggregator_url" || v === "easy_apply"
      || v === "needs_url") {
      applyFilter = v;
      flagsFilter = "";
    } else if (v) {
      flagsFilter = v;
      applyFilter = "";
    } else {
      applyFilter = "";
      flagsFilter = "";
    }
  });
  onFilterChange("region-filter", v => { regionFilter = v; });
  const onHide = (id, assign) => {
    document.getElementById(id)?.addEventListener("change", e => {
      assign(!!e.target.checked);
      saveFilterState();
      updateFiltersChrome();
      render();
      if (typeof refetchJobsForListFilters === "function") refetchJobsForListFilters();
    });
  };
  onHide("hide-clearance", v => { hideClearanceFilter = v; });
  onHide("hide-yoe6", v => { hideYoe6Filter = v; });
  onHide("hide-citizenship", v => { hideCitizenshipFilter = v; });
  onHide("hide-management", v => { hideManagementFilter = v; });
  onHide("hide-non-us", v => { hideNonUsFilter = v; });
  onHide("hide-non-ft", v => { hideNonFtFilter = v; });
  onHide("hide-applied-co", v => { hideAppliedCoFilter = v; });

  syncFilterControlsFromState();
  updateFiltersChrome();
  scheduleJdSearch();

  // Filters: click toggles; optional ~2/3s hover opens (not instant CSS :hover).
  // Always closes on mouseleave of #list-filters (toggle + panel + hit bridge),
  // plus outside click / Escape. Phone: backdrop tap also dismisses.
  document.getElementById("filters-toggle")?.addEventListener("click", e => {
    e.stopPropagation();
    const wrap = document.getElementById("list-filters");
    setFiltersPopoverOpen(!wrap?.classList.contains("open"));
  });
  if (window.JobsMap) {
    JobsMap.bind({
      getJobs: function () { return visibleJobs(); },
      onSelect: function (id) {
        if (window.JobsMap) JobsMap.close();
        selectJob(id);
      },
    });
  }
  document.getElementById("filters-mobile-backdrop")?.addEventListener("click", e => {
    e.stopPropagation();
    setFiltersPopoverOpen(false);
  });
  const filtersWrap = document.getElementById("list-filters");
  filtersWrap?.addEventListener("mouseenter", () => {
    if (filtersWrap.classList.contains("open")) return;
    clearFiltersHoverOpenTimer();
    filtersHoverOpenTimer = setTimeout(() => {
      filtersHoverOpenTimer = null;
      if (!filtersWrap.classList.contains("open")) {
        setFiltersPopoverOpen(true);
      }
    }, FILTERS_HOVER_OPEN_MS);
  });
  filtersWrap?.addEventListener("mouseleave", () => {
    clearFiltersHoverOpenTimer();
    if (filtersWrap.classList.contains("open")) {
      setFiltersPopoverOpen(false);
    }
  });
  document.getElementById("filters-popover")?.addEventListener("click", e => {
    e.stopPropagation();
  });

  const clearFilters = () => clearListFilters();
  document.getElementById("clear-filters-btn")?.addEventListener("click", clearFilters);
  document.getElementById("filters-popover-clear")?.addEventListener("click", clearFilters);
  document.getElementById("filters-today")?.addEventListener("click", applyTodayFilterPreset);
  if (typeof OpsFilterPresets !== "undefined") {
    OpsFilterPresets.init({
      $: (id) => document.getElementById(id),
      getFamily: () => filterFamilyForQueue(queue),
      capture: () => captureFilterState(),
      apply: (filters, family) => {
        applyFilterState(filters, family);
        if (typeof syncFilterControlsFromState === "function") syncFilterControlsFromState();
        if (typeof saveFilterState === "function") saveFilterState();
        if (typeof updateFiltersChrome === "function") updateFiltersChrome();
        render();
        if (typeof scheduleJdSearch === "function") scheduleJdSearch();
        if (typeof refetchJobsForListFilters === "function") refetchJobsForListFilters();
      },
      applyEmpty: () => clearListFilters(),
      onReady: (store) => {
        const preset = (store && store.presets || []).find((p) => p.id === store.default_id);
        if (preset) {
          applyFilterState(preset.filters || {}, preset.family || "open");
          syncFilterControlsFromState();
          saveFilterState();
          updateFiltersChrome();
          render();
        }
      },
    }).catch(() => {});
  }
  bindExportPopover();

  // Hover/focus-within shows add-URL panel; click pins for touch/keyboard.
  document.getElementById("add-job-btn")?.addEventListener("click", e => {
    e.stopPropagation();
    const wrap = document.getElementById("add-job-wrap");
    setAddJobPopoverOpen(!wrap?.classList.contains("open"));
  });
  document.getElementById("add-job-wrap")?.addEventListener("mouseenter", () => {
    // Focus URL on hover-open so paste works immediately — but never steal
    // focus from Search (or other non-add controls) while the user is typing.
    const input = document.getElementById("add-job-url");
    const active = document.activeElement;
    if (!input || active === input) return;
    if (active && active !== document.body && active !== document.documentElement) {
      const wrap = document.getElementById("add-job-wrap");
      if (!wrap || !wrap.contains(active)) return;
    }
    requestAnimationFrame(() => {
      if (document.activeElement === document.getElementById("search")) return;
      input.focus();
    });
  });
  document.getElementById("add-job-popover")?.addEventListener("click", e => {
    e.stopPropagation();
  });

  document.addEventListener("mousedown", e => {
    const filters = document.getElementById("list-filters");
    if (filters?.classList.contains("open") && !filters.contains(e.target)) {
      setFiltersPopoverOpen(false);
    }
    const addJob = document.getElementById("add-job-wrap");
    if (addJob?.classList.contains("open") && !addJob.contains(e.target)) {
      setAddJobPopoverOpen(false);
    }
    // UI-032: dismiss Fill/Resume menus on outside click (+ blur :focus-within).
    for (const id of DOSSIER_ACTION_POPOVER_IDS) {
      const wrap = document.getElementById(id);
      if (!wrap || wrap.contains(e.target)) continue;
      if (wrap.classList.contains("open")) {
        setDossierActionPopoverOpen(id, false);
        continue;
      }
      const ae = document.activeElement;
      if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
    }
    // Phone ⋯ menu: close when clicking outside (but not when using popovers inside).
    if (isMobileLayout()) {
      const actions = document.getElementById("header-actions");
      if (actions?.classList.contains("mobile-actions-open") && !actions.contains(e.target)) {
        setMobileActionsOpen(false);
      }
    }
  });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    // Phone: dismiss overlays innermost-first (filters → nested sheet → ⋯ → list).
    if (filtersPopoverIsVisible()) {
      e.preventDefault();
      setFiltersPopoverOpen(false);
      return;
    }
    if (isMobileLayout()) {
      const prunePanel = document.getElementById("dp-prune-wrap");
      if (prunePanel?.classList.contains("open")) {
        e.preventDefault();
        closeDiscoveryPrunePanel();
        return;
      }
      const nestedOpen = ["add-job-wrap", "test-mode-wrap"]
        .map(id => document.getElementById(id))
        .find(el => el?.classList.contains("open"));
      if (nestedOpen && document.getElementById("header-actions")?.classList.contains("mobile-actions-open")) {
        e.preventDefault();
        nestedOpen.classList.remove("open");
        return;
      }
      const actionsOpen = document.getElementById("header-actions")?.classList.contains("mobile-actions-open");
      if (actionsOpen) {
        e.preventDefault();
        setMobileActionsOpen(false);
        return;
      }
      if (document.body.classList.contains("mobile-list-open")) {
        e.preventDefault();
        setMobileListOpen(false);
        return;
      }
    }
    const brand = document.getElementById("brand-wrap");
    if (brand?.classList.contains("open") || brand?.contains(document.activeElement)) {
      e.preventDefault();
      setBrandPopoverOpen(false);
      (document.activeElement)?.blur?.();
      return;
    }
    if (DOSSIER_ACTION_POPOVER_IDS.some(id => document.getElementById(id)?.classList.contains("open"))) {
      e.preventDefault();
      closeDossierActionPopovers();
      return;
    }
    const pinnedHover = document.querySelector(".hover-pop.open");
    if (pinnedHover) {
      e.preventDefault();
      pinnedHover.classList.remove("open");
      (document.activeElement)?.blur?.();
      return;
    }
    const hover = e.target?.closest?.(".hover-pop");
    if (hover) {
      e.preventDefault();
      (document.activeElement)?.blur?.();
      return;
    }
    if (addJobPopoverIsVisible()) {
      e.preventDefault();
      setAddJobPopoverOpen(false);
      return;
    }
    const exportWrap = document.getElementById("export-wrap");
    if (exportWrap?.classList.contains("open")) {
      e.preventDefault();
      setExportPopoverOpen(false);
      return;
    }
    if (document.activeElement?.id === "search") return;
    if (!filtersPopoverIsVisible()) return;
    e.preventDefault();
    setFiltersPopoverOpen(false);
  });

  document.getElementById("tl-toggle")?.addEventListener("click", e => {
    e.stopPropagation();
    setTimelineCollapsed(!timelineCollapsed);
  });
  document.getElementById("timeline-head")?.addEventListener("click", () => {
    if (timelineCollapsed) setTimelineCollapsed(false);
  });
  // Re-arm the 10s timer while the user is still interacting with the timeline
  // (pointer, scroll, wheel) — pointerdown alone misses scroll-through reading.
  const tlPane = document.getElementById("timeline-pane");
  tlPane?.addEventListener("pointerdown", armTimelineAutoCollapseOnInteraction);
  tlPane?.addEventListener("scroll", armTimelineAutoCollapseOnInteraction, true);
  tlPane?.addEventListener("wheel", armTimelineAutoCollapseOnInteraction, { passive: true });
  // Collapse when focus / click moves outside the timeline.
  document.addEventListener("pointerdown", e => {
    if (timelineCollapsed) return;
    if (eventInsideTimeline(e.target)) return;
    setTimelineCollapsed(true);
  }, true);
  document.addEventListener("focusin", e => {
    if (timelineCollapsed) return;
    if (eventInsideTimeline(e.target)) return;
    setTimelineCollapsed(true);
  }, true);

  document.getElementById("add-job-url")?.addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); addJobByUrl(); }
  });
}

/** Session expired / auth gate — leave the stuck loading UI for /login. */
function redirectToLoginIfUnauthorized(res) {
  if (!res || res.status !== 401) return false;
  try {
    const path = String(window.location?.pathname || "");
    if (path === "/login" || path.endsWith("/login")) return true;
    window.location.replace("/login");
  } catch (_) {
    window.location.href = "/login";
  }
  return true;
}

/**
 * Shared fetch helper for the action handlers. Encapsulates the repeated
 *   fetch(...) → res.json().catch(() => ({})) → if (!res.ok) alert(...)
 * dance. Returns { res, data, ok, status } so callers keep their own
 * poll()/refresh/success side effects.
 *
 * Body handling (POST default): an object is JSON.stringify'd, a string is
 * sent verbatim, and `undefined` sends no body (and no Content-Type) so
 * bodyless DELETEs match their hand-written form byte-for-byte.
 *
 * On a non-ok response: `onError(data, res)` runs if provided; else, when
 * `alertOnError` (default true), it alerts `data.error || failMsg ||
 * "<failLabel> failed (<status>)"`. Pass `alertOnError: false` for handlers
 * that surface errors their own way (feedback text, custom messages).
 */
async function apiPost(url, body, opts = {}) {
  const {
    onError,
    failMsg,
    failLabel,
    alertOnError = true,
    method = "POST",
    headers,
  } = opts;
  const init = { method };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json", ...(headers || {}) };
    init.body = typeof body === "string" ? body : JSON.stringify(body);
  } else if (headers) {
    init.headers = headers;
  }
  const res = await fetch(url, init);
  if (redirectToLoginIfUnauthorized(res)) {
    return { res, data: {}, ok: false, status: 401 };
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (typeof onError === "function") {
      onError(data, res);
    } else if (alertOnError) {
      alert(
        data.error
        || failMsg
        || (failLabel ? `${failLabel} failed (${res.status})` : `Request failed (${res.status})`)
      );
    }
  }
  return { res, data, ok: res.ok, status: res.status };
}

function jobCanResolveApplyUrl(job) {
  if (isGuestRole()) return false;
  if (!job || !job.id) return false;
  if (isEasyApplyJob(job)) return false;
  return true;
}

function jobResolveNeedsAttention(job) {
  if (!job) return false;
  const href = (typeof applicationHref === "function" ? applicationHref(job) : "")
    || job.apply_url || "";
  if (href && typeof isAcceptedApplyHopDestination === "function"
      && isAcceptedApplyHopDestination(href)) {
    return false;
  }
  if (job.unresolved_apply_url || applyUrlNeedsResolution(job)) return true;
  const status = String(job.apply_resolve_status || "").trim();
  return status === "failed";
}

function resolveApplyButtonHtml(job, { placement = "inline" } = {}) {
  if (!jobCanResolveApplyUrl(job)) return "";
  const busy = resolveApplyInflight.has(job.id);
  // Hide once apply URL is already a direct ATS / resolve succeeded — only show
  // when unresolved aggregator, unresolved_apply_url, failed resolve, or in-flight.
  if (!jobResolveNeedsAttention(job) && !busy) return "";
  const jid = jsStringEscape(job.id);
  const title = busy
    ? "Resolving company ATS apply URL…"
    : "Resolve company ATS apply URL — still LinkedIn/aggregator or last resolve failed";
  const label = busy ? "Resolving…" : "Resolve ATS/URL";
  if (placement === "action") {
    const cls = `act resolve-apply-act attention${busy ? " busy" : ""}`;
    return `<button type="button" class="${cls}"${busy ? " disabled" : ""}
      title="${escapeAttr(title)}"
      onclick="${escapeAttr(`event.stopPropagation(); resolveApplyUrl('${jid}')`)}">${label}</button>`;
  }
  return ` <button type="button" class="linkish resolve-apply-btn attention"${busy ? " disabled" : ""}
    title="${escapeAttr(title)}"
    onclick="${escapeAttr(`event.stopPropagation(); resolveApplyUrl('${jid}')`)}">${label}</button>`;
}

function resolveApplyResultFeedback(data) {
  if (!data || typeof data !== "object") {
    return { kind: "err", title: "Resolve failed", message: "Resolve ATS failed.", useAlert: false };
  }
  const conf = data.confidence || "low";
  const url = data.url || "";
  if (conf === "high" && url) {
    let host = url;
    try { host = new URL(url).hostname.replace(/^www\./, ""); } catch (_) { /* keep */ }
    return { kind: "ok", title: "ATS resolved", message: `Upgraded apply URL to ${host}`, useAlert: false };
  }
  if (conf === "medium") {
    return {
      kind: "err",
      title: "Medium confidence",
      message: "Found a possible ATS link but confidence is medium — not overwriting apply URL.\n"
        + (url || ""),
      useAlert: true,
    };
  }
  const reason = data.reason || "";
  let msg = "Could not resolve a company ATS apply URL.";
  if (reason === "easy_apply") {
    msg = "Easy Apply only — pruned (deleted_reason=easy_apply).";
  } else if (reason === "not_logged_in" || reason === "authwall") {
    if (linkedinResolveSessionReady()) {
      msg = "LinkedIn resolve Chrome is logged in — click Resolve & Fetch again.";
    } else {
      msg = data.message
        || "Open LinkedIn resolve browser first: ./open_linkedin_resolve.sh";
    }
  } else if (reason === "blocked_captcha") {
    msg = data.message
      || "CAPTCHA / bot check — stopped (never solve). Try later or open in browser.";
  } else if (reason === "challenge" || reason === "site_blocked") {
    msg = data.message
      || (reason === "challenge"
        ? "Bot check / challenge page — try later or open in browser."
        : "Blocked / suspicious activity — try later or open in browser.");
  } else if (reason === "no_ats_host") {
    msg = "Search did not find a known ATS apply URL.";
  } else if (reason === "not_needed") {
    msg = "This job already has a company/ATS apply URL.";
  } else if (reason === "no_external_apply") {
    msg = data.message || "No offsite Apply redirect found on LinkedIn.";
  } else if (reason === "unfetchable_ats") {
    msg = data.message || "Landed on Workday/iCIMS — left unresolved.";
  } else if (reason === "profile_in_use") {
    msg = data.message || "LinkedIn resolve profile is locked — quit the login window and re-run ./open_linkedin_resolve.sh";
  } else if (reason === "browser_error") {
    msg = data.message || "LinkedIn resolve browser error — open ./open_linkedin_resolve.sh and leave it running.";
  } else if (data.message) {
    msg = data.message;
  }
  return { kind: "err", title: "Resolve ATS", message: msg, useAlert: false };
}

function stampResolveApplyFields(jobId, data) {
  const local = (typeof jobs !== "undefined" && Array.isArray(jobs))
    ? jobs.find(j => j && j.id === jobId)
    : null;
  if (!local || !data) return;
  if (data.apply_url) local.apply_url = data.apply_url;
  if (data.apply_resolve_status != null) local.apply_resolve_status = data.apply_resolve_status;
  if (data.apply_resolve_reason != null) local.apply_resolve_reason = data.apply_resolve_reason;
  if (data.apply_resolve_at != null) local.apply_resolve_at = data.apply_resolve_at;
  if (data.apply_resolve_message != null) {
    local.apply_resolve_message = data.apply_resolve_message;
  } else if (data.apply_resolve_status === "ok") {
    delete local.apply_resolve_message;
  }
  if (data.unresolved_apply_url != null) {
    if (data.unresolved_apply_url) local.unresolved_apply_url = true;
    else delete local.unresolved_apply_url;
  }
}

async function resolveApplyUrl(jobId) {
  if (resolveApplyInflight.has(jobId)) return;
  resolveApplyInflight.add(jobId);
  if (selectedId === jobId) renderDossier();
  try {
    const { ok, data } = await apiPost(
      `/api/jobs/${encodeURIComponent(jobId)}/resolve-apply`,
      { write: true },
      { failLabel: "Resolve ATS", alertOnError: false },
    );
    if (!ok) {
      const msg = (data && (data.message || data.error)) || "Resolve ATS failed.";
      showToast(msg, { title: "Resolve failed" });
      return;
    }
    stampResolveApplyFields(jobId, data);
    if (selectedId === jobId) renderDossier();
    const fb = resolveApplyResultFeedback(data);
    if (fb.useAlert) {
      alert(fb.message);
    } else if (fb.message) {
      showToast(fb.message, { kind: fb.kind, title: fb.title, ms: fb.kind === "ok" ? 4200 : 6400 });
    }
    await poll();
  } finally {
    resolveApplyInflight.delete(jobId);
    if (selectedId === jobId) renderDossier();
  }
}

async function submitAnswer(jobId) {
  const answer = document.getElementById("answer").value.trim();
  if (!answer) return;
  await apiPost(`/api/jobs/${encodeURIComponent(jobId)}/answer`, { answer }, { alertOnError: false });
  await poll();
}

/** Orphan stuck jobs: Retry/Skip re-queue the local pipeline (not the agent). */
async function submitOrphanAnswer(jobId, answer) {
  await apiPost(
    `/api/jobs/${encodeURIComponent(jobId)}/answer`,
    { answer },
    { alertOnError: false },
  );
  await poll();
}

async function decideCommand(jobId, approve) {
  await apiPost(`/api/jobs/${encodeURIComponent(jobId)}/approve_command`, { approve }, { alertOnError: false });
  await poll();
}

/** Ops confirm dialog — resolves true on Continue, false on Cancel / Esc / backdrop. */
function showOpsConfirm({ title, message, cancelLabel = "Cancel", continueLabel = "Continue" }) {
  return new Promise((resolve) => {
    document.getElementById("jh-confirm-modal")?.remove();
    const backdrop = document.createElement("div");
    backdrop.id = "jh-confirm-modal";
    backdrop.className = "jh-modal-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.setAttribute("aria-labelledby", "jh-modal-title");
    backdrop.innerHTML =
      `<div class="jh-modal">`
      + `<div class="jh-modal-title" id="jh-modal-title">${escapeHtml(title)}</div>`
      + `<div class="jh-modal-body">${escapeHtml(message)}</div>`
      + `<div class="jh-modal-actions">`
      + `<button type="button" class="act" data-action="cancel">${escapeHtml(cancelLabel)}</button>`
      + `<button type="button" class="act primary" data-action="continue">${escapeHtml(continueLabel)}</button>`
      + `</div></div>`;
    const finish = (ok) => {
      document.removeEventListener("keydown", onKey, true);
      backdrop.remove();
      resolve(ok);
    };
    const onKey = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        finish(false);
      }
    };
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) finish(false);
    });
    backdrop.querySelector('[data-action="cancel"]')?.addEventListener("click", () => finish(false));
    backdrop.querySelector('[data-action="continue"]')?.addEventListener("click", () => finish(true));
    document.addEventListener("keydown", onKey, true);
    document.body.appendChild(backdrop);
    backdrop.querySelector('[data-action="continue"]')?.focus();
  });
}

/** Test Mode ON: warn once before any Start/Fill API call. */
function confirmTestModeFill() {
  return showOpsConfirm({
    title: "Test Mode",
    message:
      "This run uses dummy profile and dummy resume data only — not real applicant PII. For testing only.",
    cancelLabel: "Cancel",
    continueLabel: "Continue",
  });
}

/** Optimistic in-progress UI before /start round-trip (Fill feels instant). */
function applyFillStartLocally(jobId, { skipPartyrock, testMode }) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  const prefix = testMode ? "[DUMMY/TEST] " : "";
  job.status = skipPartyrock ? "navigating" : "tailoring";
  job.status_detail = skipPartyrock
    ? `${prefix}Starting fill…`
    : `${prefix}Tailoring resume via PartyRock…`;
  job.updated_at = new Date().toISOString();
  // Stay on the current tab (usually Open). Status change drops the job from
  // the Open list; the dossier still shows this selectedId so tailoring is visible.
  syncPollTimers();
  render();
}

/** Drop list ETag + JSON cache so the next poll must fetch a body (not 304). */
function invalidateJobsListCache() {
  lastJobsJSON = null;
  lastJobsRevision = null;
  lastJobsEtag = null;
  _jobsPagesComplete = false;
  _queueHasMore = false;
  _queueFetchInFlight = false;
  _jobsFillGen += 1;
}

/** Refetch page 0 after match-affecting filter changes (Mode/Region/…).
 *  Keeps prior ``jobsListTotal`` until the new body arrives so the FILTERS
 *  chip does not flicker to the loaded page size. */
function refetchJobsForListFilters() {
  lastJobsJSON = null;
  lastJobsRevision = null;
  lastJobsEtag = null;
  _jobsPagesComplete = false;
  _queueHasMore = false;
  _queueFetchInFlight = false;
  _jobsFillGen += 1;
  if (typeof poll === "function") poll();
}

/** Non-blocking toast in #toast-host (errors, quick confirmations). */
function showToast(message, { kind = "err", title = null, ms = 5200 } = {}) {
  const host = document.getElementById("toast-host");
  if (!host || !message) return;
  const el = document.createElement("div");
  el.className = `toast ${kind === "ok" ? "ok" : "err"}`;
  const body = escapeHtml(String(message));
  el.innerHTML = title
    ? `<div class="toast-title">${escapeHtml(title)}</div><div class="toast-body">${body}</div>`
    : `<div class="toast-body">${body}</div>`;
  host.appendChild(el);
  window.setTimeout(() => el.remove(), ms);
}

async function startJob(jobId, opts = {}) {
  const testMode = testModeEnabled;
  if (testMode) {
    const ok = await confirmTestModeFill();
    if (!ok) return;
  }
  const resumeOnly = !!opts.resumeOnly;
  const forcePartyrock = !!opts.forcePartyrock || resumeOnly;
  let skipPartyrock;
  if (forcePartyrock || resumeOnly) {
    skipPartyrock = false;
  } else if (typeof opts.skipPartyrock === "boolean") {
    skipPartyrock = opts.skipPartyrock;
  } else {
    skipPartyrock = testMode && !partyRockEnabled;
  }
  applyFillStartLocally(jobId, { skipPartyrock, testMode });
  if (resumeOnly) {
    showToast(
      testMode
        ? "Opening PartyRock Testing to generate resume (no fill)."
        : "Opening PartyRock to generate resume (no fill).",
      { kind: "ok", title: "Generate resume", ms: 4500 },
    );
  }
  const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/start`, {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify({
      test_mode: testMode,
      skip_partyrock: skipPartyrock,
      partyrock: !skipPartyrock,
      force_partyrock: forcePartyrock,
      resume_only: resumeOnly,
    }),
  });
  if (res.status === 409) {
    const d = await res.json().catch(() => ({}));
    alert(d.error || "Can't start — this job is already running.");
    invalidateJobsListCache(); // force poll to drop optimistic status (not 304)
  } else if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    const errMsg = d.error || `Fill failed (${res.status})`;
    alert(errMsg);
    showToast(errMsg, { title: resumeOnly ? "Generate resume failed" : "Fill failed" });
    invalidateJobsListCache(); // force poll to drop optimistic status (not 304)
  } else {
    try {
      const d = await res.json();
      if (d.skip_partyrock) {
        console.log(
          `[Fill] test_mode=${d.test_mode} PartyRock bypassed → ${d.fill_after_tailor}`
        );
      } else if (d.partyrock_url) {
        console.log(
          `[PartyRock] Fill test_mode=${d.test_mode} mode=${d.partyrock_mode} `
          + `force=${d.force_partyrock} url=${d.partyrock_url}`
        );
      }
    } catch (_) { /* ignore */ }
  }
  await poll();
}

function toggleTestMode() {
  testModeEnabled = !testModeEnabled;
  saveTestModeSetting(testModeEnabled);
  // Treat-as-on-file is Test Mode only — clear when switching to real.
  if (!testModeEnabled) {
    treatResumeOnFile.clear();
    saveTreatResumeOnFile();
  }
  invalidateFillModeDefaults();
  syncTestModeToggleUI();
  if (copyKitPanelJobId) fetchCopyKit(copyKitPanelJobId);
  render();
}

function togglePartyRock() {
  if (!testModeEnabled) {
    syncTestModeToggleUI();
    return;
  }
  partyRockEnabled = !partyRockEnabled;
  savePartyRockSetting(partyRockEnabled);
  // Recompute Fill default (PartyRock off → fill-only).
  invalidateFillModeDefaults();
  syncTestModeToggleUI();
  render();
}

function syncTestModeToggleUI() {
  const el = document.getElementById("test-mode-toggle");
  if (el) {
    el.classList.toggle("test-on", testModeEnabled);
    el.classList.toggle("test-off", !testModeEnabled);
    el.setAttribute("aria-pressed", testModeEnabled ? "true" : "false");
    el.setAttribute("aria-label", testModeEnabled ? "Test mode on" : "Test mode off");
    el.dataset.tooltip = testModeEnabled
      ? "Test mode ON: dummy profile + dummy resume. Fill never auto-submits."
      : "Test mode OFF: real profile. Fill never auto-submits.";
  }
  const label = document.getElementById("test-mode-label");
  if (label) {
    label.textContent = testModeEnabled ? "Test mode on" : "Test mode off";
  }
  const prEl = document.getElementById("partyrock-toggle");
  if (prEl) {
    prEl.checked = partyRockEnabled;
    prEl.disabled = !testModeEnabled;
  }
  const prLabel = document.getElementById("partyrock-label");
  if (prLabel) {
    prLabel.textContent = partyRockEnabled ? "PartyRock on" : "PartyRock off";
    prLabel.classList.toggle("pr-on", partyRockEnabled);
    prLabel.classList.toggle("pr-off", !partyRockEnabled);
  }
  const prOpt = document.getElementById("partyrock-opt");
  if (prOpt) {
    prOpt.classList.toggle("disabled", !testModeEnabled);
  }
  const hint = document.getElementById("partyrock-hint");
  if (hint) {
    if (!testModeEnabled) {
      hint.textContent = "Enable Test Mode to control PartyRock for Fill.";
    } else if (partyRockEnabled) {
      hint.textContent =
        "Fill uses PartyRock Testing, then dummy fill. Turn off to skip tailor and go straight to dummy fill.";
    } else {
      hint.textContent =
        "Fill skips PartyRock and uses dummy resume + DUMMY_PROFILE only. Never submits. Tailor + fill still forces PartyRock for one run.";
    }
  }
}

function surfaceDeletedJob(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  const inDeleted = job.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(job.status);
  if (!inDeleted) return;
  selectedId = jobId;
  render();
}

function surfaceOpenJob(jobId) {
  selectedId = jobId;
  render();
}

function surfaceAppliedJob(jobId) {
  selectedId = jobId;
  render();
}

function applyMarkedAppliedLocally(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  const now = new Date().toISOString();
  job.status = "applied";
  job.status_detail = "Marked as applied by user from dashboard.";
  job.applied_at = job.applied_at || now;
  job.updated_at = now;
  lastJobsJSON = JSON.stringify(jobs);
}

async function cancelJob(jobId) {
  const { ok, data } = await apiPost(
    `/api/jobs/${encodeURIComponent(jobId)}/cancel`,
    {},
    { failLabel: "Cancel" },
  );
  await poll();
  if (ok && data && data.status === "discovered") {
    surfaceOpenJob(jobId);
  }
}

async function skipJob(jobId, reason) {
  if (!reason) {
    if (!confirm("Skip this job? It moves to Deleted (soft). Restore from Deleted anytime.")) {
      return;
    }
  }
  const { ok, data: d } = await apiPost(
    `/api/jobs/${encodeURIComponent(jobId)}/skip`,
    reason ? { reason } : {},
    { failLabel: "Skip" },
  );
  if (!ok) {
    await poll();
    return;
  }
  await poll();
  // Duplicate merge may keep this job as survivor — stay on the current tab.
  if (d.merged_into && d.deleted_id && d.deleted_id !== jobId) {
    surfaceOpenJob(jobId);
  } else {
    surfaceDeletedJob(d.deleted_id || jobId);
  }
}

async function cartJobToProgress(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  const bucket = queueBucket(job.status);
  if (bucket !== "open" || ACTIVE_PROGRESS_STATUSES.has(job.status)) {
    alert("Only Open jobs can be moved to In Progress.");
    return;
  }
  const { ok } = await apiPost(
    `/api/jobs/${encodeURIComponent(jobId)}/cart`,
    {},
    { failLabel: "In Progress" },
  );
  if (!ok) {
    await poll();
    return;
  }
  invalidateJobsListCache();
  job.status = "resume_ready";
  job.status_detail = "Saved to In Progress — fill or tailor when ready.";
  job.updated_at = new Date().toISOString();
  syncPollTimers();
  render();
  await poll();
}

async function restoreJob(jobId) {
  const { ok } = await apiPost(`/api/jobs/${encodeURIComponent(jobId)}/restore`, {}, { failLabel: "Restore" });
  if (!ok) {
    await poll();
    return;
  }
  await poll();
  selectedId = jobId;
  render();
}

async function markSubmitted(jobId) {
  const job = jobs.find(j => j.id === jobId);
  const status = job?.status || "";
  // UI-037: stronger confirm when marking applied before Ready or while running.
  let msg;
  if (status === "ready_for_review") {
    msg = "Mark this job as applied? (You submit on the employer site — we never auto-submit.)";
  } else if (ACTIVE_PROGRESS_STATUSES.has(status) || STUCK_STATUSES.has(status)) {
    msg = `This job is ${statusLabel(status) || status}.\n\n`
      + "Mark as applied? This cancels any running fill/tailor for this job. "
      + "Only do this if you already submitted on the employer site. We never auto-submit.";
  } else {
    msg = `This job is not Ready yet (status: ${statusLabel(status) || status || "unknown"}).\n\n`
      + "Mark as applied anyway? Only do this if you already submitted on the employer site. "
      + "We never auto-submit.";
  }
  if (!confirm(msg)) return;
  const { ok } = await apiPost(
    `/api/jobs/${encodeURIComponent(jobId)}/submitted`,
    {},
    { failLabel: "Mark applied" },
  );
  if (!ok) {
    await poll();
    return;
  }
  applyMarkedAppliedLocally(jobId);
  surfaceAppliedJob(jobId);
  await poll();
}

async function uploadJobResume(jobId, inputEl) {
  const file = inputEl && inputEl.files && inputEl.files[0];
  if (!file) return;
  const job = jobs.find(j => j.id === jobId);
  if (job && ACTIVE_PROGRESS_STATUSES.has(job.status)) {
    alert("Resume upload blocked while fill/tailor is running. Cancel first.");
    try { inputEl.value = ""; } catch (_) { /* ignore */ }
    return;
  }
  const fd = new FormData();
  fd.append("resume", file, file.name);
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/resume`, {
      method: "POST",
      body: fd,
    });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) {
      alert(d.error || `Upload failed (${res.status})`);
    } else {
      treatResumeOnFile.delete(jobId);
      saveTreatResumeOnFile();
      setSelectedFillMode(jobId, "with-resume");
      console.log(`[resume] uploaded ${d.resume_path || file.name}`);
    }
  } catch (e) {
    alert(`Upload failed: ${e}`);
  } finally {
    try { inputEl.value = ""; } catch (_) { /* ignore */ }
  }
  await poll();
}

async function deleteJob(jobId) {
  const job = jobs.find(j => j.id === jobId);
  // UI-038: stronger confirm when soft-deleting an applied record.
  const msg = job && job.status === "applied"
    ? "Delete this applied job from tracking?\n\nIt moves to Deleted (soft). URL tombstones still block rediscovery."
    : "Move to Deleted?";
  if (!confirm(msg)) return;
  const { ok, data } = await apiPost(
    `/api/jobs/${encodeURIComponent(jobId)}`,
    undefined,
    { method: "DELETE", failLabel: "Delete", alertOnError: false },
  );
  if (!ok) {
    showToast(
      data?.error || "Delete failed — job was not moved to Deleted.",
      { title: "Delete failed" },
    );
    invalidateJobsListCache();
    await poll();
    return;
  }
  invalidateJobsListCache();
  const j = jobs.find(x => x.id === jobId);
  if (j) {
    j.status = "deleted";
    j.deleted_reason = "user";
    j.deleted_at = new Date().toISOString();
    j.updated_at = j.deleted_at;
  }
  if (selectedId === jobId && queue !== "deleted") selectedId = null;
  render();
  await poll();
  surfaceDeletedJob(jobId);
}

function parseContentDispositionFilename(header) {
  if (!header) return null;
  const utf8 = /filename\*=UTF-8''([^;\s]+)/i.exec(header);
  if (utf8) {
    try { return decodeURIComponent(utf8[1]); } catch (_) { return utf8[1]; }
  }
  const quoted = /filename="([^"]+)"/i.exec(header);
  if (quoted) return quoted[1];
  const plain = /filename=([^;\s]+)/i.exec(header);
  if (plain) return plain[1];
  return null;
}

function exportFallbackFilename(ext) {
  const d = new Date();
  const pad = n => String(n).padStart(2, "0");
  return `job-hunter-export-${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}.${ext}`;
}

function setExportPopoverOpen(open) {
  const wrap = document.getElementById("export-wrap");
  if (!wrap) return;
  wrap.classList.toggle("open", !!open);
  const btn = document.getElementById("export-btn");
  if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
}

function bindExportPopover() {
  const wrap = document.getElementById("export-wrap");
  const btn = document.getElementById("export-btn");
  const popover = document.getElementById("export-popover");
  if (!wrap || !btn || !popover) return;

  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    if (isMobileLayout()) {
      setExportPopoverOpen(!wrap.classList.contains("open"));
      return;
    }
    setExportPopoverOpen(true);
  });
  popover.addEventListener("click", (e) => { e.stopPropagation(); });
  wrap.addEventListener("mouseleave", () => {
    if (wrap.classList.contains("open")) return;
    const ae = document.activeElement;
    if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
  });
  document.getElementById("export-excel-btn")?.addEventListener("click", () => {
    setExportPopoverOpen(false);
    exportJobs("xlsx");
  });
  document.getElementById("export-pdf-btn")?.addEventListener("click", () => {
    setExportPopoverOpen(false);
    exportJobs("pdf");
  });
  document.addEventListener("click", (e) => {
    if (!wrap.contains(e.target)) setExportPopoverOpen(false);
  });
}

async function exportJobs(format) {
  const ext = format === "xlsx" ? "xlsx" : "pdf";
  const path = `/api/jobs/export/${ext}`;
  const btns = [
    document.getElementById("export-btn"),
    document.getElementById("export-excel-btn"),
    document.getElementById("export-pdf-btn"),
  ].filter(Boolean);
  btns.forEach(b => { b.disabled = true; });
  try {
    const payload = {
      queue,
      ...captureFilterState(),
    };
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      alert(data.error || `Export failed (${res.status})`);
      return;
    }
    const blob = await res.blob();
    const filename = parseContentDispositionFilename(res.headers.get("Content-Disposition"))
      || exportFallbackFilename(ext);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    alert(`Export failed: ${e && e.message ? e.message : e}`);
  } finally {
    btns.forEach(b => { b.disabled = false; });
  }
}

async function emptyDeleted() {
  const n = (jobsListCounts && typeof jobsListCounts.deleted === "number")
    ? jobsListCounts.deleted
    : jobs.filter(j =>
      (j.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(j.status))
      && !isHiddenFromDeletedUi(j)
    ).length;
  if (!n) { alert("Deleted is empty."); return; }
  if (!confirm("are u sure")) return;
  const emptyBtn = document.getElementById("empty-deleted-btn");
  if (emptyBtn) {
    emptyBtn.disabled = true;
    emptyBtn.title = "Emptying…";
    emptyBtn.setAttribute("aria-busy", "true");
    emptyBtn.setAttribute("aria-label", "Emptying deleted");
  }
  document.querySelectorAll(".empty-reason-btn").forEach(btn => {
    btn.disabled = true;
    btn.textContent = "Emptying…";
  });
  await yieldForPaint();
  try {
    const { ok, data } = await apiPost("/api/jobs/empty-deleted", {}, { failLabel: "Empty Deleted" });
    if (!ok) {
      render();
      return;
    }
    const remaining = (data && typeof data.remaining_deleted === "number")
      ? data.remaining_deleted : 0;
    const purged = (data && typeof data.purged === "number") ? data.purged : 0;
    const emptied = data && data.emptied === true;
    if (!emptied || remaining > 0) {
      if (remaining > 0) {
        alert(
          `Removed ${purged} deleted row(s); ${remaining} tombstone(s) remain `
          + `(including Excessive YOE — use Empty on that category).`
        );
      }
      invalidateJobsListCache(); // force poll to drop optimistic empty
      render();
      await poll();
      return;
    }
    jobs = jobs.filter(j =>
      j.status !== "deleted" && !LEGACY_SKIPPED_STATUSES.has(j.status)
    );
    deletedReasonCounts = {};
    if (jobsListCounts) jobsListCounts = { ...jobsListCounts, deleted: 0 };
    if (selectedId && !jobs.some(j => j.id === selectedId)) selectedId = null;
    invalidateJobsListCache(); // force poll to accept server list (not 304)
    render();
    await poll();
  } finally {
    document.querySelectorAll(".empty-reason-btn").forEach(btn => {
      btn.disabled = false;
      if ((btn.textContent || "") === "Emptying…") btn.textContent = "Empty";
      btn.removeAttribute("aria-busy");
    });
    if (emptyBtn) {
      emptyBtn.disabled = false;
      emptyBtn.title = "Empty deleted";
      emptyBtn.setAttribute("aria-label", "Empty deleted");
      emptyBtn.removeAttribute("aria-busy");
    }
  }
}

function jobMatchesEmptyDeletedReason(job, reason) {
  if (!job) return false;
  const st = job.status;
  if (st !== "deleted" && !LEGACY_SKIPPED_STATUSES.has(st)) return false;
  const want = normalizeDeletedReasonCode(reason) || "";
  return deletedReasonGroupKey(job) === want;
}

function paintDeletedReasonEmptying(reasonKey) {
  const list = document.getElementById("job-list");
  if (!list) return;
  const want = String(reasonKey || "");
  list.querySelectorAll(".job-row.reason-header[data-reason-key]").forEach(header => {
    if ((header.getAttribute("data-reason-key") || "") !== want) return;
    const btn = header.querySelector(".empty-reason-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Emptying…";
      btn.setAttribute("aria-busy", "true");
    }
    const count = header.querySelector(".count");
    if (count) count.textContent = "…";
  });
}

function yieldForPaint() {
  return new Promise(resolve => {
    requestAnimationFrame(() => requestAnimationFrame(resolve));
  });
}

async function emptyDeletedReason(reason) {
  const reasonKey = normalizeDeletedReasonCode(reason) || "";
  if (HIDDEN_FROM_DELETED_UI_REASONS.has(reasonKey)) {
    alert("That category is permanent always-on prune noise and is not shown in Deleted.");
    return;
  }
  const label = deletedReasonGroupLabel(reasonKey);
  const matched = jobs.filter(j => jobMatchesEmptyDeletedReason(j, reasonKey));
  const total = deletedReasonGroupTotal(reasonKey);
  const n = total != null ? total : matched.length;
  if (!n) {
    alert(`No deleted jobs in “${label}”.`);
    return;
  }
  if (!confirm(
    `Permanently remove ${n} deleted job(s) in “${label}”? `
    + `URL tombstones stay so discovery will not re-add them.`
  )) return;
  const reasonBtns = Array.from(document.querySelectorAll(".empty-reason-btn"));
  reasonBtns.forEach(btn => { btn.disabled = true; });
  const emptyBtn = document.getElementById("empty-deleted-btn");
  if (emptyBtn) emptyBtn.disabled = true;
  paintDeletedReasonEmptying(reasonKey);
  await yieldForPaint();
  try {
    const { ok, data } = await apiPost(
      "/api/jobs/empty-deleted-reason",
      { reason: reasonKey },
      { failLabel: "Empty category" },
    );
    if (!ok) {
      render();
      return;
    }
    const purged = (data && typeof data.purged === "number") ? data.purged : 0;
    if (n > 0 && purged <= 0) {
      alert(`Empty “${label}” did not remove any rows (tombstones kept).`);
      render();
      return;
    }
    // Server purges the full category (not just loaded page rows).
    jobs = jobs.filter(j => !jobMatchesEmptyDeletedReason(j, reasonKey));
    if (deletedReasonCounts && typeof deletedReasonCounts === "object") {
      deletedReasonCounts = { ...deletedReasonCounts };
      delete deletedReasonCounts[reasonKey];
    }
    if (jobsListCounts && typeof jobsListCounts.deleted === "number") {
      jobsListCounts = {
        ...jobsListCounts,
        deleted: Math.max(0, jobsListCounts.deleted - purged),
      };
    }
    if (selectedId && !jobs.some(j => j.id === selectedId)) selectedId = null;
    invalidateJobsListCache();
    render();
    await poll();
  } finally {
    reasonBtns.forEach(btn => {
      btn.disabled = false;
      if ((btn.textContent || "") === "Emptying…") btn.textContent = "Empty";
      btn.removeAttribute("aria-busy");
    });
    if (emptyBtn) emptyBtn.disabled = false;
  }
}

/** Cached prune settings so Discovery re-renders keep checkbox state. */
const ALWAYS_ON_PRUNE_REASONS = [
  "stale_listing",
  "missing_url",
  "missing_jd",
];
const DEFAULT_PRUNE_REASONS = [
  "not_relevant",
  "stale_listing",
  "missing_url",
  "missing_jd",
  "closed_posting",
];
let pruneSettingsCache = {
  reasons: DEFAULT_PRUNE_REASONS.slice(),
  interval_s: 0,
};
let pruneFeedbackCache = "";

function pruneReasonChecked(code) {
  return (pruneSettingsCache.reasons || []).includes(code);
}

function buildDiscoveryPrunePanelHtml(wasOpen) {
  const interval = String(pruneSettingsCache.interval_s ?? 0);
  const opt = (code, label, title) => {
    const locked = ALWAYS_ON_PRUNE_REASONS.includes(code);
    const checked = (locked || pruneReasonChecked(code)) ? " checked" : "";
    const disabled = locked ? " disabled" : "";
    const lockedTitle = "Always on - permanently tombstoned (row stays in jobs.db; Discover/poll cannot remint).";
    const titleAttr = ` title="${escapeAttr(locked ? lockedTitle : (title || ""))}"`;
    return `<label class="prune-opt"${titleAttr}><input type="checkbox" data-prune-reason="${code}"${checked}${disabled} onchange="savePruneSettings()"><span>${escapeHtml(label)}${locked ? " (always on)" : ""}</span></label>`;
  };
  const intervalOpts = [
    [0, "Off"],
    [300, "5 min"],
    [900, "15 min"],
    [3600, "1 hour"],
    [86400, "Daily"],
  ].map(([v, lab]) =>
    `<option value="${v}"${String(v) === interval ? " selected" : ""}>${lab}</option>`
  ).join("");
  return `
      <div class="dp-prune-wrap${wasOpen ? " open" : ""}" id="dp-prune-wrap">
        <button type="button" class="dp-btn" id="dp-prune-toggle"
          aria-expanded="${wasOpen ? "true" : "false"}"
          aria-controls="dp-prune-panel"
          onclick="toggleDiscoveryPrune(event)">Prune</button>
        <div class="dp-prune-panel" id="dp-prune-panel" role="dialog" aria-label="Prune jobs">
          <div class="prune-head">
            <div class="pop-title">Prune discovered jobs</div>
            <p class="prune-desc">Move matching Open jobs to Deleted. Age (exact or ~ 15+ days), missing URL, and missing JD are always on. Clearance, YOE, citizenship, seniority, location, and employment type are Filters, not deletes. Duplicates stay on the dedup path.</p>
          </div>
          <div class="prune-rules">
            <div class="prune-group" role="group" aria-label="Catalog">
              <div class="prune-group-label">Catalog</div>
              ${opt("not_relevant", "Not AI/ML/data role", "Title/JD outside AI, ML, data science, or data engineering")}
              ${opt("stale_listing", "Posted over 15 days", "Exact date_posted, or the ~ fallback when no exact day, older than 15 days")}
              ${opt("missing_url", "No usable URL", "No http(s) apply or listing URL after the existing resolve path")}
              ${opt("missing_jd", "No job description", "Empty JD after backfill (plain text, jd_full, or description)")}
            </div>
            <div class="prune-group" role="group" aria-label="Listing health">
              <div class="prune-group-label">Listing health</div>
              ${opt("unresolved_apply_url", "Unresolved apply URL", "LinkedIn / aggregator still unresolved after apply-URL resolve — leave in Open by default")}
              ${opt("closed_posting", "Closed / dead apply URL", "HTTP-dead ATS / company careers — dead/404, closed/lever, closed/greenhouse, …")}
            </div>
          </div>
          <div class="prune-footer">
            <label class="prune-schedule">
              <span>Automatic sweep</span>
              <select id="prune-interval" onchange="savePruneSettings()" aria-label="Automatic prune interval">
                ${intervalOpts}
              </select>
            </label>
            <button type="button" class="prune-action" id="prune-now-btn" onclick="runPrune()">Prune</button>
            <div class="prune-feedback" id="prune-feedback" aria-live="polite">${escapeHtml(pruneFeedbackCache || "")}</div>
          </div>
        </div>
      </div>`;
}

function selectedPruneReasons() {
  const checked = Array.from(document.querySelectorAll("[data-prune-reason]:checked"))
    .map(el => el.dataset.pruneReason);
  return [...new Set([...checked, ...ALWAYS_ON_PRUNE_REASONS])];
}

async function loadPruneSettings() {
  try {
    const res = await fetch("/api/prune/settings");
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    pruneSettingsCache = {
      reasons: Array.isArray(data.reasons) ? data.reasons.slice() : DEFAULT_PRUNE_REASONS.slice(),
      interval_s: Number(data.interval_s ?? 0) || 0,
    };
    const enabled = new Set(pruneSettingsCache.reasons);
    document.querySelectorAll("[data-prune-reason]").forEach(el => {
      const code = el.dataset.pruneReason;
      el.checked = ALWAYS_ON_PRUNE_REASONS.includes(code) || enabled.has(code);
    });
    const interval = document.getElementById("prune-interval");
    if (interval) interval.value = String(pruneSettingsCache.interval_s);
  } catch (e) {
    const feedback = document.getElementById("prune-feedback");
    if (feedback) {
      feedback.style.color = "var(--red)";
      feedback.textContent = `Settings unavailable: ${e}`;
    }
    pruneFeedbackCache = `Settings unavailable: ${e}`;
  }
}

async function savePruneSettings() {
  const interval = Number(document.getElementById("prune-interval")?.value ?? 0);
  const reasons = selectedPruneReasons();
  const feedback = document.getElementById("prune-feedback");
  try {
    const res = await fetch("/api/prune/settings", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ reasons, interval_s: interval }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    pruneSettingsCache = {
      reasons: Array.isArray(data.reasons) ? data.reasons.slice() : reasons.slice(),
      interval_s: Number(data.interval_s ?? interval) || 0,
    };
    if (feedback) {
      feedback.style.color = "var(--text-dim)";
      feedback.textContent = "Schedule saved";
    }
    pruneFeedbackCache = "Schedule saved";
  } catch (e) {
    if (feedback) {
      feedback.style.color = "var(--red)";
      feedback.textContent = `Save failed: ${e}`;
    }
    pruneFeedbackCache = `Save failed: ${e}`;
  }
}

function formatPruneFeedback(data) {
  const moved = Number(data && data.moved) || 0;
  const byReason = (data && data.by_reason) || {};
  const parts = [];
  if (moved > 0) parts.push(`${moved} pruned`);
  const entries = Object.entries(byReason)
    .filter(([, n]) => Number(n) > 0)
    .sort((a, b) => (b[1] || 0) - (a[1] || 0));
  for (const [reason, n] of entries.slice(0, 8)) {
    const label = (DELETED_REASON_LABELS[reason] || {}).short || reason;
    parts.push(`${n} ${label}`);
  }
  const closed = data && data.closed_posting;
  if (closed && Number(closed.checked) > 0 && !entries.length) {
    parts.push(`${closed.checked} URLs checked`);
  }
  return parts.length ? parts.join(" · ") : "0 pruned";
}

function setPruneStatusBar(active, detail) {
  const bar = document.getElementById("status-bar");
  const text = document.getElementById("status-bar-text");
  const meta = document.getElementById("status-bar-meta");
  if (!bar || !text) return;
  if (active) {
    bar.classList.add("visible", "discovery");
    bar.classList.remove("activity-ready", "activity-active");
    text.textContent = "Pruning…";
    if (meta) meta.textContent = detail || "checking filters and dead links…";
    return;
  }
  if (!(discoveryState && discoveryState.running)) {
    bar.classList.remove("visible", "discovery");
  }
}

async function runResolveLinks() {
  const btn = document.getElementById("resolve-links-btn");
  const feedback = document.getElementById("resolve-links-feedback");
  if (discoveryState && discoveryState.running) {
    if (discoveryState.resolve_only || discoveryState.cleanup_only) return;
    alert("Can't resolve links while discovery is running.");
    return;
  }
  if (btn) btn.disabled = true;
  if (feedback) {
    feedback.style.color = "var(--text-dim)";
    feedback.textContent = "Starting resolve…";
  }
  try {
    const { ok, data } = await apiPost("/api/discover/resolve-links", {}, {
      failLabel: "Resolve links",
      alertOnError: true,
    });
    if (!ok) {
      if (feedback) {
        feedback.style.color = "var(--red)";
        feedback.textContent = (data && data.error) || "Resolve failed";
      }
      return;
    }
    if (data.discovery) discoveryState = data.discovery;
    syncDiscoverUI();
    await pollStatus();
    await poll();
  } catch (e) {
    if (feedback) {
      feedback.style.color = "var(--red)";
      feedback.textContent = `Resolve failed: ${e}`;
    }
  } finally {
    syncDiscoverUI();
  }
}

function formatResolveLinksFeedback(disc) {
  if (!disc) return "";
  const p = disc.progress || {};
  const considered = Number(p.resolve_considered ?? disc.resolve_total ?? 0);
  const upgraded = Number(p.resolve_upgraded ?? 0);
  const failed = Number(p.resolve_failed ?? 0);
  if (disc.running && disc.resolve_only) {
    const done = Number(p.resolve_done ?? disc.resolve_done ?? 0);
    const total = Number(p.resolve_total ?? disc.resolve_total ?? 0);
    if (total > 0) {
      return `Resolving… ${done}/${total}${upgraded ? ` · ${upgraded} upgraded` : ""}`;
    }
    return "Resolving LinkedIn/aggregator apply URLs…";
  }
  const summary = String(disc.last_summary || "");
  if (summary && /upgraded|unresolved apply|Resolve aborted/i.test(summary)) {
    return summary;
  }
  if (considered > 0 || upgraded > 0) {
    const parts = [`${upgraded} upgraded / ${considered} considered`];
    if (failed > 0) parts.push(`${failed} errors`);
    return parts.join(" · ");
  }
  return "";
}

async function runCleanup() {
  const btn = document.getElementById("cleanup-btn");
  const feedback = document.getElementById("resolve-links-feedback");
  if (discoveryState && discoveryState.running && discoveryState.cleanup_only) {
    return;
  }
  if (btn) btn.disabled = true;
  if (feedback) {
    feedback.style.color = "var(--text-dim)";
    const willQueue = !!(discoveryState && discoveryState.running && !discoveryState.cleanup_only);
    feedback.textContent = willQueue
      ? "Queuing cleanup until Discover finishes…"
      : "Starting cleanup…";
  }
  try {
    const { ok, data } = await apiPost("/api/discover/cleanup", {}, {
      failLabel: "Cleanup",
      alertOnError: true,
    });
    if (!ok) {
      if (feedback) {
        feedback.style.color = "var(--red)";
        feedback.textContent = (data && data.error) || "Cleanup failed";
      }
      return;
    }
    if (data.discovery) discoveryState = data.discovery;
    if (feedback && data.queued) {
      feedback.style.color = "var(--text-dim)";
      feedback.textContent = "Cleanup queued — starts after Discover finishes";
    }
    syncDiscoverUI();
    await pollStatus();
    await poll();
  } catch (e) {
    if (feedback) {
      feedback.style.color = "var(--red)";
      feedback.textContent = `Cleanup failed: ${e}`;
    }
  } finally {
    syncDiscoverUI();
  }
}

function formatCleanupFeedback(disc) {
  if (!disc) return "";
  if (disc.cleanup_pending && !(disc.running && disc.cleanup_only)) {
    return "Cleanup queued — waiting for Discover…";
  }
  if (disc.running && disc.cleanup_only) {
    const label = disc.phase_label || "Cleaning up…";
    return label.endsWith("…") ? label : `${label}…`;
  }
  const summary = String(disc.last_summary || "");
  if (/already clean|cleanup finished/i.test(summary)) return summary;
  return "";
}

async function runPrune() {
  const button = document.getElementById("prune-now-btn");
  const feedback = document.getElementById("prune-feedback");
  if (button) button.disabled = true;
  if (feedback) {
    feedback.style.color = "var(--text-dim)";
    feedback.textContent = "Pruning…";
  }
  setPruneStatusBar(true, "filters + dead/404 link checks…");
  try {
    const reasons = selectedPruneReasons();
    const res = await fetch("/api/prune", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ reasons }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    if (feedback) {
      feedback.style.color = "var(--green)";
      feedback.textContent = formatPruneFeedback(data);
    }
    pruneFeedbackCache = formatPruneFeedback(data);
    await poll();
  } catch (e) {
    if (feedback) {
      feedback.style.color = "var(--red)";
      feedback.textContent = `Prune failed: ${e}`;
    }
    pruneFeedbackCache = `Prune failed: ${e}`;
  } finally {
    setPruneStatusBar(false);
    if (button) button.disabled = false;
  }
}

async function abortDiscoverSource(sourceId) {
  if (!sourceId) return;
  const { data: d } = await apiPost("/api/discover/abort", { source_id: sourceId }, { failLabel: "Abort source" });
  if (d.discovery) discoveryState = d.discovery;
  syncDiscoverUI();
  await pollStatus();
}

async function addJobByUrl() {
  const input = document.getElementById("add-job-url");
  const url = input.value.trim();
  if (!url) return;
  const res = await fetch("/api/jobs/add", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(data.error || "Could not add job.");
    return;
  }
  input.value = "";
  setAddJobPopoverOpen(false);
  await poll();
  selectJob(data.id);
}

async function runDiscover(fresh = false) {
  if (discoveryState && discoveryState.running) {
    // Cleanup yields to Discover (server preempts + requeues). Resolve blocks.
    if (discoveryState.resolve_only) {
      alert("Can't start discovery while resolve is running.");
      return;
    }
    if (!discoveryState.cleanup_only) return;
  }
  // Prefer server-persisted toggles; avoid localStorage overwriting after seed.
  await syncDiscoverySourcesFromStatus(discoveryState || {});
  const sources = enabledDiscoverySourceIds();
  if (!sources.length) {
    alert("Enable at least one discovery source in Settings.");
    return;
  }
  if (fresh && !confirm("Start a fresh discovery pass? Clears the incomplete checkpoint; still skips URLs already in jobs.json.")) {
    return;
  }
  const atsMode = (discoveryState && discoveryState.ats_fetch_mode)
    || (discoveryState && discoveryState.ats_hot_mode === false ? "full" : "hot");
  const res = await fetch("/api/discover", {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify({
      sources,
      fresh: !!fresh,
      source_days: (discoveryState && discoveryState.source_days) || {},
      default_days: (discoveryState && discoveryState.default_days) ?? null,
      discover_us: getEnabledRegions().includes("us"),
      discover_india: getEnabledRegions().includes("india"),
      discover_sources: loadDiscoverySourceSettings(),
      ats_fetch_mode: atsMode === "full" ? "full" : "hot",
    }),
  });
  if (redirectToLoginIfUnauthorized(res)) return;
  const d = await res.json().catch(() => ({}));
  if (res.status === 409) {
    alert(d.error || "Can't run discovery - it's already running.");
  } else if (res.status === 400) {
    alert(d.error || "Enable at least one discovery source.");
  }
  if (d.discovery) discoveryState = d.discovery;
  updateEnabledRegionsFromDiscovery(discoveryState);
  syncDiscoverUI();
  updateDiscoveryChip();
  syncPollTimers(true);
  if (mainView === "discovery") ensureDiscoveryPipeline();
  await loadContinuousPoll();
  await pollStatus();
  await poll();
}

function toggleDiscoveryRun() {
  // UI-031: explicit start vs abort (same handler; distinct labels in syncDiscoverUI).
  // Cleanup yields to Discover — click starts (server preempts), does not abort cleanup
  // via this button (use Abort cleanup for that).
  if (discoveryState && discoveryState.running) {
    if (discoveryState.cleanup_only) {
      runDiscover();
      return;
    }
    if (discoveryState.resolve_only) {
      return;
    }
    abortDiscover();
  } else {
    runDiscover();
  }
}

async function abortDiscover() {
  // Second Abort while already aborting: force-clear stuck abort (e.g. mid-prune).
  const force = !!(discoveryState && discoveryState.abort_requested);
  const { data: d } = await apiPost(
    "/api/discover/abort",
    { all: true, force },
    { alertOnError: false },
  );
  if (d.discovery) discoveryState = d.discovery;
  syncDiscoverUI();
  await pollStatus();
}

let discoveryState = null;
let cronState = null;
let continuousPollState = { running: false };
/** Last /api/continuous-poll/activity payload (POLL hover panel). */
let continuousPollActivity = null;
let continuousPollSources = { enabled: {}, sources: [] };
let _continuousPollActivityTimer = null;
const CONTINUOUS_POLL_ACTIVITY_MS = 10000;
const CONTINUOUS_POLL_ACTIVITY_MS_IDLE = 30000;
let lastRuntimeJSON = null;
let lastDiscoveryRunning = null;

function sourceStatusLabel(s) {
  return ({ pending: "pending", collecting: "collecting", completed: "done",
    merged: "merged", stopped: "stopped", failed: "failed", skipped: "off" })[s] || s || "pending";
}

function formatDiscoverAge(iso) {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  const ms = Date.now() - t;
  if (ms < 0) return null;
  const mins = Math.floor(ms / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 48) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

function formatDiscoverWhen(iso) {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  try {
    return d.toLocaleString(undefined, {
      month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    });
  } catch (_) {
    return formatDiscoverAge(iso);
  }
}

function lastDiscoverRunLabel(disc) {
  if (!disc) return null;
  const outcome = disc.last_outcome
    || (disc.resume_available ? "interrupted"
      : (disc.ok === true ? "success" : (disc.ok === false ? "failed" : null)));
  if (!outcome && !disc.last_finished_at && !disc.finished_at) return null;
  const when = formatDiscoverWhen(disc.last_finished_at || disc.finished_at)
    || formatDiscoverAge(disc.last_finished_at || disc.finished_at);
  const parts = [`Last run: ${outcome || "unknown"}`];
  if (when) parts.push(when);
  if (disc.last_summary) parts.push(disc.last_summary);
  else if (disc.last_jobs_added != null && disc.last_jobs_added !== "") {
    const n = Number(disc.last_jobs_added);
    if (!Number.isNaN(n)) parts.push(n ? `+${n} jobs` : "+0 jobs");
  }
  if (disc.resume_available && outcome !== "interrupted") {
    parts.push("will continue");
  }
  return parts.join(" · ");
}

/** Jobs added to Open from discovery: live while running, last run total when idle. */
function discoveryLastOutcome(disc) {
  if (!disc) return null;
  return disc.last_outcome
    || (disc.resume_available ? "interrupted"
      : (disc.ok === true ? "success" : (disc.ok === false ? "failed" : null)));
}

function discoveryPipelineActive(disc) {
  if (!disc) return false;
  if (disc.running) return true;
  const phase = String(disc.phase || "").toLowerCase();
  return phase === "completing" || phase === "resuming";
}

function discoveryRunIncomplete(disc) {
  if (!disc || discoveryPipelineActive(disc)) return false;
  const outcome = discoveryLastOutcome(disc);
  if (outcome === "success") return false;
  if (outcome) return true;
  if (disc.resume_available) return true;
  return disc.ok === false;
}

function discoveryJobsAddedCount(disc) {
  if (!disc || typeof disc !== "object") return null;
  const prog = disc.progress || {};
  if (discoveryPipelineActive(disc)) {
    const live = Number(prog.added);
    return Number.isNaN(live) || live < 0 ? 0 : live;
  }
  const outcome = discoveryLastOutcome(disc);
  const incomplete = discoveryRunIncomplete(disc);
  if (incomplete) {
    const raw = disc.last_successful_jobs_added;
    if (raw != null && raw !== "") {
      const n = Number(raw);
      if (!Number.isNaN(n) && n >= 0) return n;
    }
    return null;
  }
  if (outcome === "success" || disc.ok === true) {
    const raw = disc.last_jobs_added ?? disc.last_successful_jobs_added;
    if (raw != null && raw !== "") {
      const n = Number(raw);
      if (!Number.isNaN(n) && n >= 0) return n;
    }
    return null;
  }
  return null;
}

/** America/New_York calendar date YYYY-MM-DD for an instant (ISO string or Date). */
function etCalendarDateKey(value) {
  let d = value;
  if (typeof value === "string") d = new Date(value);
  if (!(d instanceof Date) || Number.isNaN(d.getTime())) return null;
  try {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/New_York",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(d);
  } catch (_) {
    return null;
  }
}

/** First successful Open merge stamp — mirrors stats_aggregate._ingest_at. */
function jobIngestIso(job) {
  if (!job || typeof job !== "object") return "";
  return String(job.created_at || job.discovered_at || job.first_seen || "");
}

/**
 * Open-queue jobs first-ingested today (ET). Same definition as
 * stats_aggregate.count_open_pulled_today / /api/stats open_pulled_today.
 */
let _openEmployerLastFetch = 0;
const OPEN_EMPLOYER_FETCH_MS = 60_000;

function pctEmployer(n) {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return `${Number(n).toFixed(1)}%`;
}

let _openEmployerHideTimer = null;
let _openEmployerShowTimer = null;
const OPEN_EMPLOYER_POP_HIDE_MS = 180;
const OPEN_EMPLOYER_POP_SHOW_MS = 120;

function openEmployerAnchor() {
  return document.querySelector('#mission-stats .mstat[data-queue="open"]');
}

function setOpenEmployerPopoverShow(show) {
  const anchor = openEmployerAnchor();
  if (!anchor || isGuestRole()) return;
  anchor.classList.toggle("open-employer-show", !!show);
  if (show) {
    try { refreshOpenEmployerPanel(true); } catch (_) { /* hover */ }
  }
}

function clearOpenEmployerPopoverTimers() {
  if (_openEmployerShowTimer != null) {
    clearTimeout(_openEmployerShowTimer);
    _openEmployerShowTimer = null;
  }
  if (_openEmployerHideTimer != null) {
    clearTimeout(_openEmployerHideTimer);
    _openEmployerHideTimer = null;
  }
}

function scheduleOpenEmployerPopoverHide() {
  if (_openEmployerHideTimer != null) {
    clearTimeout(_openEmployerHideTimer);
  }
  _openEmployerHideTimer = setTimeout(() => {
    _openEmployerHideTimer = null;
    const anchor = openEmployerAnchor();
    const pop = document.getElementById("open-employer-popover");
    if (anchor?.matches(":hover") || pop?.matches(":hover") || anchor?.matches(":focus-within")) return;
    setOpenEmployerPopoverShow(false);
  }, OPEN_EMPLOYER_POP_HIDE_MS);
}

function bindOpenEmployerPopover() {
  const anchor = openEmployerAnchor();
  const pop = document.getElementById("open-employer-popover");
  if (!anchor || !pop) return;
  const onEnter = () => {
    if (isGuestRole()) return;
    if (_openEmployerHideTimer != null) {
      clearTimeout(_openEmployerHideTimer);
      _openEmployerHideTimer = null;
    }
    if (anchor.classList.contains("open-employer-show")) {
      try { refreshOpenEmployerPanel(false); } catch (_) { /* hover */ }
      return;
    }
    if (_openEmployerShowTimer != null) return;
    _openEmployerShowTimer = setTimeout(() => {
      _openEmployerShowTimer = null;
      setOpenEmployerPopoverShow(true);
    }, OPEN_EMPLOYER_POP_SHOW_MS);
  };
  const onLeave = () => {
    if (_openEmployerShowTimer != null) {
      clearTimeout(_openEmployerShowTimer);
      _openEmployerShowTimer = null;
    }
    scheduleOpenEmployerPopoverHide();
  };
  anchor.addEventListener("mouseenter", onEnter);
  anchor.addEventListener("mouseleave", onLeave);
  anchor.addEventListener("focusin", onEnter);
  anchor.addEventListener("focusout", (e) => {
    if (e.relatedTarget && anchor.contains(e.relatedTarget)) return;
    scheduleOpenEmployerPopoverHide();
  });
  pop.addEventListener("mouseenter", onEnter);
  pop.addEventListener("mouseleave", onLeave);
  pop.addEventListener("click", (e) => e.stopPropagation());
  pop.addEventListener("mousedown", (e) => e.stopPropagation());
}

function renderOpenEmployerPanel(data) {
  const alertEl = document.getElementById("open-employer-alert");
  const summaryEl = document.getElementById("open-employer-summary");
  const listEl = document.getElementById("open-employer-top");
  const detailsEl = document.getElementById("open-employer-details");
  if (!summaryEl || !listEl) return;
  if (!data || typeof data !== "object") {
    summaryEl.textContent = "—";
    listEl.innerHTML = "";
    if (detailsEl) detailsEl.hidden = true;
    if (alertEl) {
      alertEl.hidden = true;
      alertEl.textContent = "";
    }
    return;
  }
  const n = Number(data.n_open) || 0;
  const label = data.label ? String(data.label) : "n/a";
  summaryEl.textContent = `${n} open · HHI ${data.hhi != null ? data.hhi : "—"} · ${label}`;
  if (alertEl) {
    if (data.alert) {
      const lead = data.top && data.top[0] ? `${data.top[0].name} (${pctEmployer(data.top[0].pct)})` : "";
      const reasons = Array.isArray(data.alert_reasons) ? data.alert_reasons.join(", ") : "";
      alertEl.hidden = false;
      alertEl.textContent =
        `Open queue is concentrated (${reasons}). Top employer: ${lead}. `
        + `Top-10 share ${pctEmployer(data.top10_pct)}; HHI ${data.hhi ?? "—"}. `
        + "Consider diversifying discovery sources.";
    } else {
      alertEl.hidden = true;
      alertEl.textContent = "";
    }
  }
  const rows = Array.isArray(data.top) ? data.top.slice(0, 10) : [];
  listEl.innerHTML = rows
    .map((row) => `<li><b>${escapeHtml(row.name)}</b> ${row.count} (${pctEmployer(row.pct)})</li>`)
    .join("");
  if (detailsEl) detailsEl.hidden = rows.length === 0;
}

async function refreshOpenEmployerPanel(force) {
  if (!document.getElementById("open-employer-summary") || !_pollEverSucceeded) return;
  const now = Date.now();
  if (!force && now - _openEmployerLastFetch < OPEN_EMPLOYER_FETCH_MS) return;
  _openEmployerLastFetch = now;
  try {
    const res = await fetch("/api/open-employers", { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) return;
    renderOpenEmployerPanel(await res.json());
  } catch (_) { /* offline / guest */ }
}

function countOpenPulledToday(jobList, now) {
  const today = etCalendarDateKey(now || new Date());
  if (!today || !Array.isArray(jobList)) return 0;
  let n = 0;
  for (const j of jobList) {
    if (!j || j.status === "deleted" || LEGACY_SKIPPED_STATUSES.has(j.status)) continue;
    if (queueBucket(j.status) !== "open") continue;
    if (isNeedsUrlListing(j)) continue;
    if (typeof isHiddenUntouchedListing === "function" && isHiddenUntouchedListing(j)) continue;
    const iso = jobIngestIso(j);
    if (!iso) continue;
    if (etCalendarDateKey(iso) === today) n += 1;
  }
  return n;
}

/** Compact Coverage chip primary value: `ON · +42`. */
function formatCoverageChipPrimary(base, pulledToday) {
  const n = Number(pulledToday);
  if (Number.isNaN(n) || n < 0) return String(base);
  return `${base} · +${n}`;
}

/** Phone queue chips are count-then-label, same shape as Open (`8100` / Open). */
function coverageChipFace(base, pulledToday) {
  const phone = typeof isMobileLayout === "function" && isMobileLayout();
  if (!phone) return formatCoverageChipPrimary(base, pulledToday);
  const n = Number(pulledToday);
  const plus = (!Number.isNaN(n) && n >= 0) ? `+${n}` : "";
  const token = String(base || "");
  if (token === "ON" || token === "OFF") return plus || token;
  return token || plus;
}

function syncQueueChipFade() {
  const el = document.getElementById("mission-stats");
  if (!el) return;
  const phone = typeof isMobileLayout === "function" && isMobileLayout();
  const more = phone && (el.scrollWidth - el.clientWidth - el.scrollLeft > 8);
  el.classList.toggle("chip-overflow", !!more);
}

function updateDiscoveryChip() {
  const disc = discoveryState;
  const discEl = document.getElementById("stat-discovery");
  const discChip = document.getElementById("stat-discovery-chip");
  if (!discEl || !discChip) return;
  const labelEl = discChip.querySelector(".l");
  const pulledToday = (typeof jobs !== "undefined" && Array.isArray(jobs))
    ? countOpenPulledToday(jobs)
    : 0;
  const todaySuffix = ` · +${pulledToday} today (ET)`;

  // Merge mode: DISCOVERY "—" is confusing — show coverage / catch-up instead.
  const mergeOn = !(continuousPollState && continuousPollState.independent_discover_allowed === true);
  if (mergeOn) {
    const catchup = !!(continuousPollState && continuousPollState.catchup);
    const pollOn = !!(continuousPollState && (
      continuousPollState.user_poll_enabled === true
      || continuousPollState.running
      || continuousPollState.catchup
    ));
    const catchupDays = continuousPollState && continuousPollState.catchup_lookback_days != null
      ? Number(continuousPollState.catchup_lookback_days) : null;
    const gapH = continuousPollState && continuousPollState.gap_hours != null
      ? Number(continuousPollState.gap_hours) : null;
    const orchState = (continuousPollState && continuousPollState.orchestrator_state) || "";
    discChip.classList.toggle("running", catchup || !!(disc && disc.running));
    discChip.classList.toggle("incomplete", false);
    discChip.setAttribute("aria-busy", catchup ? "true" : "false");
    if (labelEl) labelEl.textContent = catchup ? "Catch-up" : "Coverage";
    if (catchup) {
      const base = (catchupDays != null && !Number.isNaN(catchupDays))
        ? `${catchupDays}d`
        : "…";
      discEl.textContent = coverageChipFace(base, pulledToday);
      let title = "Coverage catch-up running";
      if (gapH != null && !Number.isNaN(gapH)) title += ` · off ${gapH.toFixed(1)}h`;
      if (catchupDays != null && !Number.isNaN(catchupDays)) title += ` · ${catchupDays}d lookback`;
      title += " — lean poll starts after";
      title += todaySuffix;
      discChip.title = title;
    } else if (pollOn || orchState === "polling") {
      discEl.textContent = coverageChipFace("ON", pulledToday);
      discChip.title = "Coverage ON — lean continuous poll (catch-up on enable after downtime)"
        + todaySuffix;
    } else {
      discEl.textContent = coverageChipFace("OFF", pulledToday);
      discChip.title = "Coverage OFF — turn CONTINUOUS on for catch-up + lean poll"
        + todaySuffix;
    }
    if (typeof syncQueueChipFade === "function") {
      requestAnimationFrame(syncQueueChipFade);
    }
    return;
  }

  if (labelEl) labelEl.textContent = "Discovery";
  const running = discoveryPipelineActive(disc);
  const incomplete = !running && discoveryRunIncomplete(disc);
  const count = discoveryJobsAddedCount(disc);
  const prog = (disc && disc.progress) || {};
  const activeSources = Number(prog.sources_active) || 0;
  // While running: show live added count; pulse green even at 0.
  if (running) {
    discEl.textContent = count != null ? String(count) : "0";
  } else {
    discEl.textContent = count != null ? String(count) : "—";
  }
  discChip.classList.toggle("running", running);
  discChip.classList.toggle("incomplete", incomplete);
  discChip.setAttribute("aria-busy", running ? "true" : "false");

  let title;
  if (running) {
    title = `Discovery running — ${count != null ? count : 0} added to Open so far`;
    if (activeSources > 0) title += ` · ${activeSources} source${activeSources === 1 ? "" : "s"} collecting`;
    if (disc && disc.phase_label) title += ` · ${disc.phase_label}`;
    else if (prog.detail) title += ` · ${prog.detail}`;
  } else if (incomplete && count != null) {
    title = `Last successful run added ${count} job${count === 1 ? "" : "s"} to Open · current run incomplete — continues on reopen or Discover`;
    const when = formatDiscoverWhen(disc.last_finished_at || disc.finished_at)
      || formatDiscoverAge(disc.last_finished_at || disc.finished_at);
    if (when) title += ` · ${when}`;
  } else if (incomplete) {
    title = "Current discovery run incomplete — auto-resumes on reopen, or click Discover to continue";
  } else if (count != null) {
    title = count > 0
      ? `Last discovery run added ${count} job${count === 1 ? "" : "s"} to Open`
      : "Last discovery run finished — no new jobs added to Open";
    const when = formatDiscoverWhen(disc.last_finished_at || disc.finished_at)
      || formatDiscoverAge(disc.last_finished_at || disc.finished_at);
    if (when) title += ` · ${when}`;
  } else {
    title = "Discovery — jobs added to Open on last successful run";
  }
  discChip.title = title + todaySuffix;
  if (typeof syncQueueChipFade === "function") {
    requestAnimationFrame(syncQueueChipFade);
  }
}

function discoveryRunSlotEl() {
  return document.querySelector("#discovery-pipeline-root [data-dp='run-slot']");
}

function renderDiscoverPopover(disc) {
  const runSlot = discoveryRunSlotEl();
  if (!runSlot) return;

  const enabledMap = loadDiscoverySourceSettings();
  const runSources = (disc && disc.sources) || [];
  const byId = Object.fromEntries(runSources.map(s => [s.id, s]));
  const catalog = mergedDiscoverySourceCatalog(disc);
  const running = discoveryPipelineActive(disc);
  const resolveOnly = !!(disc && disc.resolve_only);
  const cleanupOnly = !!(disc && disc.cleanup_only);
  const discoverRunning = running && !resolveOnly && !cleanupOnly;
  const hasRun = runSources.length > 0;
  const settingsWasOpen = !!runSlot.querySelector(".dp-settings-wrap.open");
  const pruneWasOpen = !!runSlot.querySelector(".dp-prune-wrap.open");
  const pollOn = !!(continuousPollState && (
    continuousPollState.user_poll_enabled === true
    || continuousPollState.running
    || continuousPollState.catchup
  ));
  const pollCatchup = !!(continuousPollState && continuousPollState.catchup);
  const pollPaused = !!(continuousPollState && continuousPollState.paused_for_discovery)
    || !!(discoveryState && discoveryState.running && !pollOn && !pollCatchup);
  const pollWillRestore = !!(continuousPollState && continuousPollState.restore_after_discovery);
  // Default: hide independent Discover (merge ON) until status says otherwise.
  const mergeOn = !(continuousPollState && continuousPollState.independent_discover_allowed === true);
  // Merge coverage hides Discover/Fresh — never show "Incomplete — click Discover…".
  const incompleteCta = (text) => {
    const s = String(text || "");
    return /incomplete/i.test(s) || /click discover/i.test(s) || /auto-resum/i.test(s);
  };
  let phase;
  if (running) {
    phase = disc.phase_label || (cleanupOnly
      ? "Cleaning up…"
      : (resolveOnly
        ? "Resolving apply links…"
        : (disc.resumed ? "Continuing previous run…" : "Discovering…")));
  } else if (disc && disc.resume_available && !mergeOn) {
    phase = disc.error || "Incomplete — continue";
  } else if (hasRun) {
    if (disc.ok === true) {
      phase = discoveryJobsAddedCount(disc) === 0
        ? "Completed — no new jobs"
        : "Completed";
    } else {
      const err = disc.error || "Finished";
      phase = (mergeOn && incompleteCta(err)) ? "Ready" : err;
    }
  } else {
    phase = "Ready";
  }
  const lastRun = lastDiscoverRunLabel(disc);
  const atsMode = (disc && disc.ats_fetch_mode)
    || (disc && disc.ats_hot_mode === false ? "full" : "hot");
  const atsIsHot = atsMode !== "full";
  const atsModeBlock = `<div class="discover-ats-mode">
    <div class="pop-title" style="margin-bottom:6px">ATS fetch mode</div>
    <div class="ats-mode-toggle" role="group" aria-label="ATS fetch mode">
      <button type="button" class="ats-mode-btn${atsIsHot ? " active" : ""}"
        onclick="saveAtsFetchMode('hot')" ${running ? "disabled" : ""}
        title="Allowlist ∪ URL seeds only — fast daily delta">HOT</button>
      <button type="button" class="ats-mode-btn${!atsIsHot ? " active" : ""}"
        onclick="saveAtsFetchMode('full')" ${running ? "disabled" : ""}
        title="Full ATS registry crawl (COLD / slower)">Full</button>
    </div>
    <div class="pop-hint">${atsIsHot
      ? "HOT: allowlist + URL seeds only."
      : "Full: whole ATS registry (slower)."}</div>
  </div>
  <div class="pop-sep" style="border-top:1px solid var(--border);margin:10px 0"></div>`;
  const gapH = continuousPollState && continuousPollState.gap_hours != null
    ? Number(continuousPollState.gap_hours) : null;
  const catchupDays = continuousPollState && continuousPollState.catchup_lookback_days != null
    ? Number(continuousPollState.catchup_lookback_days) : null;
  const pollHint = pollCatchup
    ? (`Catch-up running`
      + (gapH != null ? ` (off ${gapH.toFixed(1)}h` : "")
      + (catchupDays != null ? (gapH != null ? `, ${catchupDays}d lookback)` : ` ${catchupDays}d lookback`) : (gapH != null ? ")" : ""))
      + " — lean poll starts after.")
    : (pollPaused
    ? (pollWillRestore
      ? "Paused while coverage catch-up runs — continuous poll will resume when it finishes."
      : "Paused while coverage catch-up runs — continuous poll stays off until it finishes.")
    : (pollOn
      ? "Coverage ON — lean continuous poll (catch-up on enable after downtime)."
      : "Off — turn ON for catch-up + lean continuous coverage."));
  const reqTotal = continuousPollActivity && continuousPollActivity.request_count_total != null
    ? Number(continuousPollActivity.request_count_total)
    : null;
  const req10m = continuousPollActivity && continuousPollActivity.request_count_10m != null
    ? Number(continuousPollActivity.request_count_10m)
    : null;
  const reqCountsText = (reqTotal != null || req10m != null)
    ? `req ${reqTotal != null ? reqTotal : "—"} · ${req10m != null ? req10m : "—"}/10m`
    : "req —";
  // Continuous toggle lives on the toolbar row (not buried in Settings).
  const continuousLabel = pollCatchup
    ? "CATCHING UP"
    : (pollPaused && !pollOn ? "PAUSED" : "POLL");
  const continuousToolbar = `
    <label class="ios-switch dp-continuous-switch" title="${escapeAttr(pollHint)}">
      <input type="checkbox" id="continuous-poll-toggle" ${pollOn || pollCatchup ? "checked" : ""}
        ${pollPaused && !pollCatchup ? "disabled" : ""}
        onchange="toggleContinuousPoll()" aria-label="Coverage poll">
      <span class="ios-switch-track" aria-hidden="true"><span class="ios-switch-knob"></span></span>
      <span id="continuous-poll-label" class="${pollOn || pollCatchup ? "poll-on" : "poll-off"}">${continuousLabel}</span>
    </label>
    <span class="dp-poll-req-counts" id="continuous-poll-req-counts"
      title="Outbound HTTP requests (all sources): total · last 10 minutes">${escapeHtml(reqCountsText)}</span>`;
  const cronOn = !!(cronState && cronState.enabled);
  const cronHm = (cronState && cronState.hm) || "09:00";
  const cronHint = (cronState && cronState.hint) || "Daily coverage via CONTINUOUS (catch-up + lean poll).";
  const cronBlock = `<div class="discover-cron-block">
    <div class="pop-title" style="margin-bottom:6px">Scheduled coverage</div>
    <label class="cron-toggle" style="display:flex;align-items:center;gap:8px;margin-bottom:8px">
      <input type="checkbox" id="cron-toggle" ${cronOn ? "checked" : ""} onchange="toggleCron()">
      <span id="cron-label" class="${cronOn ? "cron-on" : "cron-off"}">${cronOn ? "Cron ON" : "Cron OFF"}</span>
    </label>
    <label class="cron-time-row" style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
      <span>Run at</span>
      <input type="time" id="cron-time" value="${escapeHtml(cronHm)}" step="60">
      <button type="button" class="primary" onclick="saveCronSchedule()">Save</button>
    </label>
    <div class="pop-hint" id="cron-hint">${escapeHtml(cronHint)}</div>
  </div>
  <div class="pop-sep" style="border-top:1px solid var(--border);margin:10px 0"></div>`;
  const regs = getEnabledRegions();
  const usOn = regs.includes("us");
  const indiaOn = regs.includes("india");
  const regionBlock = `<div class="discover-region-block">
    <div class="pop-title" style="margin-bottom:6px">Regions</div>
    <label class="region-toggle" style="display:flex;align-items:center;gap:8px;margin-bottom:4px">
      <input type="checkbox" id="region-us-toggle" ${usOn ? "checked" : ""}
        onchange="toggleDiscoverRegion('us', this.checked)" ${running ? "disabled" : ""}>
      <span>US</span>
    </label>
    <label class="region-toggle" style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
      <input type="checkbox" id="region-india-toggle" ${indiaOn ? "checked" : ""}
        onchange="toggleDiscoverRegion('india', this.checked)" ${running ? "disabled" : ""}>
      <span>India</span>
    </label>
  </div>
  <div class="pop-sep" style="border-top:1px solid var(--border);margin:10px 0"></div>`;
  const adaptiveDays = clampSourceDays(
    Number(disc?.adaptive_recency_days || disc?.builtin_days_since_updated || 7), 7
  );
  const blanketRaw = disc?.default_days;
  const blanketPinned = blanketRaw != null && blanketRaw !== "";
  const blanketVal = blanketPinned ? clampSourceDays(blanketRaw) : "auto";
  const blanketHint = blanketPinned
    ? `Indeed, LinkedIn, Built In, Expresskaam, Adzuna (scout hours = days×24).`
    : `Adaptive ~${adaptiveDays}d (floor 7, cap 10).`;
  const recencyBlock = `<div class="discover-recency-block">
    <div class="pop-title" style="margin-bottom:6px">Look back</div>
    <label class="recency-blanket-row" style="display:flex;align-items:center;gap:8px;margin-bottom:6px">
      <select id="discover-default-days" class="src-days src-days-blanket"
        title="Blanket lookback for date-filterable sources"
        onchange="saveDefaultDaysSetting(this.value)"
        ${running ? "disabled" : ""}>${sourceDaysSelectOptions(blanketVal, {
          includeAuto: true,
          autoLabel: `Adaptive (~${adaptiveDays}d)`,
        })}</select>
    </label>
    <div class="pop-hint">${escapeHtml(blanketHint)}</div>
  </div>
  <div class="pop-sep" style="border-top:1px solid var(--border);margin:10px 0"></div>`;
  // Settings: enable/disable only — live counts live on the diagram.
  const rows = catalog.map(c => {
    const indiaOnly = !!c.india_only || isIndiaOnlySource(c.id);
    const forcedOff = indiaOnly && !indiaOn;
    const on = !forcedOff && enabledMap[c.id] !== false;
    const live = byId[c.id];
    let st = forcedOff ? "skipped" : (live ? (live.status || "pending") : (on ? "idle" : "skipped"));
    const detail = forcedOff ? "India off" : (!on ? "Off" : "");
    const srcDomId = `disc-src-${c.id}`;
    return `<div class="discover-src-opt ${on ? "src-on" : "src-off"} ${forcedOff ? "src-forced-off" : ""} ${escapeHtml(st)}">
      <input type="checkbox" id="${escapeHtml(srcDomId)}" class="src-check" data-source-id="${escapeHtml(c.id)}" ${on ? "checked" : ""}
        ${forcedOff ? "disabled" : ""}
        onchange="toggleDiscoverySource(this.dataset.sourceId, this.checked)">
      <label class="src-main" for="${escapeHtml(srcDomId)}">
        <span class="src-label ${on ? "src-on" : "src-off"}">${escapeHtml(c.label || c.id)}${indiaOnly ? " <span class=\"src-tag\">IN</span>" : ""}</span>
        ${detail ? `<span class="src-detail">${escapeHtml(detail)}</span>` : ""}
      </label>
    </div>`;
  }).join("");

  const pollLive = (continuousPollSources && Array.isArray(continuousPollSources.sources))
    ? continuousPollSources.sources
    : [];
  const pollById = Object.fromEntries(pollLive.filter(s => s && s.id).map(s => [s.id, s]));
  const pollCatalog = mergedDiscoverySourceCatalog(disc).map(c => {
    const live = pollById[c.id];
    const kind = live && live.kind
      ? live.kind
      : (isIndiaOnlySource(c.id) ? "india" : ((c.id === "indeed" || c.id === "linkedin") ? "scout" : (c.lane === "ats" ? "ats" : "feed")));
    return {
      id: c.id,
      label: (live && live.label) || c.label || c.id,
      enabled: live ? live.enabled !== false : defaultPollSourceEnabled(c.id),
      kind,
      available: live && typeof live.available === "boolean"
        ? live.available
        : !(isIndiaOnlySource(c.id) && !indiaOn),
    };
  });
  const pollRows = pollCatalog.map(c => {
    const indiaOnly = c.kind === "india" || isIndiaOnlySource(c.id);
    const forcedOff = indiaOnly && !indiaOn;
    const on = !forcedOff && c.enabled !== false;
    const tag = indiaOnly ? " <span class=\"src-tag\">IN</span>" : (c.kind === "scout" ? " <span class=\"src-tag\">Scout</span>" : "");
    return `<div class="poll-src-row${forcedOff ? " src-forced-off" : ""}">
      <span class="poll-src-name">${escapeHtml(c.label || c.id)}${tag}</span>
      <label class="ios-switch poll-src-switch" title="${forcedOff ? "India region off" : (on ? "Polling on" : "Polling off")}">
        <input type="checkbox" data-poll-source="${escapeHtml(c.id)}" ${on ? "checked" : ""}
          ${forcedOff ? "disabled" : ""}
          onchange="togglePollSource(this.dataset.pollSource, this.checked)"
          aria-label="${escapeAttr((c.label || c.id) + " polling")}">
        <span class="ios-switch-track" aria-hidden="true"><span class="ios-switch-knob"></span></span>
        <span class="poll-src-state ${on ? "poll-on" : "poll-off"}">${on ? "ON" : "OFF"}</span>
      </label>
    </div>`;
  }).join("");
  const pollSourcesBlock = `<div class="discover-poll-sources-block">
    <div class="pop-title" style="margin-bottom:6px">Continuous poll sources <span class="src-catalog-count">(${pollCatalog.length})</span></div>
    <div class="pop-hint" style="margin:0 0 8px">Same full catalog as Discover Sources above — independent toggles. OFF skips that source on later ticks (state is kept). ON puts it back in the schedule.</div>
    <div class="poll-src-list" data-catalog-count="${pollCatalog.length}">${pollRows}</div>
  </div>
  <div class="pop-sep" style="border-top:1px solid var(--border);margin:10px 0"></div>`;

  const abortLabel = resolveOnly
    ? "Abort resolve"
    : (cleanupOnly ? "Abort cleanup" : "Abort all");
  const runActions = `
    <div class="dp-run-actions">
      ${continuousToolbar}
      <span class="dp-run-phase" title="${escapeAttr(phase)}">${escapeHtml(phase)}</span>
      ${!discoverRunning && !mergeOn
        ? `<button type="button" class="dp-btn discover-start-btn" onclick="runDiscover()"
            title="Full catch-up (full terms, 7–10d lookback) — distinct from lean continuous poll">Discover</button>`
        : ""}
      ${!discoverRunning && !mergeOn
        ? `<button type="button" class="dp-btn" onclick="runDiscover(true)" title="Clear checkpoint and start a new pass">Fresh</button>`
        : ""}
      ${running && disc.can_abort !== false
        ? `<button type="button" class="dp-btn" onclick="abortDiscover()" style="color:#ff8a8a;border-color:#e0555555">${escapeHtml(abortLabel)}</button>`
        : ""}
      <button type="button" class="dp-btn cleanup-btn${cleanupOnly ? " running" : ""}${disc && disc.cleanup_pending && !cleanupOnly ? " queued" : ""}"
        id="cleanup-btn" onclick="runCleanup()"
        title="Merge leftovers, dedupe, JD backfill/tags, prune (Resolve is a separate button)"
        ${cleanupOnly || resolveOnly ? "disabled" : ""}>${
          cleanupOnly ? "Cleaning…" : (disc && disc.cleanup_pending ? "Queued" : "Cleanup")
        }</button>
      <button type="button" class="dp-btn resolve-links-btn${resolveOnly ? " running" : ""}"
        id="resolve-links-btn" onclick="runResolveLinks()"
        title="Resolve LinkedIn/aggregator apply URLs to ATS"
        ${running && !resolveOnly ? "disabled" : ""}>${
          resolveOnly ? "Resolving…" : "Resolve"
        }</button>
      <div class="dp-settings-wrap${settingsWasOpen ? " open" : ""}" id="dp-settings-wrap">
        <button type="button" class="dp-btn" id="dp-settings-toggle"
          aria-expanded="${settingsWasOpen ? "true" : "false"}"
          aria-controls="dp-settings-panel"
          onclick="toggleDiscoverySettings(event)">Settings</button>
        <div class="dp-settings-panel discover-controls-panel" id="dp-settings-panel" role="dialog" aria-label="Discovery settings">
          <div class="pop-hint" id="continuous-poll-hint" style="margin:0 0 8px">${escapeHtml(pollHint)} Use the CONTINUOUS toggle on the toolbar.</div>
          <div class="pop-sep" style="border-top:1px solid var(--border);margin:0 0 10px"></div>
          <div class="pop-title" style="margin-bottom:6px">Sources <span class="src-catalog-count">(${catalog.length})</span></div>
          ${lastRun ? `<div class="pop-hint discover-last-run" style="margin:0 0 8px">${escapeHtml(lastRun)}</div>` : ""}
          <div class="pop-hint" style="margin:0 0 8px">${mergeOn
            ? "Full wired catalog (not loaded jobs). CONTINUOUS = catch-up then lean poll. Resolve/Cleanup remain available."
            : "Full wired catalog (not loaded jobs). Enable sources here. Discover = full catch-up (7–10d); Continuous poll sources are separate below."}</div>
          <div class="discover-src-list" data-catalog-count="${catalog.length}">${rows}</div>
          <div class="pop-sep" style="border-top:1px solid var(--border);margin:10px 0"></div>
          ${pollSourcesBlock}
          ${mergeOn ? "" : cronBlock}
          ${regionBlock}
          ${recencyBlock}
          ${atsModeBlock}
          <div class="resolve-links-feedback" id="resolve-links-feedback" aria-live="polite" style="margin-top:8px">${
            escapeHtml(formatCleanupFeedback(disc) || formatResolveLinksFeedback(disc) || "")
          }</div>
        </div>
      </div>
      ${isGuestRole() ? "" : buildDiscoveryPrunePanelHtml(pruneWasOpen)}
    </div>`;

  runSlot.innerHTML = runActions;
  refreshOpenDiscoveryFlyouts();
}

function closeDiscoverySettingsPanel() {
  const wrap = document.getElementById("dp-settings-wrap");
  if (!wrap) return;
  wrap.classList.remove("open");
  document.getElementById("dp-settings-toggle")?.setAttribute("aria-expanded", "false");
}

function closeDiscoveryPrunePanel() {
  const wrap = document.getElementById("dp-prune-wrap");
  if (!wrap) return;
  wrap.classList.remove("open");
  document.getElementById("dp-prune-toggle")?.setAttribute("aria-expanded", "false");
}

function discoveryFlyoutIsPhone() {
  return !!(window.matchMedia && window.matchMedia("(max-width: 900px)").matches);
}

function positionDiscoveryFlyout(btn, panel) {
  if (!btn || !panel) return;
  if (discoveryFlyoutIsPhone()) {
    panel.style.top = "";
    panel.style.left = "";
    panel.style.right = "";
    panel.style.bottom = "";
    panel.style.width = "";
    panel.style.maxHeight = "";
    return;
  }
  const r = btn.getBoundingClientRect();
  const width = Math.min(360, Math.max(240, window.innerWidth - 24));
  let left = r.right - width;
  if (left < 12) left = 12;
  if (left + width > window.innerWidth - 12) {
    left = Math.max(12, window.innerWidth - width - 12);
  }
  const top = Math.min(r.bottom + 6, window.innerHeight - 80);
  const maxH = Math.max(160, Math.min(520, window.innerHeight * 0.7, window.innerHeight - top - 12));
  panel.style.top = `${Math.round(Math.max(8, top))}px`;
  panel.style.left = `${Math.round(left)}px`;
  panel.style.right = "auto";
  panel.style.bottom = "auto";
  panel.style.width = `${Math.round(width)}px`;
  panel.style.maxHeight = `${Math.round(maxH)}px`;
}

function refreshOpenDiscoveryFlyouts() {
  const settings = document.getElementById("dp-settings-wrap");
  if (settings?.classList.contains("open")) {
    positionDiscoveryFlyout(
      document.getElementById("dp-settings-toggle"),
      document.getElementById("dp-settings-panel"),
    );
  }
  const prune = document.getElementById("dp-prune-wrap");
  if (prune?.classList.contains("open")) {
    positionDiscoveryFlyout(
      document.getElementById("dp-prune-toggle"),
      document.getElementById("dp-prune-panel"),
    );
  }
}

function toggleDiscoverySettings(e) {
  if (e) {
    e.preventDefault();
    e.stopPropagation();
  }
  const wrap = document.getElementById("dp-settings-wrap");
  if (!wrap) return;
  const open = !wrap.classList.contains("open");
  if (open) closeDiscoveryPrunePanel();
  wrap.classList.toggle("open", open);
  const btn = document.getElementById("dp-settings-toggle");
  if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {
    positionDiscoveryFlyout(btn, document.getElementById("dp-settings-panel"));
  }
}
window.toggleDiscoverySettings = toggleDiscoverySettings;

function toggleDiscoveryPrune(e) {
  if (e) {
    e.preventDefault();
    e.stopPropagation();
  }
  const wrap = document.getElementById("dp-prune-wrap");
  if (!wrap) return;
  const open = !wrap.classList.contains("open");
  if (open) closeDiscoverySettingsPanel();
  wrap.classList.toggle("open", open);
  const btn = document.getElementById("dp-prune-toggle");
  if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {
    positionDiscoveryFlyout(btn, document.getElementById("dp-prune-panel"));
  }
}
window.toggleDiscoveryPrune = toggleDiscoveryPrune;

document.addEventListener("click", (e) => {
  const settings = document.getElementById("dp-settings-wrap");
  const t = e.target;
  if (settings?.classList.contains("open") && t && !settings.contains(t)) {
    closeDiscoverySettingsPanel();
  }
  const prune = document.getElementById("dp-prune-wrap");
  if (prune?.classList.contains("open") && t && !prune.contains(t)) {
    closeDiscoveryPrunePanel();
  }
});
window.addEventListener("resize", refreshOpenDiscoveryFlyouts);
document.addEventListener("scroll", refreshOpenDiscoveryFlyouts, true);

function syncDiscoverUI() {
  renderDiscoverPopover(discoveryState);
  updateDiscoveryChip();
}

/** Compact status-bar meta for discovery phases (yellow bar). */
function formatDiscoveryStatusMeta(disc) {
  const p = (disc && disc.progress) || {};
  const phase = (disc && disc.phase) || "";
  const sources = (disc && disc.sources) || [];
  const parts = [];

  const num = (v) => (v == null || v === "" ? null : Number(v));
  const joinOrFallback = (fallback) => (parts.length ? parts.join(" · ") : fallback);
  const etaHint = (done, total) => {
    const d = num(done);
    const t = num(total);
    if (d == null || t == null || t <= 0 || d <= 0 || d >= t) return null;
    const left = t - d;
    if (left <= 3) return `${left} left`;
    return `~${left} left`;
  };
  const pushResolveBits = () => {
    const total = num(p.resolve_total ?? disc.resolve_total);
    const done = num(p.resolve_done ?? disc.resolve_done);
    if (total != null && total > 0) parts.push(`${done || 0}/${total} resolved`);
    else if (num(p.resolve_considered)) parts.push(`${p.resolve_considered} queued`);
    if (num(p.resolve_upgraded)) parts.push(`${p.resolve_upgraded} upgraded`);
    const failed = num(p.resolve_failed);
    if (failed != null && failed > 0) parts.push(`${failed} failed`);
    const eta = etaHint(done, total);
    if (eta) parts.push(eta);
  };

  if (phase === "resolving") {
    pushResolveBits();
    return joinOrFallback("resolving apply links…");
  }

  if (phase === "write") {
    const total = num(p.step_total);
    const done = num(p.step_done);
    if (total != null && total >= 0) {
      parts.push(`${done || 0}/${total} written`);
      const eta = etaHint(done, total);
      if (eta) parts.push(eta);
    } else if (p.detail) {
      parts.push(String(p.detail));
    }
    if (num(p.added)) parts.push(`+${p.added} added`);
    if (num(p.pruned)) parts.push(`${p.pruned} pruned`);
    if (num(p.skipped)) parts.push(`${p.skipped} skipped`);
    const reasons = p.by_reason && typeof p.by_reason === "object" ? p.by_reason : {};
    const top = Object.entries(reasons).sort((a, b) => (b[1] || 0) - (a[1] || 0))[0];
    if (top && top[1]) parts.push(`${top[1]} ${top[0]}`);
    return joinOrFallback("writing jobs…");
  }

  if (phase === "tagging" || phase === "tag") {
    const total = num(p.step_total);
    const done = num(p.step_done);
    if (total != null && total >= 0) {
      parts.push(`${done || 0}/${total} tagged`);
      const eta = etaHint(done, total);
      if (eta) parts.push(eta);
    } else if (p.detail) {
      parts.push(String(p.detail));
    }
    if (num(p.added)) parts.push(`+${p.added} added`);
    if (num(p.pruned)) parts.push(`${p.pruned} pruned`);
    if (num(p.skipped)) parts.push(`${p.skipped} skipped`);
    const reasons = p.by_reason && typeof p.by_reason === "object" ? p.by_reason : {};
    const top = Object.entries(reasons).sort((a, b) => (b[1] || 0) - (a[1] || 0))[0];
    if (top && top[1]) parts.push(`${top[1]} ${top[0]}`);
    return joinOrFallback(phase === "tag" ? "tagging jobs…" : "tagging listings…");
  }

  if (phase === "backfill_jd") {
    const total = num(p.step_total);
    const done = num(p.step_done);
    const filled = num(p.filled);
    const failed = num(p.failed);
    const remaining = num(p.remaining);
    const filledN = filled != null ? filled : (done != null ? done : null);
    if (total != null && total > 0 && filledN != null) {
      parts.push(`${filledN}/${total} filled`);
    } else if (filledN != null) {
      parts.push(`${filledN} filled`);
    } else if (done != null && total != null && total > 0) {
      parts.push(`${done}/${total} done`);
    }
    if (failed != null && failed > 0) parts.push(`${failed} failed`);
    if (remaining != null) parts.push(`${remaining} left`);
    else {
      const eta = etaHint(done, total);
      if (eta) parts.push(eta);
    }
    // Parallel resolve overlaps this phase — surface those counts too.
    const rt = num(p.resolve_total ?? disc.resolve_total);
    if (rt != null && rt > 0) {
      parts.push(`${num(p.resolve_done ?? disc.resolve_done) || 0}/${rt} resolved`);
    }
    return joinOrFallback("backfilling missing JDs…");
  }

  if (phase === "prune") {
    const pruned = num(p.pruned);
    if (pruned != null) parts.push(`${pruned} pruned`);
    if (p.detail) parts.push(String(p.detail));
    const reasons = p.by_reason && typeof p.by_reason === "object" ? p.by_reason : {};
    const top = Object.entries(reasons).sort((a, b) => (b[1] || 0) - (a[1] || 0))[0];
    if (top && top[1]) parts.push(`${top[1]} ${top[0]}`);
    return joinOrFallback("pruning disqualified jobs…");
  }

  // Post-scrape completion: never fall through to "N/N sources" (looks finished
  // while resolve/tag/prune are still pending).
  if (
    phase === "completing"
    || phase === "resuming"
    || (disc && disc.completion_subphase && disc.completion_subphase !== "completing")
  ) {
    if (disc && disc.cleanup_only && (phase === "completing" || !disc.completion_subphase || disc.completion_subphase === "completing")) {
      return joinOrFallback("cleaning up…");
    }
    const sub = (disc && disc.completion_subphase && disc.completion_subphase !== "completing")
      ? String(disc.completion_subphase).replace(/_/g, " ")
      : null;
    if (sub) parts.push(sub);
    if (num(p.added)) parts.push(`+${p.added} added`);
    if (num(p.pruned)) parts.push(`${p.pruned} pruned`);
    if (num(p.filled) != null && (num(p.step_total) || num(p.filled))) {
      const total = num(p.step_total);
      const filled = num(p.filled);
      if (total != null && total > 0) parts.push(`${filled || 0}/${total} filled`);
      else if (filled != null) parts.push(`${filled} filled`);
    }
    pushResolveBits();
    return joinOrFallback(sub ? `${sub}…` : "completing previous run…");
  }

  if (phase === "dedup") {
    if (num(p.input_listings)) parts.push(`${p.input_listings} in`);
    if (num(p.qualified) != null) parts.push(`${p.qualified} qualified`);
    if (num(p.merged)) parts.push(`${p.merged} dupes merged`);
    if (num(p.skipped)) parts.push(`${p.skipped} skipped`);
    return joinOrFallback("deduplicating listings…");
  }

  if (phase === "dedup_jobs") {
    if (num(p.merged)) parts.push(`${p.merged} dupes merged`);
    if (p.detail) parts.push(String(p.detail));
    return joinOrFallback("merging duplicate jobs…");
  }

  if (phase === "tracker") {
    if (p.detail) parts.push(String(p.detail));
    return joinOrFallback("checking tracked companies…");
  }

  // Scraping / resuming / starting / ATS / scout / builtin / write jobs…
  const listings = num(p.listings);
  if (listings == null) {
    const fallback = sources.reduce((n, s) => n + (s.count || 0), 0);
    if (fallback) parts.push(`${fallback} listings`);
  } else if (listings > 0) {
    parts.push(`${listings} listings`);
  }
  const srcTotal = num(p.sources_total);
  const srcActive = num(p.sources_active);
  const srcDone = num(p.sources_done);
  const stepTotal = num(p.step_total);
  const stepDone = num(p.step_done);
  if (stepTotal != null && stepTotal > 0) {
    parts.push(`${stepDone || 0}/${stepTotal} boards`);
  }
  if (srcTotal != null && srcTotal > 0) {
    parts.push(`${srcDone || 0}/${srcTotal} sources`);
    if (srcActive) parts.push(`${srcActive} active`);
  } else {
    const collecting = sources.filter(s => s.status === "collecting").length;
    const enabled = sources.filter(s => s.enabled !== false).length;
    if (enabled) parts.push(`${collecting}/${enabled} sources active`);
  }
  if (num(p.added)) parts.push(`+${p.added} added`);
  if (p.detail) parts.push(String(p.detail));
  return joinOrFallback(phase === "scraping" || phase === "ats" || phase === "scout"
    ? "scraping sources…"
    : "discovering…");
}

function updateStatusBar(runtime) {
  const bar = document.getElementById("status-bar");
  const text = document.getElementById("status-bar-text");
  const meta = document.getElementById("status-bar-meta");
  if (!bar || !text) return;
  const disc = runtime && runtime.discovery;
  const jobs = (runtime && runtime.running_jobs) || [];
  bar.classList.remove("activity-ready", "activity-active");
  if (disc && discoveryPipelineActive(disc)) {
    bar.classList.add("visible", "discovery");
    let label = disc.phase_label
      || (disc.resolve_only
        ? "Resolving apply links…"
        : (disc.cleanup_only
          ? "Cleaning up…"
          : (disc.resumed ? "Continuing previous run…" : "Discovering…")));
    // Cleanup must never inherit the generic "Completing discovery…" scrape label.
    if (disc.cleanup_only && (!disc.phase_label || /completing discovery/i.test(String(disc.phase_label)))) {
      label = "Cleaning up…";
    }
    // Prefer short phase titles; counters live in status-meta.
    if (disc.phase === "backfill_jd" && (!disc.phase_label || /backfill/i.test(String(disc.phase_label)))) {
      label = disc.phase_label && /resolv/i.test(String(disc.phase_label))
        ? "Backfilling JDs + resolving"
        : "Backfilling JDs";
    }
    if (disc.resumed && disc.last_interruption && disc.last_interruption.detail) {
      const kind = disc.last_interruption.kind || "";
      if (kind === "write_timeout" || kind === "shutdown" || kind === "incomplete") {
        label = `Resuming after interrupted ${disc.completion_subphase || disc.phase || "run"}…`;
      }
    }
    text.textContent = label;
    if (meta) meta.textContent = formatDiscoveryStatusMeta(disc);
    return;
  }
  if (jobs.length) {
    bar.classList.add("visible");
    bar.classList.remove("discovery");
    const j = jobs[0];
    const activity = jobActivityDot(j);
    if (activity) bar.classList.add(`activity-${activity}`);
    text.textContent = `${j.company || "Job"} — ${statusLabel(j.status)}`;
    if (meta) {
      if (j.activity_detail) meta.textContent = j.activity_detail;
      else meta.textContent = jobs.length > 1 ? `+${jobs.length - 1} more` : (j.title || "");
    }
    return;
  }
  bar.classList.remove("visible", "discovery");
}

async function pollStatus() {
  try {
    const res = await fetch("/api/status", {
      signal: _dashboardBootAbort ? _dashboardBootAbort.signal : undefined,
    });
    if (redirectToLoginIfUnauthorized(res)) return;
    if (res.status === 304) return;
    if (!res.ok) return;
    const data = await res.json();
    const prevLiReady = linkedinResolveSessionReady();
    if (data.linkedin_resolve && typeof data.linkedin_resolve === "object") {
      linkedinResolveSession = data.linkedin_resolve;
    }
    const liReadyChanged = prevLiReady !== linkedinResolveSessionReady();
    const json = JSON.stringify(data);
    const disc = data.discovery || null;
    const runningNow = discoveryPipelineActive(disc);
    const runningChanged = lastDiscoveryRunning !== runningNow;
    if (json === lastRuntimeJSON && !runningNow && !liReadyChanged) return;
    lastRuntimeJSON = json;
    lastDiscoveryRunning = runningNow;
    discoveryState = disc;
    await syncDiscoverySourcesFromStatus(discoveryState);
    const regionsChanged = updateEnabledRegionsFromDiscovery(discoveryState);
    if (regionsChanged && queue === "open") {
      const def = defaultOpenRegionFilter();
      const saved = filterStateByFamily.open;
      const regionAtOldUsDefault = !saved
        || !Object.prototype.hasOwnProperty.call(saved, "region")
        || saved.region === "us";
      if (def === "" && regionAtOldUsDefault && regionFilter === "us") {
        regionFilter = "";
        syncFilterControlsFromState();
        scheduleJdSearch();
      }
    }
    syncDiscoverUI();
    updateDiscoveryChip();
    updateStatusBar(data);
    if (runningChanged) {
      syncPollTimers(true);
      // Discover start/stop flips continuous-poll pause/restore — refresh toggle.
      loadContinuousPoll();
    }
    pushDiscoveryPipelineStatus();
    // Region toggles affect the Open list + mission stats — re-render on change.
    // Live LinkedIn session flips stale "not logged in" dossier note.
    if (regionsChanged || liReadyChanged) render();
  } catch (e) { /* ignore */ }
}

async function loadActivity() {
  if (!selectedId) return;
  const jobId = selectedId;
  try {
    const res = await fetch(`/api/jobs/${jobId}/activity`);
    const data = await res.json();
    // Ignore stale responses if the user selected another job mid-flight.
    if (selectedId !== jobId) return;
    activityEvents = data.events || [];
    renderTimeline();
  } catch (e) { /* ignore */ }
}

let lastJobsJSON = null;
let lastJobsRevision = null;
let _jobsPagesComplete = true;
/** Full-store sidebar counts from /api/jobs ``counts`` — not page length. */
let jobsListCounts = null;
/** DB-wide Deleted category totals (group key → n). Not loaded-page length. */
let deletedReasonCounts = null;
/** Current-queue match total from /api/jobs ``total`` — not the loaded page. */
let jobsListTotal = null;
let _queueHasMore = false;
let _queueFetchInFlight = false;
let _jobsFillGen = 0;
let _jobsPollAbort = null;
let _pollWanted = false;

let _pollSeq = 0;
let lastJobsEtag = null;

const POLL_JOBS_MS_ACTIVE = 3000;
const POLL_JOBS_MS_IDLE = 30000;
const POLL_STATUS_MS_ACTIVE = 1500;
const POLL_STATUS_MS_IDLE = 15000;
/** Fail to last-good; retry on POLL_RECOVERY_MS. Do not wait 90s.
 *  10s aborted Deleted page-0 when /api/jobs waited on the stamp build lock. */
const POLL_JOBS_TIMEOUT_MS = 45000;
const POLL_JOBS_TIMEOUT_MS_IDLE = POLL_JOBS_TIMEOUT_MS;
const POLL_JOBS_TIMEOUT_MS_ACTIVE = 45000;
/** Cap backoff so phone recovers within seconds after the server is back. */
const POLL_BACKOFF_MAX_MS = 8000;
const POLL_RECOVERY_MS = 2000;

let _jobsPollTimer = null;
let _statusPollTimer = null;
let _pollBackoffTimer = null;
/** null = not yet scheduled; true/false = active vs idle cadence */
let _pollTimersActive = null;

function hasActivePipelineJobs(list) {
  if (jobsListCounts) {
    if ((jobsListCounts.progress || 0) + (jobsListCounts.stuck || 0) + (jobsListCounts.ready || 0) > 0) {
      return true;
    }
  }
  for (const j of list || []) {
    const b = queueBucket(j && j.status);
    if (b === "progress" || b === "stuck" || b === "ready") return true;
  }
  return false;
}

function isDashboardVisible() {
  return typeof document === "undefined" || document.visibilityState === "visible";
}

function pauseDiscoveryAnimation() {
  if (!_discoveryPipelineHandle) return;
  if (typeof _discoveryPipelineHandle.setAnimationActive === "function") {
    try { _discoveryPipelineHandle.setAnimationActive(false); } catch (_) { /* ignore */ }
  } else {
    try { _discoveryPipelineHandle.pause(); } catch (_) { /* ignore */ }
  }
}

function resumeDiscoveryAnimationIfNeeded() {
  if (mainView !== "discovery" || !_discoveryPipelineHandle) return;
  if (typeof _discoveryPipelineHandle.setAnimationActive === "function") {
    try { _discoveryPipelineHandle.setAnimationActive(true); } catch (_) { /* ignore */ }
  } else {
    try { _discoveryPipelineHandle.resume(); } catch (_) { /* ignore */ }
  }
}

/** Slow /api/jobs + /api/status when nothing is in progress/stuck/ready. */
function syncPollTimers(forceActive) {
  if (!isDashboardVisible()) {
    if (_jobsPollTimer != null) clearInterval(_jobsPollTimer);
    if (_statusPollTimer != null) clearInterval(_statusPollTimer);
    _jobsPollTimer = null;
    _statusPollTimer = null;
    _pollTimersActive = null;
    return;
  }
  const active = forceActive != null
    ? !!forceActive
    : hasActivePipelineJobs(jobs) || !!(discoveryState && discoveryState.running);
  if (
    _pollTimersActive === active
    && _jobsPollTimer != null
    && _statusPollTimer != null
  ) {
    return;
  }
  _pollTimersActive = active;
  if (_jobsPollTimer != null) clearInterval(_jobsPollTimer);
  if (_statusPollTimer != null) clearInterval(_statusPollTimer);
  if (_pollBackoffTimer != null) {
    clearTimeout(_pollBackoffTimer);
    _pollBackoffTimer = null;
  }
  _jobsPollTimer = setInterval(
    poll,
    active ? POLL_JOBS_MS_ACTIVE : POLL_JOBS_MS_IDLE,
  );
  _statusPollTimer = setInterval(
    pollStatus,
    active ? POLL_STATUS_MS_ACTIVE : POLL_STATUS_MS_IDLE,
  );
}


function appliedDateKey(job) {
  return Date.parse(job.applied_at || job.updated_at || job.created_at || "") || 0;
}

function formatAppliedAddress(value) {
  if (typeof value === "string") return value.trim();
  if (!value || typeof value !== "object") return "";
  const line1 = value.line1 || value.address_line1 || value.street || "";
  const city = value.city || "";
  const state = value.state || value.region || "";
  const zip = value.zip || value.postal_code || value.postalCode || "";
  if (!line1 && !city && !state && !zip) return "";
  const locality = [city, state].filter(Boolean).join(", ");
  return [line1, [locality, zip].filter(Boolean).join(" ")].filter(Boolean).join(", ");
}

function appliedAddressText(job) {
  const candidates = [
    job.applied_address,
    job.filled_address,
    job.address,
    job.profile_snapshot && job.profile_snapshot.address,
    job.fill_report && job.fill_report.address,
  ];
  for (const candidate of candidates) {
    const formatted = formatAppliedAddress(candidate);
    if (formatted) return formatted;
  }
  return "";
}

/** Contact email stamped from the tailored resume PDF/tex (not profile secrets). */
function appliedEmailText(job) {
  return String(job && job.applied_email || "").trim();
}

function appliedNotesText(job) {
  return String(job && job.applied_notes || "").trim();
}

function appliedJobs() {
  const items = jobs.filter(j => j.status === "applied");
  const dir = appliedSortDir === "asc" ? 1 : -1;
  const cmpStr = (a, b, field) => dir * (a[field] || "").localeCompare(b[field] || "", undefined, { sensitivity: "base" });
  items.sort((a, b) => {
    switch (appliedSortKey) {
      case "company": return cmpStr(a, b, "company");
      case "title": return cmpStr(a, b, "title");
      case "location": return cmpStr(a, b, "location");
      case "address": return dir * appliedAddressText(a).localeCompare(appliedAddressText(b), undefined, { sensitivity: "base" });
      case "email": return dir * appliedEmailText(a).localeCompare(appliedEmailText(b), undefined, { sensitivity: "base" });
      case "source": return cmpStr(a, b, "source");
      case "date":
      default: return dir * (appliedDateKey(a) - appliedDateKey(b));
    }
  });
  return items;
}

function setAppliedSort(key) {
  if (appliedSortKey === key) {
    appliedSortDir = appliedSortDir === "asc" ? "desc" : "asc";
  } else {
    appliedSortKey = key;
    appliedSortDir = key === "date" ? "desc" : "asc";
  }
  render();
}

function setAppliedSortFromSelect(value) {
  if (!value || value === appliedSortKey) return;
  appliedSortKey = value;
  appliedSortDir = value === "date" ? "desc" : "asc";
  render();
}

function toggleAppliedSortDir() {
  appliedSortDir = appliedSortDir === "asc" ? "desc" : "asc";
  render();
}

function setAppliedTableHidden(hidden) {
  appliedTableHidden = !!hidden;
  renderDossier();
}

function toggleAppliedTableHidden() {
  setAppliedTableHidden(!appliedTableHidden);
}

function trackingSortHeader(key, label) {
  const sorted = appliedSortKey === key;
  const ind = sorted ? (appliedSortDir === "asc" ? "▲" : "▼") : "";
  return `<th class="sortable${sorted ? " sorted" : ""}" onclick="setAppliedSort('${key}')" title="Sort by ${label}">${label}${ind ? `<span class="sort-ind">${ind}</span>` : ""}</th>`;
}

function trackingLinkCell(url, label) {
  if (!url) return '<span class="cell-muted">—</span>';
  return safeExternalAnchor(
    url,
    escapeHtml(label),
    'onclick="event.stopPropagation()"',
  );
}

function appliedDateInputValue(job) {
  const raw = job.applied_at || job.updated_at || job.created_at || "";
  const parsed = new Date(raw);
  return Number.isNaN(parsed.getTime()) ? "" : parsed.toISOString().slice(0, 10);
}

function openAppliedEditor(jobId) {
  editingAppliedId = jobId;
  selectedId = jobId;
  render();
  requestAnimationFrame(() => document.querySelector("#applied-edit-form input")?.focus());
}

function cancelAppliedEditor() {
  editingAppliedId = null;
  render();
}

function openApplyUrlEditor(jobId) {
  editingApplyUrlId = jobId;
  selectedId = jobId;
  render();
  requestAnimationFrame(() => {
    const input = document.getElementById("apply-url-input");
    if (input) {
      input.focus();
      input.select();
    }
  });
}

function cancelApplyUrlEditor() {
  editingApplyUrlId = null;
  render();
}

async function saveApplyUrl(jobId) {
  const input = document.getElementById("apply-url-input");
  if (!input) return;
  const applyUrl = String(input.value || "").trim();
  if (!applyUrl) {
    alert("Apply URL is required");
    return;
  }
  try {
    new URL(applyUrl);
  } catch (_) {
    alert("Apply URL must be a valid http(s) URL");
    return;
  }
  if (!/^https?:\/\//i.test(applyUrl)) {
    alert("Apply URL must start with http:// or https://");
    return;
  }
  const saveBtn = document.querySelector(".apply-url-editor .linkish:not(.muted)");
  if (saveBtn) saveBtn.disabled = true;
  try {
    const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/apply-url`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ apply_url: applyUrl }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not save apply URL");
    const updated = result.job;
    if (updated && updated.id) {
      const idx = jobs.findIndex(j => j.id === updated.id);
      if (idx >= 0) jobs[idx] = { ...jobs[idx], ...updated };
      lastJobsJSON = JSON.stringify(jobs);
    }
    editingApplyUrlId = null;
    invalidateJobsListCache();
    render();
  } catch (error) {
    alert(error.message || "Could not save apply URL");
    if (saveBtn) saveBtn.disabled = false;
  }
}

async function saveAppliedJob(jobId) {
  const form = document.getElementById("applied-edit-form");
  if (!form) return;
  const saveButton = form.querySelector('button[type="submit"]');
  if (saveButton) saveButton.disabled = true;
  try {
    const payload = Object.fromEntries(new FormData(form).entries());
    const response = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/edit`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not save changes");
    editingAppliedId = null;
    await poll();
  } catch (error) {
    alert(error.message || "Could not save changes");
    if (saveButton) saveButton.disabled = false;
  }
}

function closeAppliedNotesModal() {
  document.getElementById("applied-notes-modal")?.remove();
}

function openAppliedNotes(jobId) {
  const job = jobs.find(j => j.id === jobId);
  if (!job) return;
  closeAppliedNotesModal();
  const company = escapeHtml(job.company || job.title || "Applied job");
  const notes = appliedNotesText(job);
  const backdrop = document.createElement("div");
  backdrop.id = "applied-notes-modal";
  backdrop.className = "jh-modal-backdrop";
  backdrop.setAttribute("role", "dialog");
  backdrop.setAttribute("aria-modal", "true");
  backdrop.setAttribute("aria-labelledby", "applied-notes-title");
  backdrop.innerHTML =
    `<div class="jh-modal applied-notes-modal">`
    + `<div class="jh-modal-title" id="applied-notes-title">Notes · ${company}</div>`
    + `<label class="applied-notes-label" for="applied-notes-input">Per-job notes</label>`
    + `<textarea id="applied-notes-input" class="applied-notes-input" rows="6"`
    + ` placeholder="Follow-ups, recruiter names, interview times…">${escapeHtml(notes)}</textarea>`
    + `<div class="jh-modal-actions">`
    + `<button type="button" class="act" data-action="cancel">Cancel</button>`
    + `<button type="button" class="act primary" data-action="save">Save</button>`
    + `</div></div>`;
  const finish = () => {
    document.removeEventListener("keydown", onKey, true);
    closeAppliedNotesModal();
  };
  const onKey = (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      finish();
    }
  };
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) finish();
  });
  backdrop.querySelector('[data-action="cancel"]')?.addEventListener("click", finish);
  backdrop.querySelector('[data-action="save"]')?.addEventListener("click", async () => {
    const saveBtn = backdrop.querySelector('[data-action="save"]');
    if (saveBtn) saveBtn.disabled = true;
    const value = String(document.getElementById("applied-notes-input")?.value || "");
    try {
      const response = await fetch(`/api/jobs/${encodeURIComponent(job.id)}/edit`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ applied_notes: value }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not save notes");
      const updated = result.job;
      if (updated && updated.id) {
        const idx = jobs.findIndex(j => j.id === updated.id);
        if (idx >= 0) jobs[idx] = { ...jobs[idx], ...updated };
        lastJobsJSON = JSON.stringify(jobs);
      }
      finish();
      invalidateJobsListCache();
      render();
    } catch (error) {
      alert(error.message || "Could not save notes");
      if (saveBtn) saveBtn.disabled = false;
    }
  });
  document.addEventListener("keydown", onKey, true);
  document.body.appendChild(backdrop);
  requestAnimationFrame(() => document.getElementById("applied-notes-input")?.focus());
}

function appliedNotesButtonHtml(job) {
  const hasNotes = !!appliedNotesText(job);
  const cls = hasNotes ? "notes-btn has-notes" : "notes-btn notes-empty";
  const title = hasNotes ? "View / edit notes" : "Add notes";
  const label = hasNotes ? "Notes" : "Notes";
  return `<button type="button" class="${cls}" title="${escapeAttr(title)}"`
    + ` aria-label="${escapeAttr(title)}"`
    + ` onclick="${escapeAttr(`event.stopPropagation(); openAppliedNotes('${jsStringEscape(job.id)}')`)}">${label}</button>`;
}

function renderAppliedEditorHtml(job) {
  const jid = jsStringEscape(job.id);
  const field = (name, label, value, type = "text") => `
    <label>${label}<input type="${type}" name="${name}" value="${escapeHtml(value || "")}"></label>`;
  return `
    <tr class="applied-edit-row">
      <td colspan="11">
        <form id="applied-edit-form" class="applied-edit-form" onsubmit="event.preventDefault(); saveAppliedJob('${jid}')">
          ${field("company", "Company", job.company)}
          ${field("title", "Title", job.title)}
          ${field("location", "Job location", job.location)}
          ${field("applied_address", "Applicant address", appliedAddressText(job))}
          ${field("applied_date", "Date applied", appliedDateInputValue(job), "date")}
          ${field("source", "Source", job.source)}
          ${field("apply_url", "Apply URL", job.apply_url || job.job_url, "url")}
          <label class="edit-notes">Status detail
            <textarea name="status_detail" rows="2">${escapeHtml(job.status_detail || "")}</textarea>
          </label>
          <div class="applied-edit-actions">
            <button type="button" onclick="cancelAppliedEditor()">Cancel</button>
            <button type="submit" class="primary">Save</button>
          </div>
        </form>
      </td>
    </tr>`;
}

function renderAppliedTableHtml() {
  const applied = appliedJobs();
  const countText = applied.length
    ? `${applied.length} applied application${applied.length === 1 ? "" : "s"}`
    : "No applied applications yet";
  const sortOptions = [
    ["date", "Date applied"],
    ["company", "Company"],
    ["title", "Title"],
    ["location", "Location"],
    ["address", "Address"],
    ["email", "Email applied using"],
    ["source", "Source"],
  ].map(([value, label]) =>
    `<option value="${value}"${appliedSortKey === value ? " selected" : ""}>${label}</option>`
  ).join("");
  const dirLabel = appliedSortDir === "asc" ? "↑ asc" : "↓ desc";

  let body;
  if (!applied.length) {
    body = '<div class="tracking-empty">Mark a job Submitted to see it here.</div>';
  } else {
    const rows = applied.map(job => {
      const href = applicationHref(job);
      const selected = job.id === selectedId ? " selected" : "";
      const address = appliedAddressText(job);
      const email = appliedEmailText(job);
      const resumeName = resumeDisplayName(job) || "Resume";
      const resumeCell = job.resume_path
        ? `<a href="/resume/${encodeURIComponent(job.id)}" target="_blank" rel="noopener" title="${escapeHtml(resumeName)}" onclick="event.stopPropagation()">${escapeHtml(resumeName)}</a>`
        : '<span class="cell-muted">—</span>';
      const editRow = editingAppliedId === job.id ? renderAppliedEditorHtml(job) : "";
      return `
      <tr class="tracking-row${selected}" onclick="${escapeAttr(`selectAppliedJob('${jsStringEscape(job.id)}')`)}">
        <td class="cell-edit"><button type="button" class="tiny-edit" title="Edit applied job" aria-label="Edit ${escapeHtml(job.company || job.title || "applied job")}" onclick="${escapeAttr(`event.stopPropagation(); openAppliedEditor('${jsStringEscape(job.id)}')`)}">✎</button></td>
        <td class="cell-company">${escapeHtml(job.company || "—")}</td>
        <td class="cell-title">${escapeHtml(job.title || "—")}</td>
        <td class="cell-muted">${escapeHtml(job.location || "—")}</td>
        <td class="cell-address cell-muted" title="${escapeHtml(address)}">${escapeHtml(address || "—")}</td>
        <td class="cell-email cell-muted" title="${escapeHtml(email)}">${escapeHtml(email || "—")}</td>
        <td class="cell-notes">${appliedNotesButtonHtml(job)}</td>
        <td class="cell-muted">${escapeHtml(job.source || "—")}</td>
        <td class="cell-muted">${formatDateFull(job.applied_at || job.updated_at || job.created_at)}</td>
        <td>${trackingLinkCell(href, "Apply")}</td>
        <td>${resumeCell}</td>
      </tr>${editRow}`;
    }).join("");
    body = `
    <div class="tracking-scroll">
      <table class="tracking-table">
        <thead>
          <tr>
            <th class="cell-edit" aria-label="Edit"></th>
            ${trackingSortHeader("company", "Company")}
            ${trackingSortHeader("title", "Title")}
            ${trackingSortHeader("location", "Location")}
            ${trackingSortHeader("address", "Address")}
            ${trackingSortHeader("email", "Email applied using")}
            <th>Notes</th>
            ${trackingSortHeader("source", "Source")}
            ${trackingSortHeader("date", "Date applied")}
            <th>Apply URL</th>
            <th>Resume</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  }

  const metaHint = appliedTableHidden ? "" : " · click a row for details";
  const toggleLabel = appliedTableHidden ? "▶ Show table" : "▼ Hide table";
  const toggleTitle = appliedTableHidden ? "Show tracking table" : "Hide tracking table";

  return `
    <div class="applied-tracking${appliedTableHidden ? " applied-tracking-hidden" : ""}">
      <div class="applied-tracking-header">
        <div>
          <h2>Applied applications</h2>
          <div class="applied-tracking-meta">${countText}${metaHint}</div>
        </div>
        <div class="applied-tracking-actions">
          ${appliedTableHidden ? "" : `<div class="applied-tracking-sort">
            <label>Sort
              <select onchange="setAppliedSortFromSelect(this.value)" aria-label="Sort applied applications">
                ${sortOptions}
              </select>
            </label>
            <button type="button" onclick="toggleAppliedSortDir()" title="Toggle sort direction">${dirLabel}</button>
          </div>`}
          <button type="button" class="applied-table-toggle icon-btn"
            onclick="toggleAppliedTableHidden()"
            title="${escapeAttr(toggleTitle)}"
            aria-expanded="${appliedTableHidden ? "false" : "true"}">${toggleLabel}</button>
        </div>
      </div>
      ${appliedTableHidden ? "" : body}
    </div>`;
}

function selectAppliedJob(id) {
  scrollToAppliedDetail = true;
  selectJob(id);
}

/** Job ids already announced (or seeded) as ready_for_review this page session. */
const spokenReadyForReviewIds = new Set();
let readyForReviewSpeechSeeded = false;

function sanitizeForSpeech(s) {
  return String(s || "")
    .replace(/[^\p{L}\p{N}\s&'.-]+/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

async function speakReadyForReview(job) {
  if (!job || !job.id || spokenReadyForReviewIds.has(job.id)) return;
  // Claim locally first so this tab can't double-fire while the claim is
  // in flight; the server then decides which single client actually speaks.
  spokenReadyForReviewIds.add(job.id);
  const company = sanitizeForSpeech(job.company);
  const title = sanitizeForSpeech(job.title);
  const parts = [company, title].filter(Boolean);
  if (!parts.length) return;
  if (typeof speechSynthesis === "undefined") return;
  // Every open dashboard tab polls independently, so without a shared claim
  // one Ready event is announced once per tab. The server grants it to one.
  try {
    const res = await fetch(
      `/api/jobs/${encodeURIComponent(job.id)}/claim-ready-announcement`,
      { method: "POST" },
    );
    if (!res.ok) return;
    const d = await res.json().catch(() => ({}));
    if (!d.speak) return;
  } catch (e) {
    return;
  }
  const phrase = `${parts.join(" ")} ready for review`;
  try {
    speechSynthesis.speak(new SpeechSynthesisUtterance(phrase));
  } catch (e) { /* ignore */ }
}

/** Announce only on new ready_for_review transitions (not every poll / not page-load seed). */
function checkReadyForReviewAnnouncements(jobList) {
  const list = jobList || [];
  if (!readyForReviewSpeechSeeded) {
    for (const j of list) {
      if (j && j.status === "ready_for_review" && j.id) {
        spokenReadyForReviewIds.add(j.id);
      }
    }
    readyForReviewSpeechSeeded = true;
    return;
  }
  for (const j of list) {
    if (j && j.status === "ready_for_review") speakReadyForReview(j);
  }
}

function jobsListUrl({ limit = JOBS_PAGE_SIZE, offset = 0, sinceRev = null, queue: tab = queue, deletedReason } = {}) {
  tab = stampQueueTab(tab);
  const q = new URLSearchParams();
  q.set("limit", String(limit));
  q.set("offset", String(offset));
  if (tab && tab !== "all") q.set("queue", String(tab));
  if (sinceRev != null && Number.isFinite(Number(sinceRev))) {
    q.set("since_rev", String(sinceRev));
  }
  // Same dims as captureFilterState (minus group/sort) so ``total`` is the
  // store-wide match for the FILTERS chip — not the loaded page size.
  const setIf = (key, val) => {
    if (val != null && String(val).trim() !== "") q.set(key, String(val));
  };
  setIf("mode", typeof workModeFilter === "string" ? workModeFilter : "");
  setIf("region", typeof regionFilter === "string" ? regionFilter : "");
  setIf("yoe", typeof yoeFilter === "string" ? yoeFilter : "");
  setIf("date", typeof dateFilter === "string" ? dateFilter : "");
  setIf("salary", typeof salaryFilter === "string" ? salaryFilter : "");
  setIf("apply", typeof applyFilter === "string" ? applyFilter : "");
  setIf("extras", typeof extrasFilter === "string" ? extrasFilter : "");
  setIf("flags", typeof flagsFilter === "string" ? flagsFilter : "");
  setIf(
    "postedAccuracy",
    typeof postedAccuracyFilter === "string" ? postedAccuracyFilter : "",
  );
  const reason = deletedReason !== undefined ? deletedReason : deletedReasonFilter;
  setIf("deletedReason", typeof reason === "string" ? reason : "");
  setIf("source", typeof sourceFilter === "string" ? sourceFilter : "");
  setIf("search", typeof searchText === "string" ? searchText.trim() : "");
  return `/api/jobs?${q.toString()}`;
}

const JOBS_LIST_COUNT_KEYS = ["open", "ready", "stuck", "progress", "applied", "deleted"];

function mergeJobsListCounts(incoming) {
  if (!incoming || typeof incoming !== "object") return;
  const prev = jobsListCounts && typeof jobsListCounts === "object" ? jobsListCounts : null;
  const next = prev ? { ...prev } : Object.create(null);
  for (const key of JOBS_LIST_COUNT_KEYS) {
    const inc = incoming[key];
    if (typeof inc !== "number" || !Number.isFinite(inc)) continue;
    const had = prev && typeof prev[key] === "number" ? prev[key] : null;
    // Stamp miss used to cache all-zero counts per queue; never clobber a warm badge.
    if (inc > 0 || had == null || had === 0) {
      next[key] = inc;
    }
  }
  jobsListCounts = next;
  if (typeof renderStats === "function") renderStats();
}

function applyJobsListCounts(data) {
  const counts = data && data.counts;
  if (counts && typeof counts === "object") {
    mergeJobsListCounts(counts);
  }
  if (
    data
    && Object.prototype.hasOwnProperty.call(data, "deleted_reason_counts")
    && data.deleted_reason_counts != null
    && typeof data.deleted_reason_counts === "object"
  ) {
    deletedReasonCounts = canonicalizeDeletedReasonCounts(data.deleted_reason_counts);
  }
  if (data && typeof data.total === "number" && Number.isFinite(data.total)) {
    jobsListTotal = data.total;
  }
  if (typeof scheduleNearDupChip === "function") scheduleNearDupChip();
}

function applyJobsPage(incoming, { reset } = {}) {
  const rows = incoming || [];
  if (reset) {
    // Poll replaces the merged list with stamp page 0. Category cursors
    // pointed into that merged list and must start over.
    deletedReasonServerOffset = Object.create(null);
    deletedReasonCategoryDone = Object.create(null);
    jobs = mergeJobsPreservingListTags(rows);
    return;
  }
  const incomingIds = new Set(rows.map(j => j && j.id).filter(Boolean));
  const kept = (jobs || []).filter(j => !j || !incomingIds.has(j.id));
  jobs = kept.concat(mergeJobsPreservingListTags(rows));
}

async function fetchMoreQueueJobs() {
  if (_queueFetchInFlight || !_queueHasMore) return;
  const fillGen = _jobsFillGen;
  const tab = queue;
  _queueFetchInFlight = true;
  try {
    const res = await fetch(jobsListUrl({ offset: jobs.length, queue: tab }), {
      credentials: "same-origin",
    });
    if (fillGen !== _jobsFillGen || tab !== queue) return;
    if (!res.ok) {
      if (typeof redirectToLoginIfUnauthorized === "function") {
        redirectToLoginIfUnauthorized(res);
      }
      return;
    }
    const data = await res.json();
    if (fillGen !== _jobsFillGen || tab !== queue) return;
    applyJobsListCounts(data);
    applyJobsPage(data.jobs || [], { reset: false });
    lastJobsJSON = JSON.stringify(jobs);
    _queueHasMore = !!data.has_more;
    _jobsPagesComplete = !_queueHasMore;
    if (!editingAppliedId && !editingApplyUrlId) {
      if (typeof renderList === "function") {
        renderList();
        if (typeof listFilterKey === "function") _lastListFilterKey = listFilterKey();
        if (typeof renderStats === "function") renderStats();
      } else if (typeof render === "function") {
        render();
      }
    } else if (typeof syncListSelection === "function") {
      syncListSelection();
    }
    // Continue filling when filters leave a short list (no scroll room).
    if (_queueHasMore) {
      queueMicrotask(() => {
        if (typeof maybeFetchMoreQueue === "function") maybeFetchMoreQueue();
      });
    }
  } catch (_e) {
    /* next scroll/poll retries */
  } finally {
    if (fillGen === _jobsFillGen) _queueFetchInFlight = false;
  }
}

/** True when a Deleted reason filter (or other list filter) still has more
 *  matching rows than ``jobs`` — keep paging until API total is exhausted. */
function filteredListStillShortOfTotal() {
  if (!_queueHasMore) return false;
  if (typeof listFiltersNarrowBeyondTabDefault !== "function"
    || !listFiltersNarrowBeyondTabDefault()) {
    return false;
  }
  if (typeof jobsListTotal !== "number" || !Number.isFinite(jobsListTotal)) {
    return false;
  }
  return (jobs || []).length < jobsListTotal;
}

/**
 * Unfiltered Deleted: category badges are full-DB totals, but the stamp
 * window is created_at order (page 0 is often one or two reasons). Expanding
 * a category that is not on that page used to render a chevron and no rows.
 * Pull one filtered page for the opened category (including keys that are
 * not in DELETED_REASON_ORDER, e.g. repost). Further pages are Load more.
 * ``list`` is unused; kept so existing callers/tests stay valid.
 */
function deletedCategoryNeedsMoreFetch(list) {
  _deletedCategoryFetchKey = null;
  if (!list) return false;
  if (queue !== "deleted" || deletedReasonFilter) return false;
  if (typeof _deletedCategoryFetchInFlight === "string" && _deletedCategoryFetchInFlight) {
    return false;
  }
  if (!deletedReasonCounts || typeof deletedReasonCounts !== "object") return false;
  const loadedBy = Object.create(null);
  for (const j of jobs || []) {
    if (!j || (typeof isHiddenFromDeletedUi === "function" && isHiddenFromDeletedUi(j))) {
      continue;
    }
    const key = typeof deletedReasonGroupKey === "function"
      ? deletedReasonGroupKey(j)
      : "";
    if (typeof HIDDEN_FROM_DELETED_UI_REASONS !== "undefined"
      && HIDDEN_FROM_DELETED_UI_REASONS.has(key)) {
      continue;
    }
    loadedBy[key] = (loadedBy[key] || 0) + 1;
  }
  const doneMap = typeof deletedReasonCategoryDone === "object" && deletedReasonCategoryDone
    ? deletedReasonCategoryDone
    : null;
  const offMap = typeof deletedReasonServerOffset === "object" && deletedReasonServerOffset
    ? deletedReasonServerOffset
    : null;
  const seen = new Set();
  const keys = [];
  // "" is the No reason group. A truthy check would skip it and fetch some
  // other expanded category instead.
  if (typeof deletedCategoryFocus === "string") keys.unshift(deletedCategoryFocus);
  const order = typeof DELETED_REASON_ORDER !== "undefined"
    ? DELETED_REASON_ORDER
    : [];
  for (const key of order) keys.push(key);
  for (const key of Object.keys(deletedReasonCounts)) keys.push(key);
  for (const key of keys) {
    const k = key == null ? "" : String(key);
    if (seen.has(k)) continue;
    seen.add(k);
    if (typeof isDeletedReasonExpanded === "function" && !isDeletedReasonExpanded(k)) {
      continue;
    }
    if (typeof HIDDEN_FROM_DELETED_UI_REASONS !== "undefined"
      && HIDDEN_FROM_DELETED_UI_REASONS.has(k)) {
      continue;
    }
    if (doneMap && doneMap[k]) continue;
    // A category page was already merged. Load more asks for the next offset.
    if (offMap && Object.prototype.hasOwnProperty.call(offMap, k)) continue;
    const total = typeof deletedReasonGroupTotal === "function"
      ? deletedReasonGroupTotal(k)
      : Number(deletedReasonCounts[k]);
    if (total == null || !Number.isFinite(total) || total <= 0) continue;
    const loaded = loadedBy[k] || 0;
    if (loaded >= total) continue;
    _deletedCategoryFetchKey = k;
    return true;
  }
  return false;
}

function deletedReasonApiParam(key) {
  const k = key == null ? "" : String(key);
  return k === "" ? "__none__" : k;
}

function loadMoreDeletedReason(key) {
  const k = key == null ? "" : String(key);
  if (queue !== "deleted") return;
  deletedCategoryFocus = k;
  if (deletedReasonCategoryDone) delete deletedReasonCategoryDone[k];
  if (countLoadedDeletedReason(k) === 0 && deletedReasonServerOffset) {
    delete deletedReasonServerOffset[k];
  }
  fetchDeletedCategoryPage(k, { force: true });
}

/** One filtered page for an expanded Deleted category. Does not reset the queue window. */
async function fetchDeletedCategoryPage(reasonKey, opts) {
  const force = !!(opts && opts.force);
  const k = reasonKey == null ? "" : String(reasonKey);
  // toggle sets pending before this runs. An early return used to leave
  // that flag set, so the header stayed on "Loading" with no request.
  const dropPending = () => {
    if (deletedCategoryPending === k && _deletedCategoryFetchInFlight !== k) {
      deletedCategoryPending = "";
    }
  };
  if (queue !== "deleted" || deletedReasonFilter) {
    dropPending();
    return;
  }
  const catBusy = typeof _deletedCategoryFetchInFlight === "string"
    && _deletedCategoryFetchInFlight !== "";
  if (catBusy || _queueFetchInFlight) {
    dropPending();
    return;
  }
  const total = typeof deletedReasonGroupTotal === "function"
    ? deletedReasonGroupTotal(k)
    : null;
  const before = countLoadedDeletedReason(k);
  if (total != null && before >= total) {
    dropPending();
    return;
  }
  const haveCursor = deletedReasonServerOffset
    && Object.prototype.hasOwnProperty.call(deletedReasonServerOffset, k);
  if (!force && (deletedReasonCategoryDone[k] || haveCursor)) {
    dropPending();
    return;
  }
  const offset = haveCursor ? deletedReasonServerOffset[k] : 0;
  const fillGen = _jobsFillGen;
  const tab = queue;
  _deletedCategoryFetchInFlight = k;
  deletedCategoryPending = k;
  let shouldPaint = false;
  try {
    const res = await fetch(jobsListUrl({
      offset,
      queue: "deleted",
      deletedReason: deletedReasonApiParam(k),
    }), { credentials: "same-origin" });
    if (fillGen !== _jobsFillGen || tab !== queue) return;
    if (!res.ok) {
      if (typeof redirectToLoginIfUnauthorized === "function") {
        redirectToLoginIfUnauthorized(res);
      }
      deletedReasonCategoryDone[k] = true;
      shouldPaint = true;
      return;
    }
    const data = await res.json();
    if (fillGen !== _jobsFillGen || tab !== queue) return;
    const rows = data.jobs || [];
    applyJobsPage(rows, { reset: false });
    const got = rows.length;
    const after = countLoadedDeletedReason(k);
    deletedReasonServerOffset[k] = offset + got;
    // Rows that do not group under this header must not spin the pager.
    if (got === 0 || after <= before) {
      deletedReasonCategoryDone[k] = true;
    } else {
      deletedReasonCategoryDone[k] = !data.has_more;
    }
    lastJobsJSON = JSON.stringify(jobs);
    shouldPaint = true;
  } catch (_e) {
    deletedReasonCategoryDone[k] = true;
    shouldPaint = true;
  } finally {
    if (_deletedCategoryFetchInFlight === k) _deletedCategoryFetchInFlight = "";
    if (deletedCategoryPending === k) deletedCategoryPending = "";
    if (
      shouldPaint
      && fillGen === _jobsFillGen
      && tab === queue
      && !editingAppliedId
      && !editingApplyUrlId
      && typeof renderList === "function"
    ) {
      try {
        renderList();
        if (typeof listFilterKey === "function") _lastListFilterKey = listFilterKey();
        if (typeof renderStats === "function") renderStats();
        if (typeof scrollOpenDeletedCategoryIntoView === "function") {
          scrollOpenDeletedCategoryIntoView();
        }
      } catch (_) { /* boot */ }
    }
  }
}

function maybeFetchMoreQueue() {
  const list = document.getElementById("job-list");
  // typeof: a missing binding must not ReferenceError the whole render.
  const catBusy = typeof _deletedCategoryFetchInFlight === "string"
    && _deletedCategoryFetchInFlight !== "";
  if (!list || _queueFetchInFlight || catBusy) return;
  const fillDeletedCategory = typeof deletedCategoryNeedsMoreFetch === "function"
    && deletedCategoryNeedsMoreFetch(list);
  if (fillDeletedCategory && _deletedCategoryFetchKey != null
      && typeof fetchDeletedCategoryPage === "function") {
    fetchDeletedCategoryPage(_deletedCategoryFetchKey);
    return;
  }
  if (!_queueHasMore) return;
  const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 320;
  // Heavy client filters can leave <1 screen of rows so scroll never fires —
  // keep pulling stamp pages until the queue is exhausted or the list fills.
  const shortFiltered = typeof listFiltersNarrowBeyondTabDefault === "function"
    && listFiltersNarrowBeyondTabDefault()
    && list.scrollHeight <= list.clientHeight + 48;
  // Filtered Deleted (e.g. Excessive YOE): keep paging until jobs.length hits
  // API total even when the first page already scrolls (80 of 712).
  const fillFiltered = filteredListStillShortOfTotal()
    && (nearBottom || shortFiltered
      || (queue === "deleted" && !!deletedReasonFilter));
  // All-collapsed Deleted is a short header list — do not treat nearBottom as
  // a cue to page every stamp into memory.
  const deletedCollapsedIdle = queue === "deleted"
    && !deletedReasonFilter
    && (!expandedDeletedReasons || expandedDeletedReasons.size === 0);
  if ((nearBottom && !deletedCollapsedIdle) || shortFiltered || fillFiltered) {
    fetchMoreQueueJobs();
  }
}

async function poll() {
  if (_dashboardUnloading) return;
  if (_pollInFlight) {
    _pollWanted = true;
    // Never abort the first Open page-1 fetch — hash/boot overlap used to
    // cancel /api/jobs, then 10s retries stacked into a minutes-long hang.
    if (_jobsPollAbort && _pollEverSucceeded) {
      try { _jobsPollAbort.abort(); } catch (_) { /* ignore */ }
    }
    return;
  }
  _pollInFlight = true;
  _pollWanted = false;
  if (!_pollWatchStartedAt) _pollWatchStartedAt = Date.now();
  _armUnreachableGrace();
  const fillGen = _jobsFillGen;
  const tab = queue;
  const stale = () => fillGen !== _jobsFillGen || tab !== queue;
  applySyncDotUI(_syncState === "error" ? "error" : "live");
  const seq = ++_pollSeq;
  const active = hasActivePipelineJobs(jobs) || !!(discoveryState && discoveryState.running);
  const timeoutMs = active ? POLL_JOBS_TIMEOUT_MS_ACTIVE : POLL_JOBS_TIMEOUT_MS_IDLE;
  const controller = new AbortController();
  _jobsPollAbort = controller;
  _jobsPollTimedOut = false;
  const timeoutId = setTimeout(() => {
    _jobsPollTimedOut = true;
    try { controller.abort(); } catch (_) { /* ignore */ }
  }, timeoutMs);
  try {
    const headers = {};
    if (lastJobsEtag) headers["If-None-Match"] = lastJobsEtag;
    const sinceRev = lastJobsJSON != null && lastJobsRevision != null ? lastJobsRevision : null;
    let res = await fetch(jobsListUrl({ offset: 0, sinceRev, queue: tab }), {
      headers,
      signal: controller.signal,
    });
    if (stale()) return;
    if (redirectToLoginIfUnauthorized(res)) return;
    if (res.status === 304) {
      // A forced refresh (failed Start, empty-deleted) clears lastJobsJSON so
      // we must not keep optimistic/partial local jobs behind a 304.
      if (lastJobsJSON == null) {
        lastJobsEtag = null;
        res = await fetch(jobsListUrl({ offset: 0, queue: tab }), { signal: controller.signal });
        if (stale()) return;
        if (redirectToLoginIfUnauthorized(res)) return;
      } else {
        lastPollAt = Date.now();
        _notePollSuccess();
        rememberQueueJobs(tab);
        syncPollTimers();
        return;
      }
    }
    if (!res.ok) {
      const err = new Error(`HTTP ${res.status}`);
      err.jhStatus = res.status;
      // 503 is the list endpoint's fail-fast while another stamp build runs.
      if (res.status === 503 || res.status === 429) err.jhRetry = true;
      throw err;
    }
    const etag = res.headers.get("ETag");
    if (etag) lastJobsEtag = etag;
    const data = await res.json();
    if (stale()) return;
    lastPollAt = Date.now();
    const hold = !!data.fill_hold_active;
    const rev = data.revision != null ? Number(data.revision) : null;
    applyJobsListCounts(data);
    if (data.unchanged) {
      if (rev != null) lastJobsRevision = rev;
      fillHoldActive = hold;
      rememberQueueJobs(tab);
      _notePollSuccess();
      syncPollTimers();
      return;
    }
    if (
      rev != null
      && rev === lastJobsRevision
      && hold === fillHoldActive
      && lastJobsJSON != null
    ) {
      rememberQueueJobs(tab);
      _notePollSuccess();
      syncPollTimers();
      return;
    }
    applyJobsPage(data.jobs || [], { reset: true });
    if (queue === "dupes" && nearDupMemberJobs.length) {
      applyJobsPage(nearDupMemberJobs, { reset: false });
    }
    const newJobsJSON = JSON.stringify(jobs);
    if (newJobsJSON === lastJobsJSON && hold === fillHoldActive) {
      if (rev != null) lastJobsRevision = rev;
      _queueHasMore = !!data.has_more;
      _jobsPagesComplete = !_queueHasMore;
      rememberQueueJobs(tab);
      _notePollSuccess();
      syncPollTimers();
      return;
    }
    fillHoldActive = hold;
    lastJobsJSON = newJobsJSON;
    if (rev != null) lastJobsRevision = rev;
    _queueHasMore = !!data.has_more;
    _jobsPagesComplete = !_queueHasMore;
    rememberQueueJobs(tab);
    restampAllFromJdCache();
    checkReadyForReviewAnnouncements(jobs);
    syncPollTimers();
    // Keep unsaved inline edits intact if another job changes during polling.
    if (editingAppliedId || editingApplyUrlId) {
      _notePollSuccess();
      if (typeof syncListSelection === "function") syncListSelection();
      return;
    }
    _notePollSuccess();
    render();
  } catch (e) {
    if (stale() || _isSupersededPollAbort(e)) {
      // Queue change / navigation abort / overlapping poll — not an outage.
    } else if (e && e.jhRetry) {
      // Server asked us to retry; the process is up.
      _schedulePollRecovery();
    } else if (e && e.name === "AbortError") {
      // Timeout or navigation of one in-flight stamp. Not "server down".
      _schedulePollRecovery();
    } else {
      console.error("poll failed", e);
      _noteJobsUnreachable();
      _schedulePollRecovery();
    }
  } finally {
    clearTimeout(timeoutId);
    if (_jobsPollAbort === controller) _jobsPollAbort = null;
    _pollInFlight = false;
    if (!stale()) updateSyncAgeIndicator();
    if (!_dashboardUnloading && (_pollWanted || stale())) {
      _pollWanted = false;
      queueMicrotask(() => { if (!_pollInFlight) poll(); });
    }
  }
}


// ------------------------------------------------------------ Main views (Cases | Discovery)

let mainView = "cases"; // "cases" | "discovery" | "system-health"
let _discoveryPipelineHandle = null;
let _systemHealthData = null;
let _systemHealthAutoTimer = null;
let _systemHealthMenuDotStatus = "unknown";

/**
 * Switch OmniDex between job Cases and Discovery particle pipeline.
 * Hash: #cases | #discovery
 */
function setMainView(view, opts) {
  const next = view === "discovery"
    ? "discovery"
    : (view === "system-health" ? "system-health" : "cases");
  if (next === "system-health" && !document.body.classList.contains("beta-on")) {
    next = "cases";
  }
  mainView = next;
  opts = opts || {};

  const opsBody = document.getElementById("ops-body");
  const discView = document.getElementById("view-discovery");
  const healthView = document.getElementById("view-system-health");
  document.body.classList.toggle("view-discovery", next === "discovery");
  document.body.classList.toggle("view-system-health", next === "system-health");
  if (opsBody) opsBody.classList.toggle("hidden-view", next !== "cases");
  if (discView) {
    discView.classList.toggle("active", next === "discovery");
    if (next === "discovery") discView.removeAttribute("hidden");
    else discView.setAttribute("hidden", "");
  }
  if (healthView) {
    healthView.classList.toggle("active", next === "system-health");
    if (next === "system-health") {
      healthView.removeAttribute("hidden");
      loadSystemHealth({ force: true });
      ensureSystemHealthAutoRefresh();
    } else {
      healthView.setAttribute("hidden", "");
      stopSystemHealthAutoRefresh();
    }
  }

  // Mission-stats Discovery chip active state (also refreshed in renderStats).
  const discChip = document.getElementById("stat-discovery-chip");
  if (discChip) {
    discChip.classList.toggle("active", next === "discovery");
    discChip.setAttribute("aria-pressed", next === "discovery" ? "true" : "false");
  }
  if (next === "cases") {
    document.querySelectorAll("#mission-stats .mstat[data-queue]").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-queue") === queue);
    });
  } else {
    document.querySelectorAll("#mission-stats .mstat[data-queue]").forEach((el) => {
      el.classList.remove("active");
    });
  }

  if (next === "discovery") {
    ensureDiscoveryPipeline();
    resumeDiscoveryAnimationIfNeeded();
  } else {
    try { closeDiscoveryPrunePanel(); } catch (_) { /* ignore */ }
    try { closeDiscoverySettingsPanel(); } catch (_) { /* ignore */ }
    pauseDiscoveryAnimation();
  }

  if (!opts.skipHash) {
    try {
      const hash = next === "discovery"
        ? "#discovery"
        : (next === "system-health" ? "#system-health" : "#cases");
      if (location.hash !== hash) history.replaceState(null, "", hash);
    } catch (_) { /* ignore */ }
  }

  if (!isGuestRole()) {
    try {
      ensureContinuousPollActivityPolling(
        !!(continuousPollState && continuousPollState.running),
      );
    } catch (_) { /* boot */ }
  }

  // Close brand popover if opened via menu item.
  try { setBrandPopoverOpen(false); } catch (_) { /* may not be defined yet */ }
}

function pushDiscoveryPipelineStatus() {
  if (!_discoveryPipelineHandle || typeof _discoveryPipelineHandle.ingestFromStatus !== "function") {
    return;
  }
  try {
    let openCount = null;
    try {
      openCount = countBucket("open", false);
    } catch (_) {
      openCount = null;
    }
    const payload = {
      discovery: discoveryState || {},
      openCount,
    };
    // Force Live before ingest so demo mode never swallows live metrics.
    if (
      discoveryState &&
      discoveryState.running &&
      typeof _discoveryPipelineHandle.getMode === "function" &&
      _discoveryPipelineHandle.getMode() === "demo" &&
      typeof _discoveryPipelineHandle.setMode === "function"
    ) {
      try {
        _discoveryPipelineHandle.setMode("live", payload);
      } catch (_) { /* ignore */ }
    }
    _discoveryPipelineHandle.ingestFromStatus(payload);
    try { pushCoverageHealthToPipeline(); } catch (_) { /* ignore */ }
  } catch (_) { /* ignore */ }
}

function ensureDiscoveryPipeline() {
  const root = document.getElementById("discovery-pipeline-root");
  if (!root) return;
  if (_discoveryPipelineHandle) {
    try { _discoveryPipelineHandle.resume(); } catch (_) { /* ignore */ }
    pushDiscoveryPipelineStatus();
    ensureContinuousPollLiveStrip();
    if (continuousPollState && continuousPollState.running) {
      pushContinuousPollToPipeline(continuousPollActivity || { running: true });
    }
    syncDiscoverUI();
    return;
  }
  if (!window.DiscoveryPipeline || typeof window.DiscoveryPipeline.mount !== "function") {
    root.innerHTML =
      '<div style="padding:16px;color:#7a828c;font-size:12px">Discovery pipeline script not loaded.</div>';
    return;
  }
  const running = discoveryPipelineActive(discoveryState);
  _discoveryPipelineHandle = window.DiscoveryPipeline.mount(root, {
    autoStart: false,
    demoMode: false,
    discoveryRunning: running,
    tickMs: 900,
    getOpenCount() {
      try {
        return countBucket("open", false);
      } catch (_) {
        return null;
      }
    },
    onReady() {
      syncDiscoverUI();
    },
  });
  pushDiscoveryPipelineStatus();
  ensureContinuousPollLiveStrip();
  if (continuousPollState && continuousPollState.running) {
    pushContinuousPollToPipeline(continuousPollActivity || { running: true });
  } else {
    try { pushCoverageHealthToPipeline(); } catch (_) { /* ignore */ }
  }
  loadContinuousPollActivity();
  syncDiscoverUI();
}

function initMainViewSwitcher() {
  // Queue / Discovery chips are bound in bindOpsChrome (mission-stats click).
  window.addEventListener("hashchange", () => {
    const h = String(location.hash || "").toLowerCase();
    if (h === "#discovery") setMainView("discovery", { skipHash: true });
    else if (h === "#system-health") setMainView("system-health", { skipHash: true });
    else if (h === "#cases" || h === "" || h === "#") setMainView("cases", { skipHash: true });
  });
  const h = String(location.hash || "").toLowerCase();
  if (h === "#discovery") setMainView("discovery", { skipHash: true });
  else if (h === "#system-health" && document.body.classList.contains("beta-on")) {
    setMainView("system-health", { skipHash: true });
  } else setMainView("cases", { skipHash: true });
}

function syncSystemHealthMenuDot(status) {
  _systemHealthMenuDotStatus = status || "unknown";
  const dot = document.getElementById("system-health-menu-dot");
  if (!dot) return;
  dot.classList.remove("green", "amber", "red");
  const map = { healthy: "green", degraded: "amber", critical: "red" };
  const color = map[status] || status;
  if (color === "green" || color === "amber" || color === "red") {
    dot.classList.add(color);
  }
}

function shFmt(n) {
  if (n === null || n === undefined || n === "") return "—";
  if (typeof n === "number" && Number.isFinite(n)) {
    if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
    if (Math.abs(n) >= 10_000) return n.toLocaleString();
    if (Number.isInteger(n)) return String(n);
    return n.toFixed(1);
  }
  return String(n);
}

function shMetricGrid(entries) {
  const safe = (entries || []).filter((e) => e && e.k);
  if (!safe.length) return '<div class="sh-empty">No data</div>';
  return `<div class="sh-grid">${safe.map((e) => (
    `<div class="sh-metric"><span class="k">${escapeHtml(e.k)}</span><span class="v">${escapeHtml(shFmt(e.v))}</span></div>`
  )).join("")}</div>`;
}

function shTempLevel(c) {
  const t = Number(c);
  if (!Number.isFinite(t)) return "cool";
  if (t >= 75) return "hot";
  if (t >= 55) return "warm";
  return "cool";
}

function shOverallBanner(overall, legacy) {
  const o = overall || {};
  const st = o.status || (legacy === "red" ? "critical" : legacy === "amber" ? "degraded" : "healthy");
  const labels = { healthy: "ALL SYSTEMS HEALTHY", degraded: "DEGRADED", critical: "CRITICAL" };
  return { st, label: labels[st] || String(st).toUpperCase(), score: o.score };
}

function shBar(pct, level) {
  const p = Math.max(0, Math.min(100, Number(pct) || 0));
  return `<div class="sh-bar ${escapeHtml(level || "")}"><span style="width:${p}%"></span></div><span class="sh-bar-pct sh-num">${shFmt(p)}%</span>`;
}

function shChip(label, value, dot, accent) {
  return `<button type="button" class="sh-jump-chip" data-sh-scroll="${escapeHtml(label)}"><span class="sh-jump-dot ${escapeHtml(dot || "muted")}"></span><span class="sh-jump-label">${escapeHtml(label)}</span><span class="sh-jump-val sh-num">${escapeHtml(String(value ?? "—"))}</span></button>`;
}

function shKpiCard(title, value, sub, accent) {
  return `<div class="sh-kpi-card ${escapeHtml(accent || "")}"><div class="sh-kpi-title">${escapeHtml(title)}</div><div class="sh-kpi-value sh-num">${escapeHtml(shFmt(value))}</div>${sub ? `<div class="sh-kpi-sub">${escapeHtml(sub)}</div>` : ""}</div>`;
}

function shStatusPill(st) {
  const s = String(st || "unknown").toLowerCase();
  return `<span class="sh-pill ${escapeHtml(s)}">${escapeHtml(s)}</span>`;
}

function shSchedulePill(tier) {
  const t = String(tier || "—").toUpperCase();
  let cls = "sched-other";
  if (t.includes("HOT")) cls = "sched-hot";
  else if (t.includes("COLD")) cls = "sched-cold";
  else if (t.includes("SCOUT")) cls = "sched-scout";
  return `<span class="sh-sched ${cls}">${escapeHtml(t)}</span>`;
}

function shCheckChip(c) {
  const lvl = (c && c.level) || "pass";
  const cls = lvl === "fail" ? "fail" : (lvl === "warning" ? "warning" : "pass");
  const lbl = (c && (c.label || c.name)) || "check";
  const val = (c && (c.value || c.reason)) || lvl;
  return `<span class="sh-check-chip ${cls}" title="${escapeHtml(String(val))}">${escapeHtml(lbl)}</span>`;
}

function shScoreRing(score, status) {
  const sc = Math.max(0, Math.min(100, Number(score) || 0));
  const r = 38;
  const circ = 2 * Math.PI * r;
  const off = circ * (1 - sc / 100);
  const stroke = status === "critical" ? "#f43f5e" : (status === "degraded" ? "#f59e0b" : "#10b981");
  return `<svg class="sh-score-ring" viewBox="0 0 88 88" aria-hidden="true">
    <circle cx="44" cy="44" r="${r}" fill="none" stroke="color-mix(in srgb, var(--border) 70%, transparent)" stroke-width="8"/>
    <circle cx="44" cy="44" r="${r}" fill="none" stroke="${stroke}" stroke-width="8"
      stroke-dasharray="${circ.toFixed(2)}" stroke-dashoffset="${off.toFixed(2)}"
      transform="rotate(-90 44 44)" stroke-linecap="round"/>
    <text x="44" y="49" text-anchor="middle" class="sh-num">${shFmt(sc)}</text>
  </svg>`;
}

function shSectionPanel(title, id, accent, body) {
  return `<section class="sh-section ${escapeHtml(accent || "")}" id="sh-sec-${escapeHtml(id)}">
    <div class="sh-section-head">${escapeHtml(title)}</div>
    <div class="sh-section-body">${body}</div>
  </section>`;
}

function shStatusSegBar(counts) {
  const c = counts || {};
  const palette = [
    ["discovered", "sh-seg-discovered"],
    ["applied", "sh-seg-applied"],
    ["resume_ready", "sh-seg-ready"],
    ["deleted", "sh-seg-deleted"],
  ];
  const labeled = palette.reduce((s, [k]) => s + (Number(c[k]) || 0), 0);
  const total = Math.max(1, Object.values(c).reduce((s, v) => s + Number(v || 0), 0));
  const other = Math.max(0, total - labeled);
  const segs = palette.map(([k, cls]) => {
    const n = Number(c[k]) || 0;
    if (!n) return "";
    const w = Math.max(1, Math.round((n / total) * 1000)) / 10;
    return `<span class="${cls}" style="width:${w}%"></span>`;
  }).join("") + (other ? `<span class="sh-seg-other" style="width:${Math.max(1, Math.round((other / total) * 1000)) / 10}%"></span>` : "");
  return `<div class="sh-seg-bar">${segs}</div>`;
}

function bindSystemHealthInteractions(root, sources) {
  root.querySelectorAll("[data-sh-scroll]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.getAttribute("data-sh-scroll");
      const el = root.querySelector(`#sh-sec-${id}`);
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  const tbody = root.querySelector("#sh-sources-tbody");
  const filterBar = root.querySelector("#sh-source-filter");
  const search = root.querySelector("#sh-source-search");
  if (!tbody || !filterBar) return;
  let activeFilter = "all";
  let sortKey = "label";
  let sortDir = 1;
  const rerender = () => {
    const q = (search && search.value ? search.value : "").trim().toLowerCase();
    let rows = (sources || []).slice();
    if (activeFilter === "stale") rows = rows.filter((r) => r.status === "stale");
    else if (activeFilter === "circuit") rows = rows.filter((r) => r.status === "circuit");
    else if (activeFilter === "disabled") rows = rows.filter((r) => !r.enabled);
    else if (activeFilter === "hot") rows = rows.filter((r) => String(r.schedule || r.tier || "").toUpperCase().includes("HOT"));
    else if (activeFilter === "cold") rows = rows.filter((r) => String(r.schedule || r.tier || "").toUpperCase().includes("COLD"));
    else if (activeFilter === "scout") rows = rows.filter((r) => String(r.schedule || r.tier || "").toUpperCase().includes("SCOUT"));
    if (q) rows = rows.filter((r) => (r.label || r.id || "").toLowerCase().includes(q));
    rows.sort((a, b) => {
      let av = a[sortKey];
      let bv = b[sortKey];
      if (sortKey === "ratio") { av = a.ratio ?? a.age_interval_ratio; bv = b.ratio ?? b.age_interval_ratio; }
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === "string") return sortDir * av.localeCompare(String(bv));
      return sortDir * (Number(av) - Number(bv));
    });
    tbody.innerHTML = rows.map((r) => {
      const st = r.status || "unknown";
      const ratio = r.ratio ?? r.age_interval_ratio;
      const barPct = ratio != null ? Math.min(100, Math.round(Number(ratio) * 40)) : 0;
      const barLevel = st === "stale" || st === "circuit" ? "hot" : ratio > 1.5 ? "warm" : "cool";
      const dbAge = r.last_db_insert_age_s;
      const dbStale = dbAge != null && dbAge > 86400;
      const circ = r.circuit_open ? '<span class="sh-pill circuit">CIRCUIT</span>' : "—";
      const errTxt = r.last_error ? escapeHtml(r.last_error) : "—";
      return `<tr>
        <td>${escapeHtml(r.label || r.id || "")}</td>
        <td>${shSchedulePill(r.schedule || r.tier)}</td>
        <td>${shStatusPill(st)}</td>
        <td class="sh-num">${shFmt(r.age_s ?? r.last_ok_age_s)}s</td>
        <td class="sh-num">${shFmt(r.interval_s)}</td>
        <td><div class="sh-ratio-cell">${shBar(barPct, barLevel)}<span class="sh-num">${shFmt(ratio)}</span></div></td>
        <td><span class="sh-db-inflow sh-num">+${shFmt(r.db_24h ?? 0)}</span></td>
        <td class="sh-num">${dbAge != null ? `${shFmt(dbAge)}s` : "—"}${dbStale ? " ⚠" : ""}</td>
        <td class="sh-num">${shFmt(r.consecutive_failed)}</td>
        <td>${circ}</td>
        <td>${escapeHtml(r.last_outcome || r.outcome || "—")}</td>
        <td class="sh-err-cell">${errTxt}</td>
      </tr>`;
    }).join("") || '<tr><td colspan="12">—</td></tr>';
  };
  filterBar.querySelectorAll("[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.getAttribute("data-filter") || "all";
      filterBar.querySelectorAll("[data-filter]").forEach((b) => b.classList.toggle("active", b === btn));
      rerender();
    });
  });
  search?.addEventListener("input", rerender);
  root.querySelectorAll("[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.getAttribute("data-sort");
      if (sortKey === key) sortDir *= -1;
      else { sortKey = key; sortDir = 1; }
      rerender();
    });
  });
  rerender();
}

function renderSystemHealthPanel(data) {
  const root = document.getElementById("system-health-root");
  if (!root || !data) return;
  _systemHealthData = data;
  const banner = shOverallBanner(data.overall, data.status);
  syncSystemHealthMenuDot(banner.st || data.status);
  const secs = data.sections || {};
  const hw = secs.hardware || {};
  const svc = secs.service || {};
  const db = secs.database || {};
  const pol = secs.polling || {};
  const ingest = secs.ingest || {};
  const dedup = secs.dedup || {};
  const resolve = secs.resolve || {};
  const web = secs.web || {};
  const pollSvc = svc.continuous_poll || {};
  const discoveryCfg = svc.discovery || {};
  const companions = Array.isArray(svc.companion_units) ? svc.companion_units : [];
  const roleHb = svc.role_heartbeats || {};
  const pipelines = resolve.pipelines || {};
  const liDrain = pipelines.linkedin_resolve_drain || {};
  const deskChrome = pipelines.desktop_chrome || {};
  const wqKinds = resolve.work_queue_by_kind || {};
  const regionOpen = db.region_open || {};
  const httpCache = web.http_cache || {};
  const qc = db.queue_counts || {};
  const sc = db.status_counts || {};
  const vel = db.velocity || {};
  const mem = hw.mem || {};
  const disk = hw.disk_staging || hw.disk_root || {};
  const fan = hw.fan || {};
  const cool = (hw.cooling || [])[0] || {};
  const pm = pol.poll_metrics_today || {};
  const logTail = ingest.poll_log_tail || dedup.log_tail || {};
  const sources = Array.isArray(pol.sources) ? pol.sources : [];
  const okCount = sources.filter((r) => r.enabled && r.status === "ok").length;
  const allChecks = (data.overall && data.overall.checks) ? data.overall.checks : [];
  const checkRibbon = allChecks.map((c) => shCheckChip(c)).join("") || '<span class="sh-check-chip pass">No checks</span>';
  const integrityOk = data.integrity_ok !== false && db.integrity_ok !== false;
  const integrityBadge = `<span class="sh-badge ${integrityOk ? "ok" : "bad"}">${integrityOk ? "INTEGRITY OK" : "CORRUPT"}</span>`;

  const thermalCards = (hw.thermals || []).map((z) => {
    const lvl = shTempLevel(z.temp_c);
    const pct = z.temp_c != null ? Math.min(100, Math.round((z.temp_c / 110) * 100)) : 0;
    const trips = [z.trip_point_0, z.trip_point_1].filter((t) => t != null).map((t) => `${shFmt(t)}°`).join(" · ");
    return `<div class="sh-thermal-card">
      <div class="sh-thermal-card-head"><span>${escapeHtml(z.type || z.id || "zone")}</span><span class="sh-num">${shFmt(z.temp_c)}°C</span></div>
      ${shBar(pct, lvl)}${trips ? `<div class="sh-kpi-sub sh-num">trips ${escapeHtml(trips)}</div>` : ""}
    </div>`;
  }).join("") || '<div class="sh-empty-inline">No thermal zones</div>';

  const procHtml = (name, p, aliveFlag) => {
    const p0 = p || {};
    const alive = !!(p0.alive || aliveFlag);
    return `<div class="sh-proc-card ${alive ? "alive" : "dead"}"><div class="sh-proc-head"><span class="sh-proc-pulse"></span>${escapeHtml(name)}</div><div class="sh-proc-meta sh-num">PID ${shFmt(p0.pid)} · RSS ${shFmt(p0.rss_mb)} MB · CPU ${shFmt(p0.cpu_time_s)}s</div></div>`;
  };

  const artifacts = hw.artifacts || {};
  const storageChips = [
    ["jobs.db", artifacts.jobs_db],
    ["WAL", artifacts.jobs_db_wal],
    ["listings", artifacts.listings_dir],
    ["logs", artifacts.logs_dir],
    ["metrics", artifacts.poll_metrics_dir],
    ["blocked", artifacts.blocked_urls],
    ["skip", artifacts.skip_urls],
  ].map(([label, st]) => {
    const mb = st && st.bytes != null ? (st.bytes / (1024 * 1024)).toFixed(1) : "—";
    return `<span class="sh-storage-chip">${escapeHtml(label)} <strong class="sh-num">${mb} MB</strong></span>`;
  }).join("");

  const statusChips = Object.entries(sc).map(([k, v]) => (
    `<span class="sh-db-chip">${escapeHtml(k)} <strong class="sh-num">${shFmt(v)}</strong></span>`
  )).join("");

  const clusters = hw.cpu_freq && hw.cpu_freq.clusters ? hw.cpu_freq.clusters : {};
  const clusterChips = Object.entries(clusters).map(([k, v]) => {
    const th = v && v.throttled;
    return `<span class="sh-cluster-chip ${th ? "throttled" : ""}">${escapeHtml(k)} ${shFmt(v && (v.mhz_cur ?? v.mhz_avg))}/${shFmt(v && v.mhz_max)} MHz</span>`;
  }).join("");

  const relevantChips = Object.entries(ingest.relevant_new_by_source || {}).map(([k, v]) => (
    `<span class="sh-src-chip">${escapeHtml(k)} <strong class="sh-num">+${shFmt(v)}</strong></span>`
  )).join("");

  const errList = (resolve.recent_errors || []).map((e) => (
    `<div class="sh-err-line"><span class="sh-err-kind">${escapeHtml(e.kind || "task")}</span> ${escapeHtml(e.error || "")}</div>`
  )).join("") || '<div class="sh-empty-inline">No recent queue errors</div>';

  const wq = resolve.work_queue || {};
  const sectionMs = data.section_ms || {};
  const maxMs = Math.max(1, ...Object.values(sectionMs).map((v) => Number(v) || 0));
  const timingBars = Object.entries(sectionMs).map(([k, v]) => {
    const p = Math.round((Number(v) / maxMs) * 100);
    return `<div class="sh-timing-bar-row"><span style="min-width:72px">${escapeHtml(k)}</span>${shBar(p, "cool")}<span class="sh-num">${shFmt(v)}ms</span></div>`;
  }).join("");

  const mergeCards = `
    <div class="sh-merge-cards">
      <div class="sh-merge-card ok">merge_ok <span class="sh-num">${shFmt(ingest.merge_ok ?? pm.merge_ok)}</span></div>
      <div class="sh-merge-card ${ingest.merge_fail ? "warn" : "ok"}">merge_fail <span class="sh-num">${shFmt(ingest.merge_fail)}</span></div>
      <div class="sh-merge-card ${(ingest.poll_log_watchdog && ingest.poll_log_watchdog.malformed_errors_recent != null ? ingest.poll_log_watchdog.malformed_errors_recent : (data.malformed_errors ?? logTail.malformed_errors)) ? "bad" : "ok"}">malformed <span class="sh-num" title="recent / tail total">${shFmt(ingest.poll_log_watchdog && ingest.poll_log_watchdog.malformed_errors_recent != null ? ingest.poll_log_watchdog.malformed_errors_recent : data.malformed_errors)}/${shFmt(logTail.malformed_errors ?? ingest.malformed_errors)}</span></div>
    </div>`;

  const eventChips = (ingest.recent_events || []).map((e) => `<div class="sh-event-chip">${escapeHtml(e)}</div>`).join("") || '<div class="sh-empty-inline">—</div>';

  const fanMode = fan.mode === "thermal-auto" ? "THERMAL AUTO" : (fan.mode || "—").toUpperCase();
  const coolPip = `${shFmt(cool.cur_state)}/${shFmt(cool.max_state)}`;

  root.innerHTML = `
    <div class="sh-hero">
      <div class="sh-hero-grid">
        ${shScoreRing(banner.score, banner.st)}
        <div>
          <div class="sh-hero-left">
            <div class="sh-orb ${escapeHtml(banner.st)}"></div>
            <div class="sh-hero-text">
              <div class="sh-hero-title">${escapeHtml(banner.label)}</div>
              <div class="sh-hero-score sh-num">Health ${shFmt(banner.score)} / 100</div>
            </div>
          </div>
          <div class="sh-checks-ribbon">${checkRibbon}</div>
        </div>
      </div>
      <div class="sh-hero-meta">
        <span class="sh-meta-chip">Updated ${escapeHtml(String(data.collected_at || "—").slice(0, 19))}</span>
        <span class="sh-meta-chip sh-num">${shFmt(data.collect_ms)} ms collect${data.cached ? " · cached" : ""}</span>
        <button type="button" class="sh-btn-primary" id="system-health-refresh-btn">Refresh (fresh)</button>
        <label class="sh-auto-label"><input type="checkbox" id="system-health-autorefresh" ${window._systemHealthAutoOn ? "checked" : ""}> Auto</label>
        <select id="system-health-interval" class="sh-interval-select">
          <option value="0" ${!window._systemHealthAutoMs ? "selected" : ""}>Off</option>
          <option value="15000" ${window._systemHealthAutoMs === 15000 ? "selected" : ""}>15s</option>
          <option value="30000" ${window._systemHealthAutoMs === 30000 ? "selected" : ""}>30s</option>
        </select>
      </div>
    </div>
    <div class="sh-jump-bar">
      ${shChip("hardware", `${shFmt(hw.max_temp_c)}°C`, shTempLevel(hw.max_temp_c), "accent-teal")}
      ${shChip("database", `${shFmt(db.total_rows)} rows`, "cool", "accent-blue")}
      ${shChip("polling", `${okCount}/${pol.enabled_count || 0} OK`, pol.stale_enabled_no_circuit ? "warm" : "cool", "accent-coral")}
      ${shChip("ingest", `${shFmt(logTail.merge_done_latest_s)}s merge`, "cool", "accent-amber")}
      ${shChip("dedup", `${shFmt(logTail.url_keys_replay_latest_ms)}ms`, "cool", "accent-violet")}
      ${shChip("resolve", `${shFmt(resolve.work_queue && resolve.work_queue.pending)} Q`, "cool", "accent-slate")}
      ${shChip("web", `rev ${shFmt((web.jobs_list_cache || {}).revision)}`, "cool", "accent-green")}
    </div>
    <div class="sh-kpi-strip">
      ${shKpiCard("Pi temp", hw.max_temp_c, fan.mode ? `Fan ${shFmt(fan.pwm1_duty_pct)}% ${fan.mode}` : null, "accent-teal")}
      ${shKpiCard("Load", hw.loadavg && hw.loadavg[0], `${shFmt(mem.used_pct)}% RAM · ${shFmt(disk.free_gb)} GB free`, "accent-blue")}
      ${shKpiCard("Database", db.total_rows, `+${shFmt(vel["1h"])} 1h · +${shFmt(vel["24h"])} 24h`, "accent-indigo")}
      ${shKpiCard("Poll", `${okCount}/${pol.enabled_count || 0}`, pm["304_rate_pct"] != null ? `${shFmt(pm["304_rate_pct"])}% 304` : null, "accent-coral")}
      ${shKpiCard("Merge replay", logTail.slim_rev_replay_latest_s, `p50 ${shFmt(logTail.merge_done_p50_s)}s`, "accent-amber")}
      ${shKpiCard("Worker Q", resolve.work_queue && resolve.work_queue.pending, (() => {
        const wq = resolve.work_queue || {};
        const recent = wq.error_recent;
        const total = wq.error_total != null ? wq.error_total : wq.error;
        if (recent != null && total != null && Number(total) > Number(recent)) {
          return `${shFmt(recent)} err (${shFmt(total)} life)`;
        }
        return `${shFmt(recent != null ? recent : wq.error)} err`;
      })(), "accent-slate")}
    </div>
    <div class="sh-sections">
      ${shSectionPanel(`Pi Hardware · ${shFmt(hw.max_temp_c)}°C`, "hardware", "accent-teal", `
        <div class="sh-thermal-grid">${thermalCards}</div>
        <div class="sh-cluster-chips">${clusterChips || "—"}</div>
        <div class="sh-split-grid">
          ${shMetricGrid([
            { k: "Hostname", v: hw.hostname },
            { k: "Fan", v: fan.pwm1_duty_pct != null ? `${fan.pwm1_duty_pct}% ${fanMode}` : fanMode },
            { k: "Cooling", v: coolPip },
            { k: "Load 1/5/15", v: hw.loadavg ? hw.loadavg.join(" / ") : null },
            { k: "RAM used", v: mem.used_mb != null ? `${mem.used_mb} MB (${mem.used_pct}%)` : null },
            { k: "Swap", v: mem.swap_used_pct != null ? `${mem.swap_used_pct}%` : null },
            { k: "Disk staging", v: disk.used_gb != null ? `${disk.used_gb}/${disk.total_gb} GB` : null },
          ])}
          <div class="sh-bars-block">
            <div class="sh-bar-row"><span>RAM</span>${shBar(mem.used_pct, mem.used_pct >= 85 ? "hot" : mem.used_pct >= 70 ? "warm" : "cool")}</div>
            <div class="sh-bar-row"><span>Disk</span>${shBar(disk.used_pct, disk.used_pct >= 85 ? "hot" : disk.used_pct >= 70 ? "warm" : "cool")}</div>
            <div class="sh-bar-row"><span>Fan PWM</span>${shBar(fan.pwm1_duty_pct, "cool")}</div>
          </div>
        </div>
        <div class="sh-storage-chips">${storageChips}</div>
        <div class="sh-subhead">Process roles</div>
        <div class="sh-proc-row">
          ${procHtml("Web", svc.processes && svc.processes.web, true)}
          ${procHtml("Poll", svc.processes && svc.processes.poll, pollSvc.process_alive)}
          ${procHtml("Worker", svc.processes && svc.processes.worker, (roleHb.worker && roleHb.worker.alive) || (svc.roles && svc.roles.worker && svc.roles.worker.alive))}
        </div>
        <div class="sh-subhead">Companion units (optional)</div>
        <div class="sh-src-chip-row">
          ${companions.map((u) => {
            const st = u.active || u.active_state || "—";
            const lvl = u.active_ok ? "ok" : (u.optional ? "info" : "bad");
            return `<span class="sh-pill ${lvl}" title="${escapeHtml(u.unit)}">${escapeHtml(String(u.unit || "").replace(".service", ""))} <strong>${escapeHtml(st)}</strong></span>`;
          }).join("") || '<span class="sh-empty-inline">—</span>'}
        </div>
        <div class="sh-subhead">Discovery regions & poll toggles</div>
        <div class="sh-src-chip-row">
          <span class="sh-pill ${discoveryCfg.discover_us !== false ? "ok" : "warn"}">US discover <strong>${discoveryCfg.discover_us !== false ? "on" : "off"}</strong></span>
          <span class="sh-pill ${discoveryCfg.discover_india ? "ok" : "info"}">India discover <strong>${discoveryCfg.discover_india ? "on" : "off"}</strong></span>
          <span class="sh-db-chip">poll sources <strong class="sh-num">${shFmt(discoveryCfg.poll_sources_enabled)}/${shFmt(discoveryCfg.poll_sources_total)}</strong></span>
          ${(discoveryCfg.india_poll_sources_enabled || []).map((sid) => `<span class="sh-src-chip">${escapeHtml(sid)} <strong>on</strong></span>`).join("")}
        </div>`)}
      ${shSectionPanel(`Database · ${shFmt(db.total_rows)} jobs`, "database", "accent-sky", `
        <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px">
          ${integrityBadge}
          <span class="sh-meta-chip">WAL ${db.wal_bytes != null ? (db.wal_bytes / (1024 * 1024)).toFixed(1) : "—"} MB</span>
          <span class="sh-meta-chip">rev ${shFmt(db.revision)}</span>
          <span class="sh-meta-chip">url_gen ${shFmt(db.url_generation)}</span>
          <span class="sh-meta-chip">FTS lag ${shFmt((db.fts || {}).lag)}</span>
        </div>
        ${shStatusSegBar(sc)}
        <div class="sh-db-chips">${statusChips || "—"}</div>
        <div class="sh-kpi-strip" style="margin:10px 0">
          ${shKpiCard("+1h", vel["1h"], "inserts", "accent-green")}
          ${shKpiCard("+24h", vel["24h"], "inserts", "accent-teal")}
          ${shKpiCard("+7d", vel["7d"], "inserts", "accent-indigo")}
          ${shKpiCard("needs_url", db.needs_url_open, `total ${shFmt(db.needs_url_total)}`, "accent-amber")}
        </div>
        ${shMetricGrid([
          { k: "Journal", v: db.journal_mode },
          { k: "DB file MB", v: db.file && db.file.bytes != null ? (db.file.bytes / (1024 * 1024)).toFixed(1) : null },
          { k: "Integrity", v: (db.integrity && db.integrity.message) || "—" },
          { k: "FTS rows", v: (db.fts || {}).job_search_rows },
          { k: "url_gen_events", v: ((db.events || {}).url_gen_events || {}).rows },
          { k: "slim_rev_events", v: ((db.events || {}).slim_rev_events || {}).rows },
        ])}
        <div class="sh-subhead">Open region breakdown (discovered)</div>
        <div class="sh-src-chip-row">
          ${Object.entries(regionOpen).map(([r, n]) => `<span class="sh-pill ${r === "india" ? "ok" : r === "us" ? "cool" : "info"}">${escapeHtml(r)} <strong class="sh-num">${shFmt(n)}</strong></span>`).join("") || "—"}
          <span class="sh-db-chip">JD incomplete open <strong class="sh-num">${shFmt(db.jd_incomplete_open)}</strong></span>
        </div>
        <div class="sh-subhead">Queue sidebar vs DB</div>
        <div class="sh-queue-chips">
          ${Object.entries(qc).map(([k, v]) => `<span class="sh-queue-chip">${escapeHtml(k)} <strong class="sh-num">${shFmt(v)}</strong></span>`).join("")}
          <span class="sh-queue-chip">discovered <strong class="sh-num">${shFmt(sc.discovered)}</strong></span>
        </div>`)}
      ${shSectionPanel(`Polling · ${okCount}/${pol.enabled_count || 0} OK · ${sources.length} sources`, "polling", "accent-coral", `
        <div class="sh-src-chip-row">
          <span class="sh-pill ok">${shFmt(pol.enabled_count)} enabled</span>
          <span class="sh-pill ${pol.stale_enabled_no_circuit ? "stale" : "ok"}">${shFmt(pol.stale_enabled_no_circuit)} stale</span>
          <span class="sh-pill ${pol.open_circuits_count ? "circuit" : "ok"}">${shFmt(pol.open_circuits_count)} circuits</span>
          <span class="sh-db-chip">ATS due ${shFmt(pol.ats_due_count)}</span>
          <span class="sh-db-chip">304 ${pm["304_rate_pct"] != null ? `${pm["304_rate_pct"]}%` : "—"}</span>
          <span class="sh-db-chip">tick ${escapeHtml(String(pol.last_tick_at || "—").slice(0, 19))}</span>
        </div>
        <div class="sh-filter-bar" id="sh-source-filter">
          ${["all", "stale", "circuit", "hot", "cold", "scout", "disabled"].map((f) => (
            `<button type="button" data-filter="${f}" class="${f === "all" ? "active" : ""}">${f}</button>`
          )).join("")}
          <input type="search" id="sh-source-search" placeholder="Search sources…" class="sh-search-input" />
        </div>
        <div class="sh-table-wrap"><table class="sh-table sh-table-dense"><thead><tr>
          <th data-sort="label">Source</th><th>Tier</th><th data-sort="status">Status</th>
          <th data-sort="age_s">Poll age</th><th data-sort="interval_s">Interval</th><th data-sort="ratio">Ratio</th>
          <th data-sort="db_24h">DB 24h</th><th>Last DB</th>
          <th data-sort="consecutive_failed">Fails</th><th>Circuit</th><th>Outcome</th><th>Last error</th>
        </tr></thead><tbody id="sh-sources-tbody"></tbody></table></div>`)}
      ${shSectionPanel("Merging & Ingest", "ingest", "accent-amber", `
        ${mergeCards}
        ${shMetricGrid([
          { k: "p50", v: logTail.merge_done_p50_s },
          { k: "p90", v: logTail.merge_done_p90_s },
          { k: "max", v: logTail.merge_done_max_s },
          { k: "latest", v: logTail.merge_done_latest_s },
          { k: "slim-rev replay", v: logTail.slim_rev_replay_latest_s },
          { k: "writer ok", v: logTail.merge_writer_ok_lines },
          { k: "writer err", v: logTail.merge_writer_error_lines },
        ])}
        <div class="sh-subhead">Relevant new by source (today)</div>
        <div class="sh-src-chip-row">${relevantChips || "—"}</div>
        <div class="sh-subhead">Recent merge events</div>
        <div class="sh-event-chips">${eventChips}</div>`)}
      ${shSectionPanel("Dedup, Tombstones & Pruning", "dedup", "accent-violet", `
        <div class="sh-bar-row"><span>url-keys replay</span>${shBar(50, "cool")}<span class="sh-num">${shFmt(logTail.url_keys_replay_latest_ms)} ms</span></div>
        <div class="sh-bar-row"><span>url-keys scanned</span>${shBar(50, "cool")}<span class="sh-num">${shFmt(logTail.url_keys_scanned_latest_s)} s</span></div>
        ${shMetricGrid([
          { k: "blocked_urls MB", v: dedup.blocked_urls && dedup.blocked_urls.bytes != null ? (dedup.blocked_urls.bytes / (1024 * 1024)).toFixed(2) : null },
          { k: "blocked keys", v: (dedup.blocked_urls && (dedup.blocked_urls.url_keys ?? dedup.blocked_urls.url_keys_estimate)) },
          { k: "tombstones", v: dedup.blocked_urls && dedup.blocked_urls.tombstones },
          { k: "skip_urls MB", v: dedup.skip_urls && dedup.skip_urls.bytes != null ? (dedup.skip_urls.bytes / 1024).toFixed(1) : null },
          { k: "listings files", v: dedup.listings && dedup.listings.file_count },
          { k: "listings MB", v: dedup.listings && dedup.listings.bytes != null ? (dedup.listings.bytes / (1024 * 1024)).toFixed(1) : null },
          { k: "poll_metrics shards", v: dedup.poll_metrics && dedup.poll_metrics.shard_count },
          { k: "poll_metrics MB", v: dedup.poll_metrics && dedup.poll_metrics.mb },
          { k: "prune mentions", v: (dedup.listing_retention && dedup.listing_retention.prune_mentions_in_tail) },
        ])}`)}
      ${shSectionPanel("Resolving, Backfill & Worker Queue", "resolve", "accent-indigo", `
        <div class="sh-kpi-strip">
          ${shKpiCard("needs_url open", resolve.needs_url_open, `total ${shFmt(resolve.needs_url_total)}`, "accent-amber")}
          ${shKpiCard("backfill filled", resolve.backfill && resolve.backfill.filled, resolve.backfill && resolve.backfill.finished_at, "accent-teal")}
        </div>
        ${resolve.backfill ? shMetricGrid([
          { k: "attempted", v: resolve.backfill.attempted },
          { k: "failed", v: resolve.backfill.failed },
          { k: "timeouts", v: resolve.backfill.timeouts },
          { k: "block_pages", v: resolve.backfill.block_pages },
        ]) : ""}
        <div class="sh-wq-grid">
          <div class="sh-wq-tile pending"><div class="n sh-num">${shFmt(wq.pending)}</div>Pending</div>
          <div class="sh-wq-tile running"><div class="n sh-num">${shFmt(wq.running)}</div>Running</div>
          <div class="sh-wq-tile done"><div class="n sh-num">${shFmt(wq.done)}</div>Done</div>
          <div class="sh-wq-tile error"><div class="n sh-num">${shFmt(wq.error)}</div>Errors</div>
        </div>
        <div class="sh-subhead">LinkedIn resolve & desktop Chrome</div>
        <div class="sh-src-chip-row">
          <span class="sh-pill ${liDrain.session_ready || liDrain.last_session_ready ? "ok" : "warn"}">LI session <strong>${liDrain.session_ready || liDrain.last_session_ready ? "ready" : "not ready"}</strong></span>
          <span class="sh-db-chip">pending est <strong class="sh-num">${shFmt(liDrain.pending_estimate)}</strong></span>
          <span class="sh-db-chip">last enq <strong class="sh-num">${shFmt(liDrain.last_enqueued)}</strong></span>
          <span class="sh-pill ${deskChrome.enabled ? "ok" : "info"}">desktop Chrome <strong>${deskChrome.enabled ? "on" : "off (Pi)"}</strong></span>
          ${deskChrome.enabled ? `<span class="sh-pill ${deskChrome.cdp_reachable ? "ok" : "bad"}">CDP :${shFmt(deskChrome.cdp_port)} <strong>${deskChrome.cdp_reachable ? "up" : "down"}</strong></span>` : ""}
        </div>
        <div class="sh-subhead">Worker queue by kind</div>
        <div class="sh-src-chip-row">${Object.entries(wqKinds).map(([kind, counts]) => {
          const pending = counts && counts.pending;
          const err = counts && counts.error;
          return `<span class="sh-src-chip">${escapeHtml(kind)} <strong class="sh-num">p${shFmt(pending)} e${shFmt(err)}</strong></span>`;
        }).join("") || "—"}</div>
        <div class="sh-subhead">Recent queue errors</div>
        <div class="sh-err-list">${errList}</div>`)}
      ${shSectionPanel("Web, API & Telemetry", "web", "accent-slate", `
        <div class="sh-src-chip-row">
          <span class="sh-timing-chip">build <strong>${escapeHtml((web.build && web.build.build_id) || "—")}</strong></span>
          <span class="sh-timing-chip">port <strong class="sh-num">${shFmt(web.build && web.build.port)}</strong></span>
          <span class="sh-timing-chip">uptime <strong class="sh-num">${shFmt(web.uptime_s)}s</strong></span>
          <span class="sh-timing-chip">cache rev <strong class="sh-num">${shFmt((web.jobs_list_cache || {}).revision)}</strong></span>
          <span class="sh-timing-chip">pages <strong class="sh-num">${shFmt((web.jobs_list_cache || {}).page_entries)}</strong></span>
          <span class="sh-timing-chip">http_cache <strong class="sh-num">${shFmt(httpCache.rows)}</strong> rows</span>
          ${web.deferred_batch_log && web.deferred_batch_log.bytes != null ? `<span class="sh-timing-chip">deferred log <strong class="sh-num">${(web.deferred_batch_log.bytes / (1024 * 1024)).toFixed(1)}</strong> MB</span>` : ""}
        </div>
        <div class="sh-subhead">Collector section_ms</div>
        <div class="sh-timing-bars">${timingBars || "—"}</div>`)}
    </div>`;

  bindSystemHealthInteractions(root, sources);
  const auto = document.getElementById("system-health-autorefresh");
  const refreshBtn = document.getElementById("system-health-refresh-btn");
  const intervalSel = document.getElementById("system-health-interval");
  if (auto) {
    auto.onchange = () => {
      window._systemHealthAutoOn = !!auto.checked;
      if (auto.checked) ensureSystemHealthAutoRefresh();
      else stopSystemHealthAutoRefresh();
    };
  }
  intervalSel?.addEventListener("change", () => {
    const v = parseInt(intervalSel.value, 10);
    window._systemHealthAutoMs = Number.isFinite(v) ? v : 0;
    if (!v) {
      window._systemHealthAutoOn = false;
      if (auto) auto.checked = false;
      stopSystemHealthAutoRefresh();
    } else if (window._systemHealthAutoOn) ensureSystemHealthAutoRefresh();
  });
  refreshBtn?.addEventListener("click", () => loadSystemHealth({ force: true }));
}

async function loadSystemHealth(opts) {
  opts = opts || {};
  if (!document.body.classList.contains("beta-on")) return;
  const root = document.getElementById("system-health-root");
  if (!root) return;
  if (opts.force || !_systemHealthData) {
    root.querySelector(".sh-empty")?.remove();
  }
  try {
    const fresh = !!(opts && opts.force);
    const res = await fetch(`/api/system-health${fresh ? "?fresh=1" : ""}`, { credentials: "same-origin" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      root.innerHTML = `<div class="sh-empty">System health error (${res.status}): ${escapeHtml(data.error || "unknown")}</div>`;
      return;
    }
    renderSystemHealthPanel(data);
    if (!opts.silent && document.body.classList.contains("beta-on")) {
      prefetchSystemHealthMenuDot();
    }
  } catch (e) {
    root.innerHTML = `<div class="sh-empty">Could not load system health: ${escapeHtml(String(e))}</div>`;
  }
}

function ensureSystemHealthAutoRefresh() {
  if (!window._systemHealthAutoOn || mainView !== "system-health") return;
  stopSystemHealthAutoRefresh();
  const ms = Number(window._systemHealthAutoMs) || 30000;
  _systemHealthAutoTimer = setInterval(() => {
    if (mainView === "system-health") loadSystemHealth({ silent: true });
  }, ms);
}

function stopSystemHealthAutoRefresh() {
  if (_systemHealthAutoTimer) {
    clearInterval(_systemHealthAutoTimer);
    _systemHealthAutoTimer = null;
  }
}

async function prefetchSystemHealthMenuDot() {
  if (!document.body.classList.contains("beta-on")) {
    syncSystemHealthMenuDot(null);
    return;
  }
  if (_systemHealthData && _systemHealthData.status) {
    syncSystemHealthMenuDot(_systemHealthData.status);
    return;
  }
  try {
    const res = await fetch("/api/system-health", { credentials: "same-origin" });
    const data = await res.json();
    if (res.ok) syncSystemHealthMenuDot(data.status || "amber");
  } catch (_) { /* ignore */ }
}

// Expose for brand menu onclick / console / diagram hover Abort.
window.setMainView = setMainView;
window.abortDiscoverSource = abortDiscoverSource;
window.abortDiscover = abortDiscover;
window.runDiscover = runDiscover;

// ------------------------------------------------------------ Utility pane

function openUtil(tab) {
  const pane = document.getElementById("console-pane");
  if (!pane) return;
  // Profile is the only util view; clicking Profile again closes it.
  if (tab === "profile" && !pane.classList.contains("hidden")) {
    pane.classList.add("hidden");
    return;
  }
  pane.classList.remove("hidden");
  for (const v of document.querySelectorAll(".util-view")) {
    v.classList.toggle("active", v.id === `view-${tab}`);
  }
  if (tab === "profile") loadProfile();
}

function closeUtil() {
  const pane = document.getElementById("console-pane");
  if (pane) pane.classList.add("hidden");
}

// -------------------------------------------------------------- Profile

async function loadProfile() {
  const res = await fetch("/api/profile");
  const data = await res.json();
  document.getElementById("profile-editor").value = JSON.stringify(data, null, 2);
}

async function saveProfile() {
  const raw = document.getElementById("profile-editor").value;
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (e) {
    alert("Not valid JSON: " + e.message);
    return;
  }
  const { ok } = await apiPost("/api/profile", parsed, { alertOnError: false });
  if (ok) alert("Profile saved."); else alert("Save failed.");
}

// ------------------------------------------------------------------ Cron

let cronJobId = null;
let cronHour = 9;
let cronMinute = 0;

function formatCronClock(hour, minute) {
  const h = ((Number(hour) % 24) + 24) % 24;
  const m = ((Number(minute) % 60) + 60) % 60;
  const ampm = h >= 12 ? "pm" : "am";
  const h12 = h % 12 || 12;
  return m ? `${h12}:${String(m).padStart(2, "0")}${ampm}` : `${h12}${ampm}`;
}

function parseCronExpr(expr) {
  const parts = String(expr || "").trim().split(/\s+/);
  if (parts.length < 2) return { minute: 0, hour: 9 };
  const minute = Number.parseInt(parts[0], 10);
  const hour = Number.parseInt(parts[1], 10);
  if (Number.isNaN(minute) || Number.isNaN(hour)) return { minute: 0, hour: 9 };
  return { minute: Math.min(59, Math.max(0, minute)), hour: Math.min(23, Math.max(0, hour)) };
}

function syncCronUI(enabled) {
  const hm = `${String(cronHour).padStart(2, "0")}:${String(cronMinute).padStart(2, "0")}`;
  let hint = "Turn on to schedule daily coverage (catch-up + lean poll).";
  if (enabled == null) hint = "Cron job not found (job-hunter-daily).";
  else if (enabled) {
    hint = `Runs CONTINUOUS coverage (catch-up then lean poll) at ${formatCronClock(cronHour, cronMinute)} local — never independent Discover.`;
  }
  cronState = { enabled, hm, hint };
  const el = document.getElementById("cron-toggle");
  if (el) {
    el.disabled = enabled == null;
    el.checked = !!enabled;
  }
  const label = document.getElementById("cron-label");
  if (label) {
    label.textContent = enabled === true ? "Cron ON" : (enabled === false ? "Cron OFF" : "Cron");
    label.classList.toggle("cron-on", enabled === true);
    label.classList.toggle("cron-off", enabled === false);
    if (enabled == null) label.classList.remove("cron-on", "cron-off");
  }
  const timeEl = document.getElementById("cron-time");
  if (timeEl) {
    timeEl.disabled = enabled == null;
    timeEl.value = hm;
  }
  const hintEl = document.getElementById("cron-hint");
  if (hintEl) hintEl.textContent = hint;
}


async function loadCron() {
  try {
    const res = await fetch("/api/cron");
    const data = await res.json();
    if (data.error || !data.id) {
      syncCronUI(null);
      return;
    }
    cronJobId = data.id;
    const hm = data.hour != null && data.minute != null
      ? { hour: data.hour, minute: data.minute }
      : parseCronExpr(data.schedule && data.schedule.expr);
    cronHour = hm.hour;
    cronMinute = hm.minute;
    syncCronUI(!!data.enabled);
  } catch (e) { /* ignore */ }
}

function syncContinuousPollUI(running, hint, meta) {
  const paused = !!(meta && meta.paused_for_discovery)
    || !!(discoveryState && discoveryState.running && !running);
  const willRestore = !!(meta && meta.restore_after_discovery);
  const catchup = !!(meta && meta.catchup);
  const userEnabled = meta && typeof meta.user_poll_enabled === "boolean"
    ? !!meta.user_poll_enabled
    : null;
  // Sticky pref drives the toggle; running/catchup are live process signals.
  const showOn = userEnabled != null
    ? (userEnabled || catchup)
    : (!!running || catchup);
  continuousPollState = {
    ...(continuousPollState || {}),
    ...(meta && typeof meta === "object" ? meta : {}),
    running: !!running,
    catchup,
    paused_for_discovery: paused,
    restore_after_discovery: willRestore,
    hint: hint || null,
  };
  const el = document.getElementById("continuous-poll-toggle");
  if (el) {
    el.checked = showOn;
    el.disabled = paused && !catchup;
  }
  const label = document.getElementById("continuous-poll-label");
  if (label) {
    label.textContent = catchup
      ? "CATCHING UP"
      : ((paused && !running && !showOn) ? "PAUSED" : "POLL");
    label.classList.toggle("poll-on", showOn);
    label.classList.toggle("poll-off", !showOn);
  }
  const hintEl = document.getElementById("continuous-poll-hint");
  if (hintEl) {
    const base = hint || (catchup
      ? "Coverage catch-up running — lean poll starts after."
      : (paused
      ? (willRestore
        ? "Paused while coverage catch-up runs — continuous poll will resume when it finishes."
        : "Paused while coverage catch-up runs — continuous poll stays off until it finishes.")
      : (showOn
        ? "Coverage ON — lean continuous poll (catch-up on enable after downtime)."
        : "Off — turn ON for catch-up + lean continuous coverage.")));
    hintEl.textContent = `${base} Use the CONTINUOUS toggle on the toolbar.`;
  }
  const logWrap = document.getElementById("continuous-poll-log");
  if (logWrap) logWrap.hidden = !showOn;
  const strip = document.getElementById("continuous-poll-live-strip");
  if (strip) {
    strip.hidden = !showOn;
    strip.classList.toggle("poll-on", showOn);
  }
  ensureContinuousPollActivityPolling(showOn);
  try { updateDiscoveryChip(); } catch (_) { /* ignore */ }
  try { pushCoverageHealthToPipeline(); } catch (_) { /* ignore */ }
}

function renderContinuousPollReqCounts(activity) {
  const el = document.getElementById("continuous-poll-req-counts");
  if (!el) return;
  const total = activity && activity.request_count_total != null
    ? Number(activity.request_count_total)
    : null;
  const recent = activity && activity.request_count_10m != null
    ? Number(activity.request_count_10m)
    : null;
  if (total == null && recent == null) {
    el.textContent = "req —";
    return;
  }
  el.textContent = `req ${total != null ? total : "—"} · ${recent != null ? recent : "—"}/10m`;
}

function renderContinuousPollLog(activity) {
  const body = document.getElementById("continuous-poll-log-body");
  const stripBody = document.getElementById("continuous-poll-strip-body");
  const lines = (activity && Array.isArray(activity.lines)) ? activity.lines : [];
  const text = lines.length
    ? lines.slice(-40).map((ln) => ln.text || "").filter(Boolean).join("\n")
    : (activity && activity.running ? "Waiting for ticks…" : "Poll off");
  if (body) body.textContent = text;
  if (stripBody) {
    const tail = lines.slice(-8).map((ln) => ln.text || "").filter(Boolean);
    stripBody.textContent = tail.length ? tail.join("\n") : text;
  }
  const meta = document.getElementById("continuous-poll-strip-meta");
  if (meta && activity) {
    const bits = [];
    if (activity.last_unit) {
      bits.push(String(activity.last_unit).replace(":", "/"));
    } else if (activity.last_source) {
      bits.push(String(activity.last_source));
    }
    if (activity.last_outcome) bits.push(activity.last_outcome);
    if (activity.relevant_new != null) bits.push(`${activity.relevant_new} relevant`);
    else if (activity.new_urls != null) bits.push(`+${activity.new_urls} new`);
    meta.textContent = bits.length ? bits.join(" · ") : (activity.running ? "polling…" : "off");
  }
  renderContinuousPollReqCounts(activity);
}

function computeCoverageHealth() {
  const poll = continuousPollState || {};
  const disc = discoveryState || {};
  const orch = String(poll.orchestrator_state || "");
  const intent = String(poll.orchestrator_intent || "");
  const running = !!(poll.running || poll.catchup);
  const paused = !!poll.paused_for_discovery;

  // Real degraded: coverage intended ON but process dead (not Discover-paused).
  if (intent === "on" && !running && !paused) {
    return { level: "issue", title: "Coverage ON but poll process not running" };
  }
  if ((orch === "polling" || orch === "catchup") && !running && !paused) {
    return { level: "issue", title: "Orchestrator active but poll not running" };
  }

  // Lean poll running but state file stopped updating — process likely wedged.
  if (
    running &&
    !poll.catchup &&
    poll.pid &&
    poll.state_updated_at
  ) {
    const updated = Date.parse(String(poll.state_updated_at));
    if (!Number.isNaN(updated)) {
      const staleMin = (Date.now() - updated) / 60000;
      if (staleMin >= 15) {
        return {
          level: "issue",
          title: `Poll state stale (${Math.floor(staleMin)}m since last tick)`,
        };
      }
    }
  }

  // Catch-up hard/soft stuck — only while catch-up still owns coverage.
  // Residual timeout_reason after lean polling must not keep the dot orange.
  if (poll.catchup) {
    if (poll.catchup_timeout_reason) {
      return {
        level: "issue",
        title: `Catch-up issue: ${String(poll.catchup_timeout_reason)}`,
      };
    }
    const soft = poll.catchup_soft_timeout_min;
    const elapsed = poll.catchup_elapsed_min;
    if (
      soft != null &&
      elapsed != null &&
      !Number.isNaN(Number(soft)) &&
      !Number.isNaN(Number(elapsed)) &&
      Number(elapsed) >= Number(soft)
    ) {
      return { level: "issue", title: "Catch-up running longer than expected" };
    }
  }

  // Healthy lean poll / active catch-up wins over Discover checkpoint residue.
  // Merge coverage intentionally leaves incomplete catch-up checkpoints when
  // flipping to lean polling — that must stay green while the poll is live.
  if (running || orch === "polling" || orch === "catchup") {
    return {
      level: "ok",
      title: poll.catchup ? "Catch-up running" : "Coverage / poll running",
    };
  }

  // No poll covering — stranded incomplete Discover is a real issue.
  if (
    typeof discoveryRunIncomplete === "function" &&
    discoveryRunIncomplete(disc) &&
    !(disc && disc.running)
  ) {
    return { level: "issue", title: "Incomplete discovery run stranded" };
  }
  return { level: "off", title: "Coverage off" };
}

function _fmtPollAge(seconds) {
  const n = Number(seconds);
  if (seconds == null || Number.isNaN(n) || n < 0) return "—";
  if (n < 60) return `${Math.round(n)}s`;
  if (n < 3600) return `${Math.floor(n / 60)}m ${Math.round(n % 60)}s`;
  const h = Math.floor(n / 3600);
  const m = Math.floor((n % 3600) / 60);
  return `${h}h ${m}m`;
}

function _fmtPollTsShort(ts) {
  if (!ts) return "—";
  const s = String(ts);
  const m = s.match(/T(\d{2}:\d{2}:\d{2})/);
  return m ? m[1] : s.slice(0, 19);
}

function buildPollHealthPanelText(activity) {
  const h = computeCoverageHealth();
  const poll = continuousPollState || {};
  const act = (activity && typeof activity === "object")
    ? activity
    : (continuousPollActivity || {});
  const disc = discoveryState || {};
  const circuits = Array.isArray(act.open_circuits) ? act.open_circuits : [];
  const adzUs = act.adzuna_us || null;
  const adzIn = act.adzuna || null;
  const adzBits = [];
  if (adzUs) {
    adzBits.push(
      `US exit=${adzUs.last_exit_code != null ? adzUs.last_exit_code : "—"}`
      + ` @ ${_fmtPollTsShort(adzUs.last_checked_at)}`
      + (adzUs.circuit_open_until ? ` CIRCUIT` : ""),
    );
  }
  if (adzIn) {
    adzBits.push(
      `IN exit=${adzIn.last_exit_code != null ? adzIn.last_exit_code : "—"}`
      + ` @ ${_fmtPollTsShort(adzIn.last_checked_at)}`
      + (adzIn.circuit_open_until ? ` CIRCUIT` : ""),
    );
  }
  const reqTotal = act.request_count_total != null ? act.request_count_total
    : (poll.request_count_total != null ? poll.request_count_total : "—");
  const req10 = act.request_count_10m != null ? act.request_count_10m
    : (poll.request_count_10m != null ? poll.request_count_10m : "—");
  const lines = [
    `dot: ${h.level.toUpperCase()} — ${h.title}`,
    `running: ${poll.running ? "yes" : "no"}   intent: ${poll.orchestrator_intent || "—"}   orch: ${poll.orchestrator_state || "—"}`,
    `pid: ${poll.pid != null ? poll.pid : "—"}   uptime: ${_fmtPollAge(poll.uptime_s)}`,
    `merge: ${poll.merge_enabled === false ? "off" : "on"}   independent Discover: ${poll.independent_discover_allowed ? "allowed" : "blocked"}`,
    `paused_for_discovery: ${poll.paused_for_discovery ? "yes" : "no"}   discovery_running: ${poll.discovery_running ? "yes" : "no"}`,
    `catchup: ${poll.catchup ? "ON" : "off"}   gap_h: ${poll.gap_hours != null ? poll.gap_hours : "—"}   lookback_d: ${poll.catchup_lookback_days != null ? poll.catchup_lookback_days : "—"}`,
    `catchup_run_id: ${poll.catchup_run_id || "—"}`,
    `catchup_timeout: ${poll.catchup_timeout_reason || "—"}   elapsed_min: ${poll.catchup_elapsed_min != null ? poll.catchup_elapsed_min : "—"}`,
    `req: ${reqTotal} total · ${req10}/10m`,
    `last tick: ${_fmtPollTsShort(act.last_tick_at || poll.last_tick_at)}   unit: ${act.last_unit || poll.last_unit || "—"}   ${act.last_outcome || poll.last_outcome || ""}`.trimEnd(),
    `boards: ${(act.active_sources || poll.active_sources || []).slice(0, 8).join(", ") || "—"}`,
    `ATS units: ${act.unit_count != null ? act.unit_count : "—"}   sources: ${act.source_count != null ? act.source_count : "—"}   due: ${act.ats_due_count != null ? act.ats_due_count : "—"}`,
    `circuits open: ${circuits.length ? circuits.slice(0, 4).map((c) => c.id).join(", ") : "none"}`,
    `Adzuna: ${adzBits.length ? adzBits.join(" · ") : "—"}`,
    `Discover residual: ${disc.resume_available || (disc.error && String(disc.error).startsWith("Incomplete")) ? (disc.error || "incomplete") : "none"}`,
  ];
  return lines.join("\n");
}

function pushCoverageHealthToPipeline(activity) {
  if (!_discoveryPipelineHandle) return;
  const h = computeCoverageHealth();
  try {
    if (typeof _discoveryPipelineHandle.setCoverageHealth === "function") {
      _discoveryPipelineHandle.setCoverageHealth(h.level, h.title);
    }
    if (typeof _discoveryPipelineHandle.setPollHealthPanel === "function") {
      _discoveryPipelineHandle.setPollHealthPanel(buildPollHealthPanelText(activity));
    }
  } catch (_) { /* ignore */ }
}

function pushContinuousPollToPipeline(activity) {
  if (!_discoveryPipelineHandle) return;
  if (activity && typeof activity === "object") {
    continuousPollActivity = activity;
    // Refresh orch/pid/uptime without storing the full activity blob on state.
    const keep = [
      "running", "pid", "uptime_s", "catchup", "paused_for_discovery",
      "restore_after_discovery", "discovery_running", "orchestrator_state",
      "orchestrator_intent", "gap_hours", "catchup_lookback_days",
      "catchup_started_at", "catchup_completed_at", "catchup_run_id",
      "catchup_elapsed_min", "catchup_soft_timeout_min", "catchup_hard_timeout_min",
      "catchup_timeout_reason", "merge_enabled", "independent_discover_allowed",
      "last_tick_at", "last_unit", "last_outcome", "last_source",
      "request_count_total", "request_count_10m", "active_sources",
    ];
    const patch = {};
    for (const k of keep) {
      if (activity[k] !== undefined) patch[k] = activity[k];
    }
    continuousPollState = {
      ...(continuousPollState || {}),
      ...patch,
      running: !!(activity.running || activity.catchup),
      catchup: !!activity.catchup,
    };
  }
  const h = computeCoverageHealth();
  const payload = {
    ...(activity && typeof activity === "object" ? activity : { running: false }),
    coverage_health: h.level,
    coverage_health_title: h.title,
  };
  try {
    // Coverage +N today (ET) — same definition as the Coverage chip.
    if (typeof countOpenPulledToday === "function" && typeof jobs !== "undefined") {
      payload.open_pulled_today = countOpenPulledToday(jobs);
    }
  } catch (_) { /* ignore */ }
  try {
    if (typeof _discoveryPipelineHandle.ingestContinuousPoll === "function") {
      _discoveryPipelineHandle.ingestContinuousPoll(payload);
    } else if (typeof _discoveryPipelineHandle.setCoverageHealth === "function") {
      _discoveryPipelineHandle.setCoverageHealth(h.level, h.title);
    }
    if (typeof _discoveryPipelineHandle.setPollHealthPanel === "function") {
      _discoveryPipelineHandle.setPollHealthPanel(buildPollHealthPanelText(activity));
    }
  } catch (_) { /* ignore */ }
}

function ensureContinuousPollLiveStrip() {
  let strip = document.getElementById("continuous-poll-live-strip");
  if (strip) {
    // Re-home into diagram empty space if still sitting as a full-width sibling.
    const host = document.querySelector('#discovery-pipeline-root [data-dp="poll-log-host"]')
      || document.querySelector('[data-dp="poll-log-host"]');
    if (host && strip.parentElement !== host) {
      host.appendChild(strip);
    }
    return strip;
  }
  const host = document.querySelector('#discovery-pipeline-root [data-dp="poll-log-host"]')
    || document.querySelector('[data-dp="poll-log-host"]')
    || document.querySelector("#discovery-pipeline-root .dp-stage-wrap");
  if (!host) return null;
  strip = document.createElement("div");
  strip.id = "continuous-poll-live-strip";
  strip.className = "continuous-poll-live-strip";
  strip.hidden = true;
  strip.setAttribute("aria-live", "polite");
  strip.innerHTML = `
    <div class="continuous-poll-strip-top">
      <span class="continuous-poll-strip-badge"><span class="dp-live-dot" aria-hidden="true"></span> Poll</span>
      <span class="continuous-poll-strip-meta" id="continuous-poll-strip-meta">—</span>
    </div>
    <pre class="continuous-poll-strip-body" id="continuous-poll-strip-body"></pre>
  `;
  host.appendChild(strip);
  return strip;
}

function ensureContinuousPollActivityPolling(running) {
  if (_continuousPollActivityTimer) {
    clearInterval(_continuousPollActivityTimer);
    _continuousPollActivityTimer = null;
  }
  if (!isDashboardVisible()) return;
  const ms = (typeof mainView !== "undefined" && mainView === "discovery")
    ? CONTINUOUS_POLL_ACTIVITY_MS
    : CONTINUOUS_POLL_ACTIVITY_MS_IDLE;
  const tick = () => { loadContinuousPollActivity(); };
  // First paint: /api/jobs must win. Activity starts after _notePollSuccess.
  if (_pollEverSucceeded) tick();
  _continuousPollActivityTimer = setInterval(tick, ms);
  if (!running) {
    const strip = document.getElementById("continuous-poll-live-strip");
    if (strip) strip.hidden = true;
  } else {
    ensureContinuousPollLiveStrip();
  }
}

async function loadContinuousPollActivity() {
  if (isGuestRole()) return;
  if (!_pollEverSucceeded) return;
  try {
    const res = await fetch("/api/continuous-poll/activity?limit=60");
    const data = await res.json();
    if (data.error) return;
    continuousPollActivity = data;
    if (typeof data.running === "boolean" &&
        (!!data.running) !== !!(continuousPollState && continuousPollState.running)) {
      syncContinuousPollUI(!!data.running, null, data);
    }
    renderContinuousPollLog(data);
    pushContinuousPollToPipeline(data);
  } catch (e) { /* ignore */ }
}

async function loadContinuousPoll() {
  if (isGuestRole()) return;
  try {
    const res = await fetch("/api/continuous-poll");
    const data = await res.json();
    if (data.error) {
      syncContinuousPollUI(false, "Could not read continuous poll status.");
      return;
    }
    const paused = !!data.paused_for_discovery;
    const willRestore = !!data.restore_after_discovery;
    const userOn = data.user_poll_enabled !== false;
    const hint = paused
      ? (willRestore
        ? "Paused while Discover runs — continuous poll will resume when Discover finishes."
        : "Paused while Discover runs — continuous poll stays off until Discover finishes.")
      : ((data.running || userOn)
        ? "Background adaptive poll active (paused automatically during Discover)."
        : "Off by default — HOT ATS + aggregator delta polling.");
    syncContinuousPollUI(!!data.running, hint, data);
    // Always load activity for request counts (and log when running).
    await loadContinuousPollActivity();
  } catch (e) { /* ignore */ }
}

async function toggleContinuousPoll() {
  const el = document.getElementById("continuous-poll-toggle");
  const wantOn = !!(el && el.checked);
  if (el) el.disabled = true;
  try {
    // Catch-up owns the pipeline under CONTINUOUS — don't block toggle OFF.
    if (wantOn && discoveryState && discoveryState.running
        && !(continuousPollState && continuousPollState.catchup)
        && continuousPollState && continuousPollState.independent_discover_allowed !== false) {
      alert("Continuous poll stays off while Discover is running.");
      await loadContinuousPoll();
      return;
    }
    const path = wantOn ? "/api/continuous-poll/start" : "/api/continuous-poll/stop";
    const { ok, data, status } = await apiPost(path, {}, { alertOnError: false });
    // Idempotent On while already live is success (never leave toast+Off mismatch).
    const alreadyOk = wantOn && data && (
      data.already_running === true
      || data.error === "already running"
    );
    if (!ok && !alreadyOk) {
      alert(data.error || `Could not ${wantOn ? "start" : "stop"} continuous poll (${status})`);
    }
  } catch (e) {
    alert(String(e));
  }
  // Always re-sync toggle from status (pref + live PID) — never leave optimistic drift.
  await loadContinuousPoll();
}
window.toggleContinuousPoll = toggleContinuousPoll;

function defaultPollSourceEnabled(id) {
  if (!id) return false;
  // Scout slow-lane ON by default (Indeed/LinkedIn); server map is source of truth.
  if (isIndiaOnlySource(id)) return false;
  return true;
}

function applyPollSourcesPayload(data) {
  if (!data || typeof data !== "object") return;
  continuousPollSources = {
    enabled: data.enabled && typeof data.enabled === "object" ? data.enabled : {},
    sources: Array.isArray(data.sources) ? data.sources : [],
  };
}

async function loadContinuousPollSources() {
  if (isGuestRole()) return;
  try {
    const res = await fetch("/api/continuous-poll/sources");
    const data = await res.json();
    if (data.error) return;
    applyPollSourcesPayload(data);
  } catch (e) { /* ignore */ }
}

async function togglePollSource(sourceId, enabled) {
  const { ok, data, status } = await apiPost("/api/continuous-poll/sources", {
    id: sourceId,
    enabled: !!enabled,
  }, { alertOnError: false });
  if (!ok) {
    alert((data && data.error) || `Could not save poll source (${status})`);
    await loadContinuousPollSources();
    return;
  }
  applyPollSourcesPayload(data);
  renderDiscoverPopover(discoveryState);
}
window.togglePollSource = togglePollSource;

async function toggleCron() {
  const el = document.getElementById("cron-toggle");
  const enable = !!(el && el.checked);
  try {
    const { ok, data, status } = await apiPost("/api/cron/toggle", { enable }, { alertOnError: false });
    if (!ok) {
      alert(data.error || `Could not ${enable ? "enable" : "disable"} cron (${status})`);
    }
  } catch (e) {
    alert(String(e));
  }
  await loadCron();
}

async function saveCronSchedule() {
  const timeEl = document.getElementById("cron-time");
  const raw = (timeEl && timeEl.value) || "09:00";
  const [hs, ms] = raw.split(":");
  const hour = Number.parseInt(hs, 10);
  const minute = Number.parseInt(ms || "0", 10);
  if (Number.isNaN(hour) || Number.isNaN(minute) || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
    alert("Enter a valid time (HH:MM).");
    return;
  }
  const { ok, data, status } = await apiPost("/api/cron/schedule", { hour, minute, time: raw }, { alertOnError: false });
  if (!ok) {
    alert(data.error || `Could not update schedule (${status})`);
    return;
  }
  cronHour = hour;
  cronMinute = minute;
  await loadCron();
}

try {
  bindOpsChrome();
} catch (chromeErr) {
  console.error("bindOpsChrome failed", chromeErr);
}
// job_sort.js should load first; fall back so a failed script tag doesn't brick render().
if (typeof compareByPosted !== "function") {
  console.error("job_sort.js missing — using posted-date sort fallbacks");
  globalThis.compareByPosted = (a, b) => {
    const at = Date.parse((a && (a.date_posted || a.date_posted_fallback)) || "") || 0;
    const bt = Date.parse((b && (b.date_posted || b.date_posted_fallback)) || "") || 0;
    return bt - at;
  };
}
if (typeof compareByPulled !== "function") {
  globalThis.compareByPulled = (a, b) => {
    const at = Date.parse((a && (a.created_at || a.discovered_at || a.first_seen)) || "") || 0;
    const bt = Date.parse((b && (b.created_at || b.discovered_at || b.first_seen)) || "") || 0;
    if (at !== bt) return bt - at;
    return compareByPosted(a, b);
  };
}
if (typeof datePostedSortKey !== "function") {
  globalThis.datePostedSortKey = (job) => {
    const t = datePostedTime(job);
    return t == null ? -Infinity : t;
  };
}
if (typeof jobPostedDisplay !== "function") {
  globalThis.jobPostedDisplay = (job) => {
    const parse = (raw) => {
      const s = String(raw == null ? "" : raw).trim();
      const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
      if (m) return new Date(+m[1], +m[2] - 1, +m[3]).getTime();
      const t = Date.parse(s);
      return Number.isNaN(t) ? NaN : t;
    };
    const exact = job && job.date_posted;
    if (exact != null && exact !== "") {
      const t = parse(exact);
      if (!Number.isNaN(t)) return { time: t, iso: exact, approx: false };
    }
    const fb = job && job.date_posted_fallback;
    if (fb != null && fb !== "") {
      const t = parse(fb);
      if (!Number.isNaN(t)) return { time: t, iso: fb, approx: true };
    }
    return { time: null, iso: null, approx: false };
  };
}
if (typeof postedAgeLabel !== "function") {
  globalThis.postedAgeLabel = (job) => {
    const { time, approx } = jobPostedDisplay(job);
    if (time == null) return "—";
    const posted = new Date(time);
    const ref = new Date();
    const start = Date.UTC(posted.getFullYear(), posted.getMonth(), posted.getDate());
    const end = Date.UTC(ref.getFullYear(), ref.getMonth(), ref.getDate());
    const days = Math.max(0, Math.round((end - start) / 86400000));
    return (approx ? "~" : "") + days + "d";
  };
}
async function applyDashboardSessionRole() {
  try {
    const res = await fetch("/api/session", {
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
      signal: _dashboardBootAbort ? _dashboardBootAbort.signal : undefined,
    });
    if (redirectToLoginIfUnauthorized(res)) return;
    const data = res.ok ? await res.json().catch(() => ({})) : {};
    const role = data && data.role === "guest" ? "guest" : "owner";
    dashboardRole = role;
    document.body?.classList.toggle("role-guest", role === "guest");
    document.body?.classList.toggle("role-owner", role === "owner");
    if (document.body) document.body.dataset.role = role;
    if (role === "guest") {
      queue = "open";
      // Role arrives after chrome bind — never leave a guest with an empty ⋯ sheet.
      if (typeof setMobileActionsOpen === "function") setMobileActionsOpen(false);
    }
  } catch (_) {
    dashboardRole = "owner";
  }
}

/** Soft-reload when server build_id changes after restart/static update.
 *  Session cookie (HttpOnly Path=/ SameSite=Lax) survives reload — login stays. */
const BUILD_POLL_MS = 90000;
let _clientBuildId = "";
let _buildReloadPending = false;
let _buildReloadInFlight = false;

function _isActivelyEditing() {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) return false;
  const tag = String(el.tagName || "").toLowerCase();
  if (tag === "textarea" || tag === "select") return true;
  if (tag === "input") {
    const t = String(el.type || "text").toLowerCase();
    return !["button", "submit", "checkbox", "radio", "file", "hidden", "reset", "image"].includes(t);
  }
  return !!el.isContentEditable;
}

function _performBuildReload(live) {
  if (_buildReloadInFlight) return;
  const key = "jhBuildReload:" + live;
  if (sessionStorage.getItem(key)) return;
  _buildReloadInFlight = true;
  _buildReloadPending = false;
  sessionStorage.setItem(key, "1");
  try {
    if (typeof showToast === "function") {
      showToast("Updating dashboard…", { kind: "ok", title: "Update", ms: 2800 });
    }
  } catch (_) { /* ignore */ }
  // Query bust helps Safari/embedded shells that stick to a cached index.html.
  window.setTimeout(() => {
    const u = new URL(window.location.href);
    u.searchParams.set("jh_boot", String(Date.now()));
    window.location.replace(u.toString());
  }, 350);
}

function _scheduleBuildReload(live) {
  if (_buildReloadInFlight) return;
  // Hidden tab or mid-typing: wait for focus / blur (don't yank the caret).
  if (document.visibilityState !== "visible" || _isActivelyEditing()) {
    _buildReloadPending = true;
    return;
  }
  _performBuildReload(live);
}

async function checkDashboardBuild() {
  try {
    if (!_clientBuildId) {
      const meta = document.querySelector('meta[name="jh-build"]');
      _clientBuildId = (meta && meta.getAttribute("content") || "").trim();
    }
    const res = await fetch("/api/build", {
      cache: "no-store",
      credentials: "same-origin",
      signal: _dashboardBootAbort ? _dashboardBootAbort.signal : undefined,
    });
    if (!res.ok) return;
    const data = await res.json().catch(() => ({}));
    const live = String((data && data.build_id) || "").trim();
    if (!live) return;
    if (!_clientBuildId) {
      _clientBuildId = live;
      return;
    }
    if (live === _clientBuildId) {
      _buildReloadPending = false;
      return;
    }
    _scheduleBuildReload(live);
  } catch (_) { /* ignore */ }
}

function startDashboardBuildWatcher() {
  window.setInterval(() => { checkDashboardBuild(); }, BUILD_POLL_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible") return;
    checkDashboardBuild();
  });
  window.addEventListener("focus", () => {
    if (_buildReloadPending) checkDashboardBuild();
  });
  document.addEventListener("focusout", () => {
    if (!_buildReloadPending) return;
    window.setTimeout(() => {
      if (_buildReloadPending && !_isActivelyEditing()) checkDashboardBuild();
    }, 80);
  });
}

(async () => {
  try {
    _dashboardBootAbort = new AbortController();
    // Don't let a hung /api/build or /api/session hold the first /api/jobs.
    await Promise.race([
      Promise.all([
        checkDashboardBuild(),
        applyDashboardSessionRole(),
      ]),
      new Promise((resolve) => setTimeout(resolve, 1500)),
    ]);
    startDashboardBuildWatcher();
    setTimelineCollapsed(timelineCollapsed);
    render();
    markDashboardPainted();
    poll();
    pollStatus();
    if (!isGuestRole()) {
      loadCron();
      loadContinuousPoll();
      loadPruneSettings();
      await loadContinuousPollSources();
      setInterval(loadCron, 30000);
      setInterval(loadContinuousPoll, 30000);
    }
    renderDiscoverPopover(null);
    syncTestModeToggleUI();
    syncPollTimers();
    window.addEventListener("online", () => {
      poll();
      pollStatus();
      checkDashboardBuild();
    });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") {
        syncPollTimers();
        pauseDiscoveryAnimation();
        if (_continuousPollActivityTimer) {
          clearInterval(_continuousPollActivityTimer);
          _continuousPollActivityTimer = null;
        }
        return;
      }
      syncPollTimers();
      resumeDiscoveryAnimationIfNeeded();
      if (!isGuestRole()) {
        try {
          ensureContinuousPollActivityPolling(
            !!(continuousPollState && continuousPollState.running),
          );
        } catch (_) { /* boot */ }
      }
      poll();
      pollStatus();
    });
  } catch (bootErr) {
    console.error("dashboard boot failed", bootErr);
    showBootError(`Dashboard failed to start (${bootErr}). Hard-refresh or restart the server.`);
  }
})();


// ---------------------------------------------------------- UI lifecycle
// Desktop app / browser tab close must stop the dashboard stack. Each tab
// gets a client_id; heartbeats track connected clients. Closing one of many
// tabs only removes that client — last tab sendBeacon / Quit / Cmd+Q shuts
// down. Idle heartbeat stall does NOT auto-quit.
// Refresh → POST /api/restart (cleanup + relaunch server) then reload *this*
// window in place — never window.close(). Quit / header X / last-window close
// → POST /api/shutdown (no restart flag); launcher then kills dedicated
// dashboard Chrome and exits the Dock applet.
const UI_CLIENT_STORAGE_KEY = "jobHunterDashboardClientId";
const UI_HEARTBEAT_MS = 5000;
let _dashboardRestartInFlight = false;
let _dashboardQuitInFlight = false;
// launch_dashboard.sh hard-reloads via Cmd+Shift+R; beforeunload must not kill the stack.
let _dashboardHardReloadInFlight = false;
// macOS Cmd+Q on CfT --app=; force shutdown so sendBeacon survives hard kill.
let _dashboardCmdQInFlight = false;
window.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.shiftKey && String(e.key || "").toLowerCase() === "r") {
    _dashboardHardReloadInFlight = true;
  }
  if (e.metaKey && !e.shiftKey && !e.ctrlKey && !e.altKey && String(e.key || "").toLowerCase() === "q") {
    _dashboardCmdQInFlight = true;
  }
}, true);

/** Cursor Simple Browser / vscode webview previews — not a real dashboard quit target. */
function isEmbeddedDashboardView() {
  try {
    if (window.self !== window.top) return true;
    const p = String(window.location?.protocol || "");
    if (p === "vscode-webview:" || p === "cursor:") return true;
    const ua = String(navigator.userAgent || "");
    if (/Cursor|vscode|Simple Browser/i.test(ua)) return true;
  } catch (_) { /* cross-origin parent */ return true; }
  return false;
}

/** Hide the static HTML fallback only after the ops shell has painted (never on boot start). */
function markDashboardPainted() {
  if (document.body?.classList.contains("jh-booted")) return;
  const paint = () => {
    const header = document.querySelector(".ops-header");
    const headerVisible = header && header.offsetHeight > 0;
    if (headerVisible) {
      document.body?.classList.add("jh-header-visible");
    }
    document.body?.classList.add("jh-booted");
    document.getElementById("ops-shell")?.classList.add("jh-booted");
  };
  if (typeof requestAnimationFrame === "function") {
    requestAnimationFrame(() => requestAnimationFrame(paint));
  } else {
    paint();
  }
}

/** Tailscale / LAN OmniDex — closing a browser tab must not kill Windows :8787. */
function isRemoteDashboardHost() {
  try {
    const h = String(window.location.hostname || "").toLowerCase();
    if (!h) return false;
    if (h === "127.0.0.1" || h === "localhost" || h === "::1") return false;
    return true;
  } catch (_) {
    return false;
  }
}

function shouldRunUiLifecycle() {
  if (isGuestRole()) return false;
  if (isEmbeddedDashboardView()) return false;
  if (isRemoteDashboardHost()) return false;
  return true;
}

const REFRESH_BTN_ICON_HTML = `
  <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
    <path fill="currentColor" d="M13.65 2.35A7.96 7.96 0 0 0 8 0C3.58 0 0 3.58 0 8s3.58 8 8 8c3.73 0 6.84-2.55 7.73-6h-2.08A5.99 5.99 0 0 1 8 14A6 6 0 1 1 8 2c1.66 0 3.14.69 4.22 1.78L9 7h7V0l-2.35 2.35z"/>
  </svg>
  <span>Refresh dashboard</span>`.trim();

function dashboardClientId() {
  let id = sessionStorage.getItem(UI_CLIENT_STORAGE_KEY);
  if (!id) {
    id = (crypto.randomUUID && crypto.randomUUID())
      || `tab-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    sessionStorage.setItem(UI_CLIENT_STORAGE_KEY, id);
  }
  return id;
}

async function sendUiHeartbeat() {
  if (!shouldRunUiLifecycle()) return;
  if (_dashboardRestartInFlight || _dashboardQuitInFlight) return;
  try {
    await fetch("/api/heartbeat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: dashboardClientId() }),
      keepalive: true,
    });
  } catch (e) { /* server may already be stopping */ }
}

function beaconUiShutdown() {
  // Embedded previews (Cursor Simple Browser) fire pagehide when discarded —
  // must not POST /api/shutdown and kill the stack for the real Desktop window.
  if (!shouldRunUiLifecycle()) return;
  // Refresh owns cleanup via /api/restart; Quit already POSTed /api/shutdown.
  // Hard reload (Desktop focus path) must not tear down the server mid-refresh.
  if (_dashboardRestartInFlight || _dashboardQuitInFlight || _dashboardHardReloadInFlight) return;
  const payload = { client_id: dashboardClientId() };
  // Cmd+Q / header Quit: force=true. Red-X last-tab close keeps force=false (multi-tab safe).
  if (_dashboardQuitInFlight || _dashboardCmdQInFlight) payload.force = true;
  const body = JSON.stringify(payload);
  try {
    if (navigator.sendBeacon) {
      navigator.sendBeacon(
        "/api/shutdown",
        new Blob([body], { type: "application/json" }),
      );
      return;
    }
  } catch (e) { /* fall through */ }
  try {
    fetch("/api/shutdown", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
    });
  } catch (e) { /* ignore */ }
}

async function restartDashboard() {
  if (_dashboardRestartInFlight || _dashboardQuitInFlight) return;
  _dashboardRestartInFlight = true;
  const btn = document.getElementById("refresh-btn");
  const quitBtn = document.getElementById("quit-btn");
  if (btn) btn.disabled = true;
  if (quitBtn) quitBtn.disabled = true;
  try {
    const res = await fetch("/api/restart", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: dashboardClientId() }),
      keepalive: true,
    });
    if (redirectToLoginIfUnauthorized(res)) return;
    if (res.status === 409) {
      let payload = {};
      try { payload = await res.json(); } catch (e) { /* ignore */ }
      if (payload.deferred) {
        showToast(
          payload.error || "Discovery is running — refresh deferred until it finishes.",
          { title: "Refresh deferred" },
        );
        return;
      }
    }
  } catch (e) { /* server dying mid-response is expected */ }
  // Keep this window open. Launcher respawns server only; we reload in place.
  // ~60s covers shutdown cleanup + preferred-port reclaim (avoid :8788 hop).
  for (let i = 0; i < 120; i++) {
    await new Promise((r) => setTimeout(r, 500));
    try {
      const res = await fetch("/api/status", { cache: "no-store" });
      if (redirectToLoginIfUnauthorized(res)) return;
      if (res.ok) {
        window.location.reload();
        return;
      }
    } catch (e) { /* still down */ }
  }
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = REFRESH_BTN_ICON_HTML;
  }
  if (quitBtn) quitBtn.disabled = false;
  _dashboardRestartInFlight = false;
  alert("Dashboard did not come back within ~60s. Check logs/dashboard_server.out.");
}

async function quitDashboard() {
  if (_dashboardQuitInFlight || _dashboardRestartInFlight) return;
  _dashboardQuitInFlight = true;
  const btn = document.getElementById("quit-btn");
  const refreshBtn = document.getElementById("refresh-btn");
  if (btn) btn.disabled = true;
  if (refreshBtn) refreshBtn.disabled = true;
  // force=true: kill stack even if other tabs are still heartbeating (explicit Quit).
  // No restart flag — launcher exits after server stops.
  try {
    await fetch("/api/shutdown", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: dashboardClientId(), force: true }),
      keepalive: true,
    });
  } catch (e) { /* server dying mid-response is expected */ }
  try { window.close(); } catch (e) { /* ignore */ }
}

sendUiHeartbeat();
setInterval(sendUiHeartbeat, UI_HEARTBEAT_MS);
window.addEventListener("pagehide", cancelInflightDashboardFetches);
window.addEventListener("beforeunload", cancelInflightDashboardFetches);
window.addEventListener("pagehide", beaconUiShutdown);
window.addEventListener("beforeunload", beaconUiShutdown);
// unload as extra belt for Cmd+Q / hard quit when pagehide alone is flaky.
window.addEventListener("unload", beaconUiShutdown);

// Logo hover menu: click/tap pins Refresh / Quit (hover/focus-within still works).
function setBrandPopoverOpen(open) {
  const wrap = document.getElementById("brand-wrap");
  if (!wrap) return;
  wrap.classList.toggle("open", !!open);
  wrap.setAttribute("aria-expanded", open ? "true" : "false");
}

const OMNIDEX_BETA_STORAGE_KEY = "omnidex-beta";
const OMNIDEX_BETA_SUB_TOUCH_KEY = "omnidex-beta-subs-touched";
const OMNIDEX_BETA_BODY_CLASSES = ["beta-on", "beta-live-flow", "beta-autofill", "beta-widgets"];

function omnidexBetaDefaultState() {
  return { enabled: false, liveFlowDemo: false, autofill: false, widgets: false };
}

function loadOmnidexBetaState() {
  try {
    const raw = localStorage.getItem(OMNIDEX_BETA_STORAGE_KEY);
    if (!raw) return omnidexBetaDefaultState();
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return omnidexBetaDefaultState();
    return {
      enabled: !!parsed.enabled,
      liveFlowDemo: !!parsed.liveFlowDemo,
      autofill: !!parsed.autofill,
      widgets: !!parsed.widgets,
    };
  } catch (_) {
    return omnidexBetaDefaultState();
  }
}

function saveOmnidexBetaState(state) {
  try {
    localStorage.setItem(OMNIDEX_BETA_STORAGE_KEY, JSON.stringify({
      enabled: !!state.enabled,
      liveFlowDemo: !!state.liveFlowDemo,
      autofill: !!state.autofill,
      widgets: !!state.widgets,
    }));
  } catch (_) { /* quota / private mode */ }
}

function omnidexBetaSubsEverTouched() {
  try {
    return sessionStorage.getItem(OMNIDEX_BETA_SUB_TOUCH_KEY) === "1";
  } catch (_) {
    return false;
  }
}

function markOmnidexBetaSubsTouched() {
  try {
    sessionStorage.setItem(OMNIDEX_BETA_SUB_TOUCH_KEY, "1");
  } catch (_) { /* ignore */ }
}

function applyOmnidexBetaClasses(state) {
  const body = document.body;
  if (!body) return;
  for (const cls of OMNIDEX_BETA_BODY_CLASSES) body.classList.remove(cls);
  if (!state.enabled) return;
  body.classList.add("beta-on");
  if (state.liveFlowDemo) body.classList.add("beta-live-flow");
  if (state.autofill) body.classList.add("beta-autofill");
  if (state.widgets) body.classList.add("beta-widgets");
}

function syncOmnidexBetaUi(state) {
  const master = document.getElementById("beta-master-toggle");
  const experimental = document.getElementById("beta-experimental");
  const brandMenu = document.getElementById("beta-brand-menu");
  const badge = document.getElementById("beta-badge");
  const live = document.getElementById("beta-live-flow-toggle");
  const autofill = document.getElementById("beta-autofill-toggle");
  const widgets = document.getElementById("beta-widgets-toggle");
  if (master) master.checked = !!state.enabled;
  if (live) live.checked = !!state.liveFlowDemo;
  if (autofill) autofill.checked = !!state.autofill;
  if (widgets) widgets.checked = !!state.widgets;
  if (experimental) experimental.hidden = !state.enabled;
  if (brandMenu) brandMenu.hidden = !state.enabled;
  if (badge) badge.hidden = !state.enabled;
}

function setOmnidexBetaState(mutator) {
  const next = mutator(loadOmnidexBetaState());
  saveOmnidexBetaState(next);
  applyOmnidexBetaClasses(next);
  syncOmnidexBetaUi(next);
  if (!next.enabled && mainView === "system-health") {
    try { setMainView("cases"); } catch (_) { /* boot */ }
  } else if (next.enabled) {
    try { prefetchSystemHealthMenuDot(); } catch (_) { /* boot */ }
  } else {
    try { syncSystemHealthMenuDot(null); } catch (_) { /* boot */ }
  }
}

function initOmnidexBetaToggles() {
  const state = loadOmnidexBetaState();
  applyOmnidexBetaClasses(state);
  syncOmnidexBetaUi(state);

  const master = document.getElementById("beta-master-toggle");
  const live = document.getElementById("beta-live-flow-toggle");
  const autofill = document.getElementById("beta-autofill-toggle");
  const widgets = document.getElementById("beta-widgets-toggle");

  const stopPin = (e) => { e.stopPropagation(); };
  for (const el of [
    document.getElementById("beta-experimental"),
    document.getElementById("beta-brand-menu"),
    ...document.querySelectorAll(".brand-beta-switch"),
  ]) {
    el?.addEventListener("click", stopPin);
  }

  master?.addEventListener("change", (e) => {
    e.stopPropagation();
    const on = !!master.checked;
    setOmnidexBetaState((prev) => {
      const next = { ...prev, enabled: on };
      if (on && !omnidexBetaSubsEverTouched()
        && !prev.liveFlowDemo && !prev.autofill && !prev.widgets) {
        next.liveFlowDemo = true;
        next.autofill = true;
        next.widgets = true;
      }
      return next;
    });
  });

  const subHandler = (key) => (e) => {
    e.stopPropagation();
    markOmnidexBetaSubsTouched();
    setOmnidexBetaState((prev) => ({ ...prev, [key]: !!e.target.checked }));
  };
  live?.addEventListener("change", subHandler("liveFlowDemo"));
  autofill?.addEventListener("change", subHandler("autofill"));
  widgets?.addEventListener("change", subHandler("widgets"));
}

initOmnidexBetaToggles();
if (document.body.classList.contains("beta-on")) {
  prefetchSystemHealthMenuDot();
}

document.getElementById("brand-wrap")?.addEventListener("click", (e) => {
  const wrap = document.getElementById("brand-wrap");
  if (!wrap) return;
  if (e.target.closest("button, a")) return;
  if (e.target.closest("label, input, .brand-beta-experimental, #beta-brand-menu")) return;
  setBrandPopoverOpen(!wrap.classList.contains("open"));
});
document.addEventListener("click", (e) => {
  const wrap = document.getElementById("brand-wrap");
  if (wrap && !wrap.contains(e.target)) setBrandPopoverOpen(false);
});

initMainViewSwitcher();

// Checkbox focus keeps :focus-within popovers open after mouseleave — blur on leave
// unless the wrap is explicitly pinned (.open).
// list-filters is click / delayed-hover only (no :focus-within open).
["test-mode-wrap", "add-job-wrap", "brand-wrap"].forEach((id) => {
  const wrap = document.getElementById(id);
  if (!wrap) return;
  wrap.addEventListener("mouseleave", () => {
    if (wrap.classList.contains("open")) return;
    const ae = document.activeElement;
    if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
  });
});
for (const id of DOSSIER_ACTION_POPOVER_IDS) {
  const wrap = document.getElementById(id);
  if (!wrap) continue;
  wrap.addEventListener("mouseleave", () => {
    if (wrap.classList.contains("open")) return;
    const ae = document.activeElement;
    if (ae && wrap.contains(ae) && typeof ae.blur === "function") ae.blur();
  });
}
// Live activity: poll only while a run is in progress.
setInterval(() => {
  if (!selectedId) return;
  const job = jobs.find(j => j.id === selectedId);
  if (!job) return;
  const active = (
    job.status === "filling"
    || job.status === "tailoring"
    || job.status === "navigating"
    || job.status === "resuming"
  );
  // Settled jobs keep a stable lifecycle timeline from /activity on select —
  // do not re-poll (old OpenClaw session.tail fallback caused Applied flicker).
  if (!active) return;
  loadActivity();
  setTimeout(() => { if (selectedId === job.id) loadActivity(); }, 1200);
}, 2000);
