import sys
sys.path.insert(0, "scripts/fastfill")
from fill_verify import (
    is_how_heard_concrete_trap,
    is_how_heard_tenant_referral_leaf,
    pick_how_heard_concrete_leaf,
)


def test_tenant_referral_leaf_not_trap():
    assert is_how_heard_tenant_referral_leaf("Referred by an Aerospace Employee")
    assert not is_how_heard_concrete_trap("Referred by an Aerospace Employee")
    assert not is_how_heard_concrete_trap("1 item selected, Referred by an Aerospace Employee")


def test_generic_referral_and_networking_stay_traps():
    for t in ("Referred by Employee", "Employee Referral", "Networking Event"):
        assert is_how_heard_concrete_trap(t), t
        assert not is_how_heard_tenant_referral_leaf(t), t


def test_prefers_joveo_over_tenant_referral_but_falls_back():
    assert pick_how_heard_concrete_leaf(["Referred by an Aerospace Employee", "Joveo"]) == "Joveo"
    assert (
        pick_how_heard_concrete_leaf(["Referred by Employee", "Referred by an Aerospace Employee"])
        == "Referred by an Aerospace Employee"
    )
    assert (
        pick_how_heard_concrete_leaf(["Referred by an Aerospace Employee"])
        == "Referred by an Aerospace Employee"
    )
