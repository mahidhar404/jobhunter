"""Offline location → lat/lon resolver for the market map. No network, no PII.

Job ``location`` strings are messy (``"Palo Alto, Santa Clara County"``,
``"San Diego, CA, US (Onsite)"``, ``"US"``, multi-city ``"A, CA; B, NY"``).
This module resolves what it honestly can against a small built-in US
gazetteer (tech-hub cities + state centroids) and labels the rest:

* ``city``      — city found in the gazetteer (``approx`` when the state was not
                  stated and the city name is ambiguous, e.g. ``Portland``)
* ``state``     — only the state is known → state centroid (plotted separately)
* ``remote``    — remote / anywhere / nationwide
* ``country``   — just ``US`` / ``United States``
* ``non_us``    — recognised non-US place (not plotted)
* ``unknown``   — could not parse (counted, never guessed)

Coordinates are city-centre approximations (~0.05°) — good for bubbles, not for
routing. Nothing here guesses beyond the table.
"""

from __future__ import annotations

import html
import re
from typing import Any

# state code -> (name, lat, lon)  — rough geographic centroids
STATES: dict[str, tuple[str, float, float]] = {
    "AL": ("Alabama", 32.8, -86.8), "AK": ("Alaska", 64.2, -149.5),
    "AZ": ("Arizona", 34.2, -111.7), "AR": ("Arkansas", 34.9, -92.4),
    "CA": ("California", 37.2, -119.7), "CO": ("Colorado", 39.0, -105.5),
    "CT": ("Connecticut", 41.6, -72.7), "DE": ("Delaware", 39.0, -75.5),
    "DC": ("District of Columbia", 38.9, -77.03), "FL": ("Florida", 28.6, -82.4),
    "GA": ("Georgia", 32.7, -83.4), "HI": ("Hawaii", 20.8, -156.3),
    "ID": ("Idaho", 44.4, -114.6), "IL": ("Illinois", 40.0, -89.2),
    "IN": ("Indiana", 39.9, -86.3), "IA": ("Iowa", 42.1, -93.5),
    "KS": ("Kansas", 38.5, -98.4), "KY": ("Kentucky", 37.5, -85.3),
    "LA": ("Louisiana", 31.1, -92.0), "ME": ("Maine", 45.3, -69.2),
    "MD": ("Maryland", 39.0, -76.8), "MA": ("Massachusetts", 42.3, -71.8),
    "MI": ("Michigan", 44.3, -85.4), "MN": ("Minnesota", 46.3, -94.3),
    "MS": ("Mississippi", 32.7, -89.7), "MO": ("Missouri", 38.4, -92.5),
    "MT": ("Montana", 47.0, -109.6), "NE": ("Nebraska", 41.5, -99.8),
    "NV": ("Nevada", 39.3, -116.6), "NH": ("New Hampshire", 43.7, -71.6),
    "NJ": ("New Jersey", 40.2, -74.7), "NM": ("New Mexico", 34.4, -106.1),
    "NY": ("New York", 42.9, -75.5), "NC": ("North Carolina", 35.6, -79.4),
    "ND": ("North Dakota", 47.5, -100.5), "OH": ("Ohio", 40.3, -82.8),
    "OK": ("Oklahoma", 35.6, -97.5), "OR": ("Oregon", 43.9, -120.6),
    "PA": ("Pennsylvania", 40.9, -77.8), "RI": ("Rhode Island", 41.7, -71.5),
    "SC": ("South Carolina", 33.9, -80.9), "SD": ("South Dakota", 44.4, -100.2),
    "TN": ("Tennessee", 35.9, -86.4), "TX": ("Texas", 31.5, -99.3),
    "UT": ("Utah", 39.3, -111.7), "VT": ("Vermont", 44.0, -72.7),
    "VA": ("Virginia", 37.5, -78.8), "WA": ("Washington", 47.4, -120.5),
    "WV": ("West Virginia", 38.6, -80.6), "WI": ("Wisconsin", 44.6, -89.9),
    "WY": ("Wyoming", 43.0, -107.5),
}
_STATE_BY_NAME = {v[0].lower(): k for k, v in STATES.items()}

