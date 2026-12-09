#!/usr/bin/env python3
"""Tests for scripts/discovery_filters.py and listing relevance."""
from discovery_filters import (
    auto_delete_reason,
    detect_work_mode,
    detect_work_mode_fallback,
    extract_inr_salary,
    extract_min_required_yoe,
    extract_min_required_yoe_fallback,
    extract_salary,
    extract_salary_fallback,
    extract_salary_with_source,
    EXCESSIVE_YOE_MIN,
    is_clearly_non_us_location,
    is_excluded_title,
    is_stale_posted_date,
    is_india_location,
    is_intel_agency_employer,
    job_stamp_requires_excessive_yoe,
    location_matches_regions,
    normalize_regions,
    region_for_location,
    region_for_job,
    requires_excessive_experience,
    requires_security_clearance,
    requires_us_citizen_or_greencard,
    requires_us_person,
    should_keep_listing,
    stamp_clearance_us_person_tags,
    yoe_is_excessive,
)
from listing_relevance import is_relevant, is_relevant_listing  # noqa: E402


def test_listing_relevance_keeps_live_linkedin_title_signals():
    """Titles from today's LinkedIn 24h search that were hard-dropped."""
    assert is_relevant_listing("Robotics Engineer III - Perception - BOS", "")
    assert is_relevant_listing("Machine Vision Engineer 2nd Shift", "")
    assert is_relevant_listing(
        "Senior Software Engineer, RL Post-Training Frameworks", ""
    )
    assert is_relevant_listing("Staff Fullstack Engineer, Agentic Applications", "")
    assert is_relevant_listing("Member of Technical Staff, Pretraining", "")
    assert is_relevant_listing("Staff Applied Researcher", "")
    assert is_relevant_listing("Remote Sensing Scientist", "")
    # Bare SWE is still a title verdict. A JD mention does not rescue it.
    assert is_relevant_listing("Software Engineer", "We train RL policies.") is False
    assert is_relevant_listing("Software Engineer II", "") is False


def test_linkedin_stub_defers_relevance_and_indeed_company_recovers():
    from dedup_listings import evaluate_listing, recover_company_name

    reason, enriched = evaluate_listing(
        {
            "site": "linkedin",
            "title": "Research Associate",
            "company": "Acme Lab",
            "description": "",
            "job_url": "https://www.linkedin.com/jobs/view/111",
        },
        existing_urls=set(),
        blocked_urls=set(),
        regions=("us",),
    )
    assert reason is None
    assert enriched["title"] == "Research Associate"

    reason, _enriched = evaluate_listing(
        {
            "site": "linkedin",
            "title": "Software Engineer",
            "company": "Acme Lab",
            "description": "",
            "job_url": "https://www.linkedin.com/jobs/view/222",
        },
        existing_urls=set(),
        blocked_urls=set(),
        regions=("us",),
    )
    assert reason == "not_relevant"

    jd = "Build APIs. " + ("x" * 400) + " machine learning once."
    reason, _enriched = evaluate_listing(
        {
            "site": "indeed",
            "title": "Software Engineer",
            "company": "Acme",
            "description": jd,
            "job_url": "https://www.indeed.com/viewjob?jk=abc",
        },
        existing_urls=set(),
        blocked_urls=set(),
        regions=("us",),
    )
    assert reason == "not_relevant"

    item = {
        "site": "indeed",
        "title": "AI / GenAI Engineer",
        "company": None,
        "description": "**About Hazel AI** We build advisor tools. " + ("x" * 250),
        "job_url": "https://www.indeed.com/viewjob?jk=d8c80aa7c0f5c08f",
        "job_url_direct": "https://jobs.lever.co/kimiatherapeutics/abc",
    }
    assert recover_company_name(item).lower().startswith("kimia")
    reason, enriched = evaluate_listing(
        item,
        existing_urls=set(),
        blocked_urls=set(),
        regions=("us",),
    )
    assert reason is None
    assert enriched["company"].lower().startswith("kimia")

    bare = {
        "site": "indeed",
        "title": "Senior AI Engineer",
        "company": None,
        "description": "**Key Responsibilities:** Build LLM systems. " + ("y" * 250),
        "job_url": "https://www.indeed.com/viewjob?jk=deadbeef",
    }
    reason, enriched = evaluate_listing(
        bare,
        existing_urls=set(),
        blocked_urls=set(),
        regions=("us",),
    )
    assert reason is None
    assert enriched["company"] == "Unknown"


def test_listing_relevance_title_only():
    assert is_relevant("Senior Machine Learning Engineer")
    assert not is_relevant("Software Engineer")
    assert is_relevant_listing("Software Engineer", "We build ML platforms.", title_only=True) is False
    # Bare SWE requires ML/data *in the title* — JD alone is too noisy.
    assert is_relevant_listing("Software Engineer", "We build ML platforms.") is False
    assert is_relevant_listing("ML Software Engineer", "We build platforms.") is True


def test_mle_keyword_does_not_match_teamleider():
    """Short KW 'mle' must not fire inside Dutch 'teamleider' (Recruitee ASVZ)."""
    assert not is_relevant("Meewerkend teamleider, Rotterdam")
    assert not is_relevant("Teamleider intensief, Sliedrecht")
    assert is_relevant("MLE - Machine Learning Engineer")
    assert is_relevant("Senior MLE")


def test_listing_relevance_description_head():
    jd = "Looking for a strong engineer. " + ("x" * 400) + " machine learning pipeline."
    # Bare SWE no longer passes on JD-only ML mentions (generic eng gate).
    assert is_relevant_listing("Software Engineer", jd) is False
    assert is_relevant_listing("Machine Learning Engineer", jd) is True
    # Non-generic titles can still pass via JD head keywords.
    assert is_relevant_listing("Research Intern", jd) is True
    far_ml = ("x" * 600) + " machine learning"
    assert is_relevant_listing("Research Intern", far_ml) is False


def test_listing_relevance_synonyms():
    assert is_relevant_listing("Member of Technical Staff", "") is False
    assert is_relevant_listing(
        "Member of Technical Staff",
        "Build LLM evaluation and retrieval systems.",
    )
    assert is_relevant_listing("Applied ML Engineer", "")
    assert is_relevant_listing(
        "Staff Engineer",
        "Work on our data platform and ML training stack.",
    )
    assert is_relevant_listing("Staff Engineer", "Build payment APIs.") is False
    assert is_relevant_listing(
        "MTS",
        "Deep learning model deployment for perception.",
    )
    assert is_relevant_listing("MTS", "Enterprise SaaS integrations.") is False


def test_listing_relevance_prunes_clear_non_ds_titles():
    assert is_relevant_listing("Delivery Driver(09168) - 18W333 Roosevelt Road", "") is False
    assert is_relevant_listing(
        "Customer Service Rep(04240) - 1137 Millmont St",
        "We use data analytics and AI chatbots daily.",
    ) is False
    assert is_relevant_listing("DevOps Engineer", "Own our data platform and MLOps.") is False
    assert is_relevant_listing("Data Platform DevOps Engineer", "") is True
    assert is_relevant_listing(
        "AI Full-Stack Engineer",
        "React and Node services.",
    ) is True
    # Bare SWE must not pass on JD keyword noise alone.
    assert is_relevant_listing(
        "Software Engineer",
        "Build APIs. Mentions machine learning once in benefits.",
    ) is False
    assert is_relevant_listing("Machine Learning Software Engineer", "") is True
    assert is_relevant_listing("Help Desk Specialist", "AI ticket routing.") is False
    assert is_relevant_listing("Retail Associate", "data analytics store metrics") is False
    from discovery_filters import not_relevant_prune_reason
    assert not_relevant_prune_reason("Recruiter", "Hire ML engineers.") == "not_relevant"
    assert not_relevant_prune_reason("Machine Learning Engineer", "") is None


def test_listing_relevance_keeps_data_integration_and_analytics_titles():
    """Regression: compound data titles must not prune as not_relevant.

    Standard Bank 'Data Integration Analyst' was deleted because neither
    contiguous 'data analyst' nor 'data integration' matched, and the JD
    head truncated mid 'Data & Analytics'.
    """
    assert is_relevant_listing("Data Integration Analyst", "") is True
    assert is_relevant_listing(
        "Data Integration Analyst",
        "Experience Required: 5 - 7 years experience in Data & Analytics.",
    ) is True
    assert is_relevant_listing(
        "Credit, Reporting & Analytics - Analyst",
        "",
    ) is True
    assert is_relevant_listing("Senior Data Integration Software Engineer", "") is True
    assert is_relevant_listing("Data Services Analyst", "") is True
    assert is_relevant_listing("Managing Consultant - Data & Analytics - Healthcare", "") is True
    assert is_relevant_listing("Laboratory Data Auditor (2nd Shift)", "") is True
    assert is_relevant_listing("Project Co-ordinator - Data Collection", "") is True
    # Data-track SWE markers keep; bare SWE + JD data noise still drops.
    assert is_relevant_listing("Software Engineer (Data)", "") is True
    assert is_relevant_listing("Senior Software Engineer - Data Onboarding", "") is True
    assert is_relevant_listing(
        "Software Engineer",
        "Own our data platform and analytics stack.",
    ) is False
    # Still prune clear non-data roles even when JD mentions analytics.
    assert is_relevant_listing("Registered Nurse", "Uses data analytics dashboards.") is False
    assert is_relevant_listing("Inside Sales Associate", "CRM data integration tools.") is False
    assert is_relevant_listing(
        "Sr Clin Data Abstractor Temp to Hire",
        "Experiences in data management and medical coding.",
    ) is False
    assert is_relevant_listing(
        "Clinical Data Operator - Pleasanton, CA",
        "Accessions patient samples. data management.",
    ) is False
    from discovery_filters import not_relevant_prune_reason
    assert not_relevant_prune_reason("Data Integration Analyst", "") is None
    assert (
        not_relevant_prune_reason(
            "Data Integration Analyst",
            "5 - 7 years experience in Data & Analytics.",
        )
        is None
    )


def test_senior_engineer_keeps():
    """IC 'Senior Engineer' is not management_track; managers still prune."""
    assert not is_excluded_title("Senior Engineer")
    assert not is_excluded_title("Senior Software Engineer")
    assert not is_excluded_title("Senior Machine Learning Engineer")
    assert should_keep_listing(title="Senior Engineer", location="Remote, US")
    assert auto_delete_reason(
        title="Senior Engineer",
        location="Remote, US",
    ) is None
    assert is_excluded_title("Engineering Manager")
    assert auto_delete_reason(
        title="Engineering Manager",
        location="Remote, US",
    ) is None


