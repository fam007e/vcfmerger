#!/usr/bin/env python3
"""
Merge and deduplicate VCF (vCard) contact files.

Contacts are matched when they share a phone number or email address (and their
names are compatible), or when they have the same name and one of them carries no
phone/email to contradict the match. Everything else is kept as a separate
contact, so a merge never discards a contact because of a weak match.

Multi-value properties (TEL, EMAIL, URL, ADR, ORG, TITLE, other) are unioned.
Single-value properties (FN, N, PHOTO) take the value from the later input file.
Output is always vCard 3.0 with CRLF line endings.
"""

from __future__ import annotations

import argparse
import logging
import os
import quopri
import re
import sys
import tempfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from importlib import metadata

try:
    __version__ = metadata.version("vcf-merger")
except metadata.PackageNotFoundError:
    __version__ = "0.0.0-dev"

logger = logging.getLogger(__name__)

__all__ = [
    "Contact",
    "VCFMerger",
    "decode_vcf_bytes",
    "main",
    "read_vcf_files",
    "write_output_file",
]

_BLOCK_RE = re.compile(r"BEGIN:VCARD.*?END:VCARD", re.DOTALL | re.IGNORECASE)
_GROUP_RE = re.compile(r"^([A-Za-z0-9-]+)\.(?=[A-Za-z])")
_APPLE_LABEL_RE = re.compile(r"^_\$!<(.*)>!\$_$")
_DATA_URI_RE = re.compile(r"^data:image/([A-Za-z0-9.+-]+);base64,(.*)$", re.I | re.S)
_GROUPED_PROPS = ("TEL", "EMAIL", "URL", "ADR")
_FOLD_LIMIT = 75


def _split_unquoted(line: str, char: str) -> tuple[str, str]:
    """Split ``line`` at the first ``char`` that is not inside double quotes."""
    in_quotes = False
    for index, current in enumerate(line):
        if current == '"':
            in_quotes = not in_quotes
        elif current == char and not in_quotes:
            return line[:index], line[index + 1 :]
    return line, ""


def _split_params(head: str) -> list[str]:
    """Split a property head (``TEL;TYPE=CELL``) at unquoted semicolons."""
    parts: list[str] = []
    rest = head
    while True:
        first, rest_after = _split_unquoted(rest, ";")
        parts.append(first)
        if first == rest:
            return parts
        rest = rest_after


def _fold(line: str) -> str:
    """Fold a content line to at most 75 octets per physical line (RFC 6350)."""
    if len(line.encode("utf-8")) <= _FOLD_LIMIT:
        return line
    physical: list[str] = []
    current = ""
    size = 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        if size + char_size > _FOLD_LIMIT:
            physical.append(current)
            current, size = " ", 1
        current += char
        size += char_size
    physical.append(current)
    return "\r\n".join(physical)


def _is_quoted_printable(line: str) -> bool:
    return "QUOTED-PRINTABLE" in line.partition(":")[0].upper()


def _logical_lines(block: str) -> list[str]:
    """Unfold lines and join quoted-printable soft line breaks."""
    raw = re.split(r"\r\n|\n|\r", block)
    logical: list[str] = []
    index = 0
    while index < len(raw):
        line = raw[index]
        index += 1
        if logical and line[:1] in (" ", "\t"):
            logical[-1] += line[1:]
            continue
        if _is_quoted_printable(line):
            while line.endswith("=") and index < len(raw):
                line = line[:-1] + raw[index]
                index += 1
        if line.strip():
            logical.append(line)
    return logical