# "city|ST|lat|lon" — first listing of an ambiguous city name is the default
# (largest / most-hiring) when the state is not given.
_CITY_ROWS = """
New York|NY|40.71|-74.01
Los Angeles|CA|34.05|-118.24
Chicago|IL|41.88|-87.63
Houston|TX|29.76|-95.37
Phoenix|AZ|33.45|-112.07
Philadelphia|PA|39.95|-75.17
San Antonio|TX|29.42|-98.49
San Diego|CA|32.72|-117.16
Dallas|TX|32.78|-96.80
San Jose|CA|37.34|-121.89
Austin|TX|30.27|-97.74
Jacksonville|FL|30.33|-81.66
Fort Worth|TX|32.76|-97.33
Columbus|OH|39.96|-83.00
Charlotte|NC|35.23|-80.84
San Francisco|CA|37.77|-122.42
Indianapolis|IN|39.77|-86.16
Seattle|WA|47.61|-122.33
Denver|CO|39.74|-104.99
Washington|DC|38.91|-77.04
Boston|MA|42.36|-71.06
El Paso|TX|31.76|-106.49
Nashville|TN|36.16|-86.78
Detroit|MI|42.33|-83.05
Oklahoma City|OK|35.47|-97.52
Portland|OR|45.52|-122.68
Las Vegas|NV|36.17|-115.14
Memphis|TN|35.15|-90.05
Louisville|KY|38.25|-85.76
Baltimore|MD|39.29|-76.61
Milwaukee|WI|43.04|-87.91
Albuquerque|NM|35.08|-106.65
Tucson|AZ|32.22|-110.97
Fresno|CA|36.74|-119.79
Sacramento|CA|38.58|-121.49
Mesa|AZ|33.42|-111.83
Kansas City|MO|39.10|-94.58
Atlanta|GA|33.75|-84.39
Omaha|NE|41.26|-95.93
Colorado Springs|CO|38.83|-104.82
Raleigh|NC|35.78|-78.64
Miami|FL|25.76|-80.19
Virginia Beach|VA|36.85|-75.98
Oakland|CA|37.80|-122.27
Minneapolis|MN|44.98|-93.27
Tulsa|OK|36.15|-95.99
Tampa|FL|27.95|-82.46
Arlington|VA|38.88|-77.10
New Orleans|LA|29.95|-90.07
Wichita|KS|37.69|-97.34
Cleveland|OH|41.50|-81.69
Bakersfield|CA|35.37|-119.02
Aurora|CO|39.73|-104.83
Anaheim|CA|33.84|-117.91
Honolulu|HI|21.31|-157.86
Santa Ana|CA|33.75|-117.87
Riverside|CA|33.95|-117.40
Corpus Christi|TX|27.80|-97.40
Lexington|KY|38.04|-84.50
Henderson|NV|36.04|-114.98
Stockton|CA|37.96|-121.29
Saint Paul|MN|44.95|-93.09
Cincinnati|OH|39.10|-84.51
St. Louis|MO|38.63|-90.20
Pittsburgh|PA|40.44|-79.99
Greensboro|NC|36.07|-79.79
Lincoln|NE|40.81|-96.70
Anchorage|AK|61.22|-149.90
Plano|TX|33.02|-96.70
Orlando|FL|28.54|-81.38
Irvine|CA|33.68|-117.83
Newark|NJ|40.74|-74.17
Durham|NC|35.99|-78.90
Chula Vista|CA|32.64|-117.08
Toledo|OH|41.65|-83.54
Fort Wayne|IN|41.08|-85.14
St. Petersburg|FL|27.77|-82.64
Laredo|TX|27.51|-99.51
Jersey City|NJ|40.73|-74.06
Chandler|AZ|33.31|-111.84
Madison|WI|43.07|-89.40
Lubbock|TX|33.58|-101.86
Scottsdale|AZ|33.49|-111.93
Reno|NV|39.53|-119.81
Buffalo|NY|42.89|-78.88
Gilbert|AZ|33.35|-111.79
Glendale|AZ|33.54|-112.19
North Las Vegas|NV|36.20|-115.12
Winston-Salem|NC|36.10|-80.24
Chesapeake|VA|36.77|-76.29
Norfolk|VA|36.85|-76.29
Fremont|CA|37.55|-121.99
Garland|TX|32.91|-96.64
Irving|TX|32.81|-96.95
Hialeah|FL|25.86|-80.28
Richmond|VA|37.54|-77.44
Boise|ID|43.62|-116.21
Spokane|WA|47.66|-117.43
Baton Rouge|LA|30.45|-91.15
Tacoma|WA|47.25|-122.44
San Bernardino|CA|34.11|-117.29
Modesto|CA|37.64|-120.99
Fontana|CA|34.09|-117.43
Des Moines|IA|41.59|-93.62
Moreno Valley|CA|33.94|-117.23
Santa Clarita|CA|34.39|-118.54
Fayetteville|NC|35.05|-78.88
Birmingham|AL|33.52|-86.80
Oxnard|CA|34.20|-119.18
Rochester|NY|43.16|-77.61
Port St. Lucie|FL|27.27|-80.35
Grand Rapids|MI|42.96|-85.67
Huntsville|AL|34.73|-86.59
Salt Lake City|UT|40.76|-111.89
Frisco|TX|33.15|-96.82
Yonkers|NY|40.93|-73.90
Amarillo|TX|35.22|-101.83
Glendale|CA|34.14|-118.26
Huntington Beach|CA|33.66|-117.99
McKinney|TX|33.20|-96.62
Montgomery|AL|32.38|-86.30
Augusta|GA|33.47|-81.97
Akron|OH|41.08|-81.52
Little Rock|AR|34.75|-92.29
Tempe|AZ|33.43|-111.94
Columbus|GA|32.46|-84.99
Overland Park|KS|38.98|-94.67
Grand Prairie|TX|32.75|-97.00
Tallahassee|FL|30.44|-84.28
Cape Coral|FL|26.56|-81.95
Mobile|AL|30.69|-88.04
Knoxville|TN|35.96|-83.92
Shreveport|LA|32.53|-93.75
Worcester|MA|42.26|-71.80
Ontario|CA|34.06|-117.65
Vancouver|WA|45.64|-122.66
Sioux Falls|SD|43.54|-96.73
Chattanooga|TN|35.05|-85.31
Brownsville|TX|25.90|-97.50
Fort Lauderdale|FL|26.12|-80.14
Providence|RI|41.82|-71.41
Newport News|VA|37.09|-76.47
Rancho Cucamonga|CA|34.11|-117.59
Santa Rosa|CA|38.44|-122.71
Peoria|AZ|33.58|-112.24
Oceanside|CA|33.20|-117.38
Elk Grove|CA|38.41|-121.37
Salem|OR|44.94|-123.04
Pembroke Pines|FL|26.00|-80.30
Eugene|OR|44.05|-123.09
Garden Grove|CA|33.77|-117.94
Cary|NC|35.79|-78.78
Fort Collins|CO|40.59|-105.08
Corona|CA|33.88|-117.57
Springfield|MO|37.21|-93.29
Jackson|MS|32.30|-90.18
Alexandria|VA|38.80|-77.05
Hayward|CA|37.67|-122.08
Clarksville|TN|36.53|-87.36
Lakewood|CO|39.70|-105.08
Lancaster|CA|34.70|-118.14
Salinas|CA|36.68|-121.66
Palmdale|CA|34.58|-118.12
Hollywood|FL|26.01|-80.15
Springfield|MA|42.10|-72.59
Macon|GA|32.84|-83.63
Kansas City|KS|39.11|-94.63
Sunnyvale|CA|37.37|-122.04
Pomona|CA|34.06|-117.75
Killeen|TX|31.12|-97.73
Escondido|CA|33.12|-117.09
Pasadena|CA|34.15|-118.14
Naperville|IL|41.79|-88.15
Bellevue|WA|47.61|-122.20
Joliet|IL|41.53|-88.08
Murfreesboro|TN|35.85|-86.39
Midland|TX|32.00|-102.08
Rockford|IL|42.27|-89.09
Paterson|NJ|40.92|-74.17
Savannah|GA|32.08|-81.09
Bridgeport|CT|41.19|-73.20
Torrance|CA|33.84|-118.34
McAllen|TX|26.20|-98.23
Syracuse|NY|43.05|-76.15
Surprise|AZ|33.63|-112.37
Denton|TX|33.21|-97.13
Roseville|CA|38.75|-121.29
Thornton|CO|39.87|-104.97
Miramar|FL|25.99|-80.23
Mesquite|TX|32.77|-96.60
Olathe|KS|38.88|-94.82
Dayton|OH|39.76|-84.19
Carrollton|TX|32.95|-96.89
Waco|TX|31.55|-97.15
Orange|CA|33.79|-117.85
Fullerton|CA|33.87|-117.92
Charleston|SC|32.78|-79.93
West Valley City|UT|40.69|-112.00
Visalia|CA|36.33|-119.29
Hampton|VA|37.03|-76.35
Gainesville|FL|29.65|-82.32
Warren|MI|42.49|-83.03
Coral Springs|FL|26.27|-80.27
Cedar Rapids|IA|41.98|-91.67
Round Rock|TX|30.51|-97.68
Sterling Heights|MI|42.58|-83.03
Kent|WA|47.38|-122.23
Columbia|SC|34.00|-81.03
Santa Clara|CA|37.35|-121.96
New Haven|CT|41.31|-72.92
Stamford|CT|41.05|-73.54
Hartford|CT|41.76|-72.68
Cambridge|MA|42.37|-71.11
Somerville|MA|42.39|-71.10
Waltham|MA|42.38|-71.24
Burlington|MA|42.50|-71.20
Lowell|MA|42.63|-71.32
Quincy|MA|42.25|-71.00
Palo Alto|CA|37.44|-122.14
Mountain View|CA|37.39|-122.08
Menlo Park|CA|37.45|-122.18
Redwood City|CA|37.49|-122.24
San Mateo|CA|37.56|-122.32
South San Francisco|CA|37.65|-122.41
Foster City|CA|37.55|-122.27
Cupertino|CA|37.32|-122.03
Milpitas|CA|37.43|-121.90
Santa Monica|CA|34.02|-118.49
Culver City|CA|34.02|-118.40
El Segundo|CA|33.92|-118.42
Burbank|CA|34.18|-118.31
Playa Vista|CA|33.97|-118.42
Carlsbad|CA|33.16|-117.35
Berkeley|CA|37.87|-122.27
Emeryville|CA|37.84|-122.29
Pleasanton|CA|37.66|-121.87
San Ramon|CA|37.78|-121.98
Walnut Creek|CA|37.91|-122.07
Boulder|CO|40.01|-105.27
Broomfield|CO|39.92|-105.09
Cherry Hill|NJ|39.93|-75.03
Princeton|NJ|40.36|-74.66
Hoboken|NJ|40.74|-74.03
Bridgewater|NJ|40.59|-74.65
Parsippany|NJ|40.86|-74.43
White Plains|NY|41.03|-73.76
Brooklyn|NY|40.65|-73.95
Albany|NY|42.65|-73.76
Ann Arbor|MI|42.28|-83.74
Troy|MI|42.61|-83.15
Dearborn|MI|42.32|-83.18
Bloomington|MN|44.84|-93.30
Eden Prairie|MN|44.85|-93.47
Plymouth|MN|45.01|-93.46
Mclean|VA|38.93|-77.18
Reston|VA|38.96|-77.36
Herndon|VA|38.97|-77.39
Tysons|VA|38.92|-77.22
Chantilly|VA|38.89|-77.43
Fairfax|VA|38.85|-77.31
Sterling|VA|39.01|-77.43
Ashburn|VA|39.04|-77.49
Bethesda|MD|38.98|-77.10
Rockville|MD|39.08|-77.15
Columbia|MD|39.20|-76.86
Annapolis|MD|38.98|-76.49
Silver Spring|MD|38.99|-77.03
Gaithersburg|MD|39.14|-77.20
Wilmington|DE|39.74|-75.55
Wilmington|NC|34.23|-77.94
Wilmington|MA|42.55|-71.17
Dover|DE|39.16|-75.52
Concord|NH|43.21|-71.54
Concord|CA|37.98|-122.03
Manchester|NH|42.99|-71.46
Portland|ME|43.66|-70.26
Burlington|VT|44.48|-73.21
Montpelier|VT|44.26|-72.58
Cheyenne|WY|41.14|-104.82
Billings|MT|45.78|-108.50
Fargo|ND|46.88|-96.79
Bismarck|ND|46.81|-100.78
Rapid City|SD|44.08|-103.23
Santa Fe|NM|35.69|-105.94
Provo|UT|40.23|-111.66
Lehi|UT|40.39|-111.85
Draper|UT|40.52|-111.86
Ogden|UT|41.22|-111.97
Boca Raton|FL|26.37|-80.13
West Palm Beach|FL|26.72|-80.05
Sarasota|FL|27.34|-82.53
Lake Mary|FL|28.76|-81.32
Melbourne|FL|28.08|-80.61
Pensacola|FL|30.42|-87.22
Alpharetta|GA|34.08|-84.29
Roswell|GA|34.02|-84.36
Marietta|GA|33.95|-84.55
Duluth|GA|34.00|-84.14
Norcross|GA|33.94|-84.21
Savannah|GA|32.08|-81.09
Franklin|TN|35.93|-86.87
Brentwood|TN|36.03|-86.78
Morrisville|NC|35.82|-78.83
Chapel Hill|NC|35.91|-79.06
Research Triangle Park|NC|35.90|-78.86
Greenville|SC|34.85|-82.40
Richardson|TX|32.95|-96.73
Addison|TX|32.96|-96.83
Southlake|TX|32.94|-97.13
Plano|TX|33.02|-96.70
Allen|TX|33.10|-96.67
The Woodlands|TX|30.16|-95.46
Sugar Land|TX|29.62|-95.64
Katy|TX|29.79|-95.82
College Station|TX|30.63|-96.33
Beaverton|OR|45.49|-122.80
Hillsboro|OR|45.52|-122.99
Redmond|WA|47.67|-122.12
Kirkland|WA|47.68|-122.21
Bothell|WA|47.76|-122.21
Everett|WA|47.98|-122.20
Renton|WA|47.48|-122.22
Issaquah|WA|47.53|-122.03
Dublin|OH|40.10|-83.11
Westerville|OH|40.13|-82.93
Mason|OH|39.36|-84.31
Southfield|MI|42.47|-83.22
Lansing|MI|42.73|-84.56
Lisle|IL|41.80|-88.07
Schaumburg|IL|42.03|-88.08
Oak Brook|IL|41.84|-87.93
Deerfield|IL|42.17|-87.84
Evanston|IL|42.05|-87.69
Urbana|IL|40.11|-88.21
Champaign|IL|40.12|-88.24
Carmel|IN|39.98|-86.12
West Lafayette|IN|40.43|-86.91
Bloomington|IN|39.17|-86.53
Chesterfield|MO|38.66|-90.58
Maryland Heights|MO|38.71|-90.43
Lenexa|KS|38.95|-94.73
Pittsburgh|PA|40.44|-79.99
King of Prussia|PA|40.09|-75.38
Malvern|PA|40.04|-75.51
Conshohocken|PA|40.08|-75.30
Harrisburg|PA|40.27|-76.88
Reading|PA|40.34|-75.93
Lancaster|PA|40.04|-76.31
Allentown|PA|40.60|-75.47
Lake Forest|CA|33.65|-117.69
Mission Viejo|CA|33.60|-117.67
Newport Beach|CA|33.62|-117.93
Long Beach|CA|33.77|-118.19
Woodland Hills|CA|34.17|-118.60
Westlake Village|CA|34.15|-118.82
Thousand Oaks|CA|34.17|-118.84
Santa Barbara|CA|34.42|-119.70
San Luis Obispo|CA|35.28|-120.66
Santa Cruz|CA|36.97|-122.03
Los Gatos|CA|37.23|-121.97
Campbell|CA|37.29|-121.95
Livermore|CA|37.68|-121.77
Alameda|CA|37.77|-122.24
Brisbane|CA|37.68|-122.40
Burlingame|CA|37.58|-122.35
Belmont|CA|37.52|-122.28
San Carlos|CA|37.51|-122.26
Alviso|CA|37.42|-121.98
Richmond|CA|37.94|-122.35
Vallejo|CA|38.10|-122.26
Napa|CA|38.30|-122.29
Davis|CA|38.54|-121.74
""".strip()

