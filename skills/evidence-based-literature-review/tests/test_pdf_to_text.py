"""Offline tests: python -m unittest discover -s tests (from the skill folder)."""
import contextlib
import importlib.util
import io
import os
import pathlib
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    "pdf_to_text", pathlib.Path(__file__).parents[1] / "scripts" / "pdf_to_text.py")
p = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(p)

HAS_PYPDF = importlib.util.find_spec("pypdf") is not None
LINE = "Emotional exhaustion was 28.47 among nurses in the night shift of the hospital."


def make_pdf(path, pages):
    """Write a minimal PDF with one line of Helvetica per page ('' = blank page)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 10 Tf 40 700 Td ({text}) Tj ET" if text else ""
        page = len(objects) + 1
        kids.append(f"{page} 0 R")
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page + 1} 0 R >>")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{body}\nendobj\n".encode("ascii")
    start = len(data)
    data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    data += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    pathlib.Path(path).write_bytes(data)


def run(*args):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = p.main(list(args))
    return code, buffer.getvalue()


class TextTest(unittest.TestCase):
    def test_arabic_presentation_forms_become_letters(self):
        self.assertEqual(p.letters("\ufefb \ufee1\ufee6"), "\u0644\u0627 \u0645\u0646")

    def test_superscripts_are_not_flattened(self):
        self.assertEqual(p.letters("10\u2075 and x\u00b2"), "10\u2075 and x\u00b2")


class MineruTest(unittest.TestCase):
    def test_missing_mineru_is_an_error(self):
        with tempfile.TemporaryDirectory() as folder:
            pdf = os.path.join(folder, "a.pdf")
            make_pdf(pdf, [LINE])
            with mock.patch.dict(os.environ, {}, clear=False), \
                    mock.patch.object(p.shutil, "which", return_value=None):
                os.environ.pop("MINERU_KIT", None)
                code, out = run(pdf, "--engine", "mineru")
            self.assertEqual(code, 2)
            self.assertIn("MinerU", out)

    def test_runs_locally_and_drops_embedded_images(self):
        def fake(command, **_):
            self.assertNotIn("--remote", command)
            self.assertEqual(command[-2:], ["--tier", "basic"])
            target = command[command.index("-o") + 1]
            pathlib.Path(target).write_text(
                f"# Title\n{LINE}\n![](data:image/png;base64,AAAA)\n", encoding="utf-8")

        with tempfile.TemporaryDirectory() as folder:
            pdf = os.path.join(folder, "a.pdf")
            make_pdf(pdf, [LINE])
            with mock.patch.object(p, "find_mineru", return_value="mineru-kit"), \
                    mock.patch.object(p.subprocess, "run", side_effect=fake):
                code, _ = run(pdf, "--engine", "mineru")
            text = pathlib.Path(folder, "a.md").read_text(encoding="utf-8")
            self.assertEqual(code, 0)
            self.assertNotIn("base64", text)
            self.assertIn("28.47", text)


@unittest.skipUnless(HAS_PYPDF, "pypdf not installed")
class PypdfTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.pdf = os.path.join(self.folder.name, "study.pdf")
        self.out = pathlib.Path(self.folder.name, "study.md")

    def test_text_with_page_markers(self):
        make_pdf(self.pdf, [LINE, LINE])
        code, _ = run(self.pdf)
        text = self.out.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertIn("<!-- page 2 -->", text)
        self.assertIn("28.47", text)

    def test_page_without_text_is_reported(self):
        make_pdf(self.pdf, [LINE, ""])
        code, out = run(self.pdf)
        self.assertEqual(code, 1)
        self.assertIn("page(s) 2", out)

    def test_existing_file_is_kept(self):
        make_pdf(self.pdf, [LINE])
        self.out.write_text("my review", encoding="utf-8")
        code, _ = run(self.pdf)
        self.assertEqual(code, 2)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "my review")
        self.assertEqual(run(self.pdf, "--force")[0], 0)

    def test_damaged_file_does_not_stop_the_others(self):
        make_pdf(self.pdf, [LINE])
        bad = os.path.join(self.folder.name, "bad.pdf")
        pathlib.Path(bad).write_bytes(b"not a pdf")
        code, _ = run(bad, self.pdf, "--lang", "ar")
        self.assertEqual(code, 2)
        self.assertTrue(self.out.exists())


if __name__ == "__main__":
    unittest.main()