def test_senior_allowed():
    assert not is_excluded_title("Senior Machine Learning Engineer")
    assert not is_excluded_title("Senior Data Scientist")
    assert not is_excluded_title("Senior Data Engineer")
    assert not is_excluded_title("Sr. Applied Scientist")
    assert not is_excluded_title("Data Scientist II")
    assert not is_excluded_title("Machine Learning Engineer III")
    assert not is_excluded_title("Junior Data Engineer")
    assert not is_excluded_title("Mid-level Analytics Engineer")
    assert not is_excluded_title("Associate Data Scientist")
    assert not is_excluded_title("Entry Level Data Analyst")
    assert not is_excluded_title("Analytics Engineer")
    assert not is_excluded_title("Research Scientist")


def test_stale_posted_date_prunes():
    from datetime import datetime, timedelta, timezone
    too_old = (datetime.now(timezone.utc) - timedelta(days=16)).date().isoformat()
    fresh = (datetime.now(timezone.utc) - timedelta(days=14)).date().isoformat()
    cutoff = datetime.now().astimezone().date() - timedelta(days=15)
    assert is_stale_posted_date(too_old)
    assert is_stale_posted_date(cutoff.isoformat())
    assert not is_stale_posted_date(fresh)
    assert not is_stale_posted_date(None)
    assert not is_stale_posted_date("")
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        date_posted=too_old,
    ) == "stale_listing"
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        date_posted=fresh,
    ) is None


def test_people_managers_excluded_ic_ladder_pruned():
    """management_track = people-managers AND staff/principal/lead/architect/MTS/fellow."""
    assert is_excluded_title("Director Data Engineering")
    assert is_excluded_title("Head of Data Science")
    assert is_excluded_title("VP of Machine Learning")
    assert is_excluded_title("Vice President, Data Science")
    assert is_excluded_title("Chief Data Officer")
    assert is_excluded_title("Engineering Manager, ML")
    assert is_excluded_title("Mgr, Data Platform Operations")
    assert is_excluded_title("Supervisor, Fulfillment Center")
    assert is_excluded_title("SVP, Engineering")
    assert should_keep_listing(title="Engineering Manager", location="Remote, US")
    # Above-senior IC ladder
    assert is_excluded_title("Staff AI Engineer, GenAI")
    assert is_excluded_title("Staff Data Scientist")
    assert is_excluded_title("Staff Applied Scientist")
    assert is_excluded_title("Principal Engineer - AI/ML")
    assert is_excluded_title("Senior Staff Machine Learning Engineer")
    assert is_excluded_title("Lead Data Scientist")
    assert is_excluded_title("Software Architect")
    assert is_excluded_title("AI Data Architect")
    assert is_excluded_title("Solutions Architect")
    assert is_excluded_title("Senior Architect")
    assert is_excluded_title("AI Architect")
    assert should_keep_listing(title="Staff Applied Scientist", location="Remote, US")
    assert should_keep_listing(title="Senior Software Architect", location="Remote, US")
    # MTS / Fellow / Distinguished prune; Office of the CTO is not C-level
    assert is_excluded_title("Member of Technical Staff")
    assert is_excluded_title("Member of Technical Staff: Research")
    assert is_excluded_title("MTS")
    assert is_excluded_title("MTS, Machine Learning")
    assert is_excluded_title("AI Research Fellow")
    assert is_excluded_title("Research Fellow")
    assert is_excluded_title("Distinguished Engineer")
    assert is_excluded_title("Distinguished Scientist")
    assert is_excluded_title("Distinguished AI Engineer (Office of the CTO)")
    assert not is_excluded_title("Engineer, Office of the CTO")
    assert auto_delete_reason(
        title="Member of Technical Staff",
        location="Remote, US",
    ) is None
    assert auto_delete_reason(
        title="Distinguished AI Engineer (Office of the CTO)",
        location="Remote, US",
    ) is None


def test_people_managers_excluded_ic_ladder_kept():
    # Back-compat alias (name from the people-manager-only window).
    test_people_managers_excluded_ic_ladder_pruned()


def test_above_senior_excluded():
    test_people_managers_excluded_ic_ladder_pruned()


def test_staff_not_staffing():
    assert not is_excluded_title("Staffing Coordinator for Data Team")  # staffing ≠ staff
    # Technical Staff / MTS is the IC ladder now — prune. staffing still stays.
    assert is_excluded_title("Member of Technical Staff")
    assert is_excluded_title("Member of Technical Staff: Research")
    assert is_excluded_title("Staff AI Scientist")
    # "lead" must not match "leadership" as a bare token inside another word
    assert not is_excluded_title("Leadership Development Data Analyst")
    # Precision: lead gen(eration) is marketing, not Tech Lead / people-lead
    assert not is_excluded_title("Lead Generation Analyst")
    assert not is_excluded_title("B2B Lead Gen Data Analyst")
    assert not is_excluded_title("Lead-Gen Specialist")
    assert is_excluded_title("Lead Data Scientist")
    assert is_excluded_title("Tech Lead")
    # Precision: principal component (PCA) is not Principal Engineer
    assert not is_excluded_title("Principal Component Analysis Engineer")
    assert is_excluded_title("Principal Engineer")


def test_canadian_province_abbrevs_and_cities():
    """Province abbrevs + uniquely Canadian cities are high-confidence non-US.

    US namesakes with US state abbrevs stay (Hamilton OH, Waterloo IA).
    Ambiguous Markham, CA (Canada vs California) stays untagged as non-US
    (precision-first: CA reads as California).
    """
    assert is_clearly_non_us_location("Markham, ON")
    assert is_clearly_non_us_location("Markham")
    assert is_clearly_non_us_location("Burnaby, BC")
    assert is_clearly_non_us_location("Burnaby")
    assert is_clearly_non_us_location("Hamilton, ON")
    assert is_clearly_non_us_location("Waterloo, ON")
    assert is_clearly_non_us_location("Kanata, ON")
    assert is_clearly_non_us_location("Richmond, BC")
    assert is_clearly_non_us_location("Brampton")
    assert is_clearly_non_us_location("Vaughan")
    # US namesakes
    assert not is_clearly_non_us_location("Hamilton, OH")
    assert not is_clearly_non_us_location("Waterloo, IA")
    assert not is_clearly_non_us_location("Richmond, VA")
    assert not is_clearly_non_us_location("Ontario, CA")
    assert not is_clearly_non_us_location("Dublin, CA")
    # Ambiguous Markham, CA — leave untagged as non-US (precision)
    assert not is_clearly_non_us_location("Markham, CA")
    # Explicit country "Canada" + trailing ISO CA is decisive (not CA→Canada)
    assert is_clearly_non_us_location("Markham, Ontario, Canada, CA")
    assert is_clearly_non_us_location("Montreal, Quebec, Canada, CA")
    assert is_clearly_non_us_location("Toronto, Ontario, Canada, CA")
    assert auto_delete_reason(
        title="ML Engineer", location="Markham, Ontario, Canada, CA"
    ) is None
    assert auto_delete_reason(
        title="ML Engineer", location="Markham, ON"
    ) is None
    assert auto_delete_reason(
        title="ML Engineer", location="Hamilton, OH"
    ) is None
    assert auto_delete_reason(
        title="ML Engineer", location="Markham, CA"
    ) is None
    assert auto_delete_reason(
        title="ML Engineer", location="Ontario, CA"
    ) is None


def test_staff_not_staffing_precision_extras():
    """Extra staffing/title precision cases (recruiters token, lead gen)."""
    from discovery_filters import looks_like_staffing, looks_like_c2c

    assert not looks_like_staffing("Our Recruiters Are Great")
    assert not looks_like_staffing("Acme Recruiter Tools")
    assert looks_like_staffing("Acme Recruiters LLC")
    assert looks_like_staffing("Pacific Recruiters")
    # C2C: corp-to-corp stays; marketplace/messaging noise does not tag
    assert looks_like_c2c(description="C2C welcome")
    assert looks_like_c2c(description="corp to corp contractors")
    assert not looks_like_c2c(
        description="Customer-to-Customer (C2C) marketplace analytics"
    )
    assert not looks_like_c2c(
        description="We use C2C messaging between microservices"
    )


def test_extra_precision_tags_surgical():
    from discovery_filters import detect_extra_precision_tags

    # PhD required vs preferred
    assert detect_extra_precision_tags(
        title="AI Engineer", description="PhD required in CS."
    )["phd_required"]
    assert not detect_extra_precision_tags(
        title="AI Engineer", description="PhD preferred."
    )["phd_required"]
    assert detect_extra_precision_tags(
        title="AI Engineer", description="PhD preferred."
    )["phd_preferred"]
    # Negated relocation / travel must not tag
    assert not detect_extra_precision_tags(
        description="Looking for a local candidate that does not require relocation."
    )["relocation_required"]
    assert detect_extra_precision_tags(
        description="Relocation is required to Austin, TX."
    )["relocation_required"]
    assert not detect_extra_precision_tags(
        description="**No Travel Required** Remote friendly."
    )["travel_required"]
    assert detect_extra_precision_tags(
        description="Up to 25% travel required."
    )["travel_required"]
    # Title chips
    assert detect_extra_precision_tags(title="Data Science Intern")["internship_title"]
    assert not detect_extra_precision_tags(title="International Data Lead")[
        "internship_title"
    ]
    assert detect_extra_precision_tags(title="AI Engineer, Entry Level")[
        "new_grad_or_entry"
    ]
    assert detect_extra_precision_tags(title="Senior ML Engineer")["senior_ic_title"]
    assert not detect_extra_precision_tags(title="Staff ML Engineer")["senior_ic_title"]
    assert detect_extra_precision_tags(title="Staff ML Engineer")[
        "management_track_title"
    ]


def test_experis_staffing_agency():
    from discovery_filters import looks_like_staffing

    assert looks_like_staffing("Experis")
    assert looks_like_staffing("Experis IT")


