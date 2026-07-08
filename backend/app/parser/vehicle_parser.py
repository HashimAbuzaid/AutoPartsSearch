"""
Layer 3 of extraction: parse Application section lines like

    "Acura RDX 2007 2012"
    "Honda Accord Crosstour 2010 2011"
    "Honda CR-V 2007 2011"

into (make, model, year_start, year_end).

Pattern: the line ends with either one year (single-year application) or
two years separated by whitespace/dash. Everything before the year(s) is
"Make Model" — the first word is the make, the rest is the model. This
works for multi-word models like "Accord Crosstour" and "CR-V".

Known makes list is used to correctly split Make vs Model when the make
itself could be ambiguous (rare, but e.g. avoids "Land" "Rover" issues).
Extend KNOWN_MAKES as your PDF library grows.
"""

import re

KNOWN_MAKES = [
    "Acura", "Audi", "BMW", "Buick", "Cadillac", "Chevrolet", "Chrysler",
    "Dodge", "Ford", "GMC", "Honda", "Hyundai", "Infiniti", "Isuzu",
    "Jeep", "Kia", "Land Rover", "Lexus", "Lincoln", "Mazda",
    "Mercedes-Benz", "Mercury", "Mini", "Mitsubishi", "Nissan",
    "Oldsmobile", "Plymouth", "Pontiac", "Porsche", "Ram", "Saab",
    "Saturn", "Scion", "Subaru", "Suzuki", "Toyota", "Volkswagen", "Volvo",
]
# sort longest-first so "Land Rover" matches before a bare "Land"
_MAKES_SORTED = sorted(KNOWN_MAKES, key=len, reverse=True)

YEAR_PATTERN = re.compile(r"((?:19|20)\d{2})\s*[-–]?\s*((?:19|20)\d{2})?\s*$")


class ParsedApplication:
    def __init__(self, make: str, model: str, year_start: int, year_end: int, raw_line: str):
        self.make = make
        self.model = model
        self.year_start = year_start
        self.year_end = year_end
        self.raw_line = raw_line


def parse_application_line(line: str) -> ParsedApplication | None:
    line = line.strip().rstrip(";").strip()
    if not line:
        return None

    year_match = YEAR_PATTERN.search(line)
    if not year_match:
        return None  # doesn't end in a year -> not a valid application line, skip/flag

    year_start = int(year_match.group(1))
    year_end = int(year_match.group(2)) if year_match.group(2) else year_start
    make_model_text = line[: year_match.start()].strip()

    if not make_model_text:
        return None

    make, model = _split_make_model(make_model_text)
    if not make or not model:
        return None

    return ParsedApplication(make, model, year_start, year_end, line)


def _split_make_model(text: str) -> tuple[str, str]:
    for make in _MAKES_SORTED:
        if text.lower().startswith(make.lower() + " "):
            model = text[len(make):].strip()
            return make, model
    # Fallback: unknown make -> first word is make, rest is model
    parts = text.split(" ", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return "", ""


def parse_application_lines(lines: list[str]) -> tuple[list[ParsedApplication], list[str]]:
    """Returns (parsed_applications, lines_that_failed_to_parse)."""
    # Applications are often semicolon-separated on one physical line too
    flattened: list[str] = []
    for line in lines:
        flattened.extend([p.strip() for p in line.split(";") if p.strip()])

    parsed = []
    failed = []
    for line in flattened:
        result = parse_application_line(line)
        if result:
            parsed.append(result)
        else:
            failed.append(line)
    return parsed, failed
