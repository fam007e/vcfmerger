# Changelog

## Unreleased

### Changed (behavior)
- Contacts are now matched on a shared phone/email with compatible names, or on the same name when one side has no phone/email. Previously the full (name, all phones, all emails) tuple had to be identical, so the README's own example did not merge.
- Phone numbers match across formats and country-code prefixes (last 9 digits).
- ORG and TITLE values are kept (union) instead of overwritten.
- Output is CRLF with a trailing CRLF and folded lines, always vCard 3.0.
- Output order no longer depends on input order.
- The CLI exits non-zero for unreadable inputs and writes nothing. Use `--skip-unreadable` for the old skip-and-continue behavior. It refuses to overwrite an input file and writes the output atomically.
- Logging is no longer configured on import. Contact names are logged only with `-vv`.
- Minimum Python is 3.10.

### Fixed
- Contacts with no name, phone or email were all merged into one, losing data.
- Non-UTF-8 files lost characters (`errors="ignore"`) and UTF-16 files parsed as empty. Encodings are now detected.
- Apple `itemN.` grouped properties, lowercase tags, quoted-printable soft line breaks and QP in non-name properties are handled; QP values are emitted as UTF-8 instead of raw under a 3.0 header.
- vCard 4.0 `PHOTO:data:` URIs are converted.
- Duplicate phone numbers differing only in formatting are collapsed.

### Added
- Module `vcf_merger`; `merge_script` remains as a deprecated alias.
- CLI, IO and encoding tests (96% coverage). CI runs Python 3.10-3.14 plus Windows and macOS, and releases are gated on tests and lint.

## 2025.12.31 and earlier
Initial releases. See GitHub Releases.