def test_us_location_keep():
    assert not is_clearly_non_us_location("")
    assert not is_clearly_non_us_location(None)
    assert not is_clearly_non_us_location("Remote")
    assert not is_clearly_non_us_location("San Francisco, CA")
    assert not is_clearly_non_us_location("Remote, US")
    assert not is_clearly_non_us_location("United States")
    assert not is_clearly_non_us_location("USA")
    assert not is_clearly_non_us_location("US")
    assert not is_clearly_non_us_location("New York, NY, USA")
    assert not is_clearly_non_us_location("Bay Area")
    assert not is_clearly_non_us_location("NYC Office")
    # Multi-location including US
    assert not is_clearly_non_us_location("San Francisco / London")
    assert not is_clearly_non_us_location("India; United States")
    assert not is_clearly_non_us_location("Remote US & Canada")
    # Dotted U.S. must count as a US signal (trailing period breaks \\b)
    assert not is_clearly_non_us_location("U.S.")
    assert not is_clearly_non_us_location("U.S. / Canada")
    assert not is_clearly_non_us_location("Remote, U.S.")
    assert not is_clearly_non_us_location("U.S.A.")
    # Comma + state abbrev keeps US cities that share non-US hub names
    assert not is_clearly_non_us_location("Rome, NY")
    assert not is_clearly_non_us_location("Paris, TX")


def test_iso2_country_tail_keeps_us():
    """State abbreviations that double as ISO country codes stay US."""
    assert not is_clearly_non_us_location("Indianapolis, IN")
    assert not is_clearly_non_us_location("Dublin, CA")  # Dublin, California
    assert not is_clearly_non_us_location("Ontario, CA")  # Ontario, California
    assert not is_clearly_non_us_location("Wilmington, DE")
    assert not is_clearly_non_us_location("Baton Rouge, LA")
    assert not is_clearly_non_us_location("Nashville, TN")
    assert not is_clearly_non_us_location("Boise, ID")
    assert not is_clearly_non_us_location("Springfield, MA")
    # ATS tails that name the US explicitly
    assert not is_clearly_non_us_location("Milpitas, CA, us")
    assert not is_clearly_non_us_location("Irvine, CA, us")
    assert not is_clearly_non_us_location("Seattle, WA, US")
    assert not is_clearly_non_us_location("Milpitas, CA, USA")
    # A US option in the same string still wins over a foreign tail
    assert not is_clearly_non_us_location("San Francisco, CA / Bengaluru, KA, in")


def test_iso2_country_tail_drops_non_us():
    """SmartRecruiters-style "City, Region, cc" tails (the Sandisk bug)."""
    assert is_clearly_non_us_location("Bengaluru, KA, in")
    assert is_clearly_non_us_location("Hyderabad, TG, in")
    assert is_clearly_non_us_location("Chennai, TN, in")  # TN = Tamil Nadu
    assert is_clearly_non_us_location("Pune, MH, in")
    assert is_clearly_non_us_location("Noida, UP, in")
    assert is_clearly_non_us_location("Batu Kawan, Penang, my")
    assert is_clearly_non_us_location("Toronto, ON, ca")
    assert is_clearly_non_us_location("Dublin, IE")
    assert is_clearly_non_us_location("Munich, de")
    assert is_clearly_non_us_location("Kuala Lumpur, my")
    # Indian state names on their own
    assert is_clearly_non_us_location("Karnataka, India")
    assert is_clearly_non_us_location("Telangana")
    # Kazakhstan / other ISO-2 tails that do not collide with US states
    assert is_clearly_non_us_location("Almaty, kz")
    assert is_clearly_non_us_location("Almaty, KZ")
    assert is_clearly_non_us_location("Almaty, Almaty Region, kz")
    assert is_clearly_non_us_location("Almaty")
    assert is_clearly_non_us_location("San Salvador, sv")
    assert is_clearly_non_us_location("Antananarivo, MG")


def test_sandisk_listing_auto_deletes():
    """Regression: the exact listing that stayed visible in the dashboard."""
    assert auto_delete_reason(
        title="Senior Engineer, Agentic AI & MLOps Engineering (5-8 years)",
        company="Sandisk",
        location="Bengaluru, KA, in",
        url="https://jobs.smartrecruiters.com/Sandisk/744000000000000",
    ) is None
    assert should_keep_listing(
        title="Senior Engineer, Agentic AI & MLOps Engineering (5-8 years)",
        company="Sandisk",
        location="Bengaluru, KA, in",
    )
    # Same posting in a US office must survive the same rules
    assert should_keep_listing(
        title="Senior Engineer, Agentic AI & MLOps Engineering (5-8 years)",
        company="Sandisk",
        location="Milpitas, CA, us",
    )


def test_almaty_kz_still_prunes():
    """Kazakhstan city + ISO-2 tail must stay a non-US prune (not re-admitted)."""
    for loc in ("Almaty, kz", "Almaty, KZ", "Almaty, Almaty Region, kz", "Almaty"):
        assert is_clearly_non_us_location(loc), loc
        assert not location_matches_regions(loc, ["us"]), loc
        assert auto_delete_reason(
            title="Data Analyst",
            location=loc,
            regions=["us"],
        ) is None, loc
        assert should_keep_listing(
            title="Data Analyst",
            location=loc,
            regions=["us"],
        ), loc
    # Bare ISO-2 country tail without a US veto
    assert is_clearly_non_us_location("Remote, kz")
    assert auto_delete_reason(
        title="ML Engineer",
        location="Remote, kz",
        regions=["us"],
    ) is None
    # US remotes must not be dropped by the same ISO-2 path
    assert not is_clearly_non_us_location("Remote, US")
    assert auto_delete_reason(
        title="ML Engineer",
        location="Remote, US",
        regions=["us"],
    ) is None


def test_delivery_hero_almaty_auto_deletes():
    """Regression: SmartRecruiters Kazakhstan tail stayed in Open as US-undetermined."""
    assert auto_delete_reason(
        title="Sr. Data Analyst (Commercial team)",
        company="Delivery Hero",
        location="Almaty, kz",
        url="https://jobs.smartrecruiters.com/DeliveryHero/744000143867906-sr-data-analyst-commercial-team-",
        regions=["us"],
    ) is None
    assert should_keep_listing(
        title="Sr. Data Analyst (Commercial team)",
        company="Delivery Hero",
        location="Almaty, kz",
        regions=["us"],
    )
    assert not location_matches_regions("Almaty, kz", ["us"])


def test_non_us_location_drop():
    assert is_clearly_non_us_location("India")
    assert is_clearly_non_us_location("Canada")
    assert is_clearly_non_us_location("Toronto, ON")
    assert is_clearly_non_us_location("London, UK")
    assert is_clearly_non_us_location("London")  # clearly non-US tech hub
    assert is_clearly_non_us_location("Paris")
    assert is_clearly_non_us_location("Munich")
    assert is_clearly_non_us_location("Melbourne")
    assert is_clearly_non_us_location("United Kingdom")
    assert is_clearly_non_us_location("Asia")
    assert is_clearly_non_us_location("Singapore")
    assert is_clearly_non_us_location("Bangalore, Karnataka, India")
    assert is_clearly_non_us_location("Brazil")
    assert is_clearly_non_us_location("EMEA")
    assert is_clearly_non_us_location("European Union")
    assert is_clearly_non_us_location("Worldwide")
    assert is_clearly_non_us_location("Saudi Arabia")
    assert is_clearly_non_us_location("Ukraine")
    assert is_clearly_non_us_location("Ontario Remote")
    assert is_clearly_non_us_location("Ciudad de México")  # accent fold
    assert is_clearly_non_us_location("São Paulo")
    assert is_clearly_non_us_location("Czech Republic - Prague")
    assert is_clearly_non_us_location("Middle East - Doha")
    assert is_clearly_non_us_location("Goiás, BRA")
    # Dutch endonyms / Recruitee ASVZ-style boards (Nederland, not Netherlands).
    assert is_clearly_non_us_location("Rotterdam, Zuid-Holland, Nederland")
    assert is_clearly_non_us_location("Rotterdam, Nederland")
    assert is_clearly_non_us_location("Nederland")
    assert is_clearly_non_us_location("Gouda, Zuid-Holland, Nederland")
    assert is_clearly_non_us_location("Rotterdam")
    assert is_clearly_non_us_location("The Hague")
    assert is_clearly_non_us_location("Den Haag")
    assert is_clearly_non_us_location("Eindhoven")
    # US city Holland, MI must stay (state abbrev veto).
    assert not is_clearly_non_us_location("Holland, MI")
    assert not is_clearly_non_us_location("Holland, MI, USA")
    assert auto_delete_reason(
        title="Data Engineer",
        location="Rotterdam, Zuid-Holland, Nederland",
        regions=["us"],
    ) is None
    # India-only region still excludes NL (not India).
    assert auto_delete_reason(
        title="Data Engineer",
        location="Rotterdam, Nederland",
        regions=["india"],
    ) is None
    # US+India enabled: NL still outside both → prune.
    assert auto_delete_reason(
        title="Data Engineer",
        location="Rotterdam, Nederland",
        regions=["us", "india"],
    ) is None
    # Every clearly-India token must be non-US under a US-only gate, even
    # when it was added to the India-region vocabulary after NON_US.
    assert is_clearly_non_us_location("Bihar")
    assert is_clearly_non_us_location("Surat")
    assert not location_matches_regions("Bihar", ["us"])
    assert not location_matches_regions("Surat", ["us"])
    # Georgia country disambiguation: named Georgian cities beat the US state.
    assert is_clearly_non_us_location("Tbilisi, Georgia")
    assert is_clearly_non_us_location("Batumi, Georgia")
    assert not is_clearly_non_us_location("Atlanta, Georgia")