# Hand aliases for informal names → (city, state)
ALIASES: dict[str, tuple[str, str]] = {
    "nyc": ("New York", "NY"),
    "new york city": ("New York", "NY"),
    "manhattan": ("New York", "NY"),
    "sf": ("San Francisco", "CA"),
    "san francisco bay area": ("San Francisco", "CA"),
    "bay area": ("San Francisco", "CA"),
    "south bay": ("San Jose", "CA"),
    "silicon valley": ("San Jose", "CA"),
    "greater boston": ("Boston", "MA"),
    "greater seattle": ("Seattle", "WA"),
    "dfw": ("Dallas", "TX"),
    "dallas-fort worth": ("Dallas", "TX"),
    "dc": ("Washington", "DC"),
    "washington dc": ("Washington", "DC"),
    "washington d.c.": ("Washington", "DC"),
    "washington, dc": ("Washington", "DC"),
    "la": ("Los Angeles", "CA"),
    "mcLean": ("Mclean", "VA"),
    "saint louis": ("St. Louis", "MO"),
    "st louis": ("St. Louis", "MO"),
    "saint petersburg": ("St. Petersburg", "FL"),
    "st petersburg": ("St. Petersburg", "FL"),
    "hayes valley": ("San Francisco", "CA"),
    "soma": ("San Francisco", "CA"),
    "south of market": ("San Francisco", "CA"),
    "mission bay": ("San Francisco", "CA"),
    "financial district": ("San Francisco", "CA"),
    "rtp": ("Research Triangle Park", "NC"),
    "minneapolis-saint paul": ("Minneapolis", "MN"),
    "st. paul": ("Saint Paul", "MN"),
    "st paul": ("Saint Paul", "MN"),
}

