// Generated from scripts/discovery_filters.py — do not edit by hand.
// python -c "from discovery_filters import write_filters_snapshot; write_filters_snapshot()"
const OFFICE_OF_CXO_RE = new RegExp("office\\s+of\\s+the\\s+(?:cto|ceo|cpo|cfo|coo|cio)\\b", "i");
const SENIORITY_EXCLUDE_RE = new RegExp("\\b(principal(?!\\s+component)|staff|lead(?![\\s\\-]*gen(?:eration|erating)?\\b)|mts|fellow|distinguished|manager|mgr|director|vp|svp|evp|vice[\\s-]+president|head\\s+of|chief|founder|supervisor|architect|cto|ceo|cpo|cfo|coo|cio)\\b", "i");
const NON_US_LOCATION_RE = new RegExp("\\b(india|japan|china|singapore|philippines|germany|france|poland|mexico|brazil|australia|vietnam|indonesia|malaysia|thailand|canada|united\\s+kingdom|\\buk\\b|england|scotland|ireland|wales|netherlands|nederland|holland|zuid[\\s\\-]?holland|noord[\\s\\-]?holland|noord[\\s\\-]?brabant|spain|italy|sweden|norway|denmark|switzerland|belgium|portugal|austria|finland|israel|south\\s+korea|\\bkorea\\b|taiwan|hong\\s+kong|dubai|u\\.?a\\.?e\\.?|united\\s+arab\\s+emirates|new\\s+zealand|argentina|colombia|chile|peru|ecuador|bolivia|uruguay|paraguay|venezuela|guatemala|honduras|nicaragua|costa\\s+rica|panama|dominican\\s+republic|saudi\\s+arabia|\\bksa\\b|qatar|kuwait|bahrain|oman|jordan|lebanon|egypt|morocco|tunisia|nigeria|kenya|ghana|ethiopia|south\\s+africa|ukraine|romania|serbia|slovakia|slovenia|croatia|hungary|czech(\\s+republic)?|\\bczechia\\b|bulgaria|lithuania|latvia|estonia|greece|turkey|turkiye|pakistan|bangladesh|sri\\s+lanka|nepal|cambodia|myanmar|armenia|azerbaijan|kazakhstan|uzbekistan|tajikistan|north\\s+macedonia|macedonia|belarus|moldova|europe|european(\\s+union)?|emea|apac|latam|\\basia\\b|africa|middle\\s+east|worldwide|\\bglobal\\b|ontario|quebec|alberta|manitoba|saskatchewan|british\\s+columbia|nova\\s+scotia|new\\s+brunswick|newfoundland|prince\\s+edward|karnataka|telangana|maharashtra|tamil\\s+nadu|kerala|gujarat|haryana|uttar\\s+pradesh|west\\s+bengal|andhra\\s+pradesh|rajasthan|madhya\\s+pradesh|odisha|assam|jharkhand|bangalore|bengaluru|mumbai|delhi|hyderabad|pune|chennai|kolkata|gurgaon|gurugram|noida|ahmedabad|jaipur|coimbatore|kochi|thiruvananthapuram|trivandrum|indore|bhubaneswar|vadodara|nagpur|mysuru|visakhapatnam|lucknow|chandigarh|kuala\\s+lumpur|penang|bangkok|hanoi|ho\\s+chi\\s+minh|istanbul|athens|zagreb|gdansk|wroclaw|tokyo|osaka|shanghai|beijing|shenzhen|manila|jakarta|toronto|vancouver|montreal|ottawa|calgary|edmonton|kitchener|kitchener-waterloo|mississauga|winnipeg|halifax|markham|burnaby|brampton|vaughan|scarborough|etobicoke|kanata|oakville|gatineau|laval|richmond\\s+hill|london|paris|munich|berlin|amsterdam|dublin|zurich|geneva|stockholm|copenhagen|oslo|helsinki|lisbon|madrid|barcelona|rotterdam|eindhoven|utrecht|den\\s+haag|the\\s+hague|groningen|tilburg|breda|nijmegen|enschede|haarlem|arnhem|maastricht|leiden|dordrecht|zwolle|gouda|delft|hilversum|rome|milan|prague|budapest|vienna|brussels|warsaw|krakow|bucharest|sofia|belgrade|bratislava|vilnius|tallinn|riga|edinburgh|glasgow|melbourne|sydney|brisbane|perth|adelaide|auckland|wellington|seoul|taipei|tel\\s+aviv|jerusalem|haifa|sao\\s+paulo|rio\\s+de\\s+janeiro|bogota|medellin|santiago|buenos\\s+aires|lima|quito|montevideo|mexico\\s+city|ciudad\\s+de\\s+mexico|guadalajara|monterrey|dubai|abu\\s+dhabi|doha|riyadh|jeddah|cape\\s+town|johannesburg|lagos|nairobi|almaty|astana|nur-sultan|san\\s+salvador|stuttgart|frankfurt|hamburg|cologne|dusseldorf|lyon|marseille|toulouse|lille|\\bgbr\\b|\\bcan\\b|\\bind\\b|\\baus\\b|\\bdeu\\b|\\bfra\\b|\\bnld\\b|\\bsgp\\b|\\birl\\b|\\bnzl\\b|\\bpol\\b|\\bmex\\b|\\bbra\\b|\\besp\\b|\\bita\\b|\\bswe\\b|\\bnor\\b|\\bdnk\\b|\\bche\\b|\\bbel\\b|\\bprt\\b|\\baut\\b|\\bfin\\b|\\bisr\\b|\\bkor\\b|\\btwn\\b|\\bphl\\b|\\bare\\b|\\brou\\b|\\buae\\b|\\bsau\\b|\\bqat\\b)\\b", "i");
const US_LOCATION_STRONG_RE = new RegExp("\\b(united\\s+states|u\\.s\\.a\\.?|u\\.s(?!\\w)|\\busa\\b|\\bus\\b|remote[,\\s/-]*us|us[,\\s/-]*remote|us[-\\s]?based|us[-\\s]?only|alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indianapolis|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new\\s+hampshire|new\\s+jersey|new\\s+mexico|new\\s+york|north\\s+carolina|north\\s+dakota|ohio|oklahoma|oregon|pennsylvania|rhode\\s+island|south\\s+carolina|south\\s+dakota|tennessee|texas|utah|vermont|virginia|washington|west\\s+virginia|wisconsin|wyoming|district\\s+of\\s+columbia|san\\s+francisco|seattle|austin|boston|chicago|denver|atlanta|dallas|houston|miami|phoenix|portland|salt\\s+lake|los\\s+angeles|san\\s+diego|san\\s+jose|palo\\s+alto|mountain\\s+view|sunnyvale|redmond|bellevue|cupertino|menlo\\s+park|foster\\s+city|oakland|irvine|raleigh|durham|charlotte|nashville|minneapolis|pittsburgh|philadelphia|washington,\\s*dc|new\\s+york\\s+city|\\bnyc\\b|bay\\s+area|silicon\\s+valley)\\b", "i");
const US_STATE_ABBREV_RE = new RegExp(",\\s*(?:AL|AK|AZ|AR|CA|CO|CT|DC|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\\b", "i");
const CA_PROVINCE_ABBREV_RE = new RegExp(",\\s*(?:ON|BC|AB|QC|MB|SK|NS|NB|NL|PE|NT|YT|NU)\\b", "i");
const US_LOCATION_RE = new RegExp("(?:\\b(united\\s+states|u\\.s\\.a\\.?|u\\.s(?!\\w)|\\busa\\b|\\bus\\b|remote[,\\s/-]*us|us[,\\s/-]*remote|us[-\\s]?based|us[-\\s]?only|alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indianapolis|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new\\s+hampshire|new\\s+jersey|new\\s+mexico|new\\s+york|north\\s+carolina|north\\s+dakota|ohio|oklahoma|oregon|pennsylvania|rhode\\s+island|south\\s+carolina|south\\s+dakota|tennessee|texas|utah|vermont|virginia|washington|west\\s+virginia|wisconsin|wyoming|district\\s+of\\s+columbia|san\\s+francisco|seattle|austin|boston|chicago|denver|atlanta|dallas|houston|miami|phoenix|portland|salt\\s+lake|los\\s+angeles|san\\s+diego|san\\s+jose|palo\\s+alto|mountain\\s+view|sunnyvale|redmond|bellevue|cupertino|menlo\\s+park|foster\\s+city|oakland|irvine|raleigh|durham|charlotte|nashville|minneapolis|pittsburgh|philadelphia|washington,\\s*dc|new\\s+york\\s+city|\\bnyc\\b|bay\\s+area|silicon\\s+valley)\\b|,\\s*(?:AL|AK|AZ|AR|CA|CO|CT|DC|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\\b)", "i");
const US_STATE_ABBREVS = new Set(["AK", "AL", "AR", "AS", "AZ", "CA", "CO", "CT", "DC", "DE", "FL", "GA", "GU", "HI", "IA", "ID", "IL", "IN", "KS", "KY", "LA", "MA", "MD", "ME", "MI", "MN", "MO", "MP", "MS", "MT", "NC", "ND", "NE", "NH", "NJ", "NM", "NV", "NY", "OH", "OK", "OR", "PA", "PR", "RI", "SC", "SD", "TN", "TX", "UT", "VA", "VI", "VT", "WA", "WI", "WV", "WY"]);
const NON_US_ISO2_CODES = new Set(["ae", "ar", "at", "au", "bd", "be", "bg", "bh", "br", "by", "ca", "ch", "cl", "cn", "co", "cr", "cz", "de", "dk", "do", "eg", "es", "fi", "fr", "gb", "gr", "gt", "hk", "hr", "hu", "id", "ie", "il", "in", "it", "jo", "jp", "ke", "kr", "kw", "kz", "lk", "lt", "lu", "lv", "ma", "mg", "mx", "my", "ng", "nl", "no", "nz", "pa", "pe", "ph", "pk", "pl", "pt", "qa", "ro", "rs", "ru", "sa", "se", "sg", "si", "sk", "sv", "th", "tr", "tw", "ua", "uk", "uy", "ve", "vn", "za"]);
const INDIA_ADMIN_CODES = new Set(["AN", "AP", "AR", "AS", "BR", "CG", "CH", "CT", "DD", "DH", "DL", "DN", "GA", "GJ", "HP", "HR", "JH", "JK", "KA", "KL", "LA", "LD", "MH", "ML", "MN", "MP", "MZ", "NL", "OD", "OR", "PB", "PY", "RJ", "SK", "TG", "TN", "TR", "TS", "UK", "UP", "WB"]);
var DISCOVERY_SOURCE_CATALOG = [
  {
    "id": "indeed",
    "label": "Indeed",
    "india_only": false,
    "recency": true,
    "lane": "scout"
  },
  {
    "id": "linkedin",
    "label": "LinkedIn",
    "india_only": false,
    "recency": true,
    "lane": "scout"
  },
  {
    "id": "greenhouse",
    "label": "Greenhouse",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "lever",
    "label": "Lever",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "ashby",
    "label": "Ashby",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "recruitee",
    "label": "Recruitee",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "personio",
    "label": "Personio",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "smartrecruiters",
    "label": "SmartRecruiters",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "workable",
    "label": "Workable",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "rippling",
    "label": "Rippling",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "breezy",
    "label": "Breezy",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "bamboohr",
    "label": "BambooHR",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "teamtailor",
    "label": "Teamtailor",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "jazzhr",
    "label": "JazzHR",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "pinpoint",
    "label": "Pinpoint",
    "india_only": false,
    "recency": false,
    "lane": "ats"
  },
  {
    "id": "builtin",
    "label": "Built In",
    "india_only": false,
    "recency": true,
    "lane": "feeds"
  },
  {
    "id": "remoteok",
    "label": "RemoteOK",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "remotive",
    "label": "Remotive",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "himalayas",
    "label": "Himalayas",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "jobicy",
    "label": "Jobicy",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "jobright",
    "label": "Jobright",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "rss_feeds",
    "label": "RSS feeds",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "startupjobs",
    "label": "Startup Jobs",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "fourdayweek",
    "label": "4dayweek",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "hackernews",
    "label": "Hacker News",
    "india_only": false,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "expresskaam",
    "label": "Expresskaam",
    "india_only": false,
    "recency": true,
    "lane": "feeds"
  },
  {
    "id": "adzuna_us",
    "label": "Adzuna (US)",
    "india_only": false,
    "recency": true,
    "lane": "feeds"
  },
  {
    "id": "internshala",
    "label": "Internshala",
    "india_only": true,
    "recency": false,
    "lane": "feeds"
  },
  {
    "id": "adzuna",
    "label": "Adzuna (IN)",
    "india_only": true,
    "recency": true,
    "lane": "feeds"
  },
  {
    "id": "expresskaam_in",
    "label": "Expresskaam (IN)",
    "india_only": true,
    "recency": true,
    "lane": "feeds"
  }
];
/* list-search loader. Keep this trailer after the generated catalog. */
(function () {
  if (typeof document === "undefined" || document.getElementById("jh-list-search")) return;
  var css = '<link id="jh-list-search-css" rel="stylesheet" href="/list_search.css?v=list-search-6">';
  var js = '<script id="jh-list-search" src="/list_search.js?v=list-search-6"><\/script>';
  if (document.readyState === "loading") {
    document.write(css);
    document.write(js);
    return;
  }
  var link = document.createElement("link");
  link.id = "jh-list-search-css";
  link.rel = "stylesheet";
  link.href = "/list_search.css?v=list-search-6";
  document.head.appendChild(link);
  var script = document.createElement("script");
  script.id = "jh-list-search";
  script.src = "/list_search.js?v=list-search-6";
  document.body.appendChild(script);
})();
/* filter-drawer loader. Keep after the list-search trailer. */
(function () {
  if (typeof document === "undefined" || document.getElementById("jh-filter-drawer-js")) return;
  var css = '<link id="jh-filter-drawer-css" rel="stylesheet" href="/filter_drawer.css?v=filter-drawer-6&amp;fl=filter-labels-1&amp;rs=region-search-1&amp;ux=filters-ux-1&amp;nc=no-caps-1&amp;sc=skill-caps-1&amp;flat=filter-flat-1">';
  var js = '<script id="jh-filter-drawer-js" src="/filter_drawer.js?v=filter-drawer-6&amp;hr=hide-removal-1&amp;fl=filter-labels-1&amp;rs=region-search-1&amp;ux=filters-ux-1&amp;nc=no-caps-1&amp;sc=skill-caps-1&amp;flat=filter-flat-1"><\/script>';
  if (document.readyState === "loading") {
    document.write(css);
    document.write(js);
    return;
  }
  var link = document.createElement("link");
  link.id = "jh-filter-drawer-css";
  link.rel = "stylesheet";
  link.href = "/filter_drawer.css?v=filter-drawer-6&fl=filter-labels-1&rs=region-search-1&ux=filters-ux-1&nc=no-caps-1&sc=skill-caps-1&flat=filter-flat-1";
  document.head.appendChild(link);
  var script = document.createElement("script");
  script.id = "jh-filter-drawer-js";
  script.src = "/filter_drawer.js?v=filter-drawer-6&hr=hide-removal-1&fl=filter-labels-1&rs=region-search-1&ux=filters-ux-1&nc=no-caps-1&sc=skill-caps-1&flat=filter-flat-1";
  document.body.appendChild(script);
})();
