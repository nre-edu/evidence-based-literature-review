#!/usr/bin/env python3
"""Check a review's references against Crossref (and doi.org).

    python verify_refs.py review.md              # reads the References / المراجع section
    python verify_refs.py refs.txt               # one reference or DOI per line
    python verify_refs.py --doi 10.1038/nature14539

Standard library only (Python >= 3.9).

Network: sends DOIs to api.crossref.org and doi.org. For a reference that has no
DOI, the reference text is sent to Crossref to look for candidates. Nothing else
is sent; --mailto is added only when you pass it (Crossref "polite pool").

Exit code: 0 every entry verified, 1 something needs attention, 2 bad input.
A network failure is reported as ERROR, never as verified.
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.crossref.org/works"
HANDLES = "https://doi.org/api/handles/"
AGENT = "literature-review-verify/1.0"

DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"'\u060c\u061b]+")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
REF_HEADING_RE = re.compile(
    r"^(?:[\d\u0660-\u0669]+[.)\-]?\s*)?(?:references|reference list|bibliography|"
    r"المراجع|قائمة المراجع|المصادر والمراجع)\s*:?$",
    re.IGNORECASE,
)
ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)]|\[\d+\])\s+")

RETRACTING = {"retraction", "withdrawal", "removal"}
CONCERNING = {"expression_of_concern", "partial_retraction"}

LABELS = {
    "VERIFIED": ("Verified", "متحقق منه"),
    "FOUND": ("DOI found", "DOI موجود"),
    "RETRACTED": ("RETRACTED", "مسحوبة"),
    "CONCERN": ("Concern raised", "عليها تنبيه علمي"),
    "NOT_FOUND": ("DOI does not exist", "DOI غير موجود"),
    "MISMATCH": ("Metadata mismatch", "بيانات غير مطابقة"),
    "REVIEW": ("Check details", "راجع التفاصيل"),
    "OUTSIDE_CROSSREF": ("Unverified: not in Crossref", "غير متحقق منه: خارج Crossref"),
    "NO_DOI": ("Unverified: no DOI", "غير متحقق منه: بلا DOI"),
    "ERROR": ("Unverified: lookup failed", "غير متحقق منه: تعذّر الفحص"),
}
OK = {"VERIFIED", "FOUND"}


# ---------------------------------------------------------------- input

def clean_doi(raw: str) -> str:
    """Strip punctuation that belongs to the sentence, not to the DOI."""
    doi = raw
    while doi:
        last = doi[-1]
        unbalanced = any(
            last == close and doi.count(close) > doi.count(opening)
            for opening, close in (("(", ")"), ("[", "]"), ("<", ">"), ("{", "}"))
        )
        if unbalanced or last in ".,;:*_`":
            doi = doi[:-1]
        else:
            break
    return doi


def find_dois(text: str) -> list[str]:
    seen: dict[str, str] = {}
    for match in DOI_RE.finditer(text):
        # "[10.x/y](https://doi.org/10.x/y)" runs together without this split
        for part in match.group(0).split("]("):
            found = DOI_RE.search(part)
            if found:
                doi = clean_doi(urllib.parse.unquote(found.group(0)))
                seen.setdefault(doi.lower(), doi)
    return list(seen.values())


def plain(entry: str) -> str:
    entry = re.sub(r"\[([^\]]*)\]\((https?://[^\s]+)\)", r"\1 \2", entry)
    return re.sub(r"[*`]", "", entry).strip()


def reference_section(text: str) -> list[str] | None:
    lines: list[str] = []
    level = 0
    found = False
    for line in text.splitlines():
        heading = HEADING_RE.match(line.strip())
        if heading:
            title = re.sub(r"[*_`]", "", heading.group(2)).strip()
            if REF_HEADING_RE.match(title):
                found, level = True, len(heading.group(1))
                continue
            if level and len(heading.group(1)) <= level:
                level = 0
            if level:
                lines.append("")
            continue
        if level:
            lines.append(line)
    return lines if found else None


def split_markdown(lines: list[str]) -> list[str]:
    blocks: list[list[str]] = [[]]
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("|") or set(stripped) <= {"-", "_", "*"}:
            blocks.append([])
        elif ITEM_RE.match(line):
            blocks.append([ITEM_RE.sub("", line).strip()])
        else:
            blocks[-1].append(stripped)
    entries: list[str] = []
    for block in blocks:
        joined = " ".join(block)
        # entries written on consecutive lines, without a blank line between
        if len(find_dois(joined)) > 1:
            entries.extend(block)
        elif joined:
            entries.append(joined)
    return [plain(e) for e in entries if plain(e)]


def read_entries(path: str) -> list[str]:
    with open(path, encoding="utf-8-sig") as fh:
        text = fh.read()
    if path.lower().endswith((".md", ".markdown")):
        section = reference_section(text)
        if section is None:
            raise ValueError("no References / المراجع heading found in " + path)
        return split_markdown(section)
    return [plain(ITEM_RE.sub("", line)) for line in text.splitlines() if line.strip()]


# ---------------------------------------------------------------- network

class Client:
    def __init__(self, mailto: str | None = None, delay: float = 0.2, timeout: int = 30):
        self.mailto, self.delay, self.timeout = mailto, delay, timeout

    def get(self, url: str) -> tuple[int, dict | None]:
        """Return (HTTP status, JSON). Status 0 means the lookup failed."""
        if self.mailto and url.startswith(API):
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode({"mailto": self.mailto})
        request = urllib.request.Request(url, headers={"User-Agent": AGENT})
        for attempt in range(3):
            time.sleep(self.delay)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    return 404, None
                if error.code != 429 and error.code < 500:
                    return 0, None
            except (OSError, ValueError):
                pass
            if attempt < 2:
                time.sleep(2 ** (attempt + 1))
        return 0, None


# ---------------------------------------------------------------- comparison

def normalize(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c) and c != "\u0640")
    text = text.translate({0x0649: 0x064A, 0x0629: 0x0647, 0x0671: 0x0627})
    return " ".join(re.sub(r"[^\w]|_", " ", text.casefold()).split())


def bare_title(title: str) -> str:
    return re.sub(r"^\s*(?:retracted(?: article)?|withdrawn)\s*:\s*", "", title, flags=re.IGNORECASE)


def title_score(title: str, reference: str) -> float:
    wanted, text = normalize(title), normalize(reference)
    if not wanted:
        return 0.0
    if f" {wanted} " in f" {text} ":
        return 1.0
    words, size = text.split(), len(wanted.split())
    best = 0.0
    for width in range(max(1, size - 2), size + 3):
        for start in range(max(1, len(words) - width + 1)):
            window = " ".join(words[start:start + width])
            best = max(best, difflib.SequenceMatcher(None, wanted, window, autojunk=False).ratio())
    return best


def years_of(work: dict) -> list[int]:
    years = []
    for key in ("published-print", "published-online", "issued", "published"):
        parts = (work.get(key) or {}).get("date-parts") or [[None]]
        if parts[0] and parts[0][0] and parts[0][0] not in years:
            years.append(parts[0][0])
    return years


def summarize(work: dict) -> dict:
    authors = work.get("author") or []
    first = authors[0] if authors else {}
    return {
        "doi": work.get("DOI", ""),
        "title": html.unescape((work.get("title") or [""])[0]),
        "first_author": first.get("family") or first.get("name") or "",
        "years": years_of(work),
        "journal": html.unescape((work.get("container-title") or [""])[0]),
        "volume": work.get("volume", ""),
        "issue": work.get("issue", ""),
        "pages": work.get("page") or work.get("article-number") or "",
    }


def notices(work: dict) -> tuple[list[str], list[str]]:
    """(serious, informational) editorial notices recorded for a work."""
    serious: list[str] = []
    info: list[str] = []
    for update in work.get("updated-by") or []:
        kind = re.sub(r"[\s\-]+", "_", str(update.get("type", "")).lower())
        parts = (update.get("updated") or {}).get("date-parts") or [[]]
        date = "-".join(str(p) for p in parts[0])
        note = f"{kind} {date} (notice {update.get('DOI', '?')})".replace("  ", " ")
        if kind in RETRACTING:
            serious.append("RETRACTED|" + note)
        elif kind in CONCERNING:
            serious.append("CONCERN|" + note)
        else:
            info.append(note)
    title = (work.get("title") or [""])[0]
    if bare_title(title) != title and not any(s.startswith("RETRACTED") for s in serious):
        serious.append("RETRACTED|the record title is marked retracted/withdrawn")
    for update in work.get("update-to") or []:
        if str(update.get("type", "")).lower() in RETRACTING and update.get("DOI", "").lower() != work.get("DOI", "").lower():
            serious.append(f"CONCERN|this DOI is a {update['type']} notice for {update.get('DOI')}, not the study")
    return serious, info


def compare(reference: str, record: dict) -> tuple[list[str], list[str]]:
    """(mismatches in identity, details to check) between a reference and its record."""
    mismatches: list[str] = []
    details: list[str] = []
    # DOI and URLs carry digits that must not count as year, volume or page
    text = re.sub(r"https?://\S+", " ", DOI_RE.sub(" ", reference))
    words = normalize(text).split()

    title = bare_title(record["title"])
    if title and title_score(title, text) < 0.9:
        mismatches.append(f"title differs; Crossref: {title}")
    family = normalize(record["first_author"])
    if family and f" {family} " not in f" {' '.join(words)} ":
        mismatches.append(f"first author not found; Crossref: {record['first_author']}")
    if record["years"]:
        cited = re.findall(r"\(\s*((?:19|20)\d\d)[a-z]?\s*[,)]", text) or re.findall(r"\b((?:19|20)\d\d)[a-z]?\b", text)
        if not cited:
            details.append(f"no year in the reference; Crossref: {record['years'][0]}")
        elif not {int(y) for y in cited} & set(record["years"]):
            mismatches.append(f"year differs; Crossref: {'/'.join(map(str, record['years']))}")
    if record["volume"] and normalize(record["volume"]) not in words:
        details.append(f"volume missing or different; Crossref: {record['volume']}")
    if record["pages"]:
        first_page = normalize(record["pages"].split("-")[0])
        if first_page and not any(w == first_page or w == "e" + first_page for w in words):
            details.append(f"pages missing or different; Crossref: {record['pages']}")
    return mismatches, details


def worst(statuses: list[str]) -> str:
    order = list(LABELS)
    flagged = [s for s in statuses if s not in OK]
    return min(flagged, key=order.index) if flagged else statuses[0]


# ---------------------------------------------------------------- checks

def check_doi(doi: str, reference: str, client) -> dict:
    result = {"doi": doi, "status": "ERROR", "notes": [], "record": None}
    status, data = client.get(f"{API}/{urllib.parse.quote(doi, safe='/()')}")
    if status == 404:
        handle_status, handle = client.get(HANDLES + urllib.parse.quote(doi, safe="/()"))
        if handle_status == 200 and handle and handle.get("responseCode") == 1:
            result["status"] = "OUTSIDE_CROSSREF"
            result["notes"].append("the DOI resolves but Crossref has no record; check it with its registry")
        elif handle_status == 404:
            result["status"] = "NOT_FOUND"
        else:
            result["notes"].append("not in Crossref, and doi.org could not be checked")
        return result
    if status != 200 or not data:
        result["notes"].append("Crossref lookup failed; run again")
        return result

    work = data["message"]
    record = result["record"] = summarize(work)
    serious, info = notices(work)
    bare = not normalize(DOI_RE.sub(" ", re.sub(r"https?://\S+", " ", reference)))
    statuses = ["FOUND" if bare else "VERIFIED"]
    for item in serious:
        kind, note = item.split("|", 1)
        statuses.append(kind)
        result["notes"].append(note)
    if not bare:
        mismatches, details = compare(reference, record)
        statuses += ["MISMATCH"] * bool(mismatches) + ["REVIEW"] * bool(details)
        result["notes"] += mismatches + details
    result["notes"] += info
    result["status"] = worst(statuses)
    return result


def suggest(reference: str, client) -> dict:
    """No DOI: propose candidates. A candidate is never counted as verification."""
    result = {"doi": "", "status": "NO_DOI", "notes": [], "record": None}
    query = urllib.parse.urlencode({"query.bibliographic": reference[:500], "rows": 3})
    status, data = client.get(f"{API}?{query}")
    if status != 200 or not data:
        result["status"] = "ERROR"
        result["notes"].append("Crossref search failed; run again")
        return result
    for work in data["message"].get("items") or []:
        record = summarize(work)
        if not record["title"] or compare(reference, record)[0]:
            continue
        result["record"] = record
        result["notes"].append(f"candidate DOI to confirm: {record['doi']}")
        serious, _ = notices(work)
        result["notes"] += ["candidate " + item.split("|", 1)[1] for item in serious]
        return result
    result["notes"].append("no close match in Crossref; verify with the publisher or an index")
    return result


def check_entry(entry: str, client) -> list[dict]:
    dois = find_dois(entry)
    results = [check_doi(d, entry, client) for d in dois] if dois else [suggest(entry, client)]
    for result in results:
        result["reference"] = entry
    return results


# ---------------------------------------------------------------- report

def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def report(results: list[dict], lang: str) -> str:
    ar = lang == "ar"
    index = 1 if ar else 0
    counts: dict[str, int] = {}
    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    summary = "، " if ar else ", "
    lines = [
        "# تقرير التحقق من المراجع" if ar else "# Reference verification report",
        "",
        ("المصدر: Crossref وdoi.org بتاريخ " if ar else "Source: Crossref and doi.org, ") + time.strftime("%Y-%m-%d"),
        "",
        f"**{len(results)}** — " + summary.join(
            f"{LABELS[s][index]}: {counts[s]}" for s in LABELS if s in counts),
        "",
        "| # | الحالة | المرجع | DOI | ملاحظات |" if ar else "| # | Status | Reference | DOI | Notes |",
        "|---|---|---|---|---|",
    ]
    for number, result in enumerate(results, 1):
        reference = result["reference"]
        if len(reference) > 90:
            reference = reference[:87] + "..."
        lines.append("| {} | {} | {} | {} | {} |".format(
            number, LABELS[result["status"]][index], cell(reference),
            cell(result["doi"]), cell("; ".join(result["notes"]))))
    lines += [
        "",
        "لا يعني غياب تنبيه السحب أن الدراسة غير مسحوبة يقينًا؛ Crossref يعرض ما أُبلغ به فقط. "
        "والتطابق هنا يخص البيانات الببليوجرافية، لا دعم المصدر للادعاء."
        if ar else
        "No retraction notice does not prove a study was never retracted: Crossref shows only what was "
        "reported to it. A match covers bibliographic data, not whether the source supports your claim.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify references against Crossref.")
    parser.add_argument("file", nargs="?", help=".md review, or .txt with one reference/DOI per line")
    parser.add_argument("--doi", action="append", default=[], help="check a single DOI (repeatable)")
    parser.add_argument("--lang", choices=["ar", "en"], help="report language (default: from the input)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of a Markdown table")
    parser.add_argument("--out", help="write the report to a file")
    parser.add_argument("--mailto", help="your e-mail, sent to Crossref for its polite pool (optional)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    try:
        entries = (read_entries(args.file) if args.file else []) + args.doi
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if not entries:
        print("error: no references to check", file=sys.stderr)
        return 2

    client = Client(args.mailto)
    results: list[dict] = []
    for number, entry in enumerate(entries, 1):
        print(f"checking {number}/{len(entries)}", file=sys.stderr)
        results += check_entry(entry, client)

    # the review's own language, not that of its (often English) references
    sample = " ".join(entries)
    if args.file:
        with open(args.file, encoding="utf-8-sig") as fh:
            sample = fh.read()
    arabic = sum("\u0621" <= c <= "\u064a" for c in sample)
    latin = sum(c.isascii() and c.isalpha() for c in sample)
    lang = args.lang or ("ar" if arabic > latin else "en")
    output = json.dumps(results, ensure_ascii=False, indent=2) if args.json else report(results, lang)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(output)
        flagged = sum(r["status"] not in OK for r in results)
        print(f"{len(results)} checked, {flagged} need attention -> {args.out}")
    else:
        print(output)
    return 0 if all(r["status"] in OK for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