_COUNTRY_TOKENS = frozenset(
    {"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america", "america"}
)
_NON_US_TOKENS = frozenset(
    {
        "india", "canada", "united kingdom", "uk", "england", "germany", "france",
        "ireland", "netherlands", "spain", "italy", "poland", "israel", "singapore",
        "australia", "japan", "china", "mexico", "brazil", "argentina", "colombia",
        "philippines", "pakistan", "bangladesh", "ukraine", "romania", "portugal",
        "sweden", "norway", "denmark", "finland", "switzerland", "belgium", "austria",
        "czech republic", "turkey", "egypt", "nigeria", "kenya", "south africa",
        "uae", "united arab emirates", "saudi arabia", "hong kong", "taiwan",
        "south korea", "korea", "vietnam", "indonesia", "malaysia", "thailand",
        "new zealand", "chile", "peru", "costa rica", "canada (remote)",
        "british columbia", "quebec", "alberta",
        "toronto", "montreal", "bengaluru", "bangalore",
        "hyderabad", "pune", "mumbai", "chennai", "gurgaon", "noida",
        "amsterdam", "tel aviv", "sydney",
        "de", "fr", "nl", "es", "ie", "pl", "gb", "luxembourg", "cyprus", "bundesweit",
        "secunderabad", "kolkata", "ahmedabad", "jaipur", "kochi", "coimbatore",
    }
)
_REMOTE_RE = re.compile(
    r"^(?:fully\s+)?(?:remote|anywhere|work\s+from\s+home|wfh|nationwide|distributed|virtual)\b",
    re.I,
)
_NOISE_RE = re.compile(
    r"\+\s*\d+\s*more\S*|\(.*?\)|\[.*?\]|\b(?:onsite|on-site|hybrid|remote)\b|\b\d{5}(?:-\d{4})?\b",
    re.I,
)

