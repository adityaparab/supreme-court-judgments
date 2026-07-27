"""Corpus inventory and profiling (issue #3).

Answers the two questions every downstream decision hangs on: the digital/scanned
split per era (sizes the OCR budget, issue #7) and headnote prevalence per era
(shapes the tier-1 golden set, issue #10). Output is deterministic by design so
re-runs are diffable: records sorted by path, no timestamps in artifacts.
"""

import hashlib
import json
import multiprocessing
import re
import statistics
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf

# A page with fewer extractable characters is treated as image-only. Old scanned
# judgments occasionally carry OCR cruft; 100 chars separates that from real text.
TEXTY_CHARS_PER_PAGE = 100
DIGITAL_MIN_TEXTY_RATIO = 0.9
SCANNED_MAX_TEXTY_RATIO = 0.1
HEADNOTE_PROBE_PAGES = 2
HEADNOTE_RE = re.compile(r"HEADNOTE|\bHeld\s*:|SYLLABUS", re.IGNORECASE)
FILENAME_RE = re.compile(
    r"^(?P<title>.+?)_on_(?P<day>\d{1,2})_(?P<month>[A-Za-z]+)_(?P<year>\d{4})(?:_(?P<n>\d+))?$"
)


def parse_filename(name: str) -> dict | None:
    """Parse Indian Kanoon-style names: Party_vs_Party_on_3_February_1972_1.PDF."""
    stem = re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE)
    m = FILENAME_RE.match(stem)
    if not m:
        return None
    title = m.group("title")
    petitioner, _, respondent = title.partition("_vs_")
    return {
        "petitioner": petitioner.replace("_", " ").strip() or None,
        "respondent": respondent.replace("_", " ").strip() or None,
        "day": int(m.group("day")),
        "month": m.group("month"),
        "year": int(m.group("year")),
        "suffix": int(m.group("n")) if m.group("n") else None,
    }


def classify_text_layer(page_chars: list[int]) -> str:
    """digital / scanned / mixed, from per-page extractable character counts."""
    if not page_chars:
        return "corrupt"
    texty = sum(1 for c in page_chars if c >= TEXTY_CHARS_PER_PAGE)
    ratio = texty / len(page_chars)
    if ratio >= DIGITAL_MIN_TEXTY_RATIO:
        return "digital"
    if ratio <= SCANNED_MAX_TEXTY_RATIO:
        return "scanned"
    return "mixed"


def profile_pdf(args: tuple[str, str, int | None]) -> dict:
    """Worker: profile one PDF. Never raises — failures classify as corrupt."""
    abs_path, rel_path, year = args
    pymupdf.TOOLS.mupdf_display_errors(False)

    sha = hashlib.sha256()
    size = 0
    readable = True
    try:
        with open(abs_path, "rb") as fh:
            while chunk := fh.read(1 << 20):
                sha.update(chunk)
                size += len(chunk)
    except OSError:
        readable = False  # unreadable file must not kill a 26k-doc run

    record = {
        "path": rel_path,
        "year": year,
        "size": size,
        "sha256": sha.hexdigest(),
        "pages": 0,
        "text_layer": "corrupt",
        "headnote_marker": False,
        "filename_parsed": parse_filename(Path(rel_path).name) is not None,
    }
    if not readable:
        return record
    try:
        with pymupdf.open(abs_path) as doc:
            page_chars = []
            probe_text = []
            for i, page in enumerate(doc):
                text = page.get_text()
                page_chars.append(len(text.strip()))
                if i < HEADNOTE_PROBE_PAGES:
                    probe_text.append(text)
            record["pages"] = len(page_chars)
            record["text_layer"] = classify_text_layer(page_chars)
            if record["text_layer"] in ("digital", "mixed"):
                record["headnote_marker"] = bool(HEADNOTE_RE.search("\n".join(probe_text)))
    except Exception:
        pass  # stays corrupt; the report lists it
    return record