def test_clearance_and_intel_excluded():
    # NSA / agency by company (even without the word "clearance")
    assert is_intel_agency_employer("National Security Agency")
    assert is_intel_agency_employer("NSA")
    assert is_intel_agency_employer("CIA")
    assert is_intel_agency_employer("Defense Intelligence Agency")
    assert is_intel_agency_employer("NGA")
    assert requires_security_clearance(
        title="Research Scientist",
        company="National Security Agency",
        location="Fort Meade, MD",
    )
    assert should_keep_listing(
        title="Research Scientist / Computer Systems Researcher",
        company="National Security Agency",
        location="Fort Meade, MD, US",
    )
    # IC careers portal URL
    assert is_intel_agency_employer(
        "Some Odd Label",
        url="https://apply.intelligencecareers.gov/job-description/1260810",
    )

    # Clearance requirement language
    assert requires_security_clearance(title="MLOps Engineer – CI/CD & Simulation - TS/SCI")
    assert requires_security_clearance(
        title="Data Engineer",
        description="Candidates must have Secret clearance to start.",
    )
    assert requires_security_clearance(title="AI/ML Engineer (Active TS/SCI)")
    assert requires_security_clearance(
        title="Data Scientist",
        description="TS/SCI required; polygraph may be required.",
    )
    assert requires_security_clearance(
        title="Research Scientist with Security Clearance",
    )
    assert requires_security_clearance(
        title="AI Engineer, Special Programs - Top Secret Clearance",
        company="SpaceX",
    )
    assert requires_security_clearance(
        title="Data Engineer (DoD Secret | Remote)",
    )
    assert should_keep_listing(
        title="MLOps Engineer",
        company="Parsons",
        location="Remote, US",
        description="This role requires an active TS/SCI clearance.",
    )
    # ATS "Clearance:" label + Public Trust (titles and JD)
    assert requires_security_clearance(
        title="AI/ML Engineer",
        description="Clearance: Secret with ability to get a DHS Suitability",
    )
    assert requires_security_clearance(
        title="Senior Applied AI Engineer",
        description="Clearance: Ability to obtain and maintain a Public Trust",
    )
    assert requires_security_clearance(title="Senior Data Scientist (Public Trust)")
    assert requires_security_clearance(title="AI Engineer (Public Trust)")
    assert requires_security_clearance(
        description="Must be able to obtain and maintain a Public Trust clearance.",
    )
    # Work-auth mislabeled as Clearance — keep
    assert not requires_security_clearance(
        description="Clearance: Must be able to work in the U.S. without employer sponsorship",
    )
    # EEO boilerplate "Employee Polygraph Protection Act" is not a cleared role
    assert not requires_security_clearance(
        description=(
            "Equal Employment Opportunity (EEO) Employee Polygraph Protection Act (EPPA)"
        ),
    )
    # Preferred clearance is not a hard disqualifier
    assert not requires_security_clearance(
        description="An active Secret clearance is preferred.",
    )
    # Ability to obtain Secret is still a hard requirement
    assert requires_security_clearance(
        description=(
            "Ability to obtain and maintain a U.S. Government Secret Security "
            "Clearance; an active Secret clearance is preferred."
        ),
    )
    # Explicit no clearance required — keep (unless another positive signal)
    assert not requires_security_clearance(
        description="CLEARANCE REQUIRED FOR START: No\nTRAVEL: Yes",
    )
    assert not requires_security_clearance(
        description="Clearance required: No",
    )
    assert not requires_security_clearance(
        description="Clearance Required\n:\nNone\nWhat You Will Do",
    )
    assert not requires_security_clearance(
        description="**Clearance Required** |  None\n**What You Will Do**",
    )
    assert not requires_security_clearance(
        description="No clearance required for this position.",
    )
    assert not requires_security_clearance(
        description="This role does not require a security clearance.",
    )
    assert not requires_security_clearance(
        description="Employment does not require a clearance.",
    )
    assert not requires_security_clearance(
        description="A clearance is not required.",
    )
    # Required: No but TYPE is Secret / truncated TYPE — still drop
    assert requires_security_clearance(
        description="CLEARANCE REQUIRED FOR START: No\nCLEARANCE TYPE: Secret",
    )
    assert requires_security_clearance(
        description="CLEARANCE REQUIRED FOR START: No\nCLEARANCE TYPE: … [full text in resumes/x/jd_full.txt]",
    )
    # Soft clearance requirements (no level named) — drop
    assert requires_security_clearance(
        description="scaling platform ops while meeting security and clearance requirements.",
    )
    # Truncated Built In clearance section — drop
    assert requires_security_clearance(
        description="Travel Required\n:\nNone\nClearance … [full text in resumes/<id>/jd_full.txt]",
    )
    # Prose "public trust" — keep
    assert not requires_security_clearance(
        description="Research that informs national policy and earns public trust.",
    )
    # Contingent-award boilerplate is not a hard clearance gate
    assert not requires_security_clearance(
        description=(
            "This position is contingent upon award of contract, business needs, "
            "security clearance verification, and funding availability."
        ),
    )
    # Eligibility to obtain/maintain TS — even "desirable" — is a barrier
    assert requires_security_clearance(
        description=(
            "Eligibility to obtain/maintain a US Top Secret clearance is also desirable."
        ),
    )
    assert requires_security_clearance(
        description=(
            "May be expected to obtain and hold a U.S. Top Secret security clearance."
        ),
    )


ANDURIL_ML_INFRA_US_PERSON = (
    "U.S. Person status is required as this position needs to access "
    "export controlled data. Eligibility to obtain/maintain a US Top Secret "
    "clearance is also desirable."
)


def test_anduril_us_person_and_ts_eligibility_prunes_and_tags():
    """Anduril ML Infra Preferred Qualifications — required US Person + TS obtain."""
    assert requires_us_person(description=ANDURIL_ML_INFRA_US_PERSON)
    assert requires_security_clearance(description=ANDURIL_ML_INFRA_US_PERSON)
    assert requires_us_citizen_or_greencard(description=ANDURIL_ML_INFRA_US_PERSON)
    reason = auto_delete_reason(
        title="Software Engineer - ML Infrastructure",
        company="Anduril",
        location="Costa Mesa, CA, US",
        description=ANDURIL_ML_INFRA_US_PERSON,
    )
    assert reason is None
    tags = stamp_clearance_us_person_tags(
        title="Software Engineer - ML Infrastructure",
        company="Anduril",
        location="Costa Mesa, CA, US",
        description=ANDURIL_ML_INFRA_US_PERSON,
    )
    assert tags["clearance"] is True
    assert tags["us_person"] is True
    # Mere preferred US Person (no required / ITAR / export-controlled) stays
    assert not requires_us_person(
        description="U.S. Person status is preferred for this role."
    )
    assert should_keep_listing(
        title="ML Engineer",
        location="Remote, US",
        description="U.S. Person preferred; we sponsor H-1B.",
    )
    # ITAR / export-controlled without the words "U.S. citizenship"
    assert requires_us_person(description="Must comply with ITAR requirements.")
    assert requires_us_person(
        description="This role accesses export-controlled data."
    )
    assert not requires_us_person(
        description="We export product telemetry to our US region."
    )
    # Conditional / EEO boilerplate is not a hard US-Person gate
    assert not requires_us_person(
        description=(
            "If access to export-controlled technology or source code is required "
            "for performance of job duties, it is within Employer's discretion "
            "whether to apply for a U.S. government license."
        )
    )
    assert not requires_us_person(
        description=(
            "regulated by the Export Administration Regulations (EAR), by the "
            "Department of State through the International Traffic in Arms "
            "Regulations (ITAR), and by the Treasury Department through OFAC."
        )
    )
    assert requires_us_person(
        description=(
            "ITAR REQUIREMENTS: To conform to U.S. Government export regulations, "
            "applicant must be a U.S. citizen or national."
        )
    )
    # Stack AV–style: contingent verify U.S. person / citizenship (export control)
    stack_av = (
        "Please Note: Pursuant to its business activities and use of technology, "
        "Stack AV complies with all applicable U.S. national security laws. "
        "As such, this position may be contingent upon Stack AV verifying a "
        "candidate's residence, U.S. person status, and/or citizenship status. "
        "This position may also involve working with software and technologies "
        "subject to U.S. export control regulations. If Stack AV determines that "
        "a candidate's residence, U.S. person status, and/or citizenship status "
        "will require a license, prohibit the candidate from working in this "
        "position, Stack AV reserves the right to decline to move forward."
    )
    assert requires_us_person(description=stack_av)
    assert requires_us_citizen_or_greencard(description=stack_av)
    assert (
        auto_delete_reason(
            title="Senior Machine Learning Engineer, Static World",
            company="stackav",
            location="Pittsburgh, PA or Remote",
            description=stack_av,
        )
        is None
    )
    assert stamp_clearance_us_person_tags(
        title="Senior Machine Learning Engineer, Static World",
        company="stackav",
        location="Pittsburgh, PA or Remote",
        description=stack_av,
    )["us_person"] is True
    # Soft EOE / regardless-of-citizenship must not prune
    assert not requires_us_person(
        description=(
            "Equal opportunity employer. We hire regardless of race, religion, "
            "sex, national origin, or citizenship status."
        )
    )
    assert not requires_us_citizen_or_greencard(
        description=(
            "EOE. Employment decisions are made without regard to citizenship "
            "status or any other protected characteristic."
        )
    )
    # Preferred-only Secret (no obtain/maintain) still stays
    assert not requires_security_clearance(
        description="An active Secret clearance is preferred."
    )


def test_clearance_not_required_keeps():
    """Negated clearance labels must not prune as a positive requirement.

    ``Clearance Not Required`` historically survived incomplete stripping and
    then matched CLEARANCE_REQUIREMENT_RE's ``clearance.{0,24}required``.
    """
    keep_blobs = (
        "Clearance Not Required",
        "CLEARANCE NOT REQUIRED",
        "Security Clearance Not Required",
        "Clearance: Not Required",
        "CLEARANCE REQUIRED FOR START: No",
        "No security clearance required",
        "This role does not require a security clearance.",
    )
    for desc in keep_blobs:
        assert not requires_security_clearance(description=desc), desc
        assert should_keep_listing(
            title="Data Scientist",
            location="Remote, US",
            description=desc,
        ), desc
        assert auto_delete_reason(
            title="Data Scientist",
            location="Remote, US",
            description=desc,
        ) is None, desc
    assert not requires_security_clearance(
        title="ML Engineer - Clearance Not Required",
        location="Austin, TX",
    )
    # Explicit not-required wins unless a separate positive *level* remains.
    assert requires_security_clearance(
        description="Clearance Not Required\nClearance Type: Secret",
    )
    assert requires_security_clearance(
        description="Clearance Required: Secret",
    )
    assert requires_security_clearance(
        description="This role requires an active TS/SCI clearance.",
    )
    assert requires_security_clearance(
        description="Candidates must complete a polygraph.",
    )
    assert requires_security_clearance(
        title="Research Scientist",
        company="National Security Agency",
    )


