"""The claim agent's configuration and the improver's recipe, kept in versions.

The current version of the configuration is the newest one that was kept. The
current recipe is the newest one. Each version's diff from the one before is
worked out with difflib, as in labs/week2day5.ipynb.
"""

import difflib
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, Table, func, select

from backend import db, documents

CONTEXT = 3


def diff(old: str, new: str) -> list[dict[str, Any]]:
    """The lines that changed from old to new, with a few unchanged lines around
    each change and a gap for the unchanged lines left out between them."""
    before, after = old.splitlines(), new.splitlines()
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    if matcher.ratio() == 1:
        return []
    lines: list[dict[str, Any]] = []
    shown = 0
    for group in matcher.get_grouped_opcodes(CONTEXT):
        if group[0][1] > shown:
            lines.append({"kind": "gap", "lines": group[0][1] - shown})
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                lines += [
                    {"kind": "same", "old": i + 1, "new": j + 1, "text": before[i]}
                    for i, j in zip(range(i1, i2), range(j1, j2), strict=True)
                ]
                continue
            lines += [
                {"kind": "removed", "old": i + 1, "new": None, "text": before[i]}
                for i in range(i1, i2)
            ]
            lines += [
                {"kind": "added", "old": None, "new": j + 1, "text": after[j]}
                for j in range(j1, j2)
            ]
        shown = group[-1][2]
    if shown < len(before):
        lines.append({"kind": "gap", "lines": len(before) - shown})
    return lines


def handler_names(connection: Connection) -> dict[str, str]:
    rows = connection.execute(select(db.handlers.c.handler_id, db.handlers.c.record))
    return {handler_id: record["name"] for handler_id, record in rows}


def current_number(connection: Connection) -> int:
    """The current version of the configuration: the newest one kept."""
    versions = db.config_versions.c
    return connection.execute(
        select(func.max(versions.number)).where(versions.kept.is_(True))
    ).scalar_one()


def find(connection: Connection, table: Table, number: int) -> dict[str, Any]:
    """One version of the configuration or the recipe, or answer 404."""
    row = connection.execute(select(table).where(table.c.number == number))
    found = row.mappings().first()
    if found is None:
        raise HTTPException(404, f"Version {number} not found")
    return dict(found)


def next_number(connection: Connection, table: Table) -> int:
    """The number the next version of the configuration or the recipe takes."""
    newest = connection.execute(select(func.max(table.c.number))).scalar_one()
    return (newest or 0) + 1


def for_the_agent(connection: Connection, number: int) -> dict[str, Any]:
    """A version as the claim agent receives it: its instructions, ending with the
    contents of the wording and the manual, its model and its reasoning effort."""
    version = find(connection, db.config_versions, number)
    return {
        "number": number,
        "model": version["model"],
        "reasoning_effort": version["reasoning_effort"],
        "instructions": version["instructions"] + documents.contents(),
    }


def configurations(
    connection: Connection, scores: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Every version of the configuration, newest first, with who proposed and
    approved it, the number of the round it came from, its scores and what it
    changed from the version before."""
    rows = connection.execute(
        select(db.config_versions).order_by(db.config_versions.c.number)
    ).mappings()
    names = handler_names(connection)
    round_numbers = dict(
        connection.execute(select(db.rounds.c.round_id, db.rounds.c.number)).all()
    )
    current = current_number(connection)
    by_number: dict[int, dict[str, Any]] = {}
    listed = []
    for version in map(dict, rows):
        by_number[version["number"]] = version
        before = by_number.get(version["based_on"])
        listed.append(
            version
            | {
                "approved_by": names.get(version["approved_by"] or ""),
                "round_number": round_numbers.get(version["round_id"]),
                "current": version["number"] == current,
                "scores": scores.get(version["number"]),
                "before": before
                and {
                    "number": before["number"],
                    "model": before["model"],
                    "reasoning_effort": before["reasoning_effort"],
                },
                "diff": diff(before["instructions"], version["instructions"])
                if before
                else [],
            }
        )
    return listed[::-1]


def recipes(connection: Connection) -> list[dict[str, Any]]:
    """Every version of the improver's recipe, newest first, with its diff."""
    rows = connection.execute(
        select(db.recipe_versions).order_by(db.recipe_versions.c.number)
    ).mappings()
    names = handler_names(connection)
    listed, before = [], None
    for version in map(dict, rows):
        listed.append(
            version
            | {
                "approved_by": names.get(version["approved_by"] or ""),
                "current": False,
                "diff": diff(before["recipe"], version["recipe"]) if before else [],
            }
        )
        before = version
    if listed:
        listed[-1]["current"] = True
    return listed[::-1]
