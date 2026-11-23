"""The policy wording and the claims manual, section by section."""

import re
from typing import Literal

from backend import db

Document = Literal["wording", "manual"]
DOCUMENTS: dict[str, tuple[str, str]] = {
    "wording": ("Policy wording", "policy_wording.md"),
    "manual": ("Claims manual", "claims_manual.md"),
}
HEADING = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
NOTE = re.compile(r"^\*\*(.+?)\.\*\*", re.MULTILINE)


def sections(document: str) -> dict[int, tuple[str, str]]:
    """Split a document at its numbered headings: each section's title and text."""
    text = (db.DATA / DOCUMENTS[document][1]).read_text(encoding="utf-8")
    parts = HEADING.split(text)
    return {
        int(number): (title, body.strip())
        for number, title, body in zip(
            parts[1::3], parts[2::3], parts[3::3], strict=True
        )
    }


def title(document: str, number: int, heading: str) -> str:
    """A section's full title, such as "Claims manual, section 9: Repeat claims"."""
    return f"{DOCUMENTS[document][0]}, section {number}: {heading}"


def contents() -> str:
    """The contents of both documents: each section, and the notes named in it."""
    lines = [
        "## What you can look up",
        "",
        "Read a section with `read_section`, giving the document and the section"
        " number. Notes named in brackets are inside that section.",
    ]
    for document, (name, _) in DOCUMENTS.items():
        lines += ["", f"### {name} (`{document}`)", ""]
        for number, (heading, body) in sections(document).items():
            notes = NOTE.findall(body)
            named = f" ({', '.join(notes)})" if notes else ""
            lines.append(f"- Section {number}: {heading}{named}")
    return "\n".join(lines) + "\n"