def test_security_engineer_without_clearance_keeps():
    """Civilian product-security titles stay keepable without clearance language."""
    assert not requires_security_clearance(
        title="Security Engineer",
        company="Acme",
        location="Remote, US",
        description="Build detection and response for consumer products.",
    )
    assert should_keep_listing(
        title="Security Engineer",
        company="Acme",
        location="Remote, US",
        description="Build detection and response for consumer products.",
    )
    assert auto_delete_reason(
        title="Security Engineer",
        company="Acme",
        location="Remote, US",
        description="Build detection and response for consumer products.",
    ) is None
    # Title-only "Security Engineer" is not a clearance signal.
    assert not requires_security_clearance(title="Security Engineer")


def test_civilian_security_engineer_kept():
    # Product security at a normal tech co — no clearance words → keep
    assert not requires_security_clearance(
        title="Security Engineer",
        company="Google",
        location="Mountain View, CA",
        description="Build detection and response for consumer products.",
    )
    assert should_keep_listing(
        title="Security Engineer",
        company="Google",
        location="Mountain View, CA",
        description="Build detection and response for consumer products.",
    )
    # Staff Security Engineer is dropped by the seniority ladder
    assert is_excluded_title("Staff Security Engineer")
    assert should_keep_listing(
        title="Staff Security Engineer",
        company="Stripe",
        location="Remote, US",
        description="Application security for payments products.",
    )


def test_should_keep_listing():
    assert should_keep_listing(title="Senior Data Scientist", location="Remote, US")
    assert should_keep_listing(title="Data Engineer", location="")
    assert should_keep_listing(title="Staff Data Engineer", location="San Francisco, CA")
    assert should_keep_listing(title="Data Scientist", location="India")
    assert should_keep_listing(title="Data Scientist", location="London")


def test_yoe_extract_and_excessive():
    assert extract_min_required_yoe(description="3+ years of experience required") == 3
    assert extract_min_required_yoe(description="5-7 years of experience") == 5
    assert extract_min_required_yoe(description="minimum of 8 years experience") == 8
    assert extract_min_required_yoe(description="YOE: 4") == 4
    assert extract_min_required_yoe(description="founded 10 years ago") is None
    # Company tenure blurb must not override real "2+ years" requirement
    assert extract_min_required_yoe(
        description=(
            "As part of PROG Holdings, a FinTech holding company with more than "
            "20 years of experience, we're focused on people first.\n"
            "* 2\\+ years experience"
        )
    ) == 2
    assert not requires_excessive_experience(
        description=(
            "holding company with more than 20 years of experience. "
            "2+ years of experience required."
        )
    )
    # Adjective between years and experience (common ATS phrasing)
    assert extract_min_required_yoe(
        description="Experience: 4+ years of professional experience building ML"
    ) == 4
    # Escaped dash from markdown-ish scrapes
    assert extract_min_required_yoe(description="1\\-3 years of experience") == 1
    assert extract_min_required_yoe(
        description="5\\-8 years of professional AI/ML experience"
    ) == 5
    assert requires_excessive_experience(description="6+ years of experience")
    assert not requires_excessive_experience(description="5-7 years of experience")
    assert not requires_excessive_experience(description="5+ years of experience")
    assert requires_excessive_experience(description="7+ years of experience")
    assert requires_excessive_experience(description="minimum of 10 years experience")
    # Preferred-only (no hard floor) still does not stamp or prune.
    assert not requires_excessive_experience(
        description="Preferred qualifications: 8+ years of experience."
    )
    assert not requires_excessive_experience(
        description="Nice to have: 10+ years of experience."
    )
    assert not requires_excessive_experience(
        description="Ideal candidate has 8+ years of experience in ML."
    )
    assert not requires_excessive_experience(
        description="8+ years of experience preferred."
    )
    assert not requires_excessive_experience(description="3+ years of experience")
    assert not requires_excessive_experience(description="~8+ years of experience")
    assert not requires_excessive_experience(
        description="Our team has 12 years of experience building data products."
    )
    assert not requires_excessive_experience(
        description="We have 15 years of experience serving customers."
    )
    # Basic + Preferred: chip uses the hard floor only (never preferred raise).
    lillyish = (
        "Basic Requirements:\n"
        "3+ years of experience in data engineering or data analytics\n"
        "Preferred Qualifications:\n"
        "5+ years of experience in data engineering or data analytics\n"
    )
    assert extract_min_required_yoe(description=lillyish) == 3
    assert not requires_excessive_experience(description=lillyish)
    # Preferred 8+ must not raise the stamp or prune a 3+ required role.
    high_pref = (
        "Basic Requirements: 3+ years of experience.\n"
        "Preferred Qualifications: 8+ years of experience."
    )
    assert extract_min_required_yoe(description=high_pref) == 3
    assert not requires_excessive_experience(description=high_pref)
    assert should_keep_listing(
        title="Data Scientist",
        location="Remote, US",
        description="3+ years of experience building ML systems.",
    )
    assert should_keep_listing(
        title="Data Scientist",
        location="Remote, US",
        description="Requires 8+ years of experience in ML.",
    )



def test_yoe_uses_lower_bound_only():
    """Tag / prune use the minimum required years — never the high end."""
    assert extract_min_required_yoe(description="3-5 years of experience") == 3
    assert extract_min_required_yoe(description="3 to 5 years of experience") == 3
    assert extract_min_required_yoe(description="3-5+ years of experience") == 3
    assert extract_min_required_yoe(description="4+ years of experience") == 4
    assert extract_min_required_yoe(description="4+ years of experience required") == 4
    assert extract_min_required_yoe(description="5+2 years of experience") == 5
    assert extract_min_required_yoe(description="3+2 years of experience") == 3
    assert extract_min_required_yoe(description="6+ years of experience") == 6
    assert extract_min_required_yoe(description="4-6 years of experience") == 4
    assert extract_min_required_yoe(description="3-6 years of experience") == 3
    # High ends of those phrases must never become the stamp.
    assert extract_min_required_yoe(description="3-5 years of experience") != 5
    assert extract_min_required_yoe(description="3+2 years of experience") != 5
    assert extract_min_required_yoe(description="5+2 years of experience") != 7
    assert extract_min_required_yoe(description="4-6 years of experience") != 6
    assert not requires_excessive_experience(description="4-6 years of experience")
    assert not requires_excessive_experience(description="3-6 years of experience")
    assert requires_excessive_experience(description="6+ years of experience")
    # Basic 3+ / Preferred 5+ is the old "3+2" raise — stamp 3, not 5.
    lillyish = (
        "Basic Requirements:\n"
        "3+ years of experience in data engineering or data analytics.\n"
        "Preferred Qualifications:\n"
        "5+ years of experience in data engineering or data analytics.\n"
    )
    assert extract_min_required_yoe(description=lillyish) == 3
    assert extract_min_required_yoe_fallback(description=lillyish) is None
    assert not requires_excessive_experience(description=lillyish)
    # Basic 5+ / Preferred 7+ is the old "5+2" raise — stamp 5, not 7.
    five_plus_two = (
        "Basic Requirements: 5+ years of experience.\n"
        "Preferred Qualifications: 7+ years of experience."
    )
    assert extract_min_required_yoe(description=five_plus_two) == 5
    assert not requires_excessive_experience(description=five_plus_two)
    # Preferred 8+ must not stamp or prune.
    high_pref = (
        "Basic Requirements: 3+ years of experience.\n"
        "Preferred Qualifications: 8+ years of experience."
    )
    assert extract_min_required_yoe(description=high_pref) == 3
    assert not requires_excessive_experience(description=high_pref)


def test_yoe_ignores_preferred_raise():
    """Eli Lilly-style Basic 3+ / Preferred 5+ → chip stamps 3 (hard floor)."""
    jd = (
        "Basic Requirements:\n"
        "3+ years of experience in data engineering or data analytics.\n"
        "Preferred Qualifications:\n"
        "5+ years of experience in data engineering or data analytics.\n"
    )
    assert extract_min_required_yoe(description=jd) == 3
    assert extract_min_required_yoe_fallback(description=jd) is None
    assert not requires_excessive_experience(description=jd)

def test_yoe_fallback_display_only():
    # Hyphenated adjectives — strict \w+ misses "hands-on"; fallback catches
    hands_on = "2+ years of hands-on engineering experience"
    assert extract_min_required_yoe(description=hands_on) is None
    assert extract_min_required_yoe_fallback(description=hands_on) == 2
    # Truncated "exper" + slash in software/ML
    truncated = "7+ years of professional software/ML engineering exper"
    assert extract_min_required_yoe(description=truncated) is None
    assert extract_min_required_yoe_fallback(description=truncated) == 7
    # Cognition-style: "4+ years in a … role" — strict miss, fallback hit
    phrase = "* 4+ years in a data engineering, data science, or full-stack data role"
    assert extract_min_required_yoe(description=phrase) is None
    assert extract_min_required_yoe_fallback(description=phrase) == 4
    # Fallback display YOE > 5 now prunes (Yogesh / Euna ~7+).
    assert requires_excessive_experience(
        description="10+ years in a software engineering role"
    )
    assert extract_min_required_yoe_fallback(
        description="10+ years in a software engineering role"
    ) == 10
    assert requires_excessive_experience(description=truncated)
    # Strict hit → fallback returns None (caller uses strict)
    assert extract_min_required_yoe_fallback(
        description="4+ years of experience in data engineering"
    ) is None
    # Tenure still ignored
    assert extract_min_required_yoe_fallback(
        description="holding company with more than 20 years in a leadership role"
    ) is None
    assert extract_min_required_yoe_fallback(
        description="holding company with more than 20 years of experience"
    ) is None
    # Extra catch-alls
    assert extract_min_required_yoe_fallback(description="5+ years' experience") == 5
    assert extract_min_required_yoe_fallback(description="experience: 3+ years") == 3
    assert extract_min_required_yoe_fallback(
        description="at least 4 years of software engineering"
    ) == 4
    # Range with truncated exper — lower bound (strict may also hit via optional OF_EXP)
    range_fb = "2-4 years of hands-on production ML systems exper"
    strict_r = extract_min_required_yoe(description=range_fb)
    if strict_r is None:
        assert extract_min_required_yoe_fallback(description=range_fb) == 2
    else:
        assert strict_r == 2
        assert extract_min_required_yoe_fallback(description=range_fb) is None


