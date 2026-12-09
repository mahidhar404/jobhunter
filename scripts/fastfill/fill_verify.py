"""Shared honest-fill verification (no Playwright / no fast_fill imports).

``is_verified_fill_row`` is a thin wrapper over ``field_done`` (the SSoT).
How-heard priority helpers stay here. Keep this module free of
``fast_fill`` / ``exp_workday_selectors`` imports to avoid cycles.
"""

from __future__ import annotations

import re
from typing import Any

from field_map import HOW_HEARD
from verified_select import (
    is_placeholder_select_value,
    soft_value_match,
    value_matches_readback,
)


def _how_heard_chip_matches_intent(rb: str, *, intended: str, picked: str | None) -> bool:
    """True when readback chip names picked/intended leaf — not an unrelated source."""
    if picked and soft_value_match(str(picked), rb):
        return True
    if (
        intended
        and not is_how_heard_category_option(intended)
        and (
            soft_value_match(intended, rb)
            or intended.lower() in rb.lower()
        )
    ):
        return True
    return False


def _gh_select_readback_verified(row: dict, rb: str) -> bool:
    """gh_select rows must show committed display matching aliases — never click-claimed."""
    display = rb or str(row.get("shown") or row.get("picked") or "").strip()
    if not display or is_placeholder_select_value(display):
        return False
    ftype = str(row.get("type") or "")
    aliases = row.get("aliases_tried")
    if isinstance(aliases, list) and aliases:
        cands = [str(a) for a in aliases if a]
    elif ftype in (HOW_HEARD, "how_heard"):
        cands = how_heard_candidates({HOW_HEARD: row.get("value") or ""})
    else:
        val = str(row.get("value") or row.get("picked") or "")
        cands = [val] if val else []
        picked = str(row.get("picked") or "")
        if picked and picked not in cands:
            cands.append(picked)
    if not cands:
        return bool(display)
    try:
        from gh_select import _score_option
        from verified_select import select_readback_ok

        return select_readback_ok(
            display,
            cands,
            picked=str(row.get("picked") or ""),
            score_fn=_score_option,
            min_score=50,
        )
    except Exception:
        val = str(row.get("value") or row.get("picked") or "")
        return bool(val and value_matches_readback(val, display, mode="fill"))


def is_verified_fill_row(row: dict | None) -> bool:
    """Honest filled metric — delegates to ``field_done`` SSoT.

    Do not add a parallel oracle here. Phone-country / how-heard / placeholder
    rules live in ``field_is_done_from_row`` / ``field_is_done_from_readback``.
    """
    from field_done import field_is_done_from_row

    return field_is_done_from_row(row).ok


# Workday tenants (Walmart etc.) use these as *category* headers, not leaf chips.
HOW_HEARD_CATEGORY_LABELS = frozenset(
    {
        "internet job board",
        "internet",
        "job board",
        "job boards",
        "website",
        "web site",
        "advertising",
        "advertisement",
        "event",
        "events",
        "social media",
        "social network",
        "social networks",
        "career fair",
        "career fairs",
        "university",
        "campus",
        "agency",
        "staffing agency",
        "employee referral",
        "internal",
        "other source",
        "other sources",
    }
)

# Single source of truth: job-board / career-site priority (first match wins).
# Each entry: (canonical label, match aliases for enumerated options).
HOW_HEARD_SOURCE_PRIORITY: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("LinkedIn", ("linkedin", "linked in")),
    ("Indeed", ("indeed",)),
    ("BuiltIn", ("builtin", "built in", "built-in", "builtin.com")),
    ("Glassdoor", ("glassdoor",)),
    ("ZipRecruiter", ("ziprecruiter", "zip recruiter", "zip-recruiter")),
    ("Monster", ("monster",)),
    ("CareerBuilder", ("careerbuilder", "career builder")),
    (
        "Company Website",
        (
            "company website",
            "company site",
            "company web site",
            "career site",
            "careers site",
            "employer website",
            "corporate website",
        ),
    ),
    ("Job Board", ("job board", "internet job board", "online job board")),
    ("Other", ("other",)),
)

