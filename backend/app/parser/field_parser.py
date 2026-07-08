"""
Layer 2 of extraction: turn raw page text into the structured fields
(Part Number, CARDONE, OE Manufacturer, etc).

Approach: label-anchored line parsing. These spec sheets are computer-
generated with a consistent layout, so each field appears as
"Label: Value" or "Label    Value" on its own line (or the value is on
the next line). We build one regex per known label and scan line by
line. This is far more reliable than trying to guess column positions.

If you get real sample PDFs, drop 3-5 of their raw_text dumps in here
as fixtures and adjust the LABEL_PATTERNS regexes to match exactly —
label wording/punctuation varies slightly between spec-sheet vendors.
"""

import re

# Order matters only for readability; matching is done independently per field.
# Each pattern captures the value after the label, up to end of line, ignoring
# a trailing colon/dash separator and extra whitespace.
LABEL_PATTERNS: dict[str, str] = {
    "part_number":            r"Part\s*Number\s*[:\-]?\s*(.+)",
    "cardone":                r"CARDONE\s*[:\-]?\s*(.+)",
    "oe_manufacturer":        r"OE\s*Manufacturer\s*[:\-]?\s*(.+)",
    "bleeder_side":           r"Bleeder\s*Side\s*[:\-]?\s*(.+)",
    "casting_number":         r"(?<!Bracket\s)Casting\s*#\s*[:\-]?\s*(.+)",
    "casting_material":       r"Casting\s*Material\s*[:\-]?\s*(.+)",
    "bracket_casting_number": r"Bracket\s*Casting\s*#\s*[:\-]?\s*(.+)",
    "bbb_nugeon":             r"BBB\s*/\s*Nugeon\s*[:\-]?\s*(.+)",
    "piston_dia":             r"Piston\s*Dia\.?\s*[:\-]?\s*(.+)",
    "piston_material":        r"Piston\s*Material\s*[:\-]?\s*(.+)",
    "inlet":                  r"Inlet\s*[:\-]?\s*(.+)",
    "bleeder":                r"(?<!\S\s)Bleeder\s*[:\-]?\s*(.+)",  # avoid re-matching "Bleeder Side"
}

# Fields whose value legitimately can be blank/short — don't penalize confidence for these
OPTIONAL_FIELDS = {"bracket_casting_number", "bbb_nugeon", "notes"}

SECTION_HEADERS = ["Application", "Notes"]


class FieldParseResult:
    def __init__(self):
        self.fields: dict[str, str] = {}
        self.application_lines: list[str] = []
        self.notes: str = ""
        self.field_confidence: dict[str, float] = {}


def parse_fields(raw_text: str) -> FieldParseResult:
    result = FieldParseResult()
    lines = [l.strip() for l in raw_text.splitlines() if l.strip()]

    section = None  # None | "application" | "notes"
    notes_lines: list[str] = []

    for line in lines:
        if re.match(r"^Application\b", line, re.IGNORECASE):
            section = "application"
            # handle "Application:" possibly followed by inline first entry
            remainder = re.sub(r"^Application\s*[:\-]?\s*", "", line, flags=re.IGNORECASE)
            if remainder:
                result.application_lines.append(remainder)
            continue

        if re.match(r"^Notes\b", line, re.IGNORECASE):
            section = "notes"
            remainder = re.sub(r"^Notes\s*[:\-]?\s*", "", line, flags=re.IGNORECASE)
            if remainder:
                notes_lines.append(remainder)
            continue

        if section == "application":
            result.application_lines.append(line)
            continue

        if section == "notes":
            notes_lines.append(line)
            continue

        # Top-of-sheet spec fields — try each label pattern
        matched = False
        for field_name, pattern in LABEL_PATTERNS.items():
            if field_name in result.fields:
                continue  # already found, first match wins
            m = re.match(pattern, line, re.IGNORECASE)
            if m:
                value = m.group(1).strip(" \t:-")
                if value:
                    result.fields[field_name] = value
                    result.field_confidence[field_name] = 1.0
                    matched = True
                    break
        # unmatched lines before any section are ignored (headers, page numbers, etc.)

    result.notes = "\n".join(notes_lines).strip()

    # Fill in confidence = 0 for any known field that wasn't found at all,
    # unless it's an optional field
    for field_name in LABEL_PATTERNS:
        if field_name not in result.fields and field_name not in OPTIONAL_FIELDS:
            result.field_confidence[field_name] = 0.0

    return result


def compute_overall_confidence(field_confidence: dict[str, float]) -> float:
    if not field_confidence:
        return 0.0
    return round(sum(field_confidence.values()) / len(field_confidence), 3)
