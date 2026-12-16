"""The metrics glossary as data, and the glossary doc generated from it.

``glossary.toml`` (next to this module) is the one source: beginner mode reads
its plain-language definitions, and ``docs/metrics-glossary.md`` is written
from it. After editing the TOML, regenerate the doc with
``uv run python -m weekly_close.report.glossary``; a test fails while the two
differ.
"""
from __future__ import annotations

import argparse
import sys
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path
from collections.abc import Sequence

DOC_PATH = Path(__file__).resolve().parents[3] / "docs" / "metrics-glossary.md"
_GENERATED_NOTE = (
    "<!-- Generated from src/weekly_close/report/glossary.toml by "
    "`uv run python -m weekly_close.report.glossary`. Edit the TOML, not this file. -->"
)


@dataclass(frozen=True)
class Term:
    key: str
    name: str
    meaning: str
    keep_in_mind: str = ""
    plain: str = ""


@dataclass(frozen=True)
class Section:
    name: str
    intro: str = ""
    text: str = ""
    terms: tuple[Term, ...] = ()


@dataclass(frozen=True)
class Glossary:
    title: str
    intro: str
    note: str
    sections: tuple[Section, ...] = ()
    terms: dict[str, Term] = field(default_factory=dict)

    def __getitem__(self, key: str) -> Term:
        return self.terms[key]

    def __contains__(self, key: object) -> bool:
        return key in self.terms


def parse_glossary(text: str) -> Glossary:
    data = tomllib.loads(text)
    sections = []
    terms: dict[str, Term] = {}
    for raw in data.get("section", []):
        section_terms = []
        for item in raw.get("term", []):
            term = Term(
                key=item["key"],
                name=item["name"],
                meaning=item["meaning"],
                keep_in_mind=item.get("keep_in_mind", ""),
                plain=item.get("plain", ""),
            )
            if term.key in terms:
                raise ValueError(f"glossary key used twice: {term.key}")
            terms[term.key] = term
            section_terms.append(term)
        sections.append(
            Section(
                name=raw["name"],
                intro=raw.get("intro", ""),
                text=raw.get("text", ""),
                terms=tuple(section_terms),
            )
        )
    return Glossary(
        title=data["title"],
        intro=data["intro"],
        note=data["note"],
        sections=tuple(sections),
        terms=terms,
    )


@lru_cache(maxsize=1)
def load_glossary() -> Glossary:
    """The packaged glossary (read once)."""
    text = resources.files("weekly_close.report").joinpath("glossary.toml").read_text(encoding="utf-8")
    return parse_glossary(text)


def render_glossary_markdown(glossary: Glossary | None = None) -> str:
    """The glossary doc: one table per section, a "Keep in mind" column where used."""
    glossary = glossary or load_glossary()
    lines = [f"# {glossary.title}", "", _GENERATED_NOTE, "", glossary.intro, "", f"> {glossary.note}"]
    for section in glossary.sections:
        lines += ["", f"## {section.name}", ""]
        if section.intro:
            lines += [section.intro, ""]
        if section.text:
            lines.append(section.text)
        if not section.terms:
            continue
        with_notes = any(term.keep_in_mind for term in section.terms)
        if with_notes:
            lines += ["| Term | Meaning | Keep in mind |", "|------|---------|--------------|"]
        else:
            lines += ["| Term | Meaning |", "|------|---------|"]
        for term in section.terms:
            cells = [f"**{term.name}**", term.meaning] + ([term.keep_in_mind] if with_notes else [])
            lines.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m weekly_close.report.glossary",
        description="Write docs/metrics-glossary.md from glossary.toml.",
    )
    parser.add_argument("--check", action="store_true", help="only report whether the doc is up to date")
    args = parser.parse_args(argv)
    text = render_glossary_markdown()
    if args.check:
        current = DOC_PATH.read_text(encoding="utf-8") if DOC_PATH.is_file() else ""
        if current != text:
            print(f"{DOC_PATH} is out of date; run python -m weekly_close.report.glossary", file=sys.stderr)
            return 1
        return 0
    DOC_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(DOC_PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
