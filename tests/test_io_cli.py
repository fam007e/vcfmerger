"""Encoding detection, file IO and the command line interface."""

import importlib
import logging
import runpy
import sys

import pytest

import vcf_merger
from vcf_merger import decode_vcf_bytes, main, read_vcf_files

CARD = "BEGIN:VCARD\nVERSION:3.0\nFN:{name}\nTEL:{tel}\nEND:VCARD\n"


def test_decode_utf8_latin1_and_boms():
    """Decode utf8 latin1 and boms."""
    assert decode_vcf_bytes("José".encode())[1] == "utf-8"
    assert decode_vcf_bytes("José".encode("latin-1")) == ("José", "cp1252")
    assert decode_vcf_bytes(b"\xef\xbb\xbfabc") == ("abc", "utf-8-sig")
    assert decode_vcf_bytes("Zoë".encode("utf-16")) == ("Zoë", "utf-16")
    assert decode_vcf_bytes("Zoë".encode("utf-32")) == ("Zoë", "utf-32")


def test_read_files_never_drops_characters(tmp_path):
    """Read files never drops characters."""
    latin = tmp_path / "a.vcf"
    latin.write_bytes(CARD.format(name="José Müller", tel="1").encode("latin-1"))
    utf16 = tmp_path / "b.vcf"
    utf16.write_bytes(CARD.format(name="Zoë", tel="2").encode("utf-16"))
    texts = read_vcf_files([str(latin), str(utf16)])
    assert "José Müller" in texts[0] and "Zoë" in texts[1]


def test_read_missing_file_raises_or_skips(tmp_path):
    """Read missing file raises or skips."""
    missing = str(tmp_path / "nope.vcf")
    with pytest.raises(FileNotFoundError):
        read_vcf_files([missing])
    assert not read_vcf_files([missing], skip_errors=True)


def test_cli_merges_and_writes_utf8_crlf(tmp_path):
    """Cli merges and writes utf8 crlf."""
    a, b, out = tmp_path / "a.vcf", tmp_path / "b.vcf", tmp_path / "out.vcf"
    a.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    b.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    main([str(out), str(a), str(b)])
    data = out.read_bytes()
    assert data.count(b"BEGIN:VCARD") == 1
    assert b"\r\n" in data and data.endswith(b"\r\n")


def test_cli_missing_input_fails_nonzero(tmp_path):
    """Cli missing input fails nonzero."""
    out = tmp_path / "out.vcf"
    with pytest.raises(SystemExit) as exc:
        main([str(out), str(tmp_path / "nope.vcf")])
    assert exc.value.code == 1
    assert not out.exists()


def test_cli_skip_unreadable_continues(tmp_path):
    """Cli skip unreadable continues."""
    good, out = tmp_path / "g.vcf", tmp_path / "out.vcf"
    good.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    main(["--skip-unreadable", str(out), str(tmp_path / "nope.vcf"), str(good)])
    assert b"FN:Ann" in out.read_bytes()


def test_cli_refuses_to_overwrite_an_input(tmp_path):
    """Cli refuses to overwrite an input."""
    f = tmp_path / "in.vcf"
    original = CARD.format(name="Ann", tel="1234567")
    f.write_text(original, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(f), str(f)])
    assert exc.value.code == 2
    assert f.read_text(encoding="utf-8") == original


def test_cli_no_vcards_fails_and_writes_nothing(tmp_path):
    """Cli no vcards fails and writes nothing."""
    src, out = tmp_path / "x.vcf", tmp_path / "out.vcf"
    src.write_text("not a vcard", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(out), str(src)])
    assert exc.value.code == 1
    assert not out.exists()


def test_cli_unwritable_output_fails(tmp_path):
    """Cli unwritable output fails."""
    src = tmp_path / "x.vcf"
    src.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(tmp_path / "no_such_dir" / "out.vcf"), str(src)])
    assert exc.value.code == 1


def test_contact_names_only_logged_with_vv(tmp_path, caplog):
    """Contact names only logged with vv."""
    src = tmp_path / "x.vcf"
    src.write_text(CARD.format(name="Secret Name", tel="1234567"), encoding="utf-8")
    vcf_merger.logger.setLevel("INFO")
    with caplog.at_level("INFO", logger="vcf_merger"):
        vcf_merger.VCFMerger().merge_vcfs([src.read_text(encoding="utf-8")])
    assert "Secret Name" not in caplog.text


def test_importing_module_does_not_configure_logging(monkeypatch):
    # basicConfig() is a no-op when the root logger already has handlers (pytest
    # installs some), so start from a clean root logger to make this test bite.
    """Importing module does not configure logging."""
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    runpy.run_module("vcf_merger", run_name="vcf_merger_import_check", alter_sys=True)
    assert not root.handlers


def test_legacy_merge_script_alias_warns_and_reexports(monkeypatch):
    """Legacy merge script alias warns and reexports."""
    monkeypatch.delitem(sys.modules, "merge_script", raising=False)
    with pytest.warns(DeprecationWarning, match="merge_script"):
        legacy = importlib.import_module("merge_script")
    assert legacy.VCFMerger is vcf_merger.VCFMerger
    assert legacy.main is vcf_merger.main