# Back-compat alias for callers that imported HOW_HEARD_LEAF_LABELS.
HOW_HEARD_LEAF_LABELS = tuple(label for label, _ in HOW_HEARD_SOURCE_PRIORITY)


def is_how_heard_category_option(text: str | None) -> bool:
    """True when option text is a Workday how-heard *subsection/category* header."""
    raw = str(text or "").strip()
    t = " ".join(re.sub(r"\s*[>›»]\s*$", "", raw).strip().lower().split())
    if not t or t == "internet":
        return True
    if t in HOW_HEARD_CATEGORY_LABELS:
        return True
    # Drill rows: "Website >", "Employee Referral >"
    if raw.rstrip().endswith(">") or raw.rstrip().endswith("›"):
        return True
    # "Other Job Board" is a leaf-ish chip Walmart emits; not a navigable category.
    if t.startswith("other ") and "board" in t:
        return False
    if t.endswith(" job board") or t.endswith(" job boards"):
        return True
    return False


def _norm_how_heard_text(text: str | None) -> str:
    return " ".join(str(text or "").strip().lower().split())


def how_heard_priority_labels(*, include_categories: bool = False) -> list[str]:
    """Ordered canonical labels from ``HOW_HEARD_SOURCE_PRIORITY``."""
    out: list[str] = []
    for canonical, _ in HOW_HEARD_SOURCE_PRIORITY:
        if not include_categories and is_how_heard_category_option(canonical):
            if _norm_how_heard_text(canonical) != "job board":
                continue
        if canonical.lower() not in {c.lower() for c in out}:
            out.append(canonical)
    return out


def how_heard_option_matches_priority(priority_label: str, option_text: str) -> bool:
    """True when *option_text* matches a priority entry (canonical or alias)."""
    opt = _norm_how_heard_text(option_text)
    if not opt:
        return False
    want = _norm_how_heard_text(priority_label)
    for canonical, patterns in HOW_HEARD_SOURCE_PRIORITY:
        if _norm_how_heard_text(canonical) != want:
            continue
        canon_norm = _norm_how_heard_text(canonical)
        if opt == canon_norm:
            return True
        for pat in patterns:
            pn = _norm_how_heard_text(pat)
            if pn == opt or pn in opt or opt in pn:
                return True
        if soft_value_match(canonical, option_text):
            return True
        for pat in patterns:
            if soft_value_match(pat, option_text):
                return True
        return False
    return False


def is_how_heard_reject_leaf(text: str | None) -> bool:
    """True for placeholders / nav headers that must never be How-Heard chips.

    Jefferson 577093: Advertisement kids included ``Select One`` — never click.
    """
    raw = str(text or "").strip()
    if not raw:
        return True
    t = _norm_how_heard_text(raw)
    if not t:
        return True
    if t in {"select one", "select", "choose one", "please select", "none", "n/a"}:
        return True
    if t.startswith("select ") and len(t) < 28:
        return True
    if t not in ("job board", "internet job board", "online job board") and is_how_heard_category_option(raw):
        return True
    return False


# Jefferson Advertisement subsection — concrete chips when LinkedIn is absent.
# Prefer checkbox-commit leaves. Never lead with traps below.
HOW_HEARD_CONCRETE_FALLBACK: tuple[str, ...] = (
    "Recruitment Event",
    "Joveo",
    "General Conference",
    "Current Clinical Student",
)

# Live traps: Referred → name/email follow-up (711183); Networking → bare
# stuck text without ``N items selected`` (711182). Cisive/Ingram
# "Connection in the company" opens "What's their name or email address?*"
# — dummy must not invent a person (or fill the follow-up with its own alias).
HOW_HEARD_CONCRETE_TRAPS: tuple[str, ...] = (
    "Networking Event",
    "Referred by Employee",
    "Employee Referral",
    "Connection in the company",
    "A connection in the company",
    "Company connection",
)


