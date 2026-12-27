"""The policy wording and the claims manual, split into numbered sections."""

import re

from backend.db import DATA
from backend.models import DocumentContents, SearchHit, Section, SectionTitle

DOCUMENTS = {
    "policy-wording": ("Policy wording", "policy_wording.md"),
    "claims-manual": ("Claims manual", "claims_manual.md"),
}
HEADING = re.compile(r"## (\d+)\. (.+)")
MAX_LINES = 3


def split(document_id: str) -> list[Section]:
    """Split a document at its `## N.` headings; the text before section 1 is 0."""
    title, filename = DOCUMENTS[document_id]
    text = (DATA / filename).read_text(encoding="utf-8")
    sections = []
    for part in re.split(r"^(?=## )", text, flags=re.MULTILINE):
        match = HEADING.match(part)
        number, name = match.groups() if match else ("0", "About this document")
        sections.append(
            Section(
                document_id=document_id,
                document_title=title,
                section=number,
                title=name,
                text=part,
            )
        )
    return sections


def contents(document_id: str) -> DocumentContents:
    """List a document's sections by number and title."""
    return DocumentContents(
        document_id=document_id,
        title=DOCUMENTS[document_id][0],
        sections=[
            SectionTitle(section=s.section, title=s.title) for s in split(document_id)
        ],
    )


def find(document_id: str, number: str) -> Section | None:
    """Find one section of a document, or None."""
    if document_id not in DOCUMENTS:
        return None
    return next((s for s in split(document_id) if s.section == number), None)


def search(query: str) -> list[SearchHit]:
    """Find the sections that contain every word of the query, with matching lines."""
    words = query.lower().split()
    hits = []
    for document_id in DOCUMENTS:
        for section in split(document_id):
            text = section.text.lower()
            if not all(word in text for word in words):
                continue
            lines = [
                line.strip()
                for line in section.text.splitlines()
                if any(word in line.lower() for word in words)
            ]
            hits.append(
                SearchHit(
                    document_id=document_id,
                    document_title=section.document_title,
                    section=section.section,
                    title=section.title,
                    lines=lines[:MAX_LINES],
                )
            )
    return hits
