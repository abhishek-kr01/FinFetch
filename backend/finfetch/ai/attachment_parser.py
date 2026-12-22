"""Bounded local fixture parsing. Executed in a separate, short-lived process."""

import base64
import csv
import io
import json
import posixpath
import re
import sys
import warnings
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import PurePosixPath
from typing import Any
from zipfile import ZipFile

from defusedxml import ElementTree  # type: ignore[import-untyped]
from openpyxl import load_workbook  # type: ignore[import-untyped]
from openpyxl.utils.cell import (  # type: ignore[import-untyped]
    column_index_from_string,
    get_column_letter,
    range_boundaries,
)
from PIL import Image
from pypdf import PdfReader, PdfWriter, apply_configuration
from pypdf.generic import DictionaryObject

MAX_FILE = 3 * 1024 * 1024
MAX_ROWS = 1000
MAX_COLS = 50
MAX_CELLS = 10_000
MAX_SELECTION = 400
MAX_PAGES = 100
MAX_SELECTED_PAGES = 20
MAX_TEXT = 65_536
MAX_PIXELS = 4_000_000
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_PART_BYTES = 3 * 1024 * 1024


class Rejected(ValueError):
    pass


def text_value(value: str) -> str:
    if len(value) > MAX_TEXT or any(
        ord(char) < 32 and char not in "\t\n\r" for char in value
    ):
        raise Rejected("Text is unreadable or exceeds the processing limit.")
    return value


def office_archive(raw: bytes, kind: str) -> ZipFile:
    archive = ZipFile(io.BytesIO(raw))
    entries = archive.infolist()
    names = {entry.filename for entry in entries}
    required = "xl/workbook.xml" if kind == "xlsx" else "word/document.xml"
    if (
        len(entries) > 200
        or len(names) != len(entries)
        or required not in names
        or "[Content_Types].xml" not in names
        or sum(item.file_size for item in entries) > MAX_ARCHIVE
    ):
        raise Rejected("Invalid or over-limit Office document.")
    for entry in entries:
        path = PurePosixPath(entry.filename)
        lower = entry.filename.lower()
        if (
            entry.flag_bits & 1
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in entry.filename
            or entry.file_size > 4 * 1024 * 1024
            or (
                entry.file_size > 64 * 1024
                and entry.file_size > max(entry.compress_size, 1) * 150
            )
            or any(
                token in lower
                for token in (
                    "vbaproject",
                    "activex",
                    "externallinks",
                    "embeddings/",
                    "oleobject",
                    "customui",
                )
            )
        ):
            raise Rejected("Unsafe or over-limit Office document.")
        if lower.endswith((".xml", ".rels")):
            root = ElementTree.fromstring(archive.read(entry))
            if lower.startswith("xl/worksheets/") and lower.endswith(".xml"):
                for node in root.iter():
                    tag = node.tag.rsplit("}", 1)[-1]
                    if tag == "row" and int(node.attrib.get("r", "1")) > MAX_ROWS:
                        raise Rejected("Spreadsheet exceeds the row limit.")
                    if tag == "c":
                        address = re.fullmatch(
                            r"([A-Z]{1,3})([1-9][0-9]{0,6})", node.attrib.get("r", "")
                        )
                        if (
                            not address
                            or column_index_from_string(address[1]) > MAX_COLS
                            or int(address[2]) > MAX_ROWS
                        ):
                            raise Rejected("Invalid or over-limit spreadsheet cell.")
            if lower.endswith(".rels") and any(
                node.attrib.get("TargetMode", "").lower() == "external"
                for node in root.iter()
            ):
                raise Rejected("External Office references are unavailable.")
    return archive


def pdf_reader(raw: bytes) -> PdfReader:
    if not raw.startswith(b"%PDF-") or not raw.rstrip().endswith(b"%%EOF"):
        raise Rejected("Invalid PDF signature.")
    reader = PdfReader(
        io.BytesIO(raw),
        strict=True,
        root_object_recovery_limit=100,
        xref_stream_maximum_entries=50_000,
        xref_rebuild_maximum_entries=50_000,
    )
    if reader.is_encrypted:
        raise Rejected("Upload an unlocked PDF.")
    root = reader.trailer["/Root"]
    if not isinstance(root, DictionaryObject) or any(
        key in root for key in ("/OpenAction", "/AA", "/Names", "/AcroForm", "/AF")
    ):
        raise Rejected("PDF active content is unavailable.")
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        raise Rejected("Choose a smaller PDF (up to 100 pages for validation).")
    for page in reader.pages:
        if any(key in page for key in ("/AA", "/Annots", "/AF")):
            raise Rejected("PDF annotations or active content are unavailable.")
    return reader


