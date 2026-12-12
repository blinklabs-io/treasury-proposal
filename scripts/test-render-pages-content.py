#!/usr/bin/env python3
"""Exercise the Pages renderer through its build entry point."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class PagesBuildTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        for directory in ("docs/site", "journal", "metadata/transactions"):
            shutil.copytree(ROOT / directory, self.root / directory)
        reports = self.root / "docs/reports"
        reports.mkdir()
        monthly = (ROOT / "docs/reports/2026-09-report.md").read_text()
        (reports / "2026-09-report.md").write_text(monthly)
        # Both reports end on the same date; quarterly must win.
        self.quarterly = reports / "2026-Q3-report.md"
        self.quarterly.write_text(monthly.replace("September 2026", "Q3 2026"))
        (self.root / "scripts").mkdir()
        for name in ("build-pages.sh", "render-pages-content.py"):
            shutil.copy2(ROOT / "scripts" / name, self.root / "scripts" / name)

    def build(self):
        return subprocess.run(
            ["bash", str(self.root / "scripts/build-pages.sh")],
            text=True, capture_output=True,
        )

    def assert_build_fails(self, diagnostic):
        result = self.build()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertFalse((self.root / "_site/.nojekyll").exists())

    def test_quarterly_status_is_rendered(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.root / "_site/index.html").read_text()
        self.assertIn('Based on <a href="https://github.com/blinklabs-io/treasury-proposal/blob/main/docs/reports/2026-Q3-report.md">', page)
        self.assertIn("Q3 2026 — In progress", page)
        self.assertIn("Q2 2026: Complete", page)
        self.assertLess(page.index("Q3 2026 — In progress"), page.index("Q2 2026 — Complete"))
        self.assertIn('<span class="status-scope">Operational hardening and storage scalability</span>', page)
        self.assertIn('<span class="status-note">Storage and parity validation advanced; audit engagement is not recorded as started.</span>', page)
        self.assertNotIn("<!-- GENERATED_", page)

    def test_latest_report_without_milestones_fails(self):
        self.quarterly.write_text(self.quarterly.read_text().replace("## Milestones", "## Other"))
        self.assert_build_fails("milestone")

    def test_missing_and_duplicate_quarters_fail(self):
        for replacement in ("Q5 2026:", "Q2 2026:"):
            with self.subTest(replacement=replacement):
                original = self.quarterly.read_text()
                self.quarterly.write_text(original.replace("Q3 2026:", replacement))
                self.assert_build_fails("expected exactly one milestone")
                self.quarterly.write_text(original)

    def test_unknown_status_fails(self):
        self.quarterly.write_text(self.quarterly.read_text().replace("| In progress |", "| Update |"))
        self.assert_build_fails("status")

    def test_missing_roadmap_placeholder_fails(self):
        template = self.root / "docs/site/index.html"
        template.write_text(template.read_text().replace("<!-- GENERATED_Q3_2026_STATUS -->", "stale status"))
        self.assert_build_fails("GENERATED_Q3_2026_STATUS")

    def test_no_reports_fails(self):
        for report in self.quarterly.parent.glob("*.md"):
            report.unlink()
        self.assert_build_fails("report")

    def test_incomplete_latest_report_is_not_skipped(self):
        self.quarterly.write_text(self.quarterly.read_text().replace("## Summary", "## Other"))
        self.assert_build_fails("Summary")

    def test_new_claim_updates_totals_bars_and_milestone_list(self):
        def rendered():
            result = self.build()
            self.assertEqual(result.returncode, 0, result.stderr)
            return (self.root / "_site/index.html").read_text()

        def row(page, milestone):
            return re.search(rf'<tr data-milestone="{milestone}">.*?</tr>', page).group()

        page = rendered()
        self.assertIn("8 of 14 milestone claims recorded", page)
        self.assertIn('width:45.53%', page)
        self.assertIn('695,833.33 USDCx</strong> claimed', page)
        self.assertIn('832,500.00 USDCx</strong> unclaimed', page)
        self.assertIn('500,000.00 USDCx marked paused', page)
        self.assertIn('Unclaimed · Paused at funding', row(page, "M-10"))
        self.assertIn('>Unclaimed</span>', row(page, "M-8"))

        journal = self.root / "journal"
        claim = (journal / "2026-10-16-milestone-claim.md").read_text()
        (journal / "2026-12-11-test-claim.md").write_text(
            claim.replace("2026-10-16", "2026-12-11"),
        )
        metadata = self.root / "metadata/transactions"
        withdrawal = json.loads((metadata / "2026-10-16-milestone-claim.json").read_text())
        withdrawal["1694"]["body"]["milestones"] = {"M-8": {"comment": "Test fixture"}}
        (metadata / "2026-12-11-test-claim.json").write_text(json.dumps(withdrawal))

        page = rendered()
        self.assertIn("9 of 14 milestone claims recorded", page)
        self.assertIn('width:45.80%', page)
        self.assertIn('700,000.00 USDCx</strong> claimed', page)
        self.assertIn('828,333.33 USDCx</strong> unclaimed', page)
        self.assertIn('width:50.00%', page)
        self.assertIn('Last recorded claim: <time datetime="2026-12-11">', page)
        self.assertIn('journal/2026-12-11-test-claim.md', row(page, "M-8"))
        self.assertIn('Unclaimed · Paused at funding', row(page, "M-10"))
        self.assertEqual(page.count('data-milestone='), 14)

    def test_missing_funding_metadata_fails(self):
        for metadata in (self.root / "metadata/transactions").glob("*.json"):
            metadata.unlink()
        self.assert_build_fails("funding")


if __name__ == "__main__":
    unittest.main()