def scan_corpus(corpus_dir: Path) -> list[tuple[str, str, int | None]]:
    """Enumerate PDFs (case-insensitive extension), sorted by relative path."""
    jobs = []
    for path in corpus_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() != ".pdf":
            continue
        rel = path.relative_to(corpus_dir).as_posix()
        parent = path.parent.name
        year = int(parent) if re.fullmatch(r"\d{4}", parent) else None
        jobs.append((str(path), rel, year))
    return sorted(jobs, key=lambda j: j[1])


def profile_corpus(
    corpus_dir: Path,
    *,
    workers: int | None = None,
    progress=None,
    jobs: list[tuple[str, str, int | None]] | None = None,
) -> list[dict]:
    """Profile every PDF in the corpus. Returns records sorted by path."""
    if jobs is None:
        jobs = scan_corpus(corpus_dir)
    records = []
    # spawn, not fork: MuPDF is not fork-safe once the parent process has touched it.
    # No max_tasks_per_child: combined with tens of thousands of queued tasks it
    # deadlocks the executor's management thread on CPython 3.11.
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        for record in pool.map(profile_pdf, jobs, chunksize=64):
            records.append(record)
            if progress is not None:
                progress()
    return sorted(records, key=lambda r: r["path"])


def _decade(year: int | None) -> str:
    return f"{year - year % 10}s" if year is not None else "unknown"