CITIES: dict[tuple[str, str], tuple[float, float]] = {}
_NAME_DEFAULT_STATE: dict[str, str] = {}
_NAME_STATES: dict[str, list[str]] = {}
_CANON: dict[str, str] = {}


def _load() -> None:
    for line in _CITY_ROWS.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 4:
            continue
        name, st, lat, lon = parts
        key = (name.lower(), st)
        if key in CITIES:
            continue
        CITIES[key] = (float(lat), float(lon))
        _CANON[name.lower()] = name
        _NAME_STATES.setdefault(name.lower(), []).append(st)
        _NAME_DEFAULT_STATE.setdefault(name.lower(), st)


_load()
_ALIASES_LC = {k.lower(): v for k, v in ALIASES.items()}


def _clean(piece: str) -> str:
    text = html.unescape(piece or "")
    text = _NOISE_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;-–—|/")
    return text


def _state_of(token: str) -> str | None:
    t = token.strip().strip(".")
    # 2-letter codes must be upper-case in the source text ("IN" yes, "in" no).
    if len(t) == 2 and t.isupper() and t in STATES:
        return t
    low = t.lower()
    if low in _STATE_BY_NAME:
        return _STATE_BY_NAME[low]
    return None


def _city_hit(name: str, state: str | None) -> tuple[str, str, bool] | None:
    """Return (canonical city, state, approx) or None."""
    low = name.lower().strip()
    if not low:
        return None
    alias = _ALIASES_LC.get(low)
    if alias:
        return alias[0], alias[1], False
    if low.startswith("greater "):
        low = low[8:]
    low = re.sub(r"\s+(?:metro(?:politan)?|area)$", "", low).strip()
    if state:
        if (low, state) in CITIES:
            return _CANON[low], state, False
        return None
    states = _NAME_STATES.get(low)
    if not states:
        return None
    return _CANON[low], states[0], len(states) > 1


