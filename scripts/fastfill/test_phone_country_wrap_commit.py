"""REQUIRED_EMPTY_JS phoneCountryWrapCommitted — placeholder, filter echo, chip commit."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _phone_country_wrap_committed_block() -> str:
    from exp_workday_selectors import REQUIRED_EMPTY_JS

    m = re.search(
        r"const phoneCountryWrapCommitted = \(wrap\) => \{(.*?)\n  \};",
        REQUIRED_EMPTY_JS,
        re.DOTALL,
    )
    assert m, "phoneCountryWrapCommitted must exist in REQUIRED_EMPTY_JS"
    return m.group(1)


def _source_contract() -> None:
    block = _phone_country_wrap_committed_block()
    assert "isSelectPlaceholder" in block
    assert "filterEcho" in block
    assert "isCountryCommittedLabel" in block
    assert "controlLabel" in block
    assert not re.search(
        r"if \(/united\\s\*states.*?test\(wt\)\) return true;",
        block,
    ), "must not treat full wrap innerText as committed"


def _squash(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _is_select_placeholder(t: str | None) -> bool:
    x = _squash(t).lower()
    if not x:
        return True
    if x in ("select one", "select") or x.startswith("select "):
        return True
    if re.match(r"^choose\b", x):
        return True
    return False


def _is_country_committed_label(t: str | None) -> bool:
    x = _squash(t)
    if not x or _is_select_placeholder(x):
        return False
    return bool(re.search(r"\(\s*\+\s*\d{1,4}\s*\)", x))


@dataclass
class _Node:
    inner_text: str = ""
    text_content: str = ""
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["_Node"] = field(default_factory=list)
    parent: _Node | None = None
    value: str = ""

    def get_attribute(self, name: str) -> str | None:
        return self.attrs.get(name)

    def closest(self, sel: str) -> _Node | None:
        if "selectedItem" in sel and "selectedItem" in self.attrs.get("data-automation-id", ""):
            return self
        return None


@dataclass
class _Wrap:
    aid: str
    inner_text: str
    combo_text: str | None = None
    filter_value: str = ""
    chip_label: str | None = None

    def get_attribute(self, name: str) -> str | None:
        if name == "data-automation-id":
            return self.aid
        return None

    def query_selector(self, sel: str) -> _Node | None:
        if "deleteSelected" in sel or "selectedItem" in sel or "promptSelection" in sel:
            if not self.chip_label:
                return None
            parent = _Node(inner_text=self.chip_label, text_content=self.chip_label)
            chip = _Node(
                inner_text="x",
                attrs={"data-automation-id": "deleteSelected"},
                parent=parent,
            )
            parent.children.append(chip)
            return chip
        if self.combo_text and (
            "combobox" in sel or "aria-required" in sel or "button:not" in sel
        ):
            return _Node(inner_text=self.combo_text, text_content=self.combo_text)
        return None

    def query_selector_all(self, sel: str) -> list[_Node]:
        if "input:not" not in sel:
            return []
        inp = _Node(
            value=self.filter_value,
            attrs={"data-automation-id": "countryPhoneCode"},
        )
        inp.attrs.update({"id": "phoneNumber--countryPhoneCode", "name": "phoneNumber--countryPhoneCode"})
        return [inp]


def _phone_country_wrap_committed_mirror(wrap: _Wrap | None) -> bool:
    """Pure mirror of REQUIRED_EMPTY_JS phoneCountryWrapCommitted (no browser)."""
    if not wrap:
        return False
    aid = (wrap.get_attribute("data-automation-id") or "").lower()
    label_slice = wrap.inner_text[:140]
    is_phone_country = bool(
        re.search(r"countryphonecode|phone.?country|phonenumber--country", aid)
    ) or bool(re.search(r"country\s*phone\s*code|phone\s*country", label_slice, re.I))
    if not is_phone_country:
        return False

    filter_inputs = []
    for inp in wrap.query_selector_all("input:not([type=hidden])"):
        blob = " ".join(
            [
                inp.get_attribute("data-automation-id") or "",
                inp.attrs.get("id", ""),
                inp.attrs.get("name", ""),
            ]
        ).lower()
        if (
            "countryphonecode" in blob
            or "phone-country" in blob
            or "phonenumber--country" in blob
            or ("dial" in blob and "code" in blob)
        ):
            filter_inputs.append(inp)
    filter_echo = _squash(next((i.value for i in filter_inputs if _squash(i.value)), ""))

    chip_node = wrap.query_selector(
        '[data-automation-id="deleteSelected"], [data-automation-id*="selectedItem"]'
    )
    control_label = ""
    if chip_node:
        chip_root = chip_node.closest('[data-automation-id*="selectedItem"]') or chip_node.parent or chip_node
        control_label = _squash(chip_root.inner_text or chip_root.text_content)
        control_label = re.sub(r"\s*[\u00d7x×]\s*$", "", control_label, flags=re.I).strip()
    else:
        combo = wrap.query_selector("button[aria-required")
        if combo:
            control_label = _squash(combo.inner_text or combo.text_content)
        else:
            btn = wrap.query_selector("button:not")
            if btn:
                control_label = _squash(btn.inner_text or btn.text_content)

    if _is_select_placeholder(control_label):
        return False
    if filter_echo and _is_select_placeholder(control_label):
        return False
    if (
        filter_echo
        and _squash(control_label) == filter_echo
        and not re.search(r"\(\s*\+\s*\d{1,4}\s*\)", control_label)
    ):
        return False
    return _is_country_committed_label(control_label)


def test_phone_country_wrap_committed_placeholder_filter_echo_and_chip():
    """Button/chip readback only — not wrap innerText or filter echo."""
    _source_contract()
    placeholder = _Wrap(
        aid="formField-phoneNumber--countryPhoneCode",
        inner_text="Country Phone Code*\nSelect One",
        combo_text="Select One",
    )
    filter_echo = _Wrap(
        aid="formField-phoneNumber--countryPhoneCode",
        inner_text="Country Phone Code*\nSelect One\nUnited States",
        combo_text="Select One",
        filter_value="United States",
    )
    committed = _Wrap(
        aid="formField-phoneNumber--countryPhoneCode",
        inner_text="Country Phone Code*\nUnited States of America (+1)",
        chip_label="United States of America (+1) x",
    )
    assert _phone_country_wrap_committed_mirror(placeholder) is False
    assert _phone_country_wrap_committed_mirror(filter_echo) is False
    assert _phone_country_wrap_committed_mirror(committed) is True