# Tenant-specific referral leaves ("Referred by an Aerospace Employee") that
# chip-commit with NO name/email follow-up (swarm_g proved on Aero). Distinct
# from the generic Jefferson-class "Referred by Employee" form-opening trap.
_TENANT_REFERRAL_RE = re.compile(
    r"^(?:\d+\s+items?\s+selected[,\s]+)?referred\s+by\s+(?:an?|the)\s+"
    r"(?!employee\b)[\w&.\-' ]{2,60}?\s+(?:employee|associate|team\s*member|colleague)s?\s*$"
)


_HOW_HEARD_PERSON_LINK_RE = re.compile(
    r"\b(?:connection|referr(?:ed|al|er)|friend|family|relative|acquaintance|"
    r"know\s+someone|knew\s+someone|personal\s+contact|existing\s+employee|"
    r"current\s+employee|employee\s+(?:referral|connection))\b"
)

# Self-identifying insider leaves ("I am a current Gartner Associate"). A dummy
# applicant is not an employee: the pick contradicts worked_here_before=No and
# can open employee-id / internal-apply follow-ups (Gartner 112849).
_HOW_HEARD_SELF_INSIDER_RE = re.compile(
    r"\bi\s+am\s+(?:a|an)\s+(?:current|former|previous|ex)\b"
    r"|\b(?:current|former|previous|ex)[\s-]+(?:[\w&.\-']+\s+){0,3}"
    r"(?:employee|associate|team\s*member|teammate|colleague|worker|"
    r"contractor|intern)s?\b"
)

# Cisive / Ingram follow-up chrome leaked into a How-Heard wrap.
_HOW_HEARD_NAME_EMAIL_FOLLOWUP_RE = re.compile(
    r"what'?s their name|name or email|their email address",
    re.I,
)

_MASTER_DEGREE_VISIBLE_RE = re.compile(
    r"\b(master|masters|master's|m\.?s\.?|msc|m\.?a\.?|mba)\b",
    re.I,
)

# Field label ``Degree*`` / leading ``Degree``, never the word in
# ``Master's Degree``. Placeholders are not a committed value.
_DEGREE_LABEL_NOISE_RE = re.compile(
    r"(?i)(?:^|\s)degree\s*\*|^\s*degree\b|\bselect one\b|\bautofill\b|\bapply manually\b"
)


def is_how_heard_tenant_referral_leaf(text: str | None) -> bool:
    """True for concrete tenant referral leaves (allowed fallback, not a trap)."""
    t = _norm_how_heard_text(text)
    if not t:
        return False
    return bool(_TENANT_REFERRAL_RE.match(t))


def is_how_heard_concrete_trap(text: str | None) -> bool:
    """True for name/email follow-up traps (generic ``Referred by Employee``) and
    Networking stuck rows. Tenant referral leaves with no follow-up are NOT traps.
    """
    t = _norm_how_heard_text(text)
    if not t:
        return False
    if is_how_heard_tenant_referral_leaf(t):
        return False
    for trap in HOW_HEARD_CONCRETE_TRAPS:
        tn = _norm_how_heard_text(trap)
        if t == tn or tn in t or t in tn:
            return True
    # Person-link leaves open a required "What's their name or email?" follow-up
    # (Cisive/Ingram "Connection in the company"); a dummy must not invent a person.
    if _HOW_HEARD_PERSON_LINK_RE.search(t):
        return True
    if _HOW_HEARD_SELF_INSIDER_RE.search(t):
        return True
    if _HOW_HEARD_NAME_EMAIL_FOLLOWUP_RE.search(t):
        return True
    return False


