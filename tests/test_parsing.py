"""Parsing: groups, quoted-printable, v2.1/v4.0 forms, case handling."""


def test_parse_simple_vcard(merger, simple_vcard):
    """Parse simple vcard."""
    contact = merger.parse_vcard_properties(simple_vcard)
    assert contact.fn == "John Doe"
    assert contact.n == "Doe;John;;;"
    assert "234567890" in contact.tel  # keyed by last 9 digits
    assert "john@example.com" in contact.email


def test_parse_complex_vcard(merger, complex_vcard):
    """Parse complex vcard."""
    contact = merger.parse_vcard_properties(complex_vcard)
    assert "551234567" in contact.tel
    assert contact.photo.startswith("PHOTO;ENCODING=b;TYPE=JPEG:iVBOR")
    assert any(line.startswith("NOTE:This is a long note") for line in contact.other)


def test_quoted_printable_is_decoded(merger):
    """Quoted printable is decoded."""
    contact = merger.parse_vcard_properties(
        "BEGIN:VCARD\nVERSION:2.1\n"
        "N;ENCODING=QUOTED-PRINTABLE:M=C3=BCller;Hans;;;\n"
        "FN;ENCODING=QUOTED-PRINTABLE:Hans M=C3=BCller\nEND:VCARD"
    )
    assert contact.fn == "Hans Müller"
    assert contact.n == "Müller;Hans;;;"


def test_quoted_printable_soft_break_and_charset(merger):
    """Quoted printable soft break and charset."""
    contact = merger.parse_vcard_properties(
        "BEGIN:VCARD\nVERSION:2.1\nFN:A\n"
        "NOTE;ENCODING=QUOTED-PRINTABLE;CHARSET=ISO-8859-1:caf=E9=\n bar\nEND:VCARD"
    )
    (line,) = contact.other
    assert line == "NOTE:café bar"


def test_quoted_printable_address_emitted_as_plain_utf8(merger):
    """Quoted printable address emitted as plain utf8."""
    contact = merger.parse_vcard_properties(
        "BEGIN:VCARD\nVERSION:2.1\nFN:A\n"
        "ADR;HOME;ENCODING=QUOTED-PRINTABLE:;;Stra=C3=9Fe 1;K=C3=B6ln;;50667;DE\n"
        "END:VCARD"
    )
    (line,) = contact.adr.values()
    assert line == "ADR;TYPE=HOME:;;Straße 1;Köln;;50667;DE"


def test_apple_groups_become_type_params(merger):
    """Apple groups become type params."""
    contact = merger.parse_vcard_properties(
        "BEGIN:VCARD\nVERSION:3.0\nFN:C\n"
        "item1.TEL:+1 555 222 3333\nitem1.X-ABLabel:_$!<Mobile>!$_\nEND:VCARD"
    )
    assert contact.tel["552223333"] == "TEL;TYPE=Mobile:+1 555 222 3333"
    assert not contact.other  # label folded into TYPE, not left dangling


def test_other_groups_are_renamed_uniquely(merger):
    """Other groups are renamed uniquely."""
    one = merger.parse_vcard_properties("BEGIN:VCARD\nFN:A\nitem1.X-FOO:1\nEND:VCARD")
    two = merger.parse_vcard_properties("BEGIN:VCARD\nFN:B\nitem1.X-FOO:2\nEND:VCARD")
    assert next(iter(one.other)).split(".")[0] != next(iter(two.other)).split(".")[0]


def test_vcard4_photo_data_uri(merger):
    """Vcard4 photo data uri."""
    contact = merger.parse_vcard_properties(
        "BEGIN:VCARD\nFN:D\nPHOTO:data:image/jpeg;base64,AAAA\nEND:VCARD"
    )
    assert contact.photo == "PHOTO;ENCODING=b;TYPE=JPEG:AAAA"


def test_vcard21_bare_params_become_type(merger):
    """Vcard21 bare params become type."""
    contact = merger.parse_vcard_properties(
        "BEGIN:VCARD\nVERSION:2.1\nFN:E\nTEL;CELL;VOICE:+15551230000\nEND:VCARD"
    )
    (line,) = contact.tel.values()
    assert line == "TEL;TYPE=CELL;TYPE=VOICE:+15551230000"


def test_lowercase_and_crlf_input(merger):
    """Lowercase and crlf input."""
    contact = merger.parse_vcard_properties(
        "begin:vcard\r\nversion:3.0\r\nfn:Low\r\ntel:123456789\r\nend:vcard\r\n"
    )
    assert contact.fn == "Low"
    assert len(contact.tel) == 1
