"""Secure PDF / XLSX / DOCX commercial offer attachment ingestion with page/cell provenance.

Security & provenance invariants:
- Strict allowlist: `.pdf`, `.xlsx`, `.docx` only.
- Magic-byte verification (`%PDF-` for PDF; `PK\\x03\\x04` for XLSX/DOCX) + file size and ZIP-bomb caps.
- Every extracted text block carries a structured `source_ref` (`<file>#page:<n>`, `<file>#<sheet>!<range>`,
  `<file>#paragraph:<n>`, or `<file>#table:<t>:row:<r>`) passed as `source_message_id` into
  `extract_offer_hybrid()`, preserving full file + page/cell provenance without bypassing sanitization.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pypdf import PdfReader

from app.core.errors import ValidationDomainError
from app.infrastructure.ai.extractor import CommercialOfferExtraction, extract_offer_hybrid

MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_UNCOMPRESSED_ZIP_BYTES = 20 * 1024 * 1024  # 20 MB ZIP-bomb guard
ALLOWED_EXTENSIONS = {".pdf", ".xlsx", ".docx"}

WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


@dataclass(frozen=True)
class AttachmentEvidenceSegment:
    source_ref: str
    location_type: str  # "page" | "sheet_row" | "paragraph" | "table_row"
    text: str


@dataclass(frozen=True)
class ParsedAttachment:
    filename: str
    extension: str
    content_type: str
    byte_size: int
    file_sha256: str
    segments: list[AttachmentEvidenceSegment]
    combined_text: str


def _sanitize_filename(filename: str) -> tuple[str, str]:
    clean = Path(filename or "attachment").name.strip()
    if not clean:
        raise ValidationDomainError("Attachment filename is required.")
    ext = Path(clean).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationDomainError(
            f"Unsupported attachment type '{ext or 'unknown'}'. Allowed types: PDF, XLSX, DOCX."
        )
    return clean, ext


def _validate_zip_safety(raw_bytes: bytes) -> None:
    if not raw_bytes.startswith(b"PK\x03\x04"):
        raise ValidationDomainError("File bytes do not match a valid Office Open XML (ZIP) archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > MAX_UNCOMPRESSED_ZIP_BYTES:
                raise ValidationDomainError("Attachment uncompressed size exceeds 20 MB safety ceiling.")
    except zipfile.BadZipFile as exc:
        raise ValidationDomainError(f"Corrupted Office archive: {exc}") from exc


def _extract_pdf_segments(filename: str, raw_bytes: bytes) -> list[AttachmentEvidenceSegment]:
    if not raw_bytes.startswith(b"%PDF-"):
        raise ValidationDomainError("File bytes do not match a valid PDF header (%PDF-).")
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise ValidationDomainError(f"Failed to parse PDF document: {exc}") from exc

    segments: list[AttachmentEvidenceSegment] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            segments.append(
                AttachmentEvidenceSegment(
                    source_ref=f"{filename}#page:{idx}",
                    location_type="page",
                    text=text,
                )
            )
    return segments


def _extract_xlsx_segments(filename: str, raw_bytes: bytes) -> list[AttachmentEvidenceSegment]:
    _validate_zip_safety(raw_bytes)
    try:
        wb = load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ValidationDomainError(f"Failed to parse XLSX workbook: {exc}") from exc

    segments: list[AttachmentEvidenceSegment] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                continue

            # Detect optional header row (first non-empty row with >= 2 text headers)
            headers: list[str] | None = None
            first_row_idx = 0
            for idx, r in enumerate(rows, start=1):
                non_empty = [str(c).strip() for c in r if c is not None and str(c).strip()]
                if non_empty:
                    first_row_idx = idx
                    if len(non_empty) >= 2 and all(not _looks_pure_number(v) for v in non_empty[:2]):
                        headers = [str(c).strip() if c is not None else "" for c in r]
                    break

            for row_idx, row in enumerate(rows, start=1):
                pairs: list[str] = []
                first_col: int | None = None
                last_col: int | None = None
                for col_idx, cell in enumerate(row, start=1):
                    if cell is None:
                        continue
                    val_str = str(cell).strip()
                    if not val_str:
                        continue
                    if first_col is None:
                        first_col = col_idx
                    last_col = col_idx
                    if headers and row_idx != first_row_idx and col_idx - 1 < len(headers) and headers[col_idx - 1]:
                        pairs.append(f"{headers[col_idx - 1]}: {val_str}")
                    else:
                        pairs.append(val_str)

                if not pairs or first_col is None or last_col is None:
                    continue
                if headers and row_idx == first_row_idx and len(rows) > first_row_idx:
                    # Header row is folded into data rows as key: value pairs
                    continue

                cell_range = f"{get_column_letter(first_col)}{row_idx}:{get_column_letter(last_col)}{row_idx}"
                segments.append(
                    AttachmentEvidenceSegment(
                        source_ref=f"{filename}#{sheet_name}!{cell_range}",
                        location_type="sheet_row",
                        text=", ".join(pairs),
                    )
                )
    finally:
        wb.close()
    return segments


def _looks_pure_number(value: str) -> bool:
    cleaned = value.replace(",", "").replace(".", "", 1).lstrip("+-")
    return cleaned.isdigit()


def _extract_docx_segments(filename: str, raw_bytes: bytes) -> list[AttachmentEvidenceSegment]:
    _validate_zip_safety(raw_bytes)
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValidationDomainError("DOCX archive is missing word/document.xml.")
            xml_bytes = zf.read("word/document.xml")
    except ValidationDomainError:
        raise
    except Exception as exc:
        raise ValidationDomainError(f"Failed to read DOCX document: {exc}") from exc

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValidationDomainError(f"Malformed DOCX XML: {exc}") from exc

    body = root.find("w:body", WORD_NS)
    if body is None:
        return []

    segments: list[AttachmentEvidenceSegment] = []
    para_idx = 0
    table_idx = 0

    for child in body:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para_idx += 1
            text = "".join(t.text or "" for t in child.findall(".//w:t", WORD_NS)).strip()
            if text:
                segments.append(
                    AttachmentEvidenceSegment(
                        source_ref=f"{filename}#paragraph:{para_idx}",
                        location_type="paragraph",
                        text=text,
                    )
                )
        elif tag == "tbl":
            table_idx += 1
            table_rows: list[list[str]] = []
            for tr in child.findall("w:tr", WORD_NS):
                cells = [
                    "".join(t.text or "" for t in tc.findall(".//w:t", WORD_NS)).strip()
                    for tc in tr.findall("w:tc", WORD_NS)
                ]
                if any(cells):
                    table_rows.append(cells)

            if not table_rows:
                continue
            headers = table_rows[0] if len(table_rows) >= 2 else None
            start_row = 1 if headers else 0
            for r_offset, row_cells in enumerate(table_rows[start_row:], start=start_row + 1):
                if headers:
                    row_text = ", ".join(
                        f"{headers[i]}: {val}" if i < len(headers) and headers[i] else val
                        for i, val in enumerate(row_cells)
                        if val
                    )
                else:
                    row_text = ", ".join(val for val in row_cells if val)
                if row_text:
                    segments.append(
                        AttachmentEvidenceSegment(
                            source_ref=f"{filename}#table:{table_idx}:row:{r_offset}",
                            location_type="table_row",
                            text=row_text,
                        )
                    )

    return segments


def parse_offer_attachment(
    *,
    filename: str,
    raw_bytes: bytes,
    content_type: str | None = None,
) -> ParsedAttachment:
    """Validate and extract text/table segments with page/cell evidence references."""
    clean_name, ext = _sanitize_filename(filename)
    if not raw_bytes:
        raise ValidationDomainError("Uploaded attachment is empty.")
    if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
        raise ValidationDomainError(f"Attachment exceeds maximum allowed size of {MAX_ATTACHMENT_BYTES} bytes.")

    file_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    if ext == ".pdf":
        segments = _extract_pdf_segments(clean_name, raw_bytes)
        resolved_ct = content_type or "application/pdf"
    elif ext == ".xlsx":
        segments = _extract_xlsx_segments(clean_name, raw_bytes)
        resolved_ct = content_type or "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        segments = _extract_docx_segments(clean_name, raw_bytes)
        resolved_ct = content_type or "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    combined_text = "\n".join(f"[{seg.source_ref}] {seg.text}" for seg in segments)
    return ParsedAttachment(
        filename=clean_name,
        extension=ext,
        content_type=resolved_ct,
        byte_size=len(raw_bytes),
        file_sha256=file_sha256,
        segments=segments,
        combined_text=combined_text,
    )


def ingest_attachment_and_extract_offer(
    *,
    filename: str,
    raw_bytes: bytes,
    content_type: str | None = None,
    expected_currency: str | None = None,
    provider: Any | None = None,
) -> tuple[ParsedAttachment, CommercialOfferExtraction]:
    """Parse PDF/XLSX/DOCX attachment and run the full 5-stage hybrid extraction pipeline."""
    parsed = parse_offer_attachment(filename=filename, raw_bytes=raw_bytes, content_type=content_type)
    if not parsed.segments:
        extraction = extract_offer_hybrid(
            [{"id": f"{parsed.filename}#empty", "content": ""}],
            expected_currency=expected_currency,
            provider=provider,
        )
        return parsed, extraction

    messages = [{"id": seg.source_ref, "content": seg.text} for seg in parsed.segments]
    extraction = extract_offer_hybrid(
        messages,
        expected_currency=expected_currency,
        provider=provider,
        context={"source_file": parsed.filename, "file_sha256": parsed.file_sha256},
    )
    return parsed, extraction