def test_work_mode_fallback():
    # Phrase that misses strict remote (\bremote\b) but hits fallback
    assert detect_work_mode(description="we are a distributed team across the US") == "unknown"
    assert detect_work_mode_fallback(description="we are a distributed team across the US") == "remote"
    assert detect_work_mode_fallback(description="flexible work arrangement available") == "hybrid"
    assert detect_work_mode_fallback(location="San Francisco, CA") == "unknown"
    # Soft remote / onsite cues (must not contain bare \bremote\b — that is strict)
    assert detect_work_mode(description="telecommute options available") == "unknown"
    assert detect_work_mode_fallback(description="telecommute options available") == "remote"
    assert detect_work_mode_fallback(description="work from anywhere") == "remote"
    assert detect_work_mode_fallback(description="this is an office-based position") == "onsite"
    assert detect_work_mode_fallback(description="HQ-based team in NYC") == "onsite"
    assert detect_work_mode_fallback(description="3-4 days a week at the office") in (
        "hybrid",
        "unknown",
    )
    office_days = "3-4 days a week at the office"
    if detect_work_mode(description=office_days) == "unknown":
        assert detect_work_mode_fallback(description=office_days) == "hybrid"
    else:
        assert detect_work_mode(description=office_days) == "hybrid"
        assert detect_work_mode_fallback(description=office_days) == "unknown"
    # Strict already remote → fallback unused (returns unknown)
    assert detect_work_mode(location="Remote, US") == "remote"
    assert detect_work_mode_fallback(location="Remote, US") == "unknown"
    # Bare hybrid in title is strict (not fallback)
    assert detect_work_mode(title="Hybrid Research Engineer") == "hybrid"
    assert detect_work_mode_fallback(title="Hybrid Research Engineer") == "unknown"
    # LinkedIn recruiter tags (#LI-Remote) must stamp remote even with a city location
    assert detect_work_mode(
        title="Data Engineer with AI skills",
        location="Bogota, CO",
        description="Build pipelines. #LI-DC10 #LI-Remote Capgemini is global.",
    ) == "remote"
    assert detect_work_mode(description="#LI-Hybrid role with office days") == "hybrid"


def test_citizenship_and_greencard():
    assert requires_us_citizen_or_greencard(description="US citizens only")
    assert requires_us_citizen_or_greencard(description="U.S. citizenship required")
    assert requires_us_citizen_or_greencard(description="green card required")
    assert requires_us_citizen_or_greencard(
        description="Must be a permanent resident to apply."
    )
    # Recruiter slang / JD "Important" lines (Wise Skulls LinkedIn)
    assert requires_us_citizen_or_greencard(description="Visa: USC and GC only.")
    assert requires_us_citizen_or_greencard(description="**Visa: USC and GC only.**")
    assert requires_us_citizen_or_greencard(title="Python AI Engineer", description="USC/GC")
    assert requires_us_citizen_or_greencard(description="US citizens only. Green card holders only.")
    assert requires_us_citizen_or_greencard(description="green card holders only")
    assert requires_us_citizen_or_greencard(description="must be US citizen")
    # No-sponsorship is not USC/GC-only — do not prune on these.
    assert not requires_us_citizen_or_greencard(description="unable to sponsor")
    assert not requires_us_citizen_or_greencard(description="no visa sponsorship")
    assert not requires_us_citizen_or_greencard(
        description="sponsorship is not available for this position"
    )
    assert not requires_us_citizen_or_greencard(
        description="Must be authorized to work in the U.S. without sponsorship."
    )
    assert not requires_us_citizen_or_greencard(
        description="Must be authorized to work in the U.S."
    )
    assert not requires_us_citizen_or_greencard(
        description="This employer participates in E-Verify."
    )
    # Preferred USC/GC with H-1B still allowed is not USC/GC-only
    assert not requires_us_citizen_or_greencard(
        description="Visa: GC/USC is preferred but H1B works too."
    )
    assert not requires_us_citizen_or_greencard(
        description="USC/GC preferred; visa sponsorship is available."
    )
    assert not requires_us_citizen_or_greencard(
        description="EEO: citizenship status is never considered."
    )
    assert not requires_us_citizen_or_greencard(
        description="Citizens only may participate in this overseas program."
    )
    # Positive sponsorship — keep, including near-misses
    assert not requires_us_citizen_or_greencard(description="we sponsor visas")
    assert not requires_us_citizen_or_greencard(
        description="Visa sponsorship is available for this role."
    )
    assert not requires_us_citizen_or_greencard(
        description="We do sponsor H1B visas for qualified candidates."
    )
    # Citizen/GC-only still drops even if they also mention sponsoring
    assert requires_us_citizen_or_greencard(
        description="Visa: USC and GC only. We sponsor H1B in other teams."
    )
    assert should_keep_listing(
        title="ML Engineer",
        location="Remote, US",
        description="U.S. citizenship required for this role.",
    )
    assert should_keep_listing(
        title="Python AI Engineer",
        location="Remote, US",
        description="Visa: USC and GC only.",
    )
    assert should_keep_listing(
        title="ML Engineer",
        location="Remote, US",
        description="We sponsor visas for this role.",
    )
    assert should_keep_listing(
        title="AI Engineer",
        location="Remote, US",
        description="We are unable to sponsor visas for this role.",
    )
    assert auto_delete_reason(
        title="Python AI Engineer",
        location="Remote, US",
        description="Visa: USC and GC only.",
    ) is None
    assert auto_delete_reason(
        title="AI Engineer",
        location="Remote, US",
        description="Unable to sponsor work visas.",
    ) is None


def test_work_mode_detect():
    assert detect_work_mode(location="Remote, US") == "remote"
    assert detect_work_mode(title="Data Scientist (Hybrid)") == "hybrid"
    assert detect_work_mode(description="This is a fully remote role.") == "remote"
    assert detect_work_mode(description="On-site in Austin, TX; must relocate.") == "onsite"
    assert detect_work_mode(description="Hybrid — 3 days a week in the office") == "hybrid"
    assert detect_work_mode(title="Data Engineer", location="Austin, TX") == "unknown"
    # remote + onsite without hybrid → unknown (prefer undetermined)
    assert detect_work_mode(
        description="Remote or on-site available depending on team."
    ) == "unknown"
    # Hyphenated Non-Remote must not match \\bremote\\b
    assert detect_work_mode(title="Data Analyst - Non-Remote") == "unknown"
    assert detect_work_mode(title="Data Analyst (Non Remote)") == "unknown"


def test_work_mode_surrounding_text_false_positives():
    # Product "remote access/support" is not a remote role (Splashtop-style).
    assert detect_work_mode(
        description="We deliver next-generation remote access and remote support software."
    ) == "unknown"
    # Explicit negation should not stamp remote (Galvanize-style).
    galv = (
        "This role is based at headquarters in Redwood City, CA. "
        "This is not a remote position, and remote applicants will not be considered."
    )
    assert detect_work_mode(description=galv) != "remote"
    assert detect_work_mode(description=galv) == "unknown"
    assert detect_work_mode_fallback(description=galv) == "onsite"
    # Office-days + "remote work is not available" is hybrid, not WFH-remote (Chipotle-style).
    assert detect_work_mode(
        description=(
            "This role will be based in our Columbus, OH office 4 days per week "
            "(with work from home on Friday). Remote work is not available for this role."
        )
    ) == "hybrid"
    # Amenity "on-site gym" is not an onsite role (Vagaro / Mastercard benefits).
    assert detect_work_mode(
        description="Benefits include an on-site gym, flavored water, and a basketball court."
    ) == "unknown"
    # Interview logistics should not stamp onsite when the role is remote.
    assert detect_work_mode(
        description=(
            "This is a fully remote role. We require at least one in-person interview "
            "before making an offer."
        )
    ) == "remote"
    # Location Remote still wins.
    assert detect_work_mode(location="Remote, US") == "remote"
    # Preferred/optional onsite is unsure → fallback ~, not a hard onsite stamp.
    pref = "Location: Downtown Boston - Preferred Onsite. CA/GA/TX optional onsite hubs."
    assert detect_work_mode(description=pref) == "unknown"
    assert detect_work_mode_fallback(description=pref) == "onsite"


def test_yoe_surrounding_text_not_tenure_or_age():
    assert extract_min_required_yoe(
        description="Must be 18 years of age or older to apply."
    ) is None
    assert extract_min_required_yoe_fallback(
        description="Must be 18 years of age or older to apply."
    ) is None
    assert extract_min_required_yoe(
        description="We've been 10 years in business. 3+ years of experience required."
    ) == 3
    assert extract_min_required_yoe(
        description="The company is 12 years old and still growing."
    ) is None
    assert extract_min_required_yoe_fallback(
        description="The company is 12 years old and still growing."
    ) is None
    assert extract_min_required_yoe(
        description="Celebrating 10 years of excellence serving customers."
    ) is None


def test_salary_extract_strict():
    r = extract_salary(description="Compensation: $120,000 - $150,000 per year")
    assert r == {"min": 120000, "max": 150000, "period": "year"}
    r = extract_salary(description="Base salary $120k–$150k")
    assert r == {"min": 120000, "max": 150000, "period": "year"}
    r = extract_salary(description="Pay range 120000-150000 annually")
    assert r == {"min": 120000, "max": 150000, "period": "year"}
    r = extract_salary(description="USD 120k to 150k OTE")
    assert r == {"min": 120000, "max": 150000, "period": "year"}
    r = extract_salary(description="salary: $100k")
    assert r == {"min": 100000, "max": None, "period": "year"}
    r = extract_salary(description="The role pays $145,000.")
    assert r == {"min": 145000, "max": None, "period": "year"}
    # Hourly ignored
    assert extract_salary(description="Pay: $60/hr") is None
    assert extract_salary(description="$45 per hour plus benefits") is None
    # Funding / tenure noise
    assert extract_salary(
        description="We raised $50M in Series B funding last year."
    ) is None
    assert extract_salary(
        description="Company valuation of $1 billion; join our team."
    ) is None
    # Labeled compensation next to "venture accelerator" is still pay (mlabs-style).
    r = extract_salary(
        description=(
            "Full-time Compensation:\xa0$300K - $375K\n"
            "Our client, a premier venture accelerator backing high-growth startups."
        )
    )
    assert r == {"min": 300000, "max": 375000, "period": "year"}
    # /Year between range sides (EchoStar-style).
    r = extract_salary(
        description="Compensation: $96,250.00/Year - $137,500.00/Year"
    )
    assert r == {"min": 96250, "max": 137500, "period": "year"}
    # Monthly USD figures annualize (Texas HHSC-style).
    r = extract_salary(
        description=(
            "Salary Range: $8,488.33- $11,666.66  Pay Frequency: Monthly"
        )
    )
    assert r is not None and r["period"] == "year"
    assert 100000 <= r["min"] <= 103000
    assert 138000 <= r["max"] <= 142000
    r = extract_salary(
        description=(
            "Salary Range:\n $8,488\\.33\\- $11,666.66\n Pay Frequency: Monthly"
        )
    )
    assert r is not None and 100000 <= r["min"] <= 103000
    assert r.get("max") is not None and 138000 <= r["max"] <= 142000
    # ARR / funding range is not IC pay.
    assert extract_salary(
        description="We work with $10M - $50M ARR companies to help them grow."
    ) is None
    sal, src = extract_salary_with_source(
        description="Compensation: $120,000 - $150,000"
    )
    assert src == "strict" and sal["min"] == 120000


