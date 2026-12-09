/* Offline job placement for the Open map.
   Order: explicit lat/lon, city cache, US state (only in a US context),
   country name, then the region stamp's country centroid.
   A miss returns null. Callers count those as unlocated and must not invent a pin.

   Upgrade path (no paid API without approval):
   1. Keep this table for country and state fallbacks.
   2. Add a local city cache file keyed by normalized "city, region" when a
      finer gazetteer is checked in.
   3. Self-host tiles or PMTiles if the public CARTO/OSM tile volume grows.
   Do not call Nominatim or a paid geocoder from the browser. */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.JobsGeo = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var COUNTRIES = {
    us: [39.8, -98.6, "US"],
    india: [22.0, 79.0, "India"],
    gb: [54.0, -2.5, "UK"],
    ae: [24.4, 54.4, "UAE"],
    ar: [-34.6, -64.0, "Argentina"],
    at: [47.6, 14.1, "Austria"],
    au: [-25.3, 133.8, "Australia"],
    bd: [23.7, 90.4, "Bangladesh"],
    be: [50.5, 4.5, "Belgium"],
    bg: [42.7, 25.5, "Bulgaria"],
    bh: [26.0, 50.5, "Bahrain"],
    br: [-14.2, -51.9, "Brazil"],
    by: [53.7, 27.9, "Belarus"],
    ca: [56.1, -106.3, "Canada"],
    ch: [46.8, 8.2, "Switzerland"],
    cl: [-35.7, -71.5, "Chile"],
    cn: [35.9, 104.2, "China"],
    co: [4.6, -74.1, "Colombia"],
    cr: [9.7, -83.8, "Costa Rica"],
    cz: [49.8, 15.5, "Czechia"],
    de: [51.2, 10.4, "Germany"],
    dk: [56.3, 9.5, "Denmark"],
    do: [18.7, -70.2, "Dominican Republic"],
    eg: [26.8, 30.8, "Egypt"],
    es: [40.5, -3.7, "Spain"],
    fi: [61.9, 25.7, "Finland"],
    fr: [46.2, 2.2, "France"],
    gr: [39.1, 21.8, "Greece"],
    gt: [15.8, -90.2, "Guatemala"],
    hk: [22.3, 114.2, "Hong Kong"],
    hr: [45.1, 15.2, "Croatia"],
    hu: [47.2, 19.5, "Hungary"],
    id: [-0.8, 113.9, "Indonesia"],
    ie: [53.1, -8.0, "Ireland"],
    il: [31.0, 34.8, "Israel"],
    it: [41.9, 12.6, "Italy"],
    jo: [30.6, 36.2, "Jordan"],
    jp: [36.2, 138.3, "Japan"],
    ke: [0.0, 37.9, "Kenya"],
    kr: [35.9, 127.8, "South Korea"],
    kw: [29.3, 47.5, "Kuwait"],
    kz: [48.0, 68.0, "Kazakhstan"],
    lk: [7.9, 80.8, "Sri Lanka"],
    lt: [55.2, 23.9, "Lithuania"],
    lu: [49.8, 6.1, "Luxembourg"],
    lv: [56.9, 24.6, "Latvia"],
    ma: [31.8, -7.1, "Morocco"],
    mg: [-18.8, 46.9, "Madagascar"],
    mx: [23.6, -102.5, "Mexico"],
    my: [4.2, 101.9, "Malaysia"],
    ng: [9.1, 8.7, "Nigeria"],
    nl: [52.1, 5.3, "Netherlands"],
    no: [60.5, 8.5, "Norway"],
    nz: [-40.9, 174.9, "New Zealand"],
    pa: [8.5, -80.8, "Panama"],
    pe: [-9.2, -75.0, "Peru"],
    ph: [12.9, 121.8, "Philippines"],
    pk: [30.4, 69.3, "Pakistan"],
    pl: [51.9, 19.1, "Poland"],
    pt: [39.4, -8.2, "Portugal"],
    qa: [25.4, 51.2, "Qatar"],
    ro: [45.9, 24.9, "Romania"],
    rs: [44.0, 21.0, "Serbia"],
    ru: [61.5, 105.3, "Russia"],
    sa: [23.9, 45.1, "Saudi Arabia"],
    se: [60.1, 18.6, "Sweden"],
    sg: [1.35, 103.8, "Singapore"],
    si: [46.1, 14.8, "Slovenia"],
    sk: [48.7, 19.7, "Slovakia"],
    sv: [13.8, -88.9, "El Salvador"],
    th: [15.9, 100.9, "Thailand"],
    tr: [39.0, 35.2, "Turkey"],
    tw: [23.7, 121.0, "Taiwan"],
    ua: [48.4, 31.2, "Ukraine"],
    uy: [-32.5, -55.8, "Uruguay"],
    ve: [6.4, -66.6, "Venezuela"],
    vn: [14.1, 108.3, "Vietnam"],
    za: [-30.6, 22.9, "South Africa"]
  };

  /* Kenya's centroid is on the equator. valid() rejects only the 0,0 pair. */
  var COUNTRY_NAMES = [
    ["united states of america", "us"],
    ["united states", "us"],
    ["united kingdom", "gb"],
    ["great britain", "gb"],
    ["united arab emirates", "ae"],
    ["czech republic", "cz"],
    ["costa rica", "cr"],
    ["south korea", "kr"],
    ["south africa", "za"],
    ["new zealand", "nz"],
    ["hong kong", "hk"],
    ["sri lanka", "lk"],
    ["el salvador", "sv"],
    ["dominican republic", "do"],
    ["saudi arabia", "sa"],
    ["indonesia", "id"],
    ["deutschland", "de"],
    ["germany", "de"],
    ["czechia", "cz"],
    ["france", "fr"],
    ["brazil", "br"],
    ["brasil", "br"],
    ["bulgaria", "bg"],
    ["canada", "ca"],
    ["poland", "pl"],
    ["spain", "es"],
    ["belgium", "be"],
    ["singapore", "sg"],
    ["japan", "jp"],
    ["china", "cn"],
    ["israel", "il"],
    ["hungary", "hu"],
    ["romania", "ro"],
    ["morocco", "ma"],
    ["australia", "au"],
    ["netherlands", "nl"],
    ["ireland", "ie"],
    ["italy", "it"],
    ["sweden", "se"],
    ["switzerland", "ch"],
    ["austria", "at"],
    ["portugal", "pt"],
    ["mexico", "mx"],
    ["vietnam", "vn"],
    ["philippines", "ph"],
    ["taiwan", "tw"],
    ["thailand", "th"],
    ["turkey", "tr"],
    ["ukraine", "ua"],
    ["england", "gb"],
    ["scotland", "gb"],
    ["india", "india"],
    ["bharat", "india"],
    ["argentina", "ar"],
    ["uae", "ae"],
    ["usa", "us"],
    ["uk", "gb"],
    ["us", "us"]
  ];

  /* name, lat, lon, region hint. Longer names are tried first. */
  var CITIES = [
    ["new york", 40.71, -74.01, "us"],
    ["nyc", 40.71, -74.01, "us"],
    ["brooklyn", 40.68, -73.94, "us"],
    ["san francisco", 37.77, -122.42, "us"],
    ["san jose", 37.34, -121.89, "us"],
    ["sunnyvale", 37.37, -122.04, "us"],
    ["mountain view", 37.39, -122.08, "us"],
    ["palo alto", 37.44, -122.14, "us"],
    ["menlo park", 37.45, -122.18, "us"],
    ["santa clara", 37.35, -121.95, "us"],
    ["cupertino", 37.32, -122.03, "us"],
    ["redwood city", 37.49, -122.24, "us"],
    ["san mateo", 37.56, -122.33, "us"],
    ["oakland", 37.80, -122.27, "us"],
    ["berkeley", 37.87, -122.27, "us"],
    ["seattle", 47.61, -122.33, "us"],
    ["bellevue", 47.61, -122.20, "us"],
    ["redmond", 47.67, -122.12, "us"],
    ["austin", 30.27, -97.74, "us"],
    ["boston", 42.36, -71.06, "us"],
    ["cambridge", 42.37, -71.11, "us"],
    ["chicago", 41.88, -87.63, "us"],
    ["los angeles", 34.05, -118.24, "us"],
    ["santa monica", 34.02, -118.49, "us"],
    ["irvine", 33.68, -117.83, "us"],
    ["san diego", 32.72, -117.16, "us"],
    ["denver", 39.74, -104.99, "us"],
    ["boulder", 40.02, -105.27, "us"],
    ["atlanta", 33.75, -84.39, "us"],
    ["dallas", 32.78, -96.80, "us"],
    ["plano", 33.02, -96.70, "us"],
    ["irving", 32.81, -96.95, "us"],
    ["houston", 29.76, -95.37, "us"],
    ["miami", 25.76, -80.19, "us"],
    ["washington dc", 38.91, -77.04, "us"],
    ["arlington", 38.88, -77.10, "us"],
    ["pittsburgh", 40.44, -79.99, "us"],
    ["philadelphia", 39.95, -75.17, "us"],
    ["phoenix", 33.45, -112.07, "us"],
    ["portland", 45.52, -122.68, "us"],
    ["minneapolis", 44.98, -93.27, "us"],
    ["detroit", 42.33, -83.05, "us"],
    ["salt lake city", 40.76, -111.89, "us"],
    ["nashville", 36.16, -86.78, "us"],
    ["charlotte", 35.23, -80.84, "us"],
    ["raleigh", 35.78, -78.64, "us"],
    ["durham", 35.99, -78.90, "us"],
    ["columbus", 39.96, -83.00, "us"],
    ["indianapolis", 39.77, -86.16, "us"],
    ["sacramento", 38.58, -121.49, "us"],
    ["pleasanton", 37.66, -121.87, "us"],
    ["bengaluru", 12.97, 77.59, "india"],
    ["bangalore", 12.97, 77.59, "india"],
    ["mumbai", 19.08, 72.88, "india"],
    ["bombay", 19.08, 72.88, "india"],
    ["hyderabad", 17.39, 78.49, "india"],
    ["pune", 18.52, 73.86, "india"],
    ["chennai", 13.08, 80.27, "india"],
    ["madras", 13.08, 80.27, "india"],
    ["new delhi", 28.61, 77.21, "india"],
    ["delhi", 28.61, 77.21, "india"],
    ["noida", 28.54, 77.39, "india"],
    ["gurugram", 28.46, 77.03, "india"],
    ["gurgaon", 28.46, 77.03, "india"],
    ["kolkata", 22.57, 88.36, "india"],
    ["ahmedabad", 23.02, 72.57, "india"],
    ["jaipur", 26.91, 75.79, "india"],
    ["coimbatore", 11.02, 76.96, "india"],
    ["kochi", 9.93, 76.27, "india"],
    ["london", 51.51, -0.13, "gb"],
    ["toronto", 43.65, -79.38, "ca"],
    ["vancouver", 49.28, -123.12, "ca"],
    ["montreal", 45.50, -73.57, "ca"],
    ["berlin", 52.52, 13.40, "de"],
    ["munich", 48.14, 11.58, "de"],
    ["frankfurt", 50.11, 8.68, "de"],
    ["paris", 48.86, 2.35, "fr"],
    ["amsterdam", 52.37, 4.90, "nl"],
    ["dublin", 53.35, -6.26, "ie"],
    ["singapore", 1.35, 103.82, "sg"],
    ["sydney", -33.87, 151.21, "au"],
    ["melbourne", -37.81, 144.96, "au"],
    ["tel aviv", 32.09, 34.78, "il"],
    ["tokyo", 35.68, 139.65, "jp"],
    ["seoul", 37.57, 126.98, "kr"],
    ["taipei", 25.03, 121.57, "tw"],
    ["zurich", 47.38, 8.54, "ch"],
    ["stockholm", 59.33, 18.07, "se"]
  ];

  var STATES = [
    ["AL", 32.8, -86.8, "Alabama"],
    ["AK", 64.2, -152.5, "Alaska"],
    ["AZ", 34.3, -111.7, "Arizona"],
    ["AR", 34.8, -92.4, "Arkansas"],
    ["CA", 37.2, -119.5, "California"],
    ["CO", 39.0, -105.5, "Colorado"],
    ["CT", 41.6, -72.7, "Connecticut"],
    ["DE", 39.0, -75.5, "Delaware"],
    ["DC", 38.9, -77.0, "District of Columbia"],
    ["FL", 28.6, -82.4, "Florida"],
    ["GA", 32.7, -83.4, "Georgia"],
    ["HI", 20.6, -156.4, "Hawaii"],
    ["ID", 44.4, -114.6, "Idaho"],
    ["IL", 40.0, -89.2, "Illinois"],
    ["IN", 40.0, -86.3, "Indiana"],
    ["IA", 42.0, -93.5, "Iowa"],
    ["KS", 38.5, -98.3, "Kansas"],
    ["KY", 37.5, -85.3, "Kentucky"],
    ["LA", 31.0, -92.0, "Louisiana"],
    ["ME", 45.3, -69.2, "Maine"],
    ["MD", 39.0, -76.7, "Maryland"],
    ["MA", 42.3, -71.8, "Massachusetts"],
    ["MI", 44.3, -85.4, "Michigan"],
    ["MN", 46.3, -94.3, "Minnesota"],
    ["MS", 32.7, -89.7, "Mississippi"],
    ["MO", 38.4, -92.5, "Missouri"],
    ["MT", 47.0, -109.6, "Montana"],
    ["NE", 41.5, -99.8, "Nebraska"],
    ["NV", 39.3, -116.6, "Nevada"],
    ["NH", 43.7, -71.6, "New Hampshire"],
    ["NJ", 40.1, -74.5, "New Jersey"],
    ["NM", 34.4, -106.1, "New Mexico"],
    ["NY", 42.9, -75.5, "New York"],
    ["NC", 35.6, -79.4, "North Carolina"],
    ["ND", 47.5, -100.5, "North Dakota"],
    ["OH", 40.3, -82.8, "Ohio"],
    ["OK", 35.6, -97.5, "Oklahoma"],
    ["OR", 44.0, -120.5, "Oregon"],
    ["PA", 40.9, -77.8, "Pennsylvania"],
    ["RI", 41.7, -71.6, "Rhode Island"],
    ["SC", 33.9, -80.9, "South Carolina"],
    ["SD", 44.4, -100.2, "South Dakota"],
    ["TN", 35.9, -86.4, "Tennessee"],
    ["TX", 31.5, -99.3, "Texas"],
    ["UT", 39.3, -111.7, "Utah"],
    ["VT", 44.1, -72.7, "Vermont"],
    ["VA", 37.5, -78.8, "Virginia"],
    ["WA", 47.4, -120.5, "Washington"],
    ["WV", 38.6, -80.6, "West Virginia"],
    ["WI", 44.6, -89.8, "Wisconsin"],
    ["WY", 43.0, -107.6, "Wyoming"]
  ];

  var STATE_BY_CODE = {};
  var STATE_NAMES = [];
  for (var s = 0; s < STATES.length; s++) {
    var row = STATES[s];
    STATE_BY_CODE[row[0]] = row;
    STATE_NAMES.push([row[3].toLowerCase(), row]);
  }
  STATE_NAMES.sort(function (a, b) { return b[0].length - a[0].length; });
  CITIES.sort(function (a, b) { return b[0].length - a[0].length; });
  COUNTRY_NAMES.sort(function (a, b) { return b[0].length - a[0].length; });

  function canon(raw) {
    var s = String(raw || "").trim().toLowerCase();
    if (!s || s === "unknown" || s === "all") return "";
    if (s === "usa" || s === "united states" || s === "u.s." || s === "u.s.a.") return "us";
    if (s === "uk" || s === "gb" || s === "great britain" || s === "u.k.") return "gb";
    if (s === "in") return "india";
    return s;
  }

  function isAlnum(ch) {
    return !!ch && ((ch >= "a" && ch <= "z") || (ch >= "0" && ch <= "9"));
  }

  function hasWord(hay, needle) {
    if (!needle) return false;
    var from = 0;
    while (from <= hay.length - needle.length) {
      var i = hay.indexOf(needle, from);
      if (i === -1) return false;
      var before = i === 0 ? "" : hay.charAt(i - 1);
      var after = hay.charAt(i + needle.length);
      if (!isAlnum(before) && !isAlnum(after)) return true;
      from = i + 1;
    }
    return false;
  }

  function round(n) {
    return Math.round(n * 1e5) / 1e5;
  }

  function valid(lat, lon) {
    return isFinite(lat) && isFinite(lon) &&
      lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180 &&
      !(lat === 0 && lon === 0);
  }

  function point(lat, lon, precision, place) {
    if (!valid(lat, lon)) return null;
    return { lat: round(lat), lon: round(lon), precision: precision, place: place };
  }

  function num(v) {
    if (v == null || v === "") return NaN;
    var n = typeof v === "number" ? v : parseFloat(String(v));
    return n;
  }

  function readExact(job) {
    var lat = num(job.lat != null ? job.lat : job.latitude);
    var lon = num(job.lon != null ? job.lon : (job.lng != null ? job.lng : job.longitude));
    if (valid(lat, lon)) return point(lat, lon, "exact", "coordinates");
    var text = String(job.location || "");
    var m = text.match(/(-?\d{1,3}\.\d{2,})\s*,\s*(-?\d{1,3}\.\d{2,})/);
    if (!m) return null;
    return point(parseFloat(m[1]), parseFloat(m[2]), "exact", "coordinates");
  }

  function normLoc(raw) {
    var s = String(raw || "").toLowerCase();
    s = s.replace(/u\.s\.a\.?/g, " usa ");
    s = s.replace(/u\.s\./g, " us ");
    s = s.replace(/u\.k\./g, " uk ");
    s = s.replace(/d\.c\./g, " dc ");
    s = s.replace(/washington,\s*dc/g, "washington dc");
    return s;
  }

  function matchCountry(low) {
    for (var i = 0; i < COUNTRY_NAMES.length; i++) {
      if (!hasWord(low, COUNTRY_NAMES[i][0])) continue;
      var code = canon(COUNTRY_NAMES[i][1]);
      var c = COUNTRIES[code];
      if (!c) continue;
      return { code: code, lat: c[0], lon: c[1], label: c[2] };
    }
    return null;
  }

  function cityOk(city, region, named) {
    var hint = city[3];
    if (hint && region && region !== hint) return false;
    if (hint && named && named.code !== hint) return false;
    return true;
  }

  function matchCity(low, region, named) {
    for (var i = 0; i < CITIES.length; i++) {
      var city = CITIES[i];
      if (!hasWord(low, city[0])) continue;
      if (!cityOk(city, region, named)) continue;
      return point(city[1], city[2], "city", city[0]);
    }
    return null;
  }

  function usContext(low, region) {
    if (region === "us") return true;
    return hasWord(low, "united states") || hasWord(low, "usa") || hasWord(low, "us");
  }

  function matchState(original, low, region) {
    if (region && region !== "us") return null;
    var named = null;
    for (var i = 0; i < STATE_NAMES.length; i++) {
      if (hasWord(low, STATE_NAMES[i][0])) {
        named = STATE_NAMES[i][1];
        break;
      }
    }
    if (named) return point(named[1], named[2], "state", named[3]);
    if (!usContext(low, region)) return null;
    var re = /(?:^|,\s*|\s)([A-Za-z]{2})(?=\s*,|\s*$)/g;
    var last = null;
    var m;
    while ((m = re.exec(original))) last = m[1].toUpperCase();
    if (!last || !STATE_BY_CODE[last]) return null;
    if (last === "IN" && (region === "india" || hasWord(low, "india"))) return null;
    var st = STATE_BY_CODE[last];
    return point(st[1], st[2], "state", st[3]);
  }

  function countryPoint(entry) {
    if (!entry) return null;
    return point(entry.lat, entry.lon, "country", entry.label);
  }

  function locateJob(job) {
    job = job || {};
    var exact = readExact(job);
    if (exact) return exact;
    var original = String(job.location || "");
    var low = normLoc(original);
    var region = canon(job.region);
    var named = low ? matchCountry(low) : null;
    if (low) {
      var city = matchCity(low, region, named);
      if (city) return city;
      var state = matchState(original, low, region);
      if (state) return state;
      if (named) return countryPoint(named);
    }
    if (region && COUNTRIES[region]) {
      var c = COUNTRIES[region];
      return point(c[0], c[1], "country", c[2]);
    }
    return null;
  }

  function plotJobs(jobs) {
    var list = jobs || [];
    var located = [];
    var unlocated = 0;
    for (var i = 0; i < list.length; i++) {
      var geo = locateJob(list[i]);
      if (!geo) {
        unlocated += 1;
        continue;
      }
      located.push({ job: list[i], geo: geo });
    }
    return { located: located, unlocated: unlocated, total: list.length };
  }

  return {
    locateJob: locateJob,
    plotJobs: plotJobs,
    countries: COUNTRIES
  };
});
