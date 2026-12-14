import contextlib
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from paper_tracker import Paper, PaperIndex, append_report, crossref_paper


class PaperTrackerTests(unittest.TestCase):
    def test_crossref_metadata_and_duplicate_doi(self):
        paper = crossref_paper({
            "DOI": "10.5555/Demo(01)",
            "title": ["  A sample title  "],
            "author": [{"given": "A.", "family": "Example"}],
            "container-title": ["Example Journal"],
            "published": {"date-parts": [[2025, 4]]},
        })
        self.assertEqual(paper.title, "A sample title")
        self.assertEqual(paper.published, "2025-04")
        self.assertEqual(paper.doi, "10.5555/demo(01)")
        history = PaperIndex("[Earlier record](https://doi.org/10.5555/demo(01)).")
        self.assertFalse(history.add(paper))

    def test_distinct_dois_are_retained_and_missing_doi_uses_title_author(self):
        history = PaperIndex()
        self.assertTrue(history.add(Paper("A Sample–Title", "A. Example", "10.5555/demo1")))
        self.assertTrue(history.add(Paper("A Sample–Title", "A. Example", "10.5555/demo2")))
        self.assertFalse(history.add(Paper("a Sample Title", "a example")))

    def test_dry_run_and_safe_retry_preserve_original_bytes(self):
        with TemporaryDirectory() as directory:
            report = Path(directory) / "weekly.md"
            original = b"\xef\xbb\xbf# Original\r\n\r\nExisting notes.\r\n"
            report.write_bytes(original)
            week = date(2025, 2, 3)
            papers = [Paper("A sample title", "A. Example")]
            with contextlib.redirect_stdout(StringIO()):
                self.assertEqual(append_report(report, papers, week, "", True), 1)
            self.assertEqual(report.read_bytes(), original)
            self.assertEqual(append_report(report, papers, week, "", False), 1)
            updated = report.read_bytes()
            self.assertTrue(updated.startswith(original))
            self.assertIn(b"### A sample title\r\n", updated)
            with_doi = [Paper("a sample title", "a example", "10.5555/demo")]
            self.assertEqual(append_report(report, with_doi, week, "", False), 0)
            self.assertEqual(report.read_bytes(), updated)

    def test_zero_result_section_can_only_be_added_once(self):
        with TemporaryDirectory() as directory:
            report = Path(directory) / "weekly.md"
            week = date(2025, 2, 3)
            append_report(report, [], week, "No match", False)
            original = report.read_bytes()
            self.assertIn(b"No match", original)
            append_report(report, [], week, "No match", False)
            self.assertEqual(report.read_bytes(), original)

    def test_retry_detects_doi_in_generated_markdown_links(self):
        with TemporaryDirectory() as directory:
            report = Path(directory) / "weekly.md"
            week = date(2025, 2, 3)
            papers = [Paper("A sample title", "A. Example", "10.5555/demo(01)")]
            self.assertEqual(append_report(report, papers, week, "", False), 1)
            original = report.read_bytes()
            self.assertEqual(append_report(report, papers, week, "", False), 0)
            self.assertEqual(report.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
