"""Encoding detection, file IO and the command line interface."""

import subprocess
import sys
from pathlib import Path

import pytest

import vcf_merger
from vcf_merger import decode_vcf_bytes, main, read_vcf_files

CARD = "BEGIN:VCARD\nVERSION:3.0\nFN:{name}\nTEL:{tel}\nEND:VCARD\n"


def test_decode_utf8_latin1_and_boms():
    assert decode_vcf_bytes("José".encode())[1] == "utf-8"
    assert decode_vcf_bytes("José".encode("latin-1")) == ("José", "cp1252")
    assert decode_vcf_bytes(b"\xef\xbb\xbfabc") == ("abc", "utf-8-sig")
    assert decode_vcf_bytes("Zoë".encode("utf-16")) == ("Zoë", "utf-16")
    assert decode_vcf_bytes("Zoë".encode("utf-32")) == ("Zoë", "utf-32")


def test_read_files_never_drops_characters(tmp_path):
    latin = tmp_path / "a.vcf"
    latin.write_bytes(CARD.format(name="José Müller", tel="1").encode("latin-1"))
    utf16 = tmp_path / "b.vcf"
    utf16.write_bytes(CARD.format(name="Zoë", tel="2").encode("utf-16"))
    texts = read_vcf_files([str(latin), str(utf16)])
    assert "José Müller" in texts[0] and "Zoë" in texts[1]


def test_read_missing_file_raises_or_skips(tmp_path):
    missing = str(tmp_path / "nope.vcf")
    with pytest.raises(FileNotFoundError):
        read_vcf_files([missing])
    assert read_vcf_files([missing], skip_errors=True) == []


def test_cli_merges_and_writes_utf8_crlf(tmp_path):
    a, b, out = tmp_path / "a.vcf", tmp_path / "b.vcf", tmp_path / "out.vcf"
    a.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    b.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    main([str(out), str(a), str(b)])
    data = out.read_bytes()
    assert data.count(b"BEGIN:VCARD") == 1
    assert b"\r\n" in data and data.endswith(b"\r\n")


def test_cli_missing_input_fails_nonzero(tmp_path):
    out = tmp_path / "out.vcf"
    with pytest.raises(SystemExit) as exc:
        main([str(out), str(tmp_path / "nope.vcf")])
    assert exc.value.code == 1
    assert not out.exists()


def test_cli_skip_unreadable_continues(tmp_path):
    good, out = tmp_path / "g.vcf", tmp_path / "out.vcf"
    good.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    main(["--skip-unreadable", str(out), str(tmp_path / "nope.vcf"), str(good)])
    assert b"FN:Ann" in out.read_bytes()


def test_cli_refuses_to_overwrite_an_input(tmp_path):
    f = tmp_path / "in.vcf"
    original = CARD.format(name="Ann", tel="1234567")
    f.write_text(original, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(f), str(f)])
    assert exc.value.code == 2
    assert f.read_text(encoding="utf-8") == original


def test_cli_no_vcards_fails_and_writes_nothing(tmp_path):
    src, out = tmp_path / "x.vcf", tmp_path / "out.vcf"
    src.write_text("not a vcard", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(out), str(src)])
    assert exc.value.code == 1
    assert not out.exists()


def test_cli_unwritable_output_fails(tmp_path):
    src = tmp_path / "x.vcf"
    src.write_text(CARD.format(name="Ann", tel="1234567"), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(tmp_path / "no_such_dir" / "out.vcf"), str(src)])
    assert exc.value.code == 1


def test_contact_names_only_logged_with_vv(tmp_path, caplog):
    src = tmp_path / "x.vcf"
    src.write_text(CARD.format(name="Secret Name", tel="1234567"), encoding="utf-8")
    vcf_merger.logger.setLevel("INFO")
    with caplog.at_level("INFO", logger="vcf_merger"):
        vcf_merger.VCFMerger().merge_vcfs([src.read_text(encoding="utf-8")])
    assert "Secret Name" not in caplog.text


def test_importing_module_does_not_configure_logging():
    code = "import logging, vcf_merger; print(logging.getLogger().handlers)"
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parent.parent,
    )
    assert result.stdout.strip() == "[]"


def test_legacy_merge_script_shim_still_works():
    code = "import warnings; warnings.simplefilter('ignore'); from merge_script import VCFMerger, main"
    subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        cwd=Path(__file__).resolve().parent.parent,
    )
