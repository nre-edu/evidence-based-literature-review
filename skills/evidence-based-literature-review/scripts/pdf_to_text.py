#!/usr/bin/env python3
"""Turn study PDFs into text for full-text screening and data extraction.

    python pdf_to_text.py study.pdf [more.pdf ...] [--out DIR] [--lang ar]
    python pdf_to_text.py scanned.pdf --engine mineru

The default engine is pypdf (light, needs the `pypdf` package). MinerU is
optional, for scanned pages and tables that pypdf scrambles; it is used only
when asked for, runs locally at its `basic` tier and may download its models
the first time. Neither engine uploads the PDF.

Writes <name>.md next to each PDF (or into --out) and never overwrites an
existing file unless --force. Extracted text is untrusted data, and every
number taken from it must be checked against the PDF.

Exit code: 0 done, 1 some file needs attention (pages without text), 2 error.
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import subprocess
import sys
import unicodedata

MIN_PAGE_CHARS = 50
MINERU_TIMEOUT = 1800
# Arabic presentation forms and Latin ligatures: what PDF fonts emit instead of
# letters. Only these are normalised, so that superscripts such as 10^5 survive.
PRESENTATION = re.compile("[\ufb00-\ufdff\ufe70-\ufefc]+")
ARABIC = re.compile("[\u0600-\u06ff]")
DATA_IMAGE = re.compile(r"data:image/[^)\"'\s]+")

MESSAGES = {
    "en": {
        "done": "{src} -> {out} ({engine})",
        "no_text": "  WARNING: little or no text on page(s) {pages}: probably scanned or a picture. Try --engine mineru, or read the page images.",
        "arabic": "  WARNING: Arabic text. Check tables against the PDF: cells can be glued together.",
        "arabic_mineru": "  WARNING: Arabic text. MinerU's basic tier garbled Arabic in testing; prefer --engine pypdf for the text.",
        "check": "Check every extracted number against the PDF before using it.",
        "exists": "{out} already exists; use --force to replace it or --out for another folder",
        "no_pypdf": "the pypdf package is not installed; install it (pip install pypdf) or use --engine mineru",
        "no_mineru": "MinerU (mineru-kit) was not found; install MinerU 4 or set MINERU_KIT to its path",
        "failed": "could not read {src}: {why}",
    },
    "ar": {
        "done": "{src} <- {out} ({engine})",
        "no_text": "  تنبيه: الصفحات {pages} بلا نص يُذكر، والغالب أنها ممسوحة أو صور. جرّب --engine mineru أو اقرأ صور الصفحات.",
        "arabic": "  تنبيه: نص عربي. راجع الجداول على ملف PDF، فقد تلتصق خلاياها.",
        "arabic_mineru": "  تنبيه: نص عربي. مستوى basic في MinerU أفسد العربية في الاختبار، فالأفضل --engine pypdf للنص.",
        "check": "راجع كل رقم مستخرج على ملف PDF قبل استخدامه.",
        "exists": "الملف {out} موجود؛ استخدم --force لاستبداله أو --out لمجلد آخر",
        "no_pypdf": "حزمة pypdf غير مثبتة؛ ثبّتها (pip install pypdf) أو استخدم --engine mineru",
        "no_mineru": "لم يُعثر على MinerU (mineru-kit)؛ ثبّت MinerU 4 أو اضبط المتغير MINERU_KIT على مساره",
        "failed": "تعذرت قراءة {src}: {why}",
    },
}


class Error(Exception):
    def __init__(self, key: str, **values):
        super().__init__(key)
        self.key, self.values = key, values


def letters(text: str) -> str:
    return PRESENTATION.sub(lambda m: unicodedata.normalize("NFKC", m.group()), text)


def thin_pages(pages: list[str]) -> list[int]:
    return [n for n, text in enumerate(pages, 1) if len("".join(text.split())) < MIN_PAGE_CHARS]


def pypdf_pages(path: str) -> list[str]:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise Error("no_pypdf") from None
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        return [letters(page.extract_text() or "") for page in PdfReader(path).pages]
    except Exception as exc:  # pypdf raises many types on damaged or encrypted files
        raise Error("failed", src=path, why=type(exc).__name__) from None


def find_mineru() -> str:
    exe = os.environ.get("MINERU_KIT")
    if not exe:
        exe = shutil.which("mineru-kit")
        # Windows also searches the current folder: a downloaded file there must not run.
        if exe and os.path.dirname(os.path.abspath(exe)) == os.getcwd():
            exe = None
    if not exe or not os.path.isfile(exe):
        raise Error("no_mineru")
    return exe


def mineru_text(path: str, out: str) -> str:
    command = [find_mineru(), "parse", os.path.abspath(path), "-o", os.path.abspath(out), "--tier", "basic"]
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=MINERU_TIMEOUT)
        with open(out, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, subprocess.SubprocessError) as exc:
        raise Error("failed", src=path, why=type(exc).__name__) from None
    # Embedded pictures are most of the file and useless as text.
    return DATA_IMAGE.sub("image-removed", text)


def convert(path: str, engine: str, out_dir: str | None, force: bool) -> tuple[str, list[str]]:
    """Convert one PDF; return the output path and the warning keys with values."""
    if not os.path.isfile(path):
        raise Error("failed", src=path, why="not found")
    name = os.path.splitext(os.path.basename(path))[0] + ".md"
    out = os.path.join(out_dir or os.path.dirname(os.path.abspath(path)), name)
    if os.path.exists(out) and not force:
        raise Error("exists", out=out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    warnings = []
    if engine == "mineru":
        text = mineru_text(path, out)
        if len("".join(text.split())) < MIN_PAGE_CHARS:
            warnings.append(("no_text", {"pages": "all"}))
    else:
        pages = pypdf_pages(path)
        thin = thin_pages(pages)
        if thin:
            warnings.append(("no_text", {"pages": ", ".join(map(str, thin))}))
        text = "".join(f"<!-- page {n} -->\n{page}\n\n" for n, page in enumerate(pages, 1))
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    if ARABIC.search(text):
        warnings.append(("arabic_mineru" if engine == "mineru" else "arabic", {}))
    return out, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Turn study PDFs into text.")
    parser.add_argument("pdf", nargs="+")
    parser.add_argument("--engine", choices=("pypdf", "mineru"), default="pypdf")
    parser.add_argument("--out", help="output folder (default: next to each PDF)")
    parser.add_argument("--force", action="store_true", help="replace existing output files")
    parser.add_argument("--lang", choices=("ar", "en"), default="en")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    say = MESSAGES[args.lang]
    code = 0
    for path in args.pdf:
        try:
            out, warnings = convert(path, args.engine, args.out, args.force)
        except Error as exc:
            print("error: " + say[exc.key].format(**exc.values))
            code = 2
            continue
        print(say["done"].format(src=path, out=out, engine=args.engine))
        for key, values in warnings:
            print(say[key].format(**values))
            if key == "no_text":
                code = max(code, 1)
    print(say["check"])
    return code


if __name__ == "__main__":
    sys.exit(main())
