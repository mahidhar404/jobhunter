"""JobSpy paging fixes used by LinkedIn and Indeed scout harvest.

Installed onto the JobSpy classes at scout import. Does not change
Built In, Jobright, or Adzuna scrapers.
"""
from __future__ import annotations

import math
import random
import time
from datetime import datetime

_INSTALLED = False

# Indeed's GraphQL query always asks for 100. JobSpy then slices to
# results_wanted (lean poll asks for 50) and the rest of that page is never
# stored. Ask for the whole page we already pay for.
INDEED_PAGE_SIZE = 100


def linkedin_next_offset(start: int, cards_on_page: int) -> int:
    """Next LinkedIn ``start`` offset.

    JobSpy adds the cumulative hit count, which skips a band of results
    after the second page. The guest API offset moves by the cards on
    this page.
    """
    return int(start) + max(0, int(cards_on_page))


def indeed_fetch_cap(results_wanted: int) -> int:
    """Minimum Indeed ``results_wanted`` so a fetched page is not sliced away."""
    wanted = max(0, int(results_wanted or 0))
    return max(wanted, INDEED_PAGE_SIZE)


def linkedin_page_is_blocked(status_code: int, body: str | None) -> bool:
    """True when LinkedIn returned a rate-limit or guest challenge, not zero jobs."""
    if int(status_code or 0) == 429:
        return True
    blob = (body or "").lower()
    if "authwall" in blob:
        return True
    if int(status_code or 0) >= 400 and 'http-equiv="refresh"' in blob:
        return True
    return False


def linkedin_card_posted_date(job_card):
    """Posted day from any ``<time datetime>`` on the card.

    JobSpy only reads ``time.job-search-card__listdate``. Current guest
    cards often use a different class, so almost every new LinkedIn row
    was stored with a null exact date.
    """
    if job_card is None:
        return None
    finder = getattr(job_card, "find_all", None)
    if finder is None:
        return None
    for tag in finder("time"):
        raw = str(tag.get("datetime") or "")[:10]
        if not raw:
            continue
        try:
            return datetime.strptime(raw, "%Y-%m-%d")
        except ValueError:
            continue
    return None


def run_indeed_scrape(original, scraper, scraper_input):
    """Call JobSpy Indeed.scrape with a cap that keeps the full GraphQL page."""
    wanted = int(getattr(scraper_input, "results_wanted", 0) or 0)
    scraper_input.results_wanted = indeed_fetch_cap(wanted)
    try:
        return original(scraper, scraper_input)
    finally:
        scraper_input.results_wanted = wanted