def pick_how_heard_concrete_leaf(options: list[str]) -> str | None:
    """When priority leaves are absent, pick a concrete tenant leaf (not Select One).

    Prefer Recruitment Event / Joveo / … Never Select One, never category
    headers, never Referred/Networking traps when safer leaves exist.
    Never Country Phone Code dial rows (typepick 383302: ``United States (+1)``).
    """
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    if not opts:
        return None
    try:
        from verified_select import how_heard_option_text_allowed
    except Exception:
        how_heard_option_text_allowed = None  # type: ignore[assignment]
    usable = []
    for o in opts:
        if is_how_heard_reject_leaf(o):
            continue
        if how_heard_option_text_allowed is not None and not how_heard_option_text_allowed(
            o
        ):
            continue
        # Dial / address country even if import failed
        if re.search(r"\(\s*\+\d{1,4}\s*\)", o):
            continue
        usable.append(o)
    if not usable:
        return None
    safe = [o for o in usable if not is_how_heard_concrete_trap(o)]
    pool = safe or usable
    for pref in HOW_HEARD_CONCRETE_FALLBACK:
        pn = _norm_how_heard_text(pref)
        for opt in pool:
            on = _norm_how_heard_text(opt)
            if on == pn or pn in on or on in pn or soft_value_match(pref, opt):
                return opt
    deny = {
        "jobstreet",
        "job street",
        "campus recruiting",
        "campus recruitment",
    }
    # Prefer Internet/Advertisement/Joveo-class leaves; tenant referral leaves
    # (chip-commit, no name/email step) only as fallback after those miss.
    ordered_pool = [o for o in pool if not is_how_heard_tenant_referral_leaf(o)] + [
        o for o in pool if is_how_heard_tenant_referral_leaf(o)
    ]
    for opt in ordered_pool:
        on = _norm_how_heard_text(opt)
        if on in deny or is_how_heard_concrete_trap(opt):
            continue
        return opt
    # Last resort: never a person-link / name-email trap (honest miss instead);
    # tenant chip-only referral leaves stay allowed (not traps).
    for opt in usable:
        if _norm_how_heard_text(opt) not in deny and not is_how_heard_concrete_trap(opt):
            return opt
    return None


def pick_how_heard_from_options(
    options: list[str],
    *,
    include_categories: bool = False,
    allow_concrete_fallback: bool = False,
) -> str | None:
    """Walk source priority; return the first dropdown option that matches."""
    opts = [str(o).strip() for o in (options or []) if str(o).strip()]
    if not opts:
        return None

    def _entry_matches(canonical: str, patterns: tuple[str, ...], opt: str) -> bool:
        if how_heard_option_matches_priority(canonical, opt):
            return True
        on = _norm_how_heard_text(opt)
        for pat in patterns:
            pn = _norm_how_heard_text(pat)
            if pn == on or pn in on or on in pn:
                return True
        return False

    for canonical, patterns in HOW_HEARD_SOURCE_PRIORITY:
        for opt in opts:
            if is_how_heard_reject_leaf(opt) and not include_categories:
                continue
            if not include_categories and is_how_heard_category_option(opt):
                # GH may commit "Job Board" as a chip; Workday categories are nav-only.
                if _norm_how_heard_text(canonical) not in (
                    "job board",
                    "internet job board",
                ):
                    continue
            if _entry_matches(canonical, patterns, opt):
                # Hierarchical tenants: "Web - LinkedIn" beats bare "LinkedIn"
                # when both are in the open list (Website vs Job Board leaves).
                web_pref = next(
                    (
                        o
                        for o in opts
                        if o.lower().startswith("web -")
                        and _entry_matches(canonical, patterns, o)
                    ),
                    None,
                )
                return web_pref or opt
    # No LinkedIn/Indeed/…. Optional concrete fallback (Jefferson Advertisement).
    if allow_concrete_fallback:
        return pick_how_heard_concrete_leaf(opts)
    # Default: do not click the first visible row — Illumina JobStreet trap.
    return None


