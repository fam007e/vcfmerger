# VCF Contact Merger

[![PyPI](https://img.shields.io/pypi/v/vcf-merger.svg)](https://pypi.org/project/vcf-merger/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Merge and deduplicate VCF (vCard) contact files. Pure Python standard library, no dependencies.

## Install

```bash
pip install vcf-merger
```

Or run the single file directly:

```bash
wget https://raw.githubusercontent.com/fam007e/VCFmerger/main/vcf_merger.py
python3 vcf_merger.py merged.vcf a.vcf b.vcf
```

## Usage

```bash
vcf-merge merged.vcf contacts1.vcf contacts2.vcf backup.vcf
```

| Option | Effect |
|---|---|
| `-v` / `-vv` | progress and summary / also log contact names (private data) |
| `--skip-unreadable` | skip unreadable inputs instead of aborting |
| `--version` | print version |

Exit codes: `0` success, `1` unreadable input / nothing to write / write error, `2` output path is also an input. Nothing is written on failure, and the output file is replaced atomically.

### Python API

```python
from vcf_merger import VCFMerger, read_vcf_files

merged = VCFMerger().merge_vcfs(read_vcf_files(["a.vcf", "b.vcf"]))
with open("merged.vcf", "w", encoding="utf-8", newline="") as out:
    out.write(merged)
```

`merge_script` (the old module name) still works but is deprecated.

## How contacts are matched

Two contacts are the same person when **either**:

1. they share a phone number or email address **and** their names are compatible (equal, one is empty, or one is a word-subset of the other, e.g. `John` / `John Doe`); **or**
2. they have the same name and at least one of them has no phone or email.

Everything else stays separate, so a weak match never discards a contact. In particular: the same name with different phones stays two contacts, the same phone with clearly different names stays two contacts, and contacts with no name, phone or email are only merged when their content is identical.

- **Phones** are compared by their last 9 digits after removing `tel:`, punctuation and `+`/`00` prefixes, so `+1 (555) 123-4567` equals `555-123-4567`.
- **Emails** are compared case-insensitively.
- **Names** come from `FN`, else `N` (given + family), else `ORG`; comparison ignores case, commas and extra spaces.

## How contacts are merged

- `TEL`, `EMAIL`, `URL`, `ADR`, `ORG`, `TITLE` and other properties are unioned and deduplicated.
- `FN`, `N` and `PHOTO` take the value from the later input file.
- Output is **vCard 3.0, UTF-8, CRLF**, with lines folded at 75 octets, sorted deterministically (the same input contacts always give the same output, regardless of file order).
- vCard 2.1 quoted-printable values are decoded (including soft line breaks and `CHARSET=`) and written as plain UTF-8. Bare 2.1 parameters (`TEL;CELL`) become `TYPE=`.
- Apple-style grouped properties (`item1.TEL` + `item1.X-ABLabel`) are supported; the label becomes a `TYPE`.
- vCard 4.0 input is accepted and written as 3.0; `data:` URI photos are converted. 4.0-only properties pass through unchanged.

### Encodings

Input files are decoded from a BOM (UTF-8/16/32), else strict UTF-8, else Windows-1252, else Latin-1. Characters are never dropped; a warning is logged when a file is not UTF-8.

## Development

```bash
git clone https://github.com/fam007e/VCFmerger.git && cd VCFmerger
pip install -e .[dev]
pytest --cov=vcf_merger
black --check . && ruff check . && mypy vcf_merger.py && pylint vcf_merger.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), [SECURITY.md](SECURITY.md) and [RELEASE.md](RELEASE.md).

## License

MIT, see [LICENSE](LICENSE). Author: Faisal Ahmed Moshiur ([@fam007e](https://github.com/fam007e)).
