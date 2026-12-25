#!/usr/bin/env python3
"""Deduplicate search results, record screening decisions, count the PRISMA flow.

    python screening.py -p DIR import --source PubMed results.nbib
    python screening.py -p DIR dedup
    python screening.py -p DIR export --stage title-abstract     # fill the CSV
    python screening.py -p DIR apply DIR/title-abstract.csv
    python screening.py -p DIR report --lang ar

Reads RIS (.ris), PubMed (.nbib) and CSV/TSV exports; a .txt is recognised by
its content. Everything is kept in
DIR/screening.json with a log of every change. Counts come only from imported
records and recorded decisions; nothing is estimated.

Standard library only (Python >= 3.9). No network access.

Exit code: 0 done (report: flow complete), 1 report is incomplete, 2 error.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata

STAGES = ("title-abstract", "full-text")
DECISIONS = {"title-abstract": ("include", "exclude", "maybe"),
             "full-text": ("include", "exclude", "maybe", "not-retrieved")}
STORE = "screening.json"
EXPORT_FIELDS = ["id", "stage", "decision", "reason", "by",
                 "title", "authors", "year", "journal", "doi", "pmid", "source", "abstract"]
CSV_ALIASES = {
    "title": ("title", "article title", "document title", "ti", "primary title"),
    "authors": ("authors", "author", "author full names", "au"),
    "year": ("year", "publication year", "py", "publication date", "date"),
    "doi": ("doi", "di"),
    "abstract": ("abstract", "ab", "abstract note"),
    "pmid": ("pmid", "pubmed id", "pm"),
    "journal": ("journal", "source title", "publication title", "so", "journal/book"),
}


class Error(Exception):
    pass


# ---------------------------------------------------------------- records

def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", re.sub(r"<[^>]+>", "", text or ""))
    text = "".join(c for c in text if not unicodedata.combining(c) and c != "\u0640")
    text = text.translate({0x0649: 0x064A, 0x0629: 0x0647, 0x0671: 0x0627})
    return " ".join(re.sub(r"[^\w]|_", " ", text.casefold()).split())


def clean_doi(text: str) -> str:
    match = re.search(r"10\.\d{4,9}/\S+", text or "")
    return match.group(0).rstrip(".,;").lower() if match else ""


def clean_year(text: str) -> str:
    match = re.search(r"(?<!\d)(?:19|20)\d\d(?!\d)", text or "")
    return match.group(0) if match else ""


def family_name(authors: str) -> str:
    """Family name of the first author, from "Smith, John", "Smith J." or "John Smith"."""
    first = re.split(r";|\|", authors or "")[0].strip()
    head = first.split(",")[0].strip()
    words = head.split()
    had_initials = False
    while len(words) > 1 and re.fullmatch(r"(?:[A-Z]\.?-?){1,4}", words[-1]):
        words.pop()
        had_initials = True
    if not words:
        return ""
    if "," in first or had_initials:
        return normalize(" ".join(words))
    return normalize(words[-1])


def record(fields: dict) -> dict:
    out = {key: " ".join(html.unescape(str(fields.get(key) or "")).split()) for key in
           ("title", "authors", "year", "doi", "abstract", "pmid", "journal")}
    out["doi"] = clean_doi(out["doi"])
    out["year"] = clean_year(out["year"])
    out["pmid"] = re.sub(r"\D", "", out["pmid"])
    return out


def parse_tagged(text: str, line_re: re.Pattern, start: str) -> list[dict]:
    """RIS and nbib: "TAG - value" lines, records opened by the `start` tag."""
    records: list[dict] = []
    current: dict[str, list[str]] | None = None
    last = None
    for line in text.splitlines():
        match = line_re.match(line)
        if match:
            tag, value = match.group(1), match.group(2).strip()
            if tag == start:
                current = {}
                records.append(current)
            if tag == "ER":
                current, last = None, None
                continue
            if current is None:
                continue
            current.setdefault(tag, []).append(value)
            last = tag
        elif current is not None and last and line.strip():
            current[last][-1] += " " + line.strip()
    return records


def parse_ris(text: str) -> list[dict]:
    out = []
    for tags in parse_tagged(text, re.compile(r"^([A-Z][A-Z0-9])  -\s?(.*)$"), "TY"):
        def first(*names):
            return next((tags[n][0] for n in names if tags.get(n)), "")
        out.append(record({
            "title": first("TI", "T1"), "authors": "; ".join(tags.get("AU", []) or tags.get("A1", [])),
            "year": first("PY", "Y1", "DA"), "doi": first("DO"), "abstract": first("AB", "N2"),
            "journal": first("JO", "JF", "T2", "JA"),
        }))
    return out


def parse_nbib(text: str) -> list[dict]:
    out = []
    for tags in parse_tagged(text, re.compile(r"^([A-Z]{2,4}) *- (.*)$"), "PMID"):
        def first(*names):
            return next((tags[n][0] for n in names if tags.get(n)), "")
        ids = tags.get("LID", []) + tags.get("AID", [])
        out.append(record({
            "title": first("TI", "BTI"), "authors": "; ".join(tags.get("FAU", []) or tags.get("AU", [])),
            "year": first("DP"), "doi": next((i for i in ids if i.endswith("[doi]")), ""),
            "abstract": first("AB"), "journal": first("JT", "TA"), "pmid": first("PMID"),
        }))
    return out


def read_table(path: str) -> tuple[list[str], list[dict]]:
    csv.field_size_limit(10_000_000)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        header = fh.readline()
        fh.seek(0)
        delimiter = max(",\t;", key=header.count)
        reader = csv.DictReader(fh, delimiter=delimiter)
        rows = [{(k or "").strip().lower(): (v or "") for k, v in row.items() if isinstance(k, str)}
                for row in reader]
        return [(f or "").strip().lower() for f in reader.fieldnames or []], rows


def parse_csv(path: str) -> list[dict]:
    header, rows = read_table(path)
    columns = {key: next((a for a in names if a in header), None) for key, names in CSV_ALIASES.items()}
    if not columns["title"]:
        raise Error("no title column found; columns are: " + ", ".join(header))
    return [record({key: row.get(col, "") for key, col in columns.items() if col}) for row in rows
            if any(v.strip() for v in row.values())]


def parse_file(path: str) -> list[dict]:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext in (".csv", ".tsv"):
            return parse_csv(path)
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    except UnicodeDecodeError:
        raise Error(f"{path} is not UTF-8; export it again as UTF-8")
    if ext == ".ris":
        return parse_ris(text)
    if ext == ".nbib":
        return parse_nbib(text)
    if ext == ".txt":  # databases use .txt for several formats: look at the content
        first = next((line for line in text.splitlines() if line.strip()), "")
        if first.startswith("PMID-"):
            return parse_nbib(text)
        if first.startswith("TY  -"):
            return parse_ris(text)
        if "\t" in first:
            return parse_csv(path)
        raise Error(f"{path}: not a PubMed, RIS or tab-delimited export")
    raise Error(f"unsupported file type {ext}; use .ris, .nbib, .csv or .tsv")


# ---------------------------------------------------------------- store

class Project:
    def __init__(self, folder: str):
        self.folder = folder
        self.path = os.path.join(folder, STORE)
        self.data = {"imports": [], "records": {}, "log": []}
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as fh:
                self.data = json.load(fh)

    @property
    def records(self) -> dict[str, dict]:
        return self.data["records"]

    def get(self, rid: str) -> dict:
        key = rid.strip().upper()
        if key not in self.records:
            raise Error(f"unknown record id: {rid}")
        return self.records[key]

    def log(self, action: str, **details) -> None:
        self.data["log"].append({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": action, **details})

    def save(self) -> None:
        os.makedirs(self.folder, exist_ok=True)
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=1)
        os.replace(temp, self.path)

    # ------------------------------------------------------------ import

    def add(self, path: str, source: str, other: bool = False, date: str | None = None, force: bool = False) -> int:
        with open(path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        if not force and any(i["sha256"] == digest for i in self.data["imports"]):
            raise Error("this file was already imported; importing it again would inflate the counts")
        records = parse_file(path)
        if not records:
            raise Error(f"no records found in {path}")
        start = len(self.records)
        for number, item in enumerate(records, start + 1):
            item.update(id=f"R{number:04d}", source=source, via="other" if other else "database",
                        duplicate_of="", manual=False, possible=[], distinct=[], decisions={})
            self.records[item["id"]] = item
        entry = {"source": source, "via": "other" if other else "database", "records": len(records),
                 "file": os.path.basename(path), "sha256": digest,
                 "search_date": date or "", "imported": time.strftime("%Y-%m-%d")}
        self.data["imports"].append(entry)
        self.log("import", source=source, file=entry["file"], records=len(records))
        return len(records)

    # ------------------------------------------------------------ duplicates

    def dedup(self) -> tuple[int, int]:
        """Mark certain duplicates; list doubtful pairs for a person to settle."""
        items = list(self.records.values())
        for item in items:
            item["possible"] = []
            if not item["manual"]:
                item["duplicate_of"] = ""

        def rank(item):  # which copy to keep
            return (not item["decisions"], not item["manual"], item["via"] != "database",
                    -sum(bool(item[k]) for k in ("doi", "pmid", "abstract", "authors", "year")), item["id"])

        kept: list[tuple[dict, str, str]] = []
        by_doi: dict[str, dict] = {}
        by_pmid: dict[str, dict] = {}
        by_title: dict[str, list[dict]] = {}
        by_year: dict[str, list[tuple[dict, str, str]]] = {}

        def remember(item, primary):
            if item["doi"]:
                by_doi.setdefault(item["doi"], primary)
            if item["pmid"]:
                by_pmid.setdefault(item["pmid"], primary)

        for item in sorted((i for i in items if not i["duplicate_of"]), key=rank):
            title, family = normalize(item["title"]), family_name(item["authors"])
            match, doubt = None, []
            for primary in (by_doi.get(item["doi"]), by_pmid.get(item["pmid"])):
                if primary and not match:
                    other = normalize(primary["title"])
                    # a book DOI can be shared by different chapters
                    if not title or not other or difflib.SequenceMatcher(None, title, other).ratio() >= 0.6:
                        match = primary
                    else:
                        doubt.append(primary)
            if not match and len(title) >= 20:
                for primary in by_title.get(title, []):
                    other_family = family_name(primary["authors"])
                    if (item["year"] and item["year"] == primary["year"]
                            and (not family or not other_family or family == other_family)
                            and not (item["doi"] and primary["doi"] and item["doi"] != primary["doi"])):
                        match = primary
                        break
            if match and match["id"] not in item["distinct"] and item["id"] not in match["distinct"]:
                if item["decisions"] or item["manual"]:
                    doubt.append(match)
                else:
                    item["duplicate_of"] = match["id"]
                    remember(item, match)
                    continue
            if len(title) >= 20:
                years = [""]
                if item["year"]:
                    years += [str(int(item["year"]) + d) for d in (-1, 0, 1)]
                else:
                    years = list(by_year)
                matcher = difflib.SequenceMatcher(None, autojunk=False)
                matcher.set_seq2(title)
                for year in years:
                    for primary, other, _ in by_year.get(year, []):
                        matcher.set_seq1(other)
                        if (matcher.real_quick_ratio() >= 0.93 and matcher.quick_ratio() >= 0.93
                                and matcher.ratio() >= 0.93):
                            doubt.append(primary)
            for primary in doubt:
                if primary["id"] not in item["distinct"] and item["id"] not in primary["distinct"] \
                        and primary["id"] not in item["possible"]:
                    item["possible"].append(primary["id"])
            kept.append((item, title, family))
            remember(item, item)
            by_title.setdefault(title, []).append(item)
            by_year.setdefault(item["year"], []).append((item, title, family))

        duplicates = sum(bool(i["duplicate_of"]) for i in items)
        doubtful = sum(len(i["possible"]) for i in items)
        self.log("dedup", duplicates=duplicates, possible=doubtful)
        return duplicates, doubtful

    def merge(self, rid: str, into: str) -> None:
        item, primary = self.get(rid), self.get(into)
        if primary["duplicate_of"]:
            primary = self.get(primary["duplicate_of"])
        if item is primary:
            raise Error("a record cannot be a duplicate of itself")
        if item["decisions"]:
            raise Error(f"{item['id']} has screening decisions; mark the other record as the duplicate")
        for other in self.records.values():
            if other["duplicate_of"] == item["id"]:
                other["duplicate_of"] = primary["id"]
        item.update(duplicate_of=primary["id"], manual=True, possible=[])
        self.log("merge", id=item["id"], into=primary["id"])

    def keep(self, rid: str) -> None:
        """A person says the record is not a duplicate of the ones it was paired with."""
        item = self.get(rid)
        pairs = item["possible"] + ([item["duplicate_of"]] if item["duplicate_of"] else [])
        pairs += [o["id"] for o in self.records.values() if item["id"] in o["possible"]]
        if not pairs:
            raise Error(f"{item['id']} is not paired with any record")
        item["distinct"] = sorted(set(item["distinct"] + pairs))
        item.update(duplicate_of="", manual=True, possible=[])
        for other in self.records.values():
            if item["id"] in other["possible"]:
                other["possible"].remove(item["id"])
        self.log("keep", id=item["id"], distinct_from=sorted(set(pairs)))

    # ------------------------------------------------------------ decisions

    def decide(self, rid: str, stage: str, decision: str, reason: str = "", by: str = "") -> bool:
        item = self.get(rid)
        stage, decision = stage.strip().lower(), decision.strip().lower()
        reason, by = " ".join(reason.split()), by.strip()
        if stage not in STAGES:
            raise Error(f"{rid}: stage must be one of {', '.join(STAGES)}")
        if decision not in DECISIONS[stage]:
            raise Error(f"{rid}: {stage} decision must be one of {', '.join(DECISIONS[stage])}")
        if not by:
            raise Error(f"{rid}: say who decided (--by or the 'by' column)")
        if item["duplicate_of"]:
            raise Error(f"{rid} is a duplicate of {item['duplicate_of']}; decide on that record")
        if stage == "full-text":
            screened = item["decisions"].get("title-abstract", {}).get("decision")
            if screened != "include" and not (item["via"] == "other" and screened is None):
                raise Error(f"{rid}: include it at title-abstract before a full-text decision")
            if decision == "exclude" and not reason:
                raise Error(f"{rid}: a full-text exclusion needs a reason")
        new = {"decision": decision, "reason": reason, "by": by}
        if item["decisions"].get(stage) == new:
            return False
        item["decisions"][stage] = new
        self.log("decide", id=item["id"], stage=stage, **new)
        if stage == "title-abstract" and decision != "include" and "full-text" in item["decisions"]:
            removed = item["decisions"].pop("full-text")
            self.log("withdraw", id=item["id"], stage="full-text", was=removed["decision"])
        return True

    def apply(self, path: str, by: str = "") -> int:
        """Apply a filled export. Any bad row raises before anything is saved."""
        header, rows = read_table(path)
        if not {"id", "stage", "decision"} <= set(header):
            raise Error("the file needs id, stage and decision columns")
        changed, errors = 0, []
        for row in rows:
            if not row.get("decision", "").strip():
                continue
            try:
                changed += self.decide(row["id"], row["stage"], row["decision"],
                                       row.get("reason", ""), row.get("by", "").strip() or by)
            except Error as error:
                errors.append(str(error))
        if errors:
            raise Error("nothing was applied:\n  " + "\n  ".join(errors[:20]))
        return changed

    def pending(self, stage: str) -> list[dict]:
        out = []
        for item in self.records.values():
            if item["duplicate_of"]:
                continue
            first = item["decisions"].get("title-abstract", {}).get("decision")
            current = item["decisions"].get(stage, {}).get("decision")
            if stage == "full-text" and first != "include" and not (item["via"] == "other" and first is None):
                continue
            if stage == "title-abstract" and item["via"] == "other" and "full-text" in item["decisions"]:
                continue
            if current in (None, "maybe"):
                out.append(item)
        return out

    def export(self, stage: str, path: str | None = None, everything: bool = False) -> tuple[str, int]:
        path = path or os.path.join(self.folder, f"{stage}.csv")
        items = [i for i in self.records.values() if not i["duplicate_of"]] if everything else self.pending(stage)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, EXPORT_FIELDS)
            writer.writeheader()
            for item in items:
                made = item["decisions"].get(stage, {})
                row = {**{k: item.get(k, "") for k in EXPORT_FIELDS}, "stage": stage,
                       "decision": made.get("decision", ""), "reason": made.get("reason", ""),
                       "by": made.get("by", "")}
                # stop spreadsheet programs from running imported text as a formula
                writer.writerow({k: "'" + v if str(v).startswith(("=", "+", "-", "@")) else v
                                 for k, v in row.items()})
        return path, len(items)

    # ------------------------------------------------------------ counts

    def counts(self) -> dict:
        items = list(self.records.values())
        out: dict = {"sources": self.data["imports"], "identified": len(items), "paths": {}}
        for via in ("database", "other"):
            all_items = [i for i in items if i["via"] == via]
            unique = [i for i in all_items if not i["duplicate_of"]]

            def made(item, stage, unique_item=True):
                return item["decisions"].get(stage, {}).get("decision")

            sought = [i for i in unique if made(i, "title-abstract") == "include"
                      or (via == "other" and made(i, "title-abstract") is None)]
            assessed = [i for i in sought if made(i, "full-text") in ("include", "exclude")]
            excluded = [i for i in assessed if made(i, "full-text") == "exclude"]
            reasons: dict[str, int] = {}
            for item in excluded:
                reason = item["decisions"]["full-text"]["reason"]
                reasons[reason] = reasons.get(reason, 0) + 1
            out["paths"][via] = {
                "identified": len(all_items),
                "duplicates_removed": len(all_items) - len(unique),
                "screened": sum(made(i, "title-abstract") is not None for i in unique),
                "excluded_title_abstract": sum(made(i, "title-abstract") == "exclude" for i in unique),
                "sought": len(sought),
                "not_retrieved": sum(made(i, "full-text") == "not-retrieved" for i in sought),
                "assessed": len(assessed),
                "excluded_full_text": len(excluded),
                "exclusion_reasons": dict(sorted(reasons.items(), key=lambda kv: (-kv[1], kv[0]))),
                "included": len(assessed) - len(excluded),
            }
        out["included"] = sum(p["included"] for p in out["paths"].values())
        out["pending"] = {stage: len(self.pending(stage)) for stage in STAGES}
        out["possible_duplicates"] = [[i["id"], other] for i in items for other in i["possible"]]
        deciders: dict[str, int] = {}
        for item in items:
            for decision in item["decisions"].values():
                deciders[decision["by"]] = deciders.get(decision["by"], 0) + 1
        out["decided_by"] = deciders
        out["deduplicated"] = self._deduplicated()
        out["complete"] = bool(items) and out["deduplicated"] and not any(out["pending"].values()) \
            and not out["possible_duplicates"]
        return out

    def _deduplicated(self) -> bool:
        actions = [e["action"] for e in self.data["log"] if e["action"] in ("import", "dedup")]
        return bool(actions) and actions[-1] == "dedup"


# ---------------------------------------------------------------- report

ROWS = (
    ("identified", "Records identified", "السجلات المحددة"),
    ("duplicates_removed", "Duplicate records removed before screening", "المكررات المحذوفة قبل الفرز"),
    ("screened", "Records screened (title/abstract)", "السجلات المفروزة (العنوان/الملخص)"),
    ("excluded_title_abstract", "Records excluded", "السجلات المستبعدة"),
    ("sought", "Reports sought for retrieval", "التقارير المطلوب استرجاعها"),
    ("not_retrieved", "Reports not retrieved", "التقارير المتعذر استرجاعها"),
    ("assessed", "Reports assessed for eligibility", "التقارير المقيمة للأهلية"),
    ("excluded_full_text", "Reports excluded", "التقارير المستبعدة"),
    ("included", "Reports included", "التقارير المدرجة"),
)


def report(counts: dict, lang: str) -> str:
    ar = lang == "ar"

    def t(en, arabic):
        return arabic if ar else en

    def cell(value):
        return str(value).replace("|", "\\|")

    databases, others = counts["paths"]["database"], counts["paths"]["other"]
    lines = [t("# PRISMA 2020 flow counts", "# أعداد مخطط PRISMA 2020"), ""]
    if not counts["complete"]:
        why = []
        if not counts["deduplicated"]:
            why.append(t("deduplication not run after the last import", "لم تُنفذ إزالة التكرار بعد آخر استيراد"))
        for stage, number in counts["pending"].items():
            if number:
                why.append(t(f"{number} awaiting a {stage} decision", f"{number} بانتظار قرار {stage}"))
        if counts["possible_duplicates"]:
            number = len(counts["possible_duplicates"])
            why.append(t(f"{number} possible duplicate pairs unresolved", f"{number} أزواج تكرار محتملة لم تُحسم"))
        lines += [t("**INCOMPLETE, do not report as final:** ", "**غير مكتمل، لا تُعتمد أرقامًا نهائية:** ")
                  + t("; ", "؛ ").join(why), ""]
    lines += [t("## Sources", "## المصادر"), "",
              t("| Source | Route | Records | Search date |", "| المصدر | المسار | السجلات | تاريخ البحث |"),
              "|---|---|---|---|"]
    for item in counts["sources"]:
        route = t("Database/register", "قاعدة بيانات/سجل") if item["via"] == "database" else t("Other method", "طريقة أخرى")
        lines.append(f"| {cell(item['source'])} | {route} | {item['records']} | "
                     f"{item['search_date'] or t('not recorded', 'غير مسجل')} |")
    lines += ["", t("## Flow", "## التدفق"), "",
              t("| Stage | Databases and registers | Other methods |", "| المرحلة | قواعد البيانات والسجلات | طرق أخرى |"),
              "|---|---|---|"]
    for key, en, arabic in ROWS:
        lines.append(f"| {t(en, arabic)} | {databases[key]} | {others[key]} |")
    lines += ["", t(f"**Total reports included: {counts['included']}**", f"**إجمالي التقارير المدرجة: {counts['included']}**"), ""]
    reasons: dict[str, list[int]] = {}
    for index, path in enumerate((databases, others)):
        for reason, number in path["exclusion_reasons"].items():
            reasons.setdefault(reason, [0, 0])[index] = number
    if reasons:
        lines += [t("## Full-text exclusion reasons", "## أسباب الاستبعاد بعد النص الكامل"), "",
                  t("| Reason | Databases and registers | Other methods |", "| السبب | قواعد البيانات والسجلات | طرق أخرى |"),
                  "|---|---|---|"]
        lines += [f"| {cell(r)} | {a} | {b} |" for r, (a, b) in reasons.items()]
        lines.append("")
    if counts["decided_by"]:
        who = t("; ", "؛ ").join(f"{name}: {number}" for name, number in counts["decided_by"].items())
        lines += [t("Decisions recorded by: ", "القرارات مسجلة بواسطة: ") + who, ""]
    lines += [t("Counts are of reports. Group several reports of one study before stating the number of studies. "
                "Disclose any automation or AI used in screening.",
                "الأعداد هنا للتقارير؛ اجمع تقارير الدراسة الواحدة قبل ذكر عدد الدراسات. "
                "وصرّح بأي أتمتة أو ذكاء اصطناعي استُخدم في الفرز."), ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deduplication, screening decisions and PRISMA counts.")
    parser.add_argument("-p", "--project", required=True, help="folder that holds screening.json")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("import", help="add one search export")
    c.add_argument("file")
    c.add_argument("--source", required=True, help="database or method, e.g. PubMed")
    c.add_argument("--date", help="date the search was run (YYYY-MM-DD)")
    c.add_argument("--other", action="store_true", help="citation searching, websites and other methods")
    c.add_argument("--force", action="store_true", help="import a file that was imported before")
    sub.add_parser("dedup", help="mark duplicates and list doubtful pairs")
    c = sub.add_parser("merge", help="mark a record as a duplicate")
    c.add_argument("id")
    c.add_argument("--of", required=True)
    c = sub.add_parser("keep", help="mark a paired record as not a duplicate")
    c.add_argument("id")
    c = sub.add_parser("decide", help="record one decision")
    c.add_argument("id")
    c.add_argument("--stage", choices=STAGES, required=True)
    c.add_argument("--decision", required=True)
    c.add_argument("--reason", default="")
    c.add_argument("--by", required=True)
    c = sub.add_parser("export", help="write a CSV of records awaiting a decision")
    c.add_argument("--stage", choices=STAGES, required=True)
    c.add_argument("--all", action="store_true", help="include records already decided")
    c.add_argument("--out")
    c = sub.add_parser("apply", help="apply a filled CSV")
    c.add_argument("file")
    c.add_argument("--by", default="", help="used where the 'by' column is empty")
    c = sub.add_parser("report", help="PRISMA counts")
    c.add_argument("--lang", choices=["ar", "en"], default="en")
    c.add_argument("--json", action="store_true")
    c.add_argument("--out")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        project = Project(args.project)
        if args.command != "import" and not project.records:
            raise Error("no records yet; run import first")
        if args.command == "import":
            number = project.add(args.file, args.source, args.other, args.date, args.force)
            print(f"imported {number} records from {args.source}; total {len(project.records)}")
        elif args.command == "dedup":
            duplicates, doubtful = project.dedup()
            print(f"{duplicates} duplicates marked; {doubtful} possible pairs to settle")
            for item in project.records.values():
                for other in item["possible"]:
                    print(f"  {item['id']}  {item['year']}  {item['title'][:80]}")
                    print(f"  ~ {other}  {project.records[other]['year']}  {project.records[other]['title'][:80]}")
        elif args.command == "merge":
            project.merge(args.id, args.of)
            print("merged")
        elif args.command == "keep":
            project.keep(args.id)
            print("kept as a separate record")
        elif args.command == "decide":
            project.decide(args.id, args.stage, args.decision, args.reason, args.by)
            print("recorded")
        elif args.command == "export":
            path, number = project.export(args.stage, args.out, args.all)
            print(f"{number} records -> {path}")
            return 0
        elif args.command == "apply":
            print(f"{project.apply(args.file, args.by)} decisions recorded")
        elif args.command == "report":
            counts = project.counts()
            output = json.dumps(counts, ensure_ascii=False, indent=2) if args.json else report(counts, args.lang)
            if args.out:
                with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(output)
                print(f"report -> {args.out}")
            else:
                print(output)
            return 0 if counts["complete"] else 1
        project.save()
        return 0
    except (Error, OSError, ValueError, csv.Error) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
