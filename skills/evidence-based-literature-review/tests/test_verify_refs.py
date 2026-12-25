"""Offline tests: python -m unittest discover -s tests (from the skill folder)."""
import importlib.util
import pathlib
import unittest

SPEC = importlib.util.spec_from_file_location(
    "verify_refs", pathlib.Path(__file__).parents[1] / "scripts" / "verify_refs.py")
v = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(v)

WORK = {
    "DOI": "10.1000/abc", "title": ["Deep learning"], "author": [{"family": "LeCun"}],
    "issued": {"date-parts": [[2015]]}, "volume": "521", "page": "436-444",
}
GOOD = "LeCun, Y. (2015). Deep learning. Nature, 521, 436-444. https://doi.org/10.1000/abc"


class Fake:
    def __init__(self, work=WORK, status=200, handle=(404, None)):
        self.work, self.status, self.handle = work, status, handle

    def get(self, url):
        if url.startswith(v.HANDLES):
            return self.handle
        if "query.bibliographic" in url:
            return self.status, {"message": {"items": [self.work]}}
        return self.status, {"message": self.work} if self.status == 200 else None


def status(entry, **fake):
    return v.check_entry(entry, Fake(**fake))[0]["status"]


class Parsing(unittest.TestCase):
    def test_doi_keeps_balanced_parentheses(self):
        text = "(see https://doi.org/10.1016/S0140-6736(97)11096-0)."
        self.assertEqual(v.find_dois(text), ["10.1016/S0140-6736(97)11096-0"])

    def test_markdown_link_counts_once(self):
        text = "[10.1000/abc](https://doi.org/10.1000/abc)"
        self.assertEqual(v.find_dois(text), ["10.1000/abc"])

    def test_reads_only_the_reference_section(self):
        text = "# T\n\n10.1000/body\n\n## 9. المراجع\n\n- One 10.1000/a\n- Two\n\n## Appendix\n\nno"
        self.assertEqual(v.split_markdown(v.reference_section(text)), ["One 10.1000/a", "Two"])

    def test_missing_section(self):
        self.assertIsNone(v.reference_section("# Title\n\ntext"))


class Verdicts(unittest.TestCase):
    def test_match(self):
        self.assertEqual(status(GOOD), "VERIFIED")

    def test_wrong_title_year_author(self):
        for bad in (GOOD.replace("Deep learning", "Shallow reasoning in cats"),
                    GOOD.replace("2015", "2012"), GOOD.replace("LeCun", "Smith")):
            self.assertEqual(status(bad), "MISMATCH", bad)

    def test_wrong_pages(self):
        self.assertEqual(status(GOOD.replace("436-444", "1-9")), "REVIEW")

    def test_retraction_beats_mismatch(self):
        work = dict(WORK, **{"updated-by": [{"type": "retraction", "DOI": "10.1000/r"}]})
        self.assertEqual(status(GOOD.replace("2015", "2012"), work=work), "RETRACTED")

    def test_expression_of_concern(self):
        work = dict(WORK, **{"updated-by": [{"type": "expression-of-concern"}]})
        self.assertEqual(status(GOOD, work=work), "CONCERN")

    def test_correction_is_only_a_note(self):
        work = dict(WORK, **{"updated-by": [{"type": "correction"}]})
        self.assertEqual(status(GOOD, work=work), "VERIFIED")

    def test_bare_doi_is_found_not_verified(self):
        self.assertEqual(status("10.1000/abc"), "FOUND")

    def test_invented_doi(self):
        self.assertEqual(status(GOOD, status=404), "NOT_FOUND")

    def test_doi_from_another_registry(self):
        self.assertEqual(status(GOOD, status=404, handle=(200, {"responseCode": 1})), "OUTSIDE_CROSSREF")

    def test_network_failure_is_never_verified(self):
        self.assertEqual(status(GOOD, status=0), "ERROR")
        self.assertEqual(status(GOOD, status=404, handle=(0, None)), "ERROR")

    def test_candidate_is_not_verification(self):
        result = v.check_entry("LeCun, Y. (2015). Deep learning.", Fake())[0]
        self.assertEqual(result["status"], "NO_DOI")
        self.assertIn("10.1000/abc", result["notes"][0])


if __name__ == "__main__":
    unittest.main()