def _decode_qp(value: str, charset: str) -> str:
    data = quopri.decodestring(value.encode("latin-1", "replace"))
    for encoding in (charset, "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("latin-1")


def _name_tokens(name: str) -> frozenset[str]:
    return frozenset(name.split())


@dataclass
class Contact:  # pylint: disable=too-many-instance-attributes
    """A parsed vCard. Multi-value maps are keyed by a dedup key."""

    fn: str = ""
    n: str = ""
    photo: str = ""
    org: dict[str, str] = field(default_factory=dict)
    title: dict[str, str] = field(default_factory=dict)
    tel: dict[str, str] = field(default_factory=dict)
    email: dict[str, str] = field(default_factory=dict)
    url: dict[str, str] = field(default_factory=dict)
    adr: dict[str, str] = field(default_factory=dict)
    other: dict[str, str] = field(default_factory=dict)

    @property
    def name_key(self) -> str:
        """Normalized name used for matching (FN, else N, else ORG)."""
        name = self.fn
        if not name and self.n:
            family, _, rest = self.n.partition(";")
            given = rest.partition(";")[0]
            name = f"{given} {family}"
        if not name and self.org:
            name = next(iter(self.org))
        return " ".join(name.casefold().replace(",", " ").split())

    @property
    def identifiers(self) -> set[str]:
        """Phone and email keys that identify this contact."""
        ids = {f"t:{key}" for key in self.tel if key}
        ids |= {f"e:{key}" for key in self.email if key}
        return ids

    def display_name(self) -> str:
        """Best human-readable name (never empty)."""
        if self.fn:
            return self.fn
        key = self.name_key
        if key and not key.startswith("\0"):
            return key
        return next(iter(self.email), "") or next(iter(self.tel), "") or "Unknown"

    def merge(self, newer: Contact) -> None:
        """Merge ``newer`` into this contact; its single values take priority."""
        for attr in ("fn", "n", "photo"):
            if getattr(newer, attr):
                setattr(self, attr, getattr(newer, attr))
        for attr in ("org", "title", "tel", "email", "url", "adr", "other"):
            target = getattr(self, attr)
            for key, line in getattr(newer, attr).items():
                target.setdefault(key, line)

    def to_vcard(self) -> str:
        """Render as a vCard 3.0 string with CRLF line endings."""
        lines = ["BEGIN:VCARD", "VERSION:3.0"]
        fn = self.fn
        if not fn and self.n:
            family, _, rest = self.n.partition(";")
            fn = f"{rest.partition(';')[0]} {family}".strip()
        fn = fn or self.display_name()
        lines.append(f"FN:{fn}")
        lines.append(f"N:{self.n}" if self.n else f"N:;{fn};;;")
        for attr in ("org", "title", "tel", "email", "url", "adr", "other"):
            mapping = getattr(self, attr)
            lines.extend(mapping[key] for key in sorted(mapping))
        if self.photo:
            lines.append(self.photo)
        lines.append("END:VCARD")
        return "".join(_fold(line) + "\r\n" for line in lines)


class _Matcher:
    """Incrementally cluster contacts that belong to the same person."""

    def __init__(self, compatible: Callable[[Contact, Contact], bool]) -> None:
        self._compatible = compatible
        self._clusters: dict[int, Contact] = {}
        self._id_index: dict[str, int] = {}
        self._name_index: dict[str, list[int]] = {}
        self._next_id = 0

    def contacts(self) -> list[Contact]:
        """Return the merged contacts."""
        return list(self._clusters.values())

    @staticmethod
    def _name_key(contact: Contact) -> str:
        if contact.identifiers or contact.name_key:
            return contact.name_key
        anonymous = sorted({*contact.other, *contact.url, *contact.adr})
        return "\0" + "|".join(anonymous)

    def _find_by_identifier(self, contact: Contact) -> list[int]:
        found = {
            self._id_index[ident]
            for ident in contact.identifiers
            if ident in self._id_index
        }
        return sorted(
            cid for cid in found if self._compatible(self._clusters[cid], contact)
        )

    def _find_by_name(self, contact: Contact, name_key: str) -> int | None:
        for cid in self._name_index.get(name_key, []):
            existing = self._clusters.get(cid)
            if existing and (not contact.identifiers or not existing.identifiers):
                return cid
        return None

    def add(self, contact: Contact) -> None:
        """Add a contact, merging it into an existing one when they match."""
        name_key = self._name_key(contact)
        matches = self._find_by_identifier(contact)
        target = matches[0] if matches else self._find_by_name(contact, name_key)

        if target is None:
            target = self._next_id
            self._next_id += 1
            self._clusters[target] = contact
            logger.debug("New contact: %s", contact.display_name())
        else:
            logger.debug("Merging contact: %s", contact.display_name())
            for other_id in matches[1:]:
                self._clusters[target].merge(self._clusters.pop(other_id))
            self._clusters[target].merge(contact)

        for ident in self._clusters[target].identifiers:
            self._id_index[ident] = target
        bucket = self._name_index.setdefault(name_key, [])
        if target not in bucket:
            bucket.append(target)


class VCFMerger:
    """Parse, match and merge vCard contacts."""

    def __init__(self) -> None:
        self._group_seq = 0

    @staticmethod
    def normalize_phone(phone: str) -> str:
        """Strip everything except digits and '+'."""
        return re.sub(r"[^0-9+]", "", phone)

    @staticmethod
    def normalize_email(email: str) -> str:
        """Lowercase and trim an email address."""
        return email.strip().lower()

    @classmethod
    def phone_key(cls, phone: str) -> str:
        """
        Key for matching phone numbers across formats.

        Drops a ``tel:`` prefix and international ``00``/``+`` prefixes and keeps
        the last 9 digits, so ``+1 555 123 4567`` matches ``555-123-4567``.
        Numbers shorter than 9 digits are compared whole.
        """
        value = re.sub(r"^tel:", "", phone.strip(), flags=re.IGNORECASE)
        digits = re.sub(r"\D", "", cls.normalize_phone(value))
        if value.lstrip().startswith("00") and len(digits) > 9:
            digits = digits[2:]
        return digits[-9:]

    def _next_group(self) -> str:
        self._group_seq += 1
        return f"g{self._group_seq}"

    def parse_vcard_properties(self, vcard_block: str) -> Contact:
        """Parse one vCard block into a :class:`Contact`."""
        entries = []
        labels: dict[str, str] = {}
        for line in _logical_lines(vcard_block):
            head, value = _split_unquoted(line, ":")
            group = ""
            match = _GROUP_RE.match(head)
            if match:
                group, head = match.group(1), head[match.end() :]
            parts = _split_params(head)
            name = parts[0].strip().upper()
            if name in ("BEGIN", "END", "VERSION", ""):
                continue
            params, value = self._normalize_params(parts[1:], value)
            if name == "PHOTO":
                params, value = self._normalize_photo(params, value)
            if name == "X-ABLABEL" and group:
                labels[group] = self._clean_label(value)
            entries.append((group, name, params, value))

        contact = Contact()
        renamed: dict[str, str] = {}
        for group, name, params, value in entries:
            if (
                name == "X-ABLABEL"
                and group in labels
                and self._consumed(entries, group)
            ):
                continue
            if name in _GROUPED_PROPS:
                label = labels.get(group, "") if group else ""
                if (
                    label
                    and name in ("TEL", "EMAIL")
                    and not any(key == "TYPE" for key, _ in params)
                ):
                    params = [*params, ("TYPE", label)]
                group = ""
            elif group:
                group = renamed.setdefault(group, self._next_group())
            self._store(contact, group, name, params, value)
        return contact

    @staticmethod
    def _consumed(entries: list, group: str) -> bool:
        """True if the group's label was folded into a TEL/EMAIL/URL/ADR TYPE."""
        return any(g == group and n in _GROUPED_PROPS for g, n, _, _ in entries)

    @staticmethod
    def _clean_label(label: str) -> str:
        label = _APPLE_LABEL_RE.sub(r"\1", label.strip())
        return re.sub(r"[^A-Za-z0-9-]", "", label)

    @staticmethod
    def _normalize_params(
        raw_params: Sequence[str], value: str
    ) -> tuple[list[tuple[str, str]], str]:
        """Convert vCard 2.1 style params to 3.0 and decode quoted-printable."""
        params: list[tuple[str, str]] = []
        quoted_printable = False
        charset = "utf-8"
        for raw in raw_params:
            raw = raw.strip()
            if not raw:
                continue
            key, equals, val = raw.partition("=")
            key = key.upper()
            if not equals:  # vCard 2.1 bare parameter: CELL, BASE64, ...
                key, val = (
                    ("ENCODING", key)
                    if key in ("QUOTED-PRINTABLE", "BASE64")
                    else ("TYPE", raw)
                )
            if key == "ENCODING":
                encoding = val.upper()
                if encoding == "QUOTED-PRINTABLE":
                    quoted_printable = True
                elif encoding in ("BASE64", "B"):
                    params.append(("ENCODING", "b"))
                else:
                    params.append((key, val))
            elif key == "CHARSET":
                charset = val.strip('"')
            else:
                params.append((key, val))
        if quoted_printable:
            value = _decode_qp(value, charset).replace("\r\n", "\n")
            value = value.replace("\r", "\n").replace("\n", "\\n")
        return params, value

    @staticmethod
    def _normalize_photo(
        params: list[tuple[str, str]], value: str
    ) -> tuple[list[tuple[str, str]], str]:
        """Turn a vCard 4.0 ``data:`` URI photo into a 3.0 base64 photo."""
        match = _DATA_URI_RE.match(value.strip())
        if match:
            kind = match.group(1).upper().replace("JPG", "JPEG")
            return [("ENCODING", "b"), ("TYPE", kind)], match.group(2)
        return params, value

    def _store(
        self,
        contact: Contact,
        group: str,
        name: str,
        params: list[tuple[str, str]],
        value: str,
    ) -> None:
        prefix = f"{group}." if group else ""
        line = f"{prefix}{name}" + "".join(f";{k}={v}" for k, v in params)
        line = f"{line}:{value}"
        stripped = value.strip()
        if name == "FN":
            contact.fn = stripped
        elif name == "N":
            contact.n = stripped
        elif name == "PHOTO":
            contact.photo = line
        elif name == "TEL":
            key = self.phone_key(value) or self.normalize_phone(value) or line
            contact.tel.setdefault(key, line)
        elif name == "EMAIL":
            contact.email.setdefault(self.normalize_email(value) or line, line)
        elif name in ("ORG", "TITLE", "URL", "ADR"):
            target = getattr(contact, name.lower())
            target.setdefault(" ".join(stripped.casefold().split()) or line, line)
        else:
            contact.other.setdefault(line, line)

    @staticmethod
    def _compatible(left: Contact, right: Contact) -> bool:
        """Names are compatible if equal, either is empty, or one is a subset."""
        a, b = left.name_key, right.name_key
        if not a or not b or a == b:
            return True
        tokens_a, tokens_b = _name_tokens(a), _name_tokens(b)
        return tokens_a <= tokens_b or tokens_b <= tokens_a

    def merge_vcfs(self, vcf_contents_list: Iterable[str]) -> str:
        """Merge the contacts of several VCF strings into one vCard 3.0 string."""
        matcher = _Matcher(self._compatible)
        total = 0
        for number, content in enumerate(vcf_contents_list, start=1):
            blocks = _BLOCK_RE.findall(content)
            logger.info("Input %d: %d contact(s)", number, len(blocks))
            for block in blocks:
                total += 1
                matcher.add(self.parse_vcard_properties(block))
        clusters = matcher.contacts()
        logger.info("Merged %d input contact(s) into %d", total, len(clusters))
        rendered = sorted((c.name_key, c.to_vcard()) for c in clusters)
        return "".join(card for _, card in rendered)


def decode_vcf_bytes(data: bytes) -> tuple[str, str]:
    """
    Decode VCF bytes without ever discarding characters.

    Tries BOM detection (UTF-8/16/32), then strict UTF-8, then cp1252 and finally
    latin-1 (which cannot fail). Returns ``(text, encoding_used)``.
    """
    boms = (
        (b"\xff\xfe\x00\x00", "utf-32"),
        (b"\x00\x00\xfe\xff", "utf-32"),
        (b"\xef\xbb\xbf", "utf-8-sig"),
        (b"\xff\xfe", "utf-16"),
        (b"\xfe\xff", "utf-16"),
    )
    for bom, encoding in boms:
        if data.startswith(bom):
            return data.decode(encoding), encoding
    for encoding in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise AssertionError("unreachable: latin-1 decodes any byte string")


def read_vcf_files(file_paths: Iterable[str], skip_errors: bool = False) -> list[str]:
    """
    Read VCF files and return their decoded contents.

    Raises ``OSError`` on the first unreadable file unless ``skip_errors`` is set,
    in which case the file is logged and skipped.
    """
    contents: list[str] = []
    for path in file_paths:
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError as error:
            if not skip_errors:
                raise
            logger.error("Skipping '%s': %s", path, error)
            continue
        text, encoding = decode_vcf_bytes(data)
        if encoding not in ("utf-8", "utf-8-sig"):
            logger.warning("'%s' is not UTF-8; decoded as %s", path, encoding)
        contents.append(text)
    return contents


def write_output_file(output_path: str, content: str) -> None:
    """Atomically write ``content`` (UTF-8, CRLF preserved) to ``output_path``."""
    directory = os.path.dirname(os.path.abspath(output_path))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".vcf-merger-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(tmp_path, output_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vcf-merge", description="Merge and deduplicate VCF contact files."
    )
    parser.add_argument("output_file", help="path of the merged VCF file to write")
    parser.add_argument("input_files", nargs="+", help="input VCF files")
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="-v: progress and summary, -vv: also log contact names (private data)",
    )
    parser.add_argument(
        "--skip-unreadable",
        action="store_true",
        help="skip unreadable input files instead of aborting",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Command line entry point. Exits non-zero on any failure."""
    args = _build_parser().parse_args(argv)
    level = (logging.WARNING, logging.INFO, logging.DEBUG)[min(args.verbose, 2)]
    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")

    output = os.path.realpath(args.output_file)
    for path in args.input_files:
        if os.path.realpath(path) == output:
            logger.error(
                "Output file '%s' is also an input; refusing to overwrite.", path
            )
            sys.exit(2)

    try:
        contents = read_vcf_files(args.input_files, skip_errors=args.skip_unreadable)
    except OSError as error:
        logger.error("Cannot read input: %s (use --skip-unreadable to continue)", error)
        sys.exit(1)
    if not contents:
        logger.error("No readable input files. Nothing written.")
        sys.exit(1)

    merged = VCFMerger().merge_vcfs(contents)
    if not merged:
        logger.error("No vCards found in the input. Nothing written.")
        sys.exit(1)

    try:
        write_output_file(args.output_file, merged)
    except OSError as error:
        logger.error("Cannot write '%s': %s", args.output_file, error)
        sys.exit(1)
    logger.info("Wrote %s", args.output_file)


if __name__ == "__main__":
    main()