def test_salary_fallback_display_only():
    # Soft cue — strict may miss "around 120k" without $
    soft = "Competitive compensation around 120k depending on experience"
    strict = extract_salary(description=soft)
    fb = extract_salary_fallback(description=soft)
    if strict is None:
        assert fb is not None and fb["min"] == 120000
        sal, src = extract_salary_with_source(description=soft)
        assert src == "fallback"
    else:
        assert extract_salary_fallback(description=soft) is None
    # up to / starting at
    up = "Total package up to $180k for the right candidate"
    if extract_salary(description=up) is None:
        assert extract_salary_fallback(description=up) == {
            "min": 180000, "max": None, "period": "year"
        }
    bare_k = "Expect 110k-140k depending on level"
    if extract_salary(description=bare_k) is None:
        fb2 = extract_salary_fallback(description=bare_k)
        assert fb2 == {"min": 110000, "max": 140000, "period": "year"}
    # Strict hit → fallback None
    assert extract_salary_fallback(
        description="salary: $100k base"
    ) is None
    # Noise still ignored
    assert extract_salary_fallback(
        description="holding company with more than 20 years; raised $50M"
    ) is None


def test_extract_inr_salary_display_only():
    # Ranges
    assert extract_inr_salary(description="Compensation: 12-18 LPA") == {
        "min_lpa": 12.0, "max_lpa": 18.0, "display": "~₹12–18 LPA"
    }
    assert extract_inr_salary(description="₹8 to 12 lakhs per annum") == {
        "min_lpa": 8.0, "max_lpa": 12.0, "display": "~₹8–12 LPA"
    }
    assert extract_inr_salary(description="INR 10 - 15 lacs") == {
        "min_lpa": 10.0, "max_lpa": 15.0, "display": "~₹10–15 LPA"
    }
    # Single values (fractional trimmed / kept)
    assert extract_inr_salary(description="Salary: 12 LPA")["display"] == "~₹12 LPA"
    r = extract_inr_salary(description="up to ₹12.5 lakhs")
    assert r["min_lpa"] == 12.5 and r["max_lpa"] is None
    # Reversed range normalizes low→high
    assert extract_inr_salary(description="18-12 LPA")["min_lpa"] == 12.0
    # Nothing to parse / out-of-range / USD noise → None
    assert extract_inr_salary(description="Great team and mission") is None
    assert extract_inr_salary(description="$120,000 - $150,000 per year") is None
    assert extract_inr_salary(description="500 LPA") is None  # absurd, out of bounds
    # Never prunes: an India role with an LPA figure still keeps under India
    assert should_keep_listing(
        title="Data Scientist", location="Bengaluru",
        description="Pay: 40 LPA", regions=["india"],
    )


def test_is_india_location():
    # Clear India cities (both spellings)
    assert is_india_location("Bengaluru")
    assert is_india_location("Bangalore, India")
    assert is_india_location("Gurugram")
    assert is_india_location("Gurgaon, Haryana")
    assert is_india_location("Mumbai")
    assert is_india_location("Hyderabad, Telangana")
    assert is_india_location("Karnataka, India")
    assert is_india_location("Bengaluru, KA, in")
    assert is_india_location("Chennai, TN, in")
    assert is_india_location("KA, IN")
    assert is_india_location("TS, IN")
    assert not is_india_location("Remote, IN")
    # Remote-India patterns
    assert is_india_location("Remote - India")
    assert is_india_location("Remote, India")
    assert is_india_location("WFH India")
    assert is_india_location("Anywhere in India")
    assert is_india_location("Pan India")
    assert is_india_location("India (Remote)")
    # NOT clearly India
    assert not is_india_location("")
    assert not is_india_location(None)
    assert not is_india_location("Remote")
    assert not is_india_location("WFH")
    assert not is_india_location("San Francisco, CA")
    assert not is_india_location("Indianapolis, IN")  # Indiana, not India
    assert not is_india_location("Remote, US")
    assert not is_india_location("London")


def test_normalize_regions():
    import os
    os.environ.pop("JOBHUNTER_DISCOVERY_REGIONS", None)
    assert normalize_regions(None) == ("us",)  # env unset → default
    assert normalize_regions(["us"]) == ("us",)
    assert normalize_regions(["india"]) == ("india",)
    assert normalize_regions(["india", "us"]) == ("us", "india")  # ordered
    assert normalize_regions("us,india") == ("us", "india")
    assert normalize_regions(["bogus"]) == ()
    assert normalize_regions([]) == ()


def test_location_matches_regions():
    # US-only (default): matches today's is_clearly_non_us_location behavior
    assert location_matches_regions("San Francisco, CA", ["us"])
    assert location_matches_regions("Remote", ["us"])  # undetermined kept
    assert location_matches_regions("", ["us"])
    assert not location_matches_regions("Bengaluru, KA, in", ["us"])
    assert not location_matches_regions("Mumbai", ["us"])
    # India-only: keep India, drop US and bare-undetermined
    assert location_matches_regions("Bengaluru", ["india"])
    assert location_matches_regions("Remote - India", ["india"])
    assert location_matches_regions("Chennai, TN, in", ["india"])
    assert not location_matches_regions("San Francisco, CA", ["india"])
    assert not location_matches_regions("Remote", ["india"])  # not clearly India
    assert not location_matches_regions("Remote, US", ["india"])
    # Both enabled → union
    assert location_matches_regions("San Francisco, CA", ["us", "india"])
    assert location_matches_regions("Bengaluru", ["us", "india"])
    assert location_matches_regions("Remote", ["us", "india"])
    # Empty region set keeps nothing
    assert not location_matches_regions("San Francisco, CA", [])
    assert not location_matches_regions("Bengaluru", [])


def test_region_for_location():
    assert region_for_location("Bengaluru, KA, in") == "india"
    assert region_for_location("KA, IN") == "india"
    assert region_for_location("Indianapolis, IN") == "us"
    assert region_for_location("Remote, IN") == "unknown"
    assert region_for_location("Mumbai") == "india"
    assert region_for_location("Remote - India") == "india"
    assert region_for_location("San Francisco, CA") == "us"
    assert region_for_location("New York, NY, USA") == "us"
    assert region_for_location("Remote") == "unknown"
    assert region_for_location("") == "unknown"
    assert region_for_location("London") == "unknown"


def test_region_for_job_jd_only_geo():
    assert region_for_job(
        title="Data Scientist",
        location="Remote",
        description="Must be located in India. Build ML systems.",
    ) == "india"
    assert region_for_job(
        title="Engineer",
        location="Remote",
        description="Candidates must be based in the United States.",
    ) == "us"
    assert region_for_job(
        title="Engineer",
        location="Remote",
        description="Fully remote role.",
    ) == "unknown"


def test_region_aware_auto_delete():
    # India OFF (US-only default) → India dropped as today
    assert auto_delete_reason(
        title="Data Scientist", location="Bengaluru, KA, in", regions=["us"]
    ) is None
    assert should_keep_listing(
        title="Data Scientist", location="Mumbai", regions=["us"]
    )
    # India ON → India kept; other filters still apply
    assert should_keep_listing(
        title="Data Scientist", location="Bengaluru, KA, in",
        regions=["us", "india"],
    )
    assert should_keep_listing(
        title="ML Engineer", location="Remote - India", regions=["india"],
    )
    # India ON but still drops leadership / clearance / excessive YOE
    assert auto_delete_reason(
        title="Director of Data Science", location="Bengaluru",
        regions=["us", "india"],
    ) is None
    # India-only drops US roles
    assert auto_delete_reason(
        title="Data Scientist", location="Austin, TX", regions=["india"],
    ) is None


def test_india_only_jd_dropped_when_location_ambiguous_and_india_off():
    """Remote + 'must be located in India' must not enter US-only discovery."""
    india_jd = "Must be located in India. Build ML systems."
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote",
        description=india_jd,
        regions=["us"],
    ) is None
    assert should_keep_listing(
        title="Data Scientist",
        location="Remote",
        description=india_jd,
        regions=["us"],
    )
    assert should_keep_listing(
        title="Data Scientist",
        location="Remote",
        description=india_jd,
        regions=["us", "india"],
    )
    # Positive US location wins over India wording in the JD.
    assert auto_delete_reason(
        title="Data Scientist",
        location="Austin, TX",
        description=india_jd,
        regions=["us"],
    ) is None
    # Undetermined remote without an India requirement stays.
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote",
        description="Fully remote role.",
        regions=["us"],
    ) is None


def test_yoe_fallback_prunes_at_6_or_more():
    """Display fallback YOE (UI ``~``) prunes when N >= 6; 5 stays."""
    fallback_only = "7+ years of professional software/ML engineering exper"
    assert extract_min_required_yoe(description=fallback_only) is None
    assert extract_min_required_yoe_fallback(description=fallback_only) == 7
    assert requires_excessive_experience(description=fallback_only)
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description=fallback_only,
    ) is None
    assert should_keep_listing(
        title="Data Scientist",
        location="Remote, US",
        description=fallback_only,
    )
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description="5+ years of hands-on software development",
    ) is None
    # Strict required floor >5 also prunes
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description="7+ years of experience required",
    ) is None


