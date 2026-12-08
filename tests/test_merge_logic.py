"""Matching and merging semantics."""

import itertools

from vcf_merger import VCFMerger


def card(body: str, version: str = "3.0") -> str:
    """Card."""
    return f"BEGIN:VCARD\nVERSION:{version}\n{body}\nEND:VCARD"


def merge(*cards: str) -> str:
    """Merge."""
    return VCFMerger().merge_vcfs(list(cards))


def count(output: str) -> int:
    """Count."""
    return output.count("BEGIN:VCARD")


def test_exact_duplicate_collapses():
    """Exact duplicate collapses."""
    c = card("FN:Bob\nTEL:222222")
    assert count(merge(c, c)) == 1


def test_shared_phone_different_email_merges():
    """README example 1."""
    out = merge(
        card("FN:John Doe\nTEL:+1234567890\nEMAIL:john@example.com"),
        card("FN:John Doe\nTEL:+1234567890\nEMAIL:john.doe@work.com\nORG:Acme Corp"),
    )
    assert count(out) == 1
    assert "EMAIL:john@example.com" in out
    assert "EMAIL:john.doe@work.com" in out
    assert "ORG:Acme Corp" in out


def test_phone_formats_match_across_country_code():
    """Phone formats match across country code."""
    out = merge(card("FN:Jane\nTEL:+1 555 123 4567"), card("FN:Jane\nTEL:555-123-4567"))
    assert count(out) == 1
    assert out.count("TEL") == 1


def test_same_number_different_formatting_kept_once():
    """Same number different formatting kept once."""
    out = merge(
        card("FN:B\nTEL;TYPE=CELL:+1 (555) 000-1111"),
        card("FN:B\nTEL;TYPE=CELL:+15550001111"),
    )
    assert out.count("TEL") == 1


def test_name_only_contact_merges_into_named_contact():
    """Name only contact merges into named contact."""
    out = merge(card("FN:Alice\nTEL:111111"), card("FN:Alice\nORG:Acme"))
    assert count(out) == 1
    assert "TEL:111111" in out and "ORG:Acme" in out


def test_same_name_phone_only_vs_email_only_stay_separate():
    """Disjoint identifiers could be two different people."""
    out = merge(card("FN:Alice\nTEL:111111"), card("FN:Alice\nEMAIL:a@example.com"))
    assert count(out) == 2


def test_same_name_disjoint_identifiers_stay_separate():
    """Same name disjoint identifiers stay separate."""
    out = merge(card("FN:Sam Lee\nTEL:1111111"), card("FN:Sam Lee\nTEL:2222222"))
    assert count(out) == 2


def test_shared_phone_but_different_names_stay_separate():
    """Shared phone but different names stay separate."""
    out = merge(
        card("FN:John Smith\nTEL:5551234567"), card("FN:Jane Smith\nTEL:5551234567")
    )
    assert count(out) == 2


def test_name_subset_with_shared_phone_merges():
    """Name subset with shared phone merges."""
    out = merge(card("FN:John\nTEL:5551234567"), card("FN:John Doe\nTEL:5551234567"))
    assert count(out) == 1


def test_n_only_matches_fn():
    """N only matches fn."""
    out = merge(
        card("N:Doe;John;;;\nTEL:5551234567"), card("FN:John Doe\nTEL:5551234567")
    )
    assert count(out) == 1


def test_nameless_contacts_are_never_collapsed():
    """Nameless contacts are never collapsed."""
    out = merge(card("ORG:Acme"), card("ORG:Globex"), card("NOTE:hello"))
    assert count(out) == 3
    assert "Acme" in out and "Globex" in out and "NOTE:hello" in out


def test_identical_anonymous_contacts_dedupe():
    """Identical anonymous contacts dedupe."""
    assert count(merge(card("NOTE:x"), card("NOTE:x"))) == 1


def test_differing_org_and_title_are_both_kept():
    """Differing org and title are both kept."""
    out = merge(
        card("FN:A\nTEL:1234567\nORG:Old Co\nTITLE:Eng"),
        card("FN:A\nTEL:1234567\nORG:New Co"),
    )
    assert "ORG:Old Co" in out and "ORG:New Co" in out and "TITLE:Eng" in out


def test_later_file_wins_for_fn_and_photo():
    """Later file wins for fn and photo."""
    out = merge(
        card("FN:John\nTEL:1234567\nPHOTO;ENCODING=b;TYPE=JPEG:OLD"),
        card("FN:John Doe\nTEL:1234567\nPHOTO;ENCODING=b;TYPE=JPEG:NEW"),
    )
    assert count(out) == 1
    assert "FN:John Doe" in out and "FN:John\r\n" not in out
    assert ":NEW" in out and ":OLD" not in out


def test_bridge_contact_joins_two_clusters():
    """Bridge contact joins two clusters."""
    out = merge(
        card("FN:Pat\nTEL:1111111"),
        card("FN:Pat\nEMAIL:pat@example.com"),  # joins first via name-only match
        card("FN:Pat\nTEL:1111111\nEMAIL:pat@example.com"),
    )
    assert count(out) == 1


def test_output_is_input_order_independent():
    """Output is input order independent."""
    cards = [card(f"FN:Same\nTEL:{i}{i}{i}{i}{i}{i}{i}") for i in range(5)]
    outputs = {merge(*perm) for perm in itertools.permutations(cards)}
    assert len(outputs) == 1


def test_output_format():
    """Output format."""
    out = merge(card("FN:E\nTEL:1234567"))
    assert out.startswith("BEGIN:VCARD\r\nVERSION:3.0\r\n")
    assert out.endswith("END:VCARD\r\n")
    assert "\n" not in out.replace("\r\n", "")


def test_vcard4_input_is_emitted_as_3_0():
    """Vcard4 input is emitted as 3 0."""
    out = merge(
        "BEGIN:VCARD\nVERSION:4.0\nFN:V\nTEL;VALUE=uri:tel:+1-555-0100\nEND:VCARD"
    )
    assert "VERSION:3.0" in out and "VERSION:4.0" not in out


def test_missing_fn_is_synthesised():
    """Missing fn is synthesised."""
    out = merge("BEGIN:VCARD\nVERSION:3.0\nN:Doe;Jane;;;\nEND:VCARD")
    assert "FN:Jane Doe" in out


def test_long_lines_are_folded_to_75_octets():
    """Long lines are folded to 75 octets."""
    out = merge(card("FN:L\nNOTE:" + "é" * 100))
    for line in out.split("\r\n"):
        assert len(line.encode()) <= 75


def test_no_cards_gives_empty_output():
    """No cards gives empty output."""
    assert merge("nothing here") == ""
