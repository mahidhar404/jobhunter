"""Explicit US/India region stamps. No city guesses, no Indiana→India."""
from discovery_filters import catalog_region, is_india_location, region_for_job


def test_indiana_and_indianapolis_are_us_not_india():
    for loc in (
        "Indiana",
        "Indianapolis",
        "Indianapolis, IN",
        "Indianapolis, Marion County",
    ):
        assert not is_india_location(loc), loc
        assert region_for_job(location=loc) == "us", loc
    assert not is_india_location("Work from home Indiana")
    assert region_for_job(location="Work from home Indiana") == "us"
    # Location wins over an India feed prefix.
    assert region_for_job(
        location="Indianapolis, IN",
        source="internshala",
        search_term="india:internshala",
    ) == "us"
    # Bare "IN" is Indiana or India. Do not pick one without a country site.
    assert not is_india_location("IN")
    assert region_for_job(location="IN") == "unknown"
    # The US Indeed host says US; the India host says India. Neither path
    # treats the word Indianapolis as India.
    assert region_for_job(
        location="IN",
        url="https://www.indeed.com/viewjob?jk=abc",
    ) == "us"
    # India Indeed host says India. The words Indiana and Indianapolis do not.
    assert region_for_job(
        location="IN",
        url="https://in.indeed.com/viewjob?jk=abc",
    ) == "india"
    assert region_for_job(
        location="Indianapolis",
        url="https://www.indeed.co.in/viewjob?jk=abc",
    ) == "us"
    # A search term that merely starts with the letters "india" is not India.
    assert region_for_job(location="Remote", search_term="indiana:jobs") == "unknown"


def test_work_from_home_india_is_india():
    assert is_india_location("Work from home India")
    assert region_for_job(location="Work from home India") == "india"
    assert region_for_job(location="Work from home, India") == "india"
    assert region_for_job(
        location="Work from home",
        source="internshala",
    ) == "india"


def test_catalog_region_names_live_countries_and_omits_unknown():
    assert catalog_region("Remote Indonesia") == "id"
    assert catalog_region("Brno, cz") == "cz"
    assert catalog_region("London, gb") == "gb"
    assert catalog_region("Paris, France") == "fr"
    assert catalog_region("São Paulo, br") == "br"
    assert catalog_region("Casablanca, Maroc") == "ma"
    assert catalog_region("Hyderabad, in") == "india"
    assert catalog_region("Indianapolis, IN") == "us"
    assert catalog_region("KA, IN") == "india"
    assert catalog_region("TN, IN") == "india"
    assert catalog_region("Carmel, IN") == "us"
    assert catalog_region("Remote, IN") == "unknown"
    assert is_india_location("KA, IN")
    assert is_india_location("MH, IN")
    assert not is_india_location("Indianapolis, IN")
    assert not is_india_location("Remote, IN")
    assert not is_india_location("Fort Wayne, IN")
    assert region_for_job(location="KA, IN") == "india"
    assert region_for_job(location="TN, IN") == "india"
    assert region_for_job(location="UL, IN") == "india"
    assert catalog_region("UL, IN") == "india"
    assert region_for_job(
        location="KA, IN",
        url="https://www.indeed.com/viewjob?jk=abc",
    ) == "india"
    assert region_for_job(location="Indianapolis, IN") == "us"
    assert region_for_job(location="Carmel, IN") == "us"
    assert region_for_job(
        location="Remote, IN",
        url="https://in.indeed.com/viewjob?jk=abc",
    ) == "india"
    assert region_for_job(
        location="Remote, IN",
        url="https://www.indeed.com/viewjob?jk=abc",
    ) == "us"
    assert catalog_region("Dublin, CA") == "us"
    assert catalog_region("United States, UNITED STATES, us") == "us"
    assert catalog_region("Redondo Beach") == "unknown"
    assert catalog_region("Remote", "us") == "us"
    assert catalog_region("Remote", "unknown") == "unknown"
    # Location country wins over a stale US stamp.
    assert catalog_region("Remote Indonesia", "us") == "id"


def test_unknown_location_stays_unknown():
    # San Mateo is a city in both the United States and the Philippines.
    assert region_for_job(location="San Mateo") == "unknown"
    assert region_for_job(location="Kigali, Rwanda") == "unknown"
    assert region_for_job(location="Remote") == "unknown"
    assert region_for_job(location="") == "unknown"
    assert region_for_job(
        location="",
        source="linkedin",
        url="https://www.linkedin.com/jobs/view/123",
    ) == "unknown"
    # A known third country blocks a US-site URL.
    assert region_for_job(
        location="London",
        url="https://www.adzuna.com/land/ad/123",
    ) == "unknown"
    assert region_for_job(
        location="Remote",
        url="https://www.adzuna.com.au/details/123",
    ) == "unknown"


def test_explicit_source_url_and_search_term():
    assert region_for_job(
        location="Remote",
        search_term="us:adzuna:machine learning",
    ) == "us"
    assert region_for_job(
        location="Plano, Collin County",
        source="adzuna",
        url="https://www.adzuna.com/land/ad/5976609229",
    ) == "us"
    assert region_for_job(
        location="Remote",
        url="https://www.adzuna.in/details/5980462891",
    ) == "india"
    assert region_for_job(
        location="Remote",
        url="https://www.indeed.com/viewjob?jk=abc",
    ) == "us"
    assert region_for_job(
        location="Remote",
        url="https://www.indeed.co.in/viewjob?jk=abc",
    ) == "india"
    # An India city stays India even on the US Adzuna host.
    assert region_for_job(
        location="Bengaluru",
        url="https://www.adzuna.com/details/1",
    ) == "india"