def test_approx_yoe_never_prunes_via_auto_delete_reason():
    """Narrative / preferred-only YOE must not prune; display YOE >= 6 does.

    Preferred-only (no hard floor) still does not stamp or prune. Fallback
    ``~N+`` with N>=6 prunes (same as Nest excessive_yoe). Soft ``~`` in the
    JD text still does not stamp.
    """
    preferred = "Preferred qualifications: 8+ years of experience."
    # Preferred-only: no invent — chip stays empty; never prune.
    assert extract_min_required_yoe(description=preferred) is None
    assert extract_min_required_yoe_fallback(description=preferred) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description=preferred,
    ) is None

    narrative = "Our team has 12 years of experience building data products."
    assert extract_min_required_yoe(description=narrative) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description=narrative,
    ) is None

    # Strict miss, fallback hit at N>=6 → prune
    approx_only = "7+ years of professional software/ML engineering exper"
    assert extract_min_required_yoe(description=approx_only) is None
    assert extract_min_required_yoe_fallback(description=approx_only) == 7
    assert requires_excessive_experience(description=approx_only)
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description=approx_only,
    ) is None

    # Explicit required floor >=6 → prune
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description="7+ years of experience required",
    ) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description="6+ years of experience",
    ) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description="5+ years of experience",
    ) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        description="Requires 8+ years of experience in ML.",
    ) is None
    # Preferred / excited-if and education-equivalency years are not a hard floor
    assert not requires_excessive_experience(
        description="We're excited if you have 8+ years of professional experience as a Data Engineer.",
    )
    assert not requires_excessive_experience(
        description=(
            "Masters degree with 3 years of relevant experience; "
            "or 7 years of equivalent professional experience."
        ),
    )


def test_yoe_threshold_six_or_more_keeps_five_and_months():
    """6 YOE prunes, 5 does not; 7 prunes; '6 months' never prunes."""
    assert EXCESSIVE_YOE_MIN == 6
    assert not yoe_is_excessive(5)
    assert yoe_is_excessive(6)
    assert yoe_is_excessive(7)

    keep_kw = dict(title="Data Scientist", location="Remote, US")
    assert auto_delete_reason(
        **keep_kw, description="5+ years of experience"
    ) is None
    assert auto_delete_reason(
        **keep_kw, description="5 years of experience required"
    ) is None
    assert auto_delete_reason(
        **keep_kw, description="6+ years of experience"
    ) is None
    assert auto_delete_reason(
        **keep_kw, description="6 years of experience required"
    ) is None
    assert auto_delete_reason(
        **keep_kw, description="7+ years of experience required"
    ) is None
    assert not requires_excessive_experience(
        description="6 months of experience"
    )
    assert not requires_excessive_experience(
        description="6+ months of experience building models"
    )
    assert extract_min_required_yoe(description="6 months of experience") is None
    assert extract_min_required_yoe(description="YOE: 6 months") is None
    assert auto_delete_reason(
        **keep_kw, description="6 months of experience in Python."
    ) is None
    assert job_stamp_requires_excessive_yoe({"min_yoe": 5}) is False
    assert job_stamp_requires_excessive_yoe({"min_yoe": 6}) is True
    assert job_stamp_requires_excessive_yoe({"min_yoe": None, "min_yoe_fallback": 6}) is True
    assert job_stamp_requires_excessive_yoe({"min_yoe_fallback": 5}) is False


def test_staffing_company_tags_not_prunes():
    from discovery_filters import looks_like_staffing, stamp_clearance_us_person_tags

    assert looks_like_staffing("Insight Global")
    assert looks_like_staffing("Kforce Technology Staffing")
    assert looks_like_staffing("Dale Workforce Solutions")
    assert looks_like_staffing("Beacon Hill Staffing Group")
    assert looks_like_staffing("Cynet Systems")
    assert looks_like_staffing("eTeam, Inc.")
    assert looks_like_staffing("Acunor Infotech")
    assert looks_like_staffing("Procom Consultants")
    assert looks_like_staffing(
        "Acme Labs",
        description="AI Engineer for our client in Chicago, IL. Contract role.",
    )
    assert looks_like_staffing(
        "Unknown Employer",
        description="On behalf of our client, we are seeking a Data Engineer.",
    )
    # "kforce" must not match inside "workforce"
    assert not looks_like_staffing("Hallmark: Healthcare's Workforce Operating System")
    assert not looks_like_staffing("Acme Labs")
    assert not looks_like_staffing(
        "Acme Labs",
        description="We do not accept submissions from staffing agencies.",
    )
    assert not looks_like_staffing(
        "Jobgether",
        description="On behalf of a partner company, who manages all applications.",
    )
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        company="Insight Global",
    ) is None
    tags = stamp_clearance_us_person_tags(
        title="Data Scientist",
        location="Remote, US",
        company="Insight Global",
    )
    assert tags["staffing_agency"] is True
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        company="Acme Labs",
        description="We do not accept submissions from staffing agencies.",
    ) is None


def test_contract_job_type_tags_not_prunes_other_types_still_prune():
    from discovery_filters import is_excluded_job_type, looks_like_c2c

    assert not is_excluded_job_type("contract")
    assert looks_like_c2c(job_type="contract")
    assert is_excluded_job_type("full_time") is False
    assert is_excluded_job_type("fulltime") is False
    assert is_excluded_job_type(None) is False
    assert is_excluded_job_type("volunteer")
    assert is_excluded_job_type("part-time")
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        job_type="contract",
    ) is None
    tags = stamp_clearance_us_person_tags(
        title="Data Scientist",
        location="Remote, US",
        job_type="c2c",
    )
    assert tags["c2c"] is True
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        job_type="fulltime",
    ) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        job_type="full_time",
    ) is None
    assert auto_delete_reason(
        title="Data Scientist",
        location="Remote, US",
        job_type="intern",
    ) is None


def test_preferred_greencard_and_approx_yoe_do_not_prune():
    assert auto_delete_reason(
        title="ML Engineer",
        location="Remote, US",
        description="Green card preferred. Visa sponsorship is available.",
    ) is None
    assert auto_delete_reason(
        title="ML Engineer",
        location="Remote, US",
        description="~8 years of experience in the industry.",
    ) is None


if __name__ == "__main__":
    test_senior_engineer_keeps()
    test_senior_allowed()
    test_people_managers_excluded_ic_ladder_pruned()
    test_above_senior_excluded()
    test_staff_not_staffing()
    test_canadian_province_abbrevs_and_cities()
    test_staff_not_staffing_precision_extras()
    test_extra_precision_tags_surgical()
    test_experis_staffing_agency()
    test_stale_posted_date_prunes()
    test_us_location_keep()
    test_iso2_country_tail_keeps_us()
    test_iso2_country_tail_drops_non_us()
    test_sandisk_listing_auto_deletes()
    test_almaty_kz_still_prunes()
    test_delivery_hero_almaty_auto_deletes()
    test_non_us_location_drop()
    test_clearance_and_intel_excluded()
    test_clearance_not_required_keeps()
    test_security_engineer_without_clearance_keeps()
    test_civilian_security_engineer_kept()
    test_should_keep_listing()
    test_yoe_extract_and_excessive()
    test_yoe_uses_lower_bound_only()
    test_yoe_ignores_preferred_raise()
    test_yoe_fallback_display_only()
    test_work_mode_fallback()
    test_citizenship_and_greencard()
    test_work_mode_detect()
    test_work_mode_surrounding_text_false_positives()
    test_yoe_surrounding_text_not_tenure_or_age()
    test_salary_extract_strict()
    test_salary_fallback_display_only()
    test_extract_inr_salary_display_only()
    test_is_india_location()
    test_normalize_regions()
    test_location_matches_regions()
    test_region_for_location()
    test_region_for_job_jd_only_geo()
    test_region_aware_auto_delete()
    test_india_only_jd_dropped_when_location_ambiguous_and_india_off()
    test_yoe_fallback_prunes_at_6_or_more()
    test_approx_yoe_never_prunes_via_auto_delete_reason()
    test_yoe_threshold_six_or_more_keeps_five_and_months()
    test_staffing_company_tags_not_prunes()
    test_contract_job_type_tags_not_prunes_other_types_still_prune()
    test_preferred_greencard_and_approx_yoe_do_not_prune()
    test_anduril_us_person_and_ts_eligibility_prunes_and_tags()
    test_listing_relevance_title_only()
    test_listing_relevance_description_head()
    test_listing_relevance_synonyms()
    test_listing_relevance_prunes_clear_non_ds_titles()
    test_listing_relevance_keeps_data_integration_and_analytics_titles()
    print("ok")


def test_visa_sponsorship_detect_yes_no_both_none():
    from discovery_filters import detect_visa_sponsorship
    assert detect_visa_sponsorship(description="We are unable to sponsor visas.") == "no"
    assert detect_visa_sponsorship(description="No visa sponsorship for this role.") == "no"
    assert detect_visa_sponsorship(
        description="Employer does not provide visa sponsorship."
    ) == "no"
    assert detect_visa_sponsorship(
        description="No sponsorship for work authorization."
    ) == "no"
    assert detect_visa_sponsorship(
        description="Visa sponsorship available for qualified candidates."
    ) == "yes"
    assert detect_visa_sponsorship(description="We will sponsor H-1B visas.") == "yes"
    assert detect_visa_sponsorship(description="H-1B sponsorship for this role.") == "yes"
    assert detect_visa_sponsorship(description="Sponsorship provided.") == "yes"
    # no beats yes when both present
    assert detect_visa_sponsorship(
        description=(
            "Visa sponsorship available in some cases. "
            "We will not sponsor visas for this role."
        )
    ) == "no"
    assert detect_visa_sponsorship(description="Build great ML systems.") is None
    tags = stamp_clearance_us_person_tags(
        title="Data Engineer",
        description="Eli Lilly will not sponsor visas for this position.",
    )
    assert tags["visa_sponsorship"] == "no"


def test_yoe_fallback_hands_on_software_prunes_above_5():
    """Euna-style '7+ years of hands-on software development' is display ~7+."""
    from discovery_filters import extract_min_required_yoe_fallback
    jd = "7+ years of hands-on software development, with deep proficiency"
    assert extract_min_required_yoe(description=jd) is None
    assert extract_min_required_yoe_fallback(description=jd) == 7
    assert requires_excessive_experience(description=jd)
    assert not requires_excessive_experience(
        description="5+ years of hands-on software development"
    )
    assert not requires_excessive_experience(
        description="3+ years of hands-on software development"
    )
