"""Extra selector rows prepended onto each ATS pack.

``apply_selector_pack`` tries these before the pack in ``fast_fill`` so a
specific id wins over a generic clone. Dummy fills only. Never submit.

Platforms with a dedicated widget module (Greenhouse, Lever, Ashby, Workday)
stay in those modules. This file covers selector gaps on every other family
the detector knows, plus unknown career pages.
"""
from __future__ import annotations

from field_map import (
    ADDRESS_CITY,
    ADDRESS_COUNTRY,
    ADDRESS_LINE1,
    ADDRESS_STATE,
    ADDRESS_ZIP,
    EMAIL,
    HOW_HEARD,
    LINKEDIN,
    PHONE,
)

# (css, field type, mode). Mode is fill | combobox | file — same as SELECTOR_PACKS.
_EXTRA: dict[str, list[tuple[str, str, str]]] = {
    "smartrecruiters": [
        ("#city-input, input[id='city-input'], input[name='city']", ADDRESS_CITY, "fill"),
        ("#phone-input, input[id='phone-input'], input[type=tel]", PHONE, "fill"),
    ],
    "workable": [
        ("#city, input[name='city'], input[id='city']", ADDRESS_CITY, "fill"),
        ("select[name='state'], select[id='state']", ADDRESS_STATE, "combobox"),
        ("select[name='country'], select[id='country']", ADDRESS_COUNTRY, "combobox"),
    ],
    "bamboohr": [
        ("input[name='linkedin'], input[id='linkedin'], input[name*='linkedin' i]", LINKEDIN, "fill"),
        ("input[name='address'], input[id='address'], input[name*='street' i]", ADDRESS_LINE1, "fill"),
        ("select[name*='state' i], select[id*='state' i]", ADDRESS_STATE, "combobox"),
        ("select[name*='country' i], select[id*='country' i]", ADDRESS_COUNTRY, "combobox"),
    ],
    "recruitee": [
        ("input[name='candidate[email]']", EMAIL, "fill"),
        ("input[name='candidate[phone]']", PHONE, "fill"),
        ("input[name='candidate[linkedin]']", LINKEDIN, "fill"),
    ],
    "rippling": [
        ("[data-testid='input-location'], input[placeholder*='Location' i]", ADDRESS_CITY, "fill"),
        ("[data-testid='input-city'], input[placeholder='City']", ADDRESS_CITY, "fill"),
    ],
    "icims": [
        ("input[name*='Address'][name*='Street'], input[id*='address1' i]", ADDRESS_LINE1, "fill"),
        ("select[name*='State' i], select[id*='State' i]", ADDRESS_STATE, "combobox"),
        ("select[name*='Country' i], select[id*='Country' i]", ADDRESS_COUNTRY, "combobox"),
        ("input[name*='linkedin' i], input[id*='linkedin' i]", LINKEDIN, "fill"),
    ],
    "personio": [
        ("#field-city, input[name='city'], input[id='field-city']", ADDRESS_CITY, "fill"),
        ("#field-zip, input[name='zip'], input[id*='zip' i]", ADDRESS_ZIP, "fill"),
    ],
    "jobvite": [
        ("input[autocomplete='address-line1']", ADDRESS_LINE1, "fill"),
        ("select[autocomplete='address-level1'], select[name*='state' i]", ADDRESS_STATE, "combobox"),
    ],
    "taleo": [
        ("select[id*='personal_info_Country' i], select[name*='Country' i]", ADDRESS_COUNTRY, "combobox"),
        ("select[id*='personal_info_State' i], select[id*='personal_info_Province' i]", ADDRESS_STATE, "combobox"),
        ("input[id*='personal_info_LinkedIn' i], input[name*='LinkedIn' i]", LINKEDIN, "fill"),
    ],
    "successfactors": [
        ("select[name*='state' i], select[id*='state' i]", ADDRESS_STATE, "combobox"),
        ("select[name*='country' i], select[id*='country' i]", ADDRESS_COUNTRY, "combobox"),
    ],
    "dayforce": [
        ("select[formcontrolname='state'], select[formcontrolname='region'], input[formcontrolname='state']", ADDRESS_STATE, "combobox"),
    ],
    "ukg": [
        ("#State, select[name='State'], select[id='State'], #Region", ADDRESS_STATE, "combobox"),
        ("#PostalCode, input[name='PostalCode'], input[id='PostalCode']", ADDRESS_ZIP, "fill"),
    ],
    "oracle": [
        ("input[id*='givenName' i]", "NAME_FIRST", "fill"),
        ("input[id*='familyName' i]", "NAME_LAST", "fill"),
    ],
    "applytojob": [
        ("select[name='resumator-state-value'], select[id='resumator-state-value']", ADDRESS_STATE, "combobox"),
    ],
    "breezy": [
        ("input[name='cLinkedin'], input[name*='linkedin' i]", LINKEDIN, "fill"),
        ("input[name='cCity'], input[placeholder*='City' i]", ADDRESS_CITY, "fill"),
    ],
    "jobscore": [
        ("input[name='candidate_card[linkedin]'], input[placeholder*='LinkedIn' i]", LINKEDIN, "fill"),
    ],
    "gem": [
        ("span:has-text('Website') + div input, div.flex-30:has(> span:has-text('Website')) input", "PORTFOLIO", "fill"),
    ],
    "dover": [
        ("input[name='location'], input[name='city'], input[placeholder*='City' i]", ADDRESS_CITY, "fill"),
    ],
    "phenom": [
        ("select[id='cntryFields.state'], input[id='cntryFields.region'], select[name='state']", ADDRESS_STATE, "combobox"),
        ("input[name*='linkedin' i]", LINKEDIN, "fill"),
    ],
    "unknown": [
        ("input[name='candidate[email]']", EMAIL, "fill"),
        ("input[name='candidate[phone]']", PHONE, "fill"),
        ("select[name*='how' i][name*='hear' i], select[id*='how_did_you_hear' i]", HOW_HEARD, "combobox"),
        ("input[autocomplete='address-level1']", ADDRESS_STATE, "combobox"),
    ],
}


def extra_selector_rows(platform: str) -> list[tuple[str, str, str]]:
    """Rows to try before the platform pack. Empty for unknown keys."""
    return list(_EXTRA.get(platform or "") or [])