def image_data(raw: bytes, kind: str) -> tuple[bytes, int, int]:
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    expected = "PNG" if kind == "png" else "JPEG"
    with Image.open(io.BytesIO(raw), formats=[expected]) as source:
        if source.format != expected or source.width * source.height > MAX_PIXELS:
            raise Rejected("Image type or dimensions exceed the supported limit.")
        if getattr(source, "n_frames", 1) != 1:
            raise Rejected("Use a single-frame image.")
        source.verify()
    with Image.open(io.BytesIO(raw), formats=[expected]) as source:
        cleaned = source.convert("RGB")
        cleaned.info.clear()
        target = io.BytesIO()
        cleaned.save(target, format=expected)
        data = target.getvalue()
        if len(data) > MAX_FILE:
            raise Rejected("Choose a smaller image.")
        return data, source.width, source.height


def cells(raw: bytes, kind: str) -> dict[str, list[list[Any]]]:
    sheets: dict[str, list[list[Any]]]
    if kind == "csv":
        text = text_value(raw.decode("utf-8-sig", errors="strict"))
        data = list(csv.reader(io.StringIO(text), strict=True))
        sheets = {"CSV": data}
    else:
        with office_archive(raw, kind) as archive:
            exact = workbook_numbers(archive)
            workbook = load_workbook(
                io.BytesIO(raw), read_only=True, data_only=False, keep_links=False
            )
            try:
                if not 1 <= len(workbook.sheetnames) <= 10:
                    raise Rejected("Choose a workbook with up to 10 sheets.")
                sheets = {}
                for sheet in workbook.worksheets:
                    if sheet.title not in exact:
                        raise Rejected("Sheet identity could not be validated.")
                    # Ignore untrusted worksheet dimensions. Bound rows and columns.
                    sheet.reset_dimensions()
                    rows = []
                    for index, row in enumerate(sheet.iter_rows()):
                        if index >= MAX_ROWS or len(row) > MAX_COLS:
                            raise Rejected(
                                "Spreadsheet exceeds the row or column limit."
                            )
                        values: list[Any] = []
                        for cell in row:
                            if cell.data_type == "f":
                                values.append(None)
                            elif cell.data_type == "n" and cell.value is not None:
                                # Preserve the original decimal lexical value
                                # without rounding through a Python float.
                                token = exact[sheet.title].get(cell.coordinate)
                                if token is None:
                                    raise Rejected(
                                        "A numeric cell has no source value."
                                    )
                                values.append(token)
                            else:
                                values.append(cell.value)
                        rows.append(values)
                    sheets[sheet.title] = rows
            finally:
                workbook.close()
    count = 0
    for rows in sheets.values():
        for row in rows:
            if len(row) > MAX_COLS or len(rows) > MAX_ROWS:
                raise Rejected("Spreadsheet exceeds the row or column limit.")
            count += len(row)
            for value in row:
                if isinstance(value, str) and len(text_value(value)) > 1000:
                    raise Rejected("Spreadsheet cell text exceeds the limit.")
    if count > MAX_CELLS or not count:
        raise Rejected("Spreadsheet is empty or exceeds the cell limit.")
    return sheets


