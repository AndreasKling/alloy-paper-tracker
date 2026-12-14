"""Search Crossref and append reviewed papers to a local Markdown report."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
import html
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode
from urllib.request import Request, urlopen


CROSSREF_WORKS = "https://api.crossref.org/v1/works"
DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s<>\"“”]+", re.IGNORECASE)
REPORT_DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s<>\"“”\[\]，。；）】]+", re.IGNORECASE)
TRACKER_MARK = re.compile(r"<!-- paper-tracker: ([a-f0-9]{64}) (doi|title) -->")


def single_line(value: str) -> str:
    return " ".join(value.split())


def normalize_doi(value: str) -> str:
    value = unquote(value.strip())
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
    if not DOI_PATTERN.fullmatch(value):
        raise ValueError(f"Invalid DOI: {value!r}")
    return value.casefold()


def title_author_key(title: str, author: str) -> str:
    def words(value: str) -> str:
        return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))

    normalized_title, normalized_author = words(title), words(author)
    if normalized_title and normalized_author:
        return sha256(f"{normalized_title}\n{normalized_author}".encode()).hexdigest()
    return ""


@dataclass(frozen=True)
class Paper:
    title: str
    first_author: str = ""
    doi: str = ""
    journal: str = ""
    published: str = ""
    note: str = ""

    @classmethod
    def from_json(cls, obj: object) -> Paper:
        if not isinstance(obj, dict):
            raise ValueError("Expected an object for each candidate")
        fields = {}
        for name in cls.__dataclass_fields__:
            value = obj.get(name, "")
            if not isinstance(value, str):
                raise ValueError(f"{name} must be text")
            fields[name] = single_line(value)
        if fields["doi"]:
            fields["doi"] = normalize_doi(fields["doi"])
        if not fields["title"] or not (fields["doi"] or title_author_key(fields["title"], fields["first_author"])):
            raise ValueError("A paper needs a title and either a DOI or a first author")
        return cls(**fields)


class PaperIndex:
    def __init__(self, report: str = ""):
        self.dois = set()
        self.titles = set()
        self.titles_without_doi = set()
        # Existing reports may use Markdown DOI links or plain DOI citations.
        for match in REPORT_DOI_PATTERN.finditer(report):
            doi = match[0].rstrip(".,;")
            while doi.endswith(")") and doi.count(")") > doi.count("("):
                doi = doi[:-1]
            try:
                self.dois.add(normalize_doi(doi))
            except ValueError:
                continue
        for key, kind in TRACKER_MARK.findall(report):
            self.titles.add(key)
            if kind == "title":
                self.titles_without_doi.add(key)

    def add(self, paper: Paper) -> bool:
        key = title_author_key(paper.title, paper.first_author)
        known_titles = self.titles_without_doi if paper.doi else self.titles
        if (paper.doi and paper.doi in self.dois) or (key and key in known_titles):
            return False
        if paper.doi:
            self.dois.add(paper.doi)
        if key:
            self.titles.add(key)
            if not paper.doi:
                self.titles_without_doi.add(key)
        return True


def crossref_paper(item: dict) -> Paper | None:
    titles = item.get("title") or []
    if not titles or not single_line(titles[0]):
        return None
    author = (item.get("author") or [{}])[0]
    author_name = " ".join(part for part in (author.get("given"), author.get("family")) if part)
    date_parts = (item.get("published", {}).get("date-parts") or [[]])[0]
    return Paper.from_json({
        "title": titles[0],
        "doi": item.get("DOI", ""),
        "first_author": author_name or author.get("name", ""),
        "journal": (item.get("container-title") or [""])[0],
        "published": "-".join(f"{part:02d}" for part in date_parts),
    })


def search(queries: list[str], start: date, end: date, limit: int, mailto: str) -> list[Paper]:
    result = []
    index = PaperIndex()
    for query in queries:
        params = {
            "query.bibliographic": query,
            "filter": f"type:journal-article,from-pub-date:{start},until-pub-date:{end}",
            "rows": limit,
            "select": "DOI,title,author,container-title,published",
        }
        if mailto:
            params["mailto"] = mailto
        request = Request(f"{CROSSREF_WORKS}?{urlencode(params)}", headers={
            "Accept": "application/json", "User-Agent": "alloy-paper-tracker/1.0",
        })
        with urlopen(request, timeout=30) as response:
            items = json.load(response)["message"]["items"]
        for item in items:
            paper = crossref_paper(item)
            if paper and index.add(paper):
                result.append(paper)
    return result


def read_candidates(path: Path) -> list[Paper]:
    papers = []
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if line.strip():
            try:
                papers.append(Paper.from_json(json.loads(line)))
            except ValueError as error:
                raise ValueError(f"{path} line {number}: {error}") from error
    return papers


def markdown_text(value: str) -> str:
    return re.sub(r"([\\`*_\[\]~])", r"\\\1", html.escape(value, quote=False))


def weekly_section(papers: list[Paper], week: date, empty_reason: str) -> str:
    lines = [f"## {week}｜文献周报", ""]
    if not papers:
        lines += [f"本期无新增文献。{markdown_text(empty_reason)}", ""]
    for paper in papers:
        lines.append(f"### {markdown_text(paper.title)}")
        key = title_author_key(paper.title, paper.first_author)
        if key:
            kind = "doi" if paper.doi else "title"
            lines.append(f"<!-- paper-tracker: {key} {kind} -->")
        lines.append("")
        for name, value in (("第一作者", paper.first_author), ("期刊", paper.journal), ("发表日期", paper.published)):
            if value:
                lines.append(f"- {name}：{markdown_text(value)}")
        if paper.doi:
            url = f"https://doi.org/{quote(paper.doi, safe='/')}"
            lines.append(f"- DOI：[{markdown_text(paper.doi)}]({url})")
        if paper.note:
            lines.append(f"- 复核备注：{markdown_text(paper.note)}")
        lines.append("")
    return "\n".join(lines) + "\n"


def append_plan(previous: bytes, papers: list[Paper], week: date, empty_reason: str) -> tuple[list[Paper], str]:
    report = previous.decode("utf-8-sig")
    index = PaperIndex(report)
    accepted = [paper for paper in papers if index.add(paper)]
    already_recorded = re.search(rf"^##\s+{week}(?:[\s｜|]|$)", report, re.MULTILINE)
    if not accepted and not (empty_reason and not papers and not already_recorded):
        return accepted, ""
    return accepted, weekly_section(accepted, week, empty_reason)


def append_report(path: Path, papers: list[Paper], week: date, empty_reason: str, dry_run: bool) -> int:
    if dry_run:
        previous = path.read_bytes() if path.exists() else b""
        accepted, section = append_plan(previous, papers, week, empty_reason)
        if section:
            print(section, end="")
        return len(accepted)

    lock = path.with_name(f".{path.name}.lock")
    try:
        with lock.open("x", encoding="utf-8") as stream:
            stream.write(f"{os.getpid()}\n")
    except FileExistsError as error:
        raise ValueError(f"Report is locked by another writer: {lock}") from error
    temporary = None
    try:
        previous = path.read_bytes() if path.exists() else b""
        accepted, section = append_plan(previous, papers, week, empty_reason)
        if not section:
            return 0
        newline = b"\r\n" if b"\r\n" in previous else b"\n"
        prefix = previous or "# 文献周报\n".encode("utf-8")
        separator = b"" if prefix.endswith(newline * 2) else newline if prefix.endswith(newline) else newline * 2
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".paper-tracker-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(prefix + separator + section.encode("utf-8").replace(b"\n", newline))
        if path.exists():
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
        return len(accepted)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        lock.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search_cmd = commands.add_parser("search", help="Write Crossref candidates as UTF-8 JSONL")
    search_cmd.add_argument("--query", action="append", required=True, help="Repeat for multiple search phrases")
    search_cmd.add_argument("--since", type=date.fromisoformat, required=True)
    search_cmd.add_argument("--until", type=date.fromisoformat, default=date.today())
    search_cmd.add_argument("--limit", type=int, default=20, help="Candidates per query, from 1 to 100")
    search_cmd.add_argument("--mailto", default="", help="Optional contact address sent only to Crossref")
    search_cmd.add_argument("-o", "--output", type=Path, help="Write to a new file, or to stdout if omitted")
    append_cmd = commands.add_parser("append", help="Append reviewed candidates to a local Markdown file")
    append_cmd.add_argument("--input", type=Path, required=True)
    append_cmd.add_argument("--report", type=Path, required=True)
    append_cmd.add_argument("--week", type=date.fromisoformat, required=True)
    append_cmd.add_argument("--empty-reason", default="", help="Record why there were no results when input is empty")
    append_cmd.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "search":
            if args.since > args.until or not 1 <= args.limit <= 100 or any(not q.strip() for q in args.query):
                parser.error("search requires nonempty queries, an ordered date range and 1 to 100 results per query")
            if args.output and args.output.exists():
                raise ValueError(f"Choose a new output file: {args.output}")
            papers = search(args.query, args.since, args.until, args.limit, args.mailto)
            payload = "".join(json.dumps(asdict(paper), ensure_ascii=False) + "\n" for paper in papers)
            if args.output:
                with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(payload)
            else:
                print(payload, end="")
            print(f"Candidates: {len(papers)}", file=sys.stderr)
        else:
            if args.input.resolve() == args.report.resolve():
                raise ValueError("Candidate and report paths must be different")
            papers = read_candidates(args.input)
            count = append_report(args.report, papers, args.week, single_line(args.empty_reason), args.dry_run)
            print(f"{'Preview' if args.dry_run else 'Done'}: {count} new papers, {len(papers) - count} duplicates", file=sys.stderr)
    except HTTPError as error:
        print(f"Crossref returned HTTP {error.code}. Try again later if rate limited.", file=sys.stderr)
        return 1
    except URLError as error:
        print(f"Cannot connect to Crossref: {error.reason}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