def how_heard_leaf_candidates(values: dict[str, Any] | None = None) -> list[str]:
    """Priority-ordered concrete sources — never bare category headers."""
    return how_heard_priority_labels(include_categories=False) or ["LinkedIn"]


def how_heard_category_candidates(values: dict[str, Any] | None = None) -> list[str]:
    """Category/subsection headers used only to *navigate* hierarchical menus."""
    heard = str((values or {}).get(HOW_HEARD) or "").strip()
    # Website first — dummy "Internet job board" is a category, not a reason to
    # rank Job Board above Website (that picks bare LinkedIn instead of Web - LinkedIn).
    out: list[str] = []
    for alt in (
        "Website",
        "Job Board",
        "Advertisement",
        "Internet job board",
        "Internet",
        "Job Boards",
        "Social Media",
    ):
        if alt.lower() not in {c.lower() for c in out}:
            out.append(alt)
    if heard and is_how_heard_category_option(heard):
        if heard.lower() not in {c.lower() for c in out}:
            out.append(heard)
    return out


def how_heard_candidates(values: dict[str, Any] | None = None) -> list[str]:
    """Ordered HOW_HEARD labels — **priority leaves first**, categories last.

    Never bare ``Internet`` (filter text). Prefer LinkedIn/Indeed over
    ``Internet job board`` / ``Job Board`` so hierarchical tenants (Walmart)
    do not lock onto a category header as if it were a committed chip.
    """
    out: list[str] = []
    for a in (
        *how_heard_leaf_candidates(values),
        *how_heard_category_candidates(values),
    ):
        s = str(a or "").strip()
        if not s or s.lower() == "internet":
            continue
        if s.lower() not in {c.lower() for c in out}:
            out.append(s)
    return out or ["LinkedIn"]


def _clean_degree_piece(text: str) -> str:
    """Strip Degree* labels, Select One, and Workday hash tokens."""
    from verified_select import looks_like_workday_internal_id

    t = " ".join(str(text or "").split())
    if not t:
        return ""
    t = re.sub(
        r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}",
        " ",
        t,
        flags=re.I,
    )
    kept = [
        p
        for p in t.split()
        if not looks_like_workday_internal_id(p.strip("(),;"))
    ]
    t = " ".join(kept)
    t = _DEGREE_LABEL_NOISE_RE.sub(" ", t)
    return " ".join(t.split()).strip(" ,;:-")


def visible_degree_readback(
    *,
    button_text: str = "",
    input_value: str = "",
    wrapper_text: str = "",
) -> str:
    """Human-visible Degree label. Hidden Workday ids never win.

    Prefer the listbox button, then wrapper innerText. ``input_value`` is last
    and only when it is already a human degree — never Aero ``2788cf62``.
    """
    from verified_select import looks_like_workday_internal_id

    def _usable(raw: str) -> str:
        t = _clean_degree_piece(raw)
        if not t or looks_like_workday_internal_id(t):
            return ""
        return t

    for raw in (button_text, wrapper_text, input_value):
        got = _usable(raw)
        if got:
            return got
    return ""


def degree_text_is_master(txt: str) -> bool:
    """True when visible Degree text is MS / Master's / MBA — never a hash id."""
    from verified_select import looks_like_workday_internal_id

    shown = visible_degree_readback(button_text=txt, wrapper_text=txt)
    if not shown or looks_like_workday_internal_id(shown):
        return False
    return bool(_MASTER_DEGREE_VISIBLE_RE.search(shown))


def degree_live_readback_ok(
    text: str,
    intent: str = "Master's Degree",
) -> bool:
    """Honest Degree verify: visible family match, never hidden-id / placeholder."""
    raw = str(text or "")
    if re.search(r"apply manually|autofill", raw, re.I):
        return False
    shown = visible_degree_readback(button_text=raw, wrapper_text=raw)
    if not shown:
        return False
    from verified_select import degree_commit_ok

    return degree_commit_ok(shown, intent)