def _place(kind: str, **kw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"kind": kind, "approx": False}
    out.update(kw)
    return out


def _resolve_piece(piece: str) -> dict[str, Any]:
    raw_piece = html.unescape(piece or "").strip()
    leading_remote = bool(_REMOTE_RE.match(raw_piece))
    if leading_remote:
        raw_piece = _REMOTE_RE.sub("", raw_piece, count=1)
    cleaned = _clean(raw_piece)
    if leading_remote:
        # "Remote - CA" / "Remote, New York" → state-level remote; else plain remote.
        for tok in re.split(r"[\s,\-–/]+", cleaned):
            st = _state_of(tok) if len(tok) == 2 else None
            if st:
                return _place("state", state=st, label=STATES[st][0], remote=True)
        for name, code in sorted(_STATE_BY_NAME.items(), key=lambda kv: -len(kv[0])):
            if re.search(rf"\b{re.escape(name)}\b", cleaned.lower()):
                return _place("state", state=code, label=STATES[code][0], remote=True)
        return _place("remote", label="Remote")
    if not cleaned:
        return _place("unknown")
    low = cleaned.lower()
    if low in _COUNTRY_TOKENS:
        return _place("country", label="United States")
    original_tokens = [t.strip() for t in cleaned.split(",") if t.strip()]
    tokens = [t for t in original_tokens if t.lower() not in _COUNTRY_TOKENS]
    if not tokens:
        return _place("country", label="United States")
    # Indian-state style "KA, IN" / "MH, IN": IN here is India, not Indiana.
    if len(tokens) == 2 and re.fullmatch(r"[A-Z]{2}", tokens[0]) and tokens[1] == "IN":
        return _place("non_us", label=cleaned)
    if any(t.lower() in _NON_US_TOKENS and not (len(t) == 2 and t.isupper() and t in STATES) for t in tokens):
        return _place("non_us", label=cleaned)
    county = any(t.lower().endswith(" county") or t.lower().endswith(" parish") for t in tokens)
    tokens = [t for t in tokens if not (t.lower().endswith(" county") or t.lower().endswith(" parish"))]
    if not tokens:
        return _place("unknown")
    state: str | None = None
    for tok in tokens[1:] or []:
        st = _state_of(tok)
        if st:
            state = st
            break
    first = tokens[0]
    # State-only ("California", "TX")
    if len(tokens) == 1:
        st = _state_of(first)
        if st and first.lower() not in _ALIASES_LC:
            return _place("state", state=st, label=STATES[st][0])
    hit = _city_hit(first, state)
    if state is None and len(tokens) > 1 and (hit is None or hit[2]):
        # Adzuna-style "Neighbourhood, City": prefer a known second-token city.
        alt = _city_hit(tokens[1], None)
        if alt is not None and _state_of(tokens[1]) is None:
            hit = alt
    if hit is None and state and re.fullmatch(r"[A-Z]{2}", first):
        # "KA, IN" (Karnataka, India) — a 2-letter first token is not a US city.
        return _place("unknown", label=cleaned[:60])
    if hit:
        name, st, approx = hit
        if county and state is None:
            approx = True
        lat, lon = CITIES.get((name.lower(), st), (None, None))
        if lat is None:
            # alias to a city not in the table
            return _place("state", state=st, label=STATES[st][0], approx=True)
        return _place("city", city=name, state=st, lat=lat, lon=lon, label=f"{name}, {st}", approx=approx)
    if state:
        return _place("state", state=state, label=STATES[state][0], approx=bool(county))
    if tokens and _state_of(first):
        st = _state_of(first)
        return _place("state", state=st, label=STATES[st][0])
    return _place("unknown", label=cleaned[:60])


def resolve_location(raw: Any, *, max_places: int = 6) -> list[dict[str, Any]]:
    """Resolve a raw job ``location`` to 1..max_places distinct places.

    Always returns at least one dict (``kind=unknown`` when empty/unparseable)
    so callers can count every job exactly once in the coverage denominator.
    """
    if not isinstance(raw, str) or not raw.strip():
        return [_place("unknown", label="")]
    text = html.unescape(raw)
    pieces = [p for p in re.split(r"\s*(?:;|\||\s/\s|\bor\b)\s*", text) if p and p.strip()]
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for piece in pieces:
        place = _resolve_piece(piece)
        key = f"{place['kind']}:{place.get('label')}"
        if key in seen:
            continue
        seen.add(key)
        out.append(place)
        if len(out) >= max_places:
            break
    return out or [_place("unknown", label="")]


def state_centroid(state: str) -> tuple[float, float] | None:
    row = STATES.get(state)
    return (row[1], row[2]) if row else None