def _patched_linkedin_scrape(self, scraper_input):
    """LinkedIn.scrape with contiguous offsets and a hard fail on 429."""
    from bs4 import BeautifulSoup

    from jobspy.exception import LinkedInException
    from jobspy.linkedin import LinkedIn
    from jobspy.linkedin.util import job_type_code
    from jobspy.model import JobResponse

    log = getattr(LinkedIn, "_jh_log", None)
    if log is None:
        from jobspy.util import create_logger

        log = create_logger("LinkedIn")

    self.scraper_input = scraper_input
    job_list = []
    seen_ids = set()
    start = scraper_input.offset // 10 * 10 if scraper_input.offset else 0
    request_count = 0
    seconds_old = scraper_input.hours_old * 3600 if scraper_input.hours_old else None
    continue_search = lambda: len(job_list) < scraper_input.results_wanted and start < 1000

    while continue_search():
        request_count += 1
        log.info(
            f"search page: {request_count} / {math.ceil(scraper_input.results_wanted / 10)}"
        )
        params = {
            "keywords": scraper_input.search_term,
            "location": scraper_input.location,
            "distance": scraper_input.distance,
            "f_WT": 2 if scraper_input.is_remote else None,
            "f_JT": (
                job_type_code(scraper_input.job_type) if scraper_input.job_type else None
            ),
            "pageNum": 0,
            "start": start,
            "f_AL": "true" if scraper_input.easy_apply else None,
            "f_C": (
                ",".join(map(str, scraper_input.linkedin_company_ids))
                if scraper_input.linkedin_company_ids
                else None
            ),
        }
        if seconds_old is not None:
            params["f_TPR"] = f"r{seconds_old}"
        params = {k: v for k, v in params.items() if v is not None}

        response = None
        for attempt in (1, 2):
            try:
                response = self.session.get(
                    f"{self.base_url}/jobs-guest/jobs/api/seeMoreJobPostings/search?",
                    params=params,
                    timeout=10,
                )
            except Exception as exc:
                if attempt == 1:
                    time.sleep(2)
                    continue
                log.error(f"LinkedIn: {exc}")
                raise LinkedInException(str(exc)) from exc
            if linkedin_page_is_blocked(response.status_code, response.text):
                if attempt == 1:
                    time.sleep(3)
                    continue
                err = f"LinkedIn blocked status {response.status_code}"
                log.error(err)
                raise LinkedInException(err)
            if response.status_code not in range(200, 400):
                err = f"LinkedIn response status code {response.status_code}"
                log.error(err)
                raise LinkedInException(err)
            break

        soup = BeautifulSoup(response.text, "html.parser")
        job_cards = soup.find_all("div", class_="base-search-card")
        if len(job_cards) == 0:
            # Guest 429/challenge HTML has no cards. Treating that as "no jobs"
            # drops the whole term until the cursor wraps around.
            if 'http-equiv="refresh"' in (response.text or "").lower():
                raise LinkedInException("LinkedIn challenge page")
            return JobResponse(jobs=job_list)

        for job_card in job_cards:
            href_tag = job_card.find("a", class_="base-card__full-link")
            if href_tag and "href" in href_tag.attrs:
                href = href_tag.attrs["href"].split("?")[0]
                job_id = href.split("-")[-1]
                if job_id in seen_ids:
                    continue
                seen_ids.add(job_id)
                try:
                    job_post = self._process_job(
                        job_card, job_id, scraper_input.linkedin_fetch_description
                    )
                    if job_post:
                        job_list.append(job_post)
                    if not continue_search():
                        break
                except Exception as exc:
                    raise LinkedInException(str(exc)) from exc

        if continue_search():
            time.sleep(random.uniform(self.delay, self.delay + self.band_delay))
            start = linkedin_next_offset(start, len(job_cards))

    return JobResponse(jobs=job_list[: scraper_input.results_wanted])


def _patched_process_job(original):
    def _process_job(self, job_card, job_id, full_descr):
        post = original(self, job_card, job_id, full_descr)
        if post is not None and getattr(post, "date_posted", None) is None:
            posted = linkedin_card_posted_date(job_card)
            if posted is not None:
                post.date_posted = posted
        return post

    return _process_job


def install_jobspy_paging_fixes() -> None:
    """Patch JobSpy LinkedIn and Indeed once per process."""
    global _INSTALLED
    if _INSTALLED:
        return
    from jobspy.indeed import Indeed
    from jobspy.linkedin import LinkedIn

    if not getattr(LinkedIn.scrape, "_jh_paging", False):
        LinkedIn.scrape = _patched_linkedin_scrape
        _patched_linkedin_scrape._jh_paging = True
    if not getattr(LinkedIn._process_job, "_jh_date", False):
        LinkedIn._process_job = _patched_process_job(LinkedIn._process_job)
        LinkedIn._process_job._jh_date = True

    original_indeed = Indeed.scrape
    if not getattr(original_indeed, "_jh_paging", False):

        def _indeed_scrape(self, scraper_input):
            return run_indeed_scrape(original_indeed, self, scraper_input)

        _indeed_scrape._jh_paging = True
        Indeed.scrape = _indeed_scrape

    _INSTALLED = True