def workbook_numbers(archive: ZipFile) -> dict[str, dict[str, str]]:
    """Resolve validated worksheet identities and original numeric cell tokens."""
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    relation_id = (
        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    )
    workbook = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    relationships = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {node.attrib["Id"]: node.attrib["Target"] for node in relationships}
    result: dict[str, dict[str, str]] = {}
    for sheet in workbook.iter(namespace + "sheet"):
        target = targets[sheet.attrib[relation_id]]
        path = posixpath.normpath(
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.join("xl", target)
        )
        if not path.startswith("xl/worksheets/") or not path.endswith(".xml"):
            raise Rejected("Unsupported worksheet location.")
        root = ElementTree.fromstring(archive.read(path))
        numbers = {}
        for cell in root.iter(namespace + "c"):
            value = cell.find(namespace + "v")
            if (
                cell.attrib.get("t", "n") == "n"
                and cell.find(namespace + "f") is None
                and value is not None
                and value.text is not None
            ):
                numbers[cell.attrib["r"]] = value.text
        result[sheet.attrib["name"]] = numbers
    return result


def dimensions(rows: list[list[Any]]) -> tuple[int, int]:
    return len(rows), max((len(row) for row in rows), default=0)


def decimal_value(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return None
    token = str(value).strip()
    if not re.fullmatch(
        r"[+-]?[0-9]{1,16}(?:\.[0-9]{1,12})?(?:[eE][+-]?[0-9]{1,2})?", token
    ):
        return None
    try:
        number = Decimal(token)
        exponent = number.as_tuple().exponent
        if not isinstance(exponent, int) or number.adjusted() > 15 or exponent < -12:
            return None
        return number
    except InvalidOperation:
        return None


def selected_table(
    rows: list[list[Any]], scope: str, figures: list[dict[str, Any]] | None = None
) -> tuple[str, str]:
    left, top, right, bottom = range_boundaries(scope)
    height, width = dimensions(rows)
    if not (1 <= top <= bottom <= height and 1 <= left <= right <= width):
        raise Rejected("Select a range within the sheet.")
    if (bottom - top + 1) * (right - left + 1) > MAX_SELECTION:
        raise Rejected("Select at most 400 cells.")
    result = []
    projection = []
    for column in range(left, right + 1):
        amounts = []
        coordinates = []
        for row_number in range(top, bottom + 1):
            row = rows[row_number - 1]
            value = row[column - 1] if column <= len(row) else None
            coordinate = f"{get_column_letter(column)}{row_number}"
            if value is not None:
                projection.append(f"{coordinate}: {value}")
            amount = decimal_value(value)
            if amount is not None:
                amounts.append(amount)
                coordinates.append(coordinate)
        if amounts:
            with localcontext() as context:
                context.prec = 48
                total = sum(amounts, Decimal(0))
            result.append(
                f"Column {get_column_letter(column)}: sum {format(total, 'f')} ({len(amounts)} numeric cells)."
            )
            if figures is not None:
                figures.append(
                    {
                        "label": f"Column {get_column_letter(column)} total",
                        "value": format(total, "f"),
                        "cells": coordinates,
                    }
                )
    source = "\n".join(projection)
    if len(source.encode("utf-8")) > 16_384:
        raise Rejected("Choose a smaller cell range.")
    summary = "\n".join(result) or "No supported numeric cells in the selected range."
    return (
        summary
        + "\nBlank, formula, non-numeric and out-of-precision cells are excluded. Units and currency are unverified.",
        source,
    )


def document_text(raw: bytes, kind: str) -> str:
    if kind == "txt":
        return text_value(raw.decode("utf-8-sig", errors="strict"))
    with office_archive(raw, kind) as archive:
        root = ElementTree.fromstring(archive.read("word/document.xml"))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        if root.tag != ns + "document":
            raise Rejected("Invalid Word document.")
        paragraphs = []
        for paragraph in root.iter(ns + "p"):
            paragraphs.append(
                "".join(node.text or "" for node in paragraph.iter(ns + "t"))
            )
        return text_value("\n".join(paragraphs))


def parse(raw: bytes, kind: str, selection: dict[str, Any] | None) -> dict[str, Any]:
    if not 0 < len(raw) <= MAX_FILE:
        raise Rejected("Choose a file up to 3 MiB.")
    if kind in ("csv", "txt") and raw.startswith(
        (b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8")
    ):
        raise Rejected("The file signature does not match the selected format.")
    if kind == "pdf":
        reader = pdf_reader(raw)
        if selection is None:
            return {"details": {"pages": len(reader.pages)}}
        start, end = selection["page_from"], selection["page_to"]
        if (
            not 1 <= start <= end <= len(reader.pages)
            or end - start + 1 > MAX_SELECTED_PAGES
        ):
            raise Rejected("Choose a valid range of up to 20 PDF pages.")
        writer = PdfWriter()
        extracts = []
        extracted_pages = []
        for index in range(start - 1, end):
            page = reader.pages[index]
            writer.add_page(page)
            snippet = text_value(page.extract_text() or "")
            if snippet:
                extracts.append(f"Page {index + 1}: {snippet}")
                if len("\n".join(extracts[:-1])) + len(f"Page {index + 1}: ") < 499:
                    extracted_pages.append(index + 1)
        target = io.BytesIO()
        writer.write(target)
        media = target.getvalue()
        if len(media) > MAX_PART_BYTES:
            raise Rejected("Choose fewer PDF pages.")
        text = "\n".join(extracts)
        preview = text[:500] + ("… (excerpt)" if len(text) > 500 else "")
        return {
            "summary": f"Selected PDF pages {start}-{end}. "
            + (
                f"Extracted text preview:\n{preview}"
                if text
                else "No extractable text. Visual analysis requires authorized Gemini inference."
            ),
            "mime": "application/pdf",
            "extracted_pages": extracted_pages,
            "media": base64.b64encode(media).decode(),
        }
    if kind in ("png", "jpg"):
        media, width, height = image_data(raw, kind)
        if selection is None:
            return {
                "details": {"width": width, "height": height},
                "media": base64.b64encode(media).decode(),
            }
        return {
            "summary": f"Validated image ({width} x {height} pixels). Chart values and visual interpretation require authorized Gemini inference.",
            "mime": "image/png" if kind == "png" else "image/jpeg",
            "media": base64.b64encode(media).decode(),
        }
    if kind in ("csv", "xlsx"):
        sheets = cells(raw, kind)
        if selection is None:
            return {
                "details": {
                    "sheets": [
                        {
                            "name": name,
                            "rows": dimensions(rows)[0],
                            "columns": dimensions(rows)[1],
                        }
                        for name, rows in sheets.items()
                        if all(dimensions(rows))
                    ]
                }
            }
        name, scope = selection["sheet"], selection["cell_range"]
        if name not in sheets:
            raise Rejected("Choose an available sheet.")
        figures: list[dict[str, Any]] = []
        summary, projection = selected_table(sheets[name], scope, figures)
        return {
            "summary": f"Sheet {name}, cells {scope}.\n{summary}",
            "text": projection,
            "figures": figures,
        }
    if kind not in ("txt", "docx"):
        raise Rejected("Unsupported file format.")
    text = document_text(raw, kind)
    if not text.strip():
        raise Rejected("The document contains no readable text.")
    if selection is None:
        return {"details": {"lines": len(text.splitlines())}}
    if len(text.encode("utf-8")) > 16_384:
        raise Rejected("Choose a smaller text document.")
    excerpt = text[:500] + ("… (excerpt)" if len(text) > 500 else "")
    return {
        "summary": f"Text preview (lines 1-{len(excerpt.splitlines())}):\n{excerpt}",
        "text": text,
        "excerpt_lines": len(excerpt.splitlines()),
    }


def main() -> None:
    # On Unix, enforce an additional process resource budget. The parent also
    # enforces a wall deadline and kills the child on timeout/cancellation.
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    try:
        request = json.loads(sys.stdin.buffer.read(5 * 1024**2))
        with apply_configuration(
            maximum_declared_stream_length=4 * 1024**2,
            zlib_maximum_output_length=16 * 1024**2,
            lzw_maximum_output_length=16 * 1024**2,
            image_maximum_buffer_size=16 * 1024**2,
            page_tree_maximum_page_entries=MAX_PAGES,
        ):
            result = parse(
                base64.b64decode(request["data"], validate=True),
                request["kind"],
                request["selection"],
            )
        print(json.dumps(result, ensure_ascii=True))
    except Rejected as exc:
        print(json.dumps({"error": str(exc)}))
    except Exception:
        # Never return parser diagnostics; they can contain supplied content.
        print(json.dumps({"error": "File is corrupt, encrypted or unreadable."}))


if __name__ == "__main__":
    main()
