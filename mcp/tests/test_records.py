from confida_integra_mcp.records import (
    EMAIL_MASK,
    TEXT_LIMIT,
    clean,
    clean_text,
    compact,
    full,
    matches_query,
    searchable,
)

from conftest import DATASET, INJECTION


def test_control_and_format_characters_are_removed():
    s = "a\nb\tc‮d​e⁦f\x00g"
    assert clean_text(s, personal=True) == "a b cdef g"


def test_long_text_is_trimmed_with_an_ellipsis():
    out = clean_text("x" * 1000, personal=True)
    assert len(out) == TEXT_LIMIT and out.endswith("…")


def test_emails_masked_unless_personal():
    s = "mail jane.doe@example.org now"
    assert clean_text(s, personal=False) == f"mail {EMAIL_MASK} now"
    assert clean_text(s, personal=True) == s


def test_personal_keys_dropped_at_every_level():
    node = DATASET[0]
    out = clean(node, personal=False)
    assert "owner_email" not in out and "data_owner" not in out
    assert "contact_email" not in out["extra"]
    kept = clean(node, personal=True)
    assert kept["owner_email"] == "owner@example.org"
    assert kept["extra"]["contact_email"] == "contact@example.org"


def test_compact_flattens_criticality_and_drops_the_rest():
    c = compact(DATASET[0], personal=False)
    assert c["criticality"] == "critical"
    assert "extra" not in c and "description" not in c and "owner_email" not in c
    assert set(c) == {"id", "name", "source_system", "destination_system", "protocol",
                      "environment", "status", "owner", "missing_since", "criticality"}


def test_full_record_is_sanitised():
    sap = next(n for n in DATASET if n["id"] == "i06")
    out = full(sap, personal=False)
    assert "‮" not in out["description"] and "\n" not in out["description"]
    assert len(out["description"]) <= TEXT_LIMIT
    assert "evil@example.com" not in out["description"]
    # The injection text itself is data: it stays visible, marked as data by the
    # tool descriptions, rather than silently disappearing.
    assert INJECTION.split(" and ")[0] in out["description"]


def test_query_matching_needs_every_word():
    text = searchable(DATASET[0])
    assert matches_query(text, "student PEPPI")
    assert not matches_query(text, "student moodle")
    assert matches_query(text, "")