def summarize(records: list[dict]) -> dict:
    """Aggregate records into the tables the markdown report renders."""
    by_year: dict[int | None, list[dict]] = defaultdict(list)
    by_decade: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_year[r["year"]].append(r)
        by_decade[_decade(r["year"])].append(r)

    def layer_counts(rs: list[dict]) -> dict:
        counts = {"digital": 0, "mixed": 0, "scanned": 0, "corrupt": 0}
        for r in rs:
            counts[r["text_layer"]] += 1
        return counts

    def headnote_stats(rs: list[dict]) -> tuple[int, int]:
        text_bearing = [r for r in rs if r["text_layer"] in ("digital", "mixed")]
        return sum(1 for r in text_bearing if r["headnote_marker"]), len(text_bearing)

    years = []
    for year in sorted(by_year, key=lambda y: (y is None, y)):
        rs = by_year[year]
        years.append(
            {
                "year": year,
                "count": len(rs),
                "size": sum(r["size"] for r in rs),
                "median_size": int(statistics.median(r["size"] for r in rs)),
                "parsed": sum(1 for r in rs if r["filename_parsed"]),
                **layer_counts(rs),
            }
        )

    decades = []
    for decade in sorted(by_decade):
        rs = by_decade[decade]
        hn, tb = headnote_stats(rs)
        decades.append(
            {
                "decade": decade,
                "count": len(rs),
                **layer_counts(rs),
                "headnote_docs": hn,
                "text_bearing_docs": tb,
            }
        )

    sha_groups = defaultdict(list)
    for r in records:
        sha_groups[r["sha256"]].append(r["path"])
    duplicates = sorted(
        (sorted(paths) for paths in sha_groups.values() if len(paths) > 1),
        key=lambda g: g[0],
    )

    fam: dict[str, int] = defaultdict(int)
    for r in records:
        parsed = parse_filename(Path(r["path"]).name)
        if parsed and parsed["suffix"] is not None:
            base = re.sub(r"_\d+(\.pdf)$", r"\1", r["path"], flags=re.IGNORECASE)
            fam[base] += 1
    suffix_families = sum(1 for count in fam.values() if count > 1)

    hn_total, tb_total = headnote_stats(records)
    return {
        "total": len(records),
        "total_size": sum(r["size"] for r in records),
        "layers": layer_counts(records),
        "headnote_docs": hn_total,
        "text_bearing_docs": tb_total,
        "years": years,
        "decades": decades,
        "duplicates": duplicates,
        "suffix_families": suffix_families,
        "corrupt_paths": sorted(r["path"] for r in records if r["text_layer"] == "corrupt"),
    }


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def render_markdown(summary: dict, corpus_dir: Path) -> str:
    s = summary
    mb = s["total_size"] / (1 << 20)
    lines = [
        "# Corpus profile",
        "",
        f"Source: `{corpus_dir}` — {s['total']:,} PDFs, {mb:,.0f} MiB.",
        "",
        "## Summary",
        "",
        "| metric | value |",
        "|---|---|",
        f"| documents | {s['total']:,} |",
    ]
    for layer in ("digital", "mixed", "scanned", "corrupt"):
        lines.append(
            f"| {layer} | {s['layers'][layer]:,} ({_pct(s['layers'][layer], s['total'])}) |"
        )
    lines += [
        f"| headnote marker (of text-bearing) | {s['headnote_docs']:,} / "
        f"{s['text_bearing_docs']:,} ({_pct(s['headnote_docs'], s['text_bearing_docs'])}) |",
        f"| duplicate content groups (same sha256) | {len(s['duplicates']):,} |",
        f"| filename `_N` suffix families | {s['suffix_families']:,} |",
        "",
        "## Per decade",
        "",
        "| decade | docs | digital | mixed | scanned | corrupt | headnote prevalence |",
        "|---|---|---|---|---|---|---|",
    ]
    for d in s["decades"]:
        lines.append(
            f"| {d['decade']} | {d['count']:,} | {d['digital']:,} | {d['mixed']:,} "
            f"| {d['scanned']:,} | {d['corrupt']:,} "
            f"| {_pct(d['headnote_docs'], d['text_bearing_docs'])} "
            f"({d['headnote_docs']:,}/{d['text_bearing_docs']:,}) |"
        )
    lines += [
        "",
        "## Per year",
        "",
        "| year | docs | size MiB | median KiB | filename parse "
        "| digital | mixed | scanned | corrupt |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for y in s["years"]:
        lines.append(
            f"| {y['year'] if y['year'] is not None else 'unknown'} | {y['count']:,} "
            f"| {y['size'] / (1 << 20):,.1f} | {y['median_size'] / 1024:,.0f} "
            f"| {_pct(y['parsed'], y['count'])} | {y['digital']:,} | {y['mixed']:,} "
            f"| {y['scanned']:,} | {y['corrupt']:,} |"
        )
    lines += ["", "## Duplicate content groups", ""]
    if s["duplicates"]:
        lines.append(f"{len(s['duplicates'])} groups share identical bytes; first 10:")
        lines.append("")
        for group in s["duplicates"][:10]:
            lines.append(f"- {' = '.join(f'`{p}`' for p in group)}")
    else:
        lines.append("None found.")
    lines += ["", "## Corrupt / unreadable files", ""]
    if s["corrupt_paths"]:
        lines += [f"- `{p}`" for p in s["corrupt_paths"]]
    else:
        lines.append("None found.")
    lines += [
        "",
        "## Methodology",
        "",
        f"- A page is *texty* when PyMuPDF extracts ≥ {TEXTY_CHARS_PER_PAGE} characters.",
        f"- `digital` ≥ {DIGITAL_MIN_TEXTY_RATIO:.0%} texty pages; "
        f"`scanned` ≤ {SCANNED_MAX_TEXTY_RATIO:.0%}; otherwise `mixed`.",
        f"- Headnote probe: first {HEADNOTE_PROBE_PAGES} pages matched against "
        f"`{HEADNOTE_RE.pattern}` (case-insensitive), text-bearing docs only.",
        "- Deterministic output: records sorted by path, no timestamps.",
        "",
    ]
    return "\n".join(lines)


def write_reports(records: list[dict], corpus_dir: Path, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "corpus-profile.json"
    md_path = output_dir / "corpus-profile.md"
    json_path.write_text(
        json.dumps(records, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(summarize(records), corpus_dir), encoding="utf-8")
    return json_path, md_path
