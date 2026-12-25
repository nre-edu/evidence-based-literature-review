"""Offline tests: python -m unittest discover -s tests (from the skill folder)."""
import importlib.util
import pathlib
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    "screening", pathlib.Path(__file__).parents[1] / "scripts" / "screening.py")
s = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(s)

TITLE = "Burnout and quality of nursing care in public hospitals"
RIS = f"""TY  - JOUR
TI  - {TITLE}
AU  - Smith, John
PY  - 2020
DO  - 10.1000/A
ER  -
TY  - JOUR
TI  - Telehealth adoption in rural clinics: a survey
AU  - Lee, Kim
PY  - 2021
ER  -
"""
NBIB = f"""PMID- 111
DP  - 2020 Jan
TI  - Burnout and quality of nursing care
      in public hospitals.
FAU - Smith, John
LID - 10.1000/a [doi]

PMID- 222
DP  - 2022
TI  - Simulation-based learning for nursing students
FAU - Ali, Sara
"""
CSV = """Title,Authors,Year,DOI
Telehealth adoption in rural clinics - a survey,Lee K.,2021,
Simulation based learning for nursing student,Ali S.,2022,
=HYPERLINK(1) a title that starts like a formula,Doe J.,2019,
"""


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.project = s.Project(str(self.dir / "p"))
        for name, text, source in (("a.ris", RIS, "Scopus"), ("b.nbib", NBIB, "PubMed"), ("c.csv", CSV, "ERIC")):
            (self.dir / name).write_text(text, encoding="utf-8")
            self.project.add(str(self.dir / name), source)

    def tearDown(self):
        self.tmp.cleanup()

    def settle(self):
        self.project.dedup()
        for item in list(self.project.records.values()):
            for other in list(item["possible"]):
                self.project.merge(item["id"], other)

    def test_txt_is_recognised_by_content(self):
        for text in (RIS, NBIB, "AU\tTI\tPY\nDoe, J\tA &amp; B\t2020\n"):
            (self.dir / "x.txt").write_text(text, encoding="utf-8")
            self.assertTrue(s.parse_file(str(self.dir / "x.txt"))[0]["title"])
        (self.dir / "x.txt").write_text("just some notes", encoding="utf-8")
        with self.assertRaises(s.Error):
            s.parse_file(str(self.dir / "x.txt"))

    def test_first_author_forms(self):
        for name in ("Smith, John", "Smith J.", "John Smith", "Smith J., Lee K.", "Smith, J.; Lee, K."):
            self.assertEqual(s.family_name(name), "smith", name)

    def test_dedup_certain_and_doubtful(self):
        duplicates, doubtful = self.project.dedup()
        self.assertEqual((duplicates, doubtful), (2, 1))  # DOI, title+year+author; one near title

    def test_same_file_twice_is_refused(self):
        with self.assertRaises(s.Error):
            self.project.add(str(self.dir / "a.ris"), "Scopus")

    def test_not_duplicate_survives_a_second_dedup(self):
        self.project.dedup()
        rid = next(i["id"] for i in self.project.records.values() if i["possible"])
        self.project.keep(rid)
        self.assertEqual(self.project.dedup()[1], 0)

    def test_rules(self):
        self.settle()
        with self.assertRaises(s.Error):
            self.project.decide("R0003", "full-text", "include", by="AB")
        self.project.decide("R0003", "title-abstract", "include", by="AB")
        with self.assertRaises(s.Error):
            self.project.decide("R0003", "full-text", "exclude", by="AB")
        with self.assertRaises(s.Error):
            self.project.decide("R0001", "title-abstract", "include", by="AB")  # duplicate

    def test_counts_and_incomplete_flag(self):
        self.settle()
        self.assertFalse(self.project.counts()["complete"])
        primaries = [i["id"] for i in self.project.records.values() if not i["duplicate_of"]]
        self.assertEqual(len(primaries), 4)
        for rid in primaries[:3]:
            self.project.decide(rid, "title-abstract", "include", by="AB")
        self.project.decide(primaries[3], "title-abstract", "exclude", by="AB")
        self.project.decide(primaries[0], "full-text", "include", by="AB")
        self.project.decide(primaries[1], "full-text", "exclude", "wrong population", by="AB")
        self.project.decide(primaries[2], "full-text", "not-retrieved", by="AB")
        counts = self.project.counts()
        path = counts["paths"]["database"]
        self.assertEqual(
            [path[k] for k in ("identified", "duplicates_removed", "screened", "excluded_title_abstract",
                               "sought", "not_retrieved", "assessed", "excluded_full_text", "included")],
            [7, 3, 4, 1, 3, 1, 2, 1, 1])
        self.assertTrue(counts["complete"])

    def test_bad_row_applies_nothing(self):
        self.settle()
        path = self.dir / "d.csv"
        path.write_text("id,stage,decision,by\nR0003,title-abstract,include,AB\nR9999,title-abstract,include,AB\n")
        self.project.save()
        self.assertEqual(s.main(["-p", self.project.folder, "apply", str(path)]), 2)
        self.assertEqual(s.Project(self.project.folder).records["R0003"]["decisions"], {})

    def test_export_round_trip_and_formula_guard(self):
        self.settle()
        path, number = self.project.export("title-abstract")
        text = pathlib.Path(path).read_text(encoding="utf-8-sig")
        self.assertIn("'=HYPERLINK", text)
        pathlib.Path(path).write_text(text.replace("title-abstract,,,", "title-abstract,include,,"), encoding="utf-8-sig")
        self.assertEqual(self.project.apply(path, by="AB"), number)
        self.assertEqual(self.project.counts()["pending"]["title-abstract"], 0)


if __name__ == "__main__":
    unittest.main()
