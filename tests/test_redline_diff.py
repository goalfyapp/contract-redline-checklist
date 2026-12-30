"""Unit tests for the Deterministic Contract Commercial-Term Redline Checker."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "checker"))

import redline_diff  # noqa: E402


class TestVendorMSAFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.v1_text = (REPO_ROOT / "samples" / "vendor_msa_v1.txt").read_text(
            encoding="utf-8"
        )
        self.v2_text = (REPO_ROOT / "samples" / "vendor_msa_v2.txt").read_text(
            encoding="utf-8"
        )
        self.report = redline_diff.compare_contracts(self.v1_text, self.v2_text)
        self.by_rule = {f["rule_id"]: f for f in self.report["findings"]}

    def test_detects_all_five_commercial_changes_with_exact_citations(self) -> None:
        self.assertEqual(self.report["summary"]["findings_total"], 5)
        self.assertEqual(self.report["summary"]["unchanged_checked"], 0)
        self.assertTrue(self.report["summary"]["requires_counsel_review"])
        self.assertEqual(
            set(self.by_rule.keys()),
            {
                "renewal_notice_change",
                "payment_terms_change",
                "liability_cap_change",
                "breach_termination_change",
                "governing_law_dispute_change",
            },
        )

    def test_renewal_notice_30_to_90_days_and_12_to_24_months(self) -> None:
        f = self.by_rule["renewal_notice_change"]
        self.assertEqual(f["v1_citation"]["clause_id"], "Section 3.2")
        self.assertEqual(f["v1_citation"]["page_start"], 2)
        self.assertEqual(f["v2_citation"]["clause_id"], "Section 3.2")
        self.assertEqual(f["v2_citation"]["page_start"], 2)
        self.assertEqual(f["v1_citation"]["extracted_terms"]["opt_out_notice_days"], 30)
        self.assertEqual(f["v2_citation"]["extracted_terms"]["opt_out_notice_days"], 90)
        self.assertEqual(f["v1_citation"]["extracted_terms"]["renewal_term_months"], 12)
        self.assertEqual(f["v2_citation"]["extracted_terms"]["renewal_term_months"], 24)

    def test_payment_terms_net_45_acceptance_to_net_15_invoice_date(self) -> None:
        f = self.by_rule["payment_terms_change"]
        self.assertEqual(f["v1_citation"]["clause_id"], "Section 4.1")
        self.assertEqual(f["v1_citation"]["page_start"], 2)
        self.assertEqual(f["v1_citation"]["extracted_terms"]["payment_days"], 45)
        self.assertEqual(f["v2_citation"]["extracted_terms"]["payment_days"], 15)
        self.assertEqual(
            f["v1_citation"]["extracted_terms"]["payment_trigger"], "written_acceptance"
        )
        self.assertEqual(
            f["v2_citation"]["extracted_terms"]["payment_trigger"], "invoice_date"
        )
        self.assertEqual(f["v1_citation"]["extracted_terms"]["late_fee_monthly_pct"], 1.0)
        self.assertEqual(f["v2_citation"]["extracted_terms"]["late_fee_monthly_pct"], 2.0)

    def test_liability_cap_reduction_and_symmetry_shift(self) -> None:
        f = self.by_rule["liability_cap_change"]
        self.assertEqual(f["v1_citation"]["clause_id"], "Section 7.1")
        self.assertEqual(f["v1_citation"]["page_start"], 3)
        self.assertEqual(f["v1_citation"]["extracted_terms"]["fee_cap_months"], 12)
        self.assertEqual(f["v2_citation"]["extracted_terms"]["fee_cap_months"], 3)
        self.assertEqual(f["v1_citation"]["extracted_terms"]["dollar_cap"], "$150,000")
        self.assertEqual(f["v2_citation"]["extracted_terms"]["dollar_cap"], "$25,000")
        self.assertEqual(f["v1_citation"]["extracted_terms"]["cap_symmetry"], "mutual")
        self.assertEqual(f["v2_citation"]["extracted_terms"]["cap_symmetry"], "vendor_only")

    def test_breach_cure_and_unilateral_termination_shift(self) -> None:
        f = self.by_rule["breach_termination_change"]
        self.assertEqual(f["v1_citation"]["clause_id"], "Section 8.1")
        self.assertEqual(f["v1_citation"]["page_start"], 3)
        self.assertEqual(f["v1_citation"]["extracted_terms"]["cure_period_days"], 30)
        self.assertEqual(f["v2_citation"]["extracted_terms"]["cure_period_days"], 10)
        self.assertTrue(
            f["v1_citation"]["extracted_terms"]["customer_convenience_termination"]
        )
        self.assertFalse(
            f["v2_citation"]["extracted_terms"]["customer_convenience_termination"]
        )
        self.assertFalse(
            f["v1_citation"]["extracted_terms"]["unilateral_vendor_termination"]
        )
        self.assertTrue(
            f["v2_citation"]["extracted_terms"]["unilateral_vendor_termination"]
        )
        self.assertTrue(f["v2_citation"]["extracted_terms"]["accelerated_fees"])

    def test_governing_law_delaware_courts_to_texas_arbitration(self) -> None:
        f = self.by_rule["governing_law_dispute_change"]
        self.assertEqual(f["v1_citation"]["clause_id"], "Section 9.1")
        self.assertEqual(f["v1_citation"]["page_start"], 4)
        self.assertEqual(
            f["v1_citation"]["extracted_terms"]["governing_law"], "State of Delaware"
        )
        self.assertEqual(
            f["v2_citation"]["extracted_terms"]["governing_law"], "State of Texas"
        )
        self.assertEqual(f["v1_citation"]["extracted_terms"]["dispute_forum"], "courts")
        self.assertEqual(
            f["v2_citation"]["extracted_terms"]["dispute_forum"], "binding_arbitration"
        )
        self.assertFalse(
            f["v1_citation"]["extracted_terms"]["prevailing_party_fee_shifting"]
        )
        self.assertTrue(
            f["v2_citation"]["extracted_terms"]["prevailing_party_fee_shifting"]
        )

    def test_every_finding_enforces_mandatory_citations_and_counsel_gate(self) -> None:
        for f in self.report["findings"]:
            self.assertTrue(f["finding_id"].startswith("RL-"))
            self.assertTrue(f["requires_counsel_review"])
            self.assertGreaterEqual(len(f["commercial_delta"]), 1)
            for cite_key in ("v1_citation", "v2_citation"):
                cite = f[cite_key]
                self.assertIsNotNone(cite)
                self.assertTrue(cite["clause_id"].startswith("Section "))
                self.assertGreaterEqual(cite["page_start"], 1)
                self.assertGreaterEqual(cite["line_start"], 1)
                self.assertGreaterEqual(cite["line_end"], cite["line_start"])
                self.assertTrue(cite["excerpt"].strip())


class TestEdgeCasesAndResilience(unittest.TestCase):
    def test_identical_versions_emit_zero_findings(self) -> None:
        v1_text = (REPO_ROOT / "samples" / "vendor_msa_v1.txt").read_text(
            encoding="utf-8"
        )
        report = redline_diff.compare_contracts(v1_text, v1_text)
        self.assertEqual(report["summary"]["findings_total"], 0)
        self.assertEqual(report["summary"]["unchanged_checked"], 5)

    def test_renumbered_section_still_matches_and_cites_both_numbers(self) -> None:
        v1 = (
            "--- Page 1 ---\n"
            "Section 7.1 Limitation of Liability\n"
            "Either party's aggregate liability shall not exceed the total fees paid during the preceding 12 months.\n"
        )
        v2 = (
            "--- Page 2 ---\n"
            "Section 9.3 Limitation of Liability\n"
            "Vendor's aggregate liability shall not exceed the total fees paid during the preceding 3 months.\n"
        )
        report = redline_diff.compare_contracts(v1, v2)
        self.assertEqual(report["summary"]["findings_total"], 1)
        f = report["findings"][0]
        self.assertEqual(f["rule_id"], "liability_cap_change")
        self.assertEqual(f["v1_citation"]["clause_id"], "Section 7.1")
        self.assertEqual(f["v1_citation"]["page_start"], 1)
        self.assertEqual(f["v2_citation"]["clause_id"], "Section 9.3")
        self.assertEqual(f["v2_citation"]["page_start"], 2)

    def test_newly_inserted_auto_renewal_clause_in_v2_is_flagged(self) -> None:
        v1 = (
            "--- Page 1 ---\n"
            "Section 1.1 Scope of Services\n"
            "Vendor shall deliver consulting services.\n"
        )
        v2 = (
            "--- Page 1 ---\n"
            "Section 1.1 Scope of Services\n"
            "Vendor shall deliver consulting services.\n"
            "--- Page 2 ---\n"
            "Section 2.1 Auto-Renewal\n"
            "This Agreement shall automatically renew for successive 12-month periods unless 60 days prior written notice is delivered.\n"
        )
        report = redline_diff.compare_contracts(v1, v2)
        self.assertEqual(report["summary"]["findings_total"], 1)
        f = report["findings"][0]
        self.assertEqual(f["rule_id"], "renewal_notice_change")
        self.assertEqual(f["change_type"], "added_in_v2")
        self.assertIsNone(f["v1_citation"])
        self.assertEqual(f["v2_citation"]["clause_id"], "Section 2.1")
        self.assertEqual(f["v2_citation"]["page_start"], 2)

    def test_rules_yaml_and_json_stay_in_sync(self) -> None:
        rules_json = json.loads(
            (REPO_ROOT / "rules" / "redline_rules.json").read_text(encoding="utf-8")
        )
        yaml_text = (REPO_ROOT / "rules" / "redline_rules.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn(rules_json["disclaimer"], yaml_text)
        for rule in rules_json["rules"]:
            self.assertIn(f"rule_id: {rule['rule_id']}", yaml_text)
            self.assertIn(f"category: {rule['category']}", yaml_text)

    def test_schema_file_is_valid_json_draft_2020_12(self) -> None:
        schema = json.loads(
            (REPO_ROOT / "schema" / "redline_finding.schema.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            schema["$schema"], "https://json-schema.org/draft/2020-12/schema"
        )
        self.assertIs(schema["properties"]["requires_counsel_review"]["const"], True)


class TestCLIContract(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(REPO_ROOT / "checker" / "redline_diff.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_human_report_exits_zero_without_strict(self) -> None:
        proc = self._run_cli(
            "--v1",
            str(REPO_ROOT / "samples" / "vendor_msa_v1.txt"),
            "--v2",
            str(REPO_ROOT / "samples" / "vendor_msa_v2.txt"),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Commercial changes detected: 5 / 5 rules", proc.stdout)
        self.assertIn("Section 3.2", proc.stdout)
        self.assertIn("p.2", proc.stdout)

    def test_cli_strict_exits_two_on_changes(self) -> None:
        proc = self._run_cli(
            "--v1",
            str(REPO_ROOT / "samples" / "vendor_msa_v1.txt"),
            "--v2",
            str(REPO_ROOT / "samples" / "vendor_msa_v2.txt"),
            "--strict",
        )
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("STRICT MODE", proc.stdout)

    def test_cli_strict_exits_zero_when_identical(self) -> None:
        v1 = str(REPO_ROOT / "samples" / "vendor_msa_v1.txt")
        proc = self._run_cli("--v1", v1, "--v2", v1, "--strict")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_cli_json_flag_emits_valid_json(self) -> None:
        proc = self._run_cli(
            "--v1",
            str(REPO_ROOT / "samples" / "vendor_msa_v1.txt"),
            "--v2",
            str(REPO_ROOT / "samples" / "vendor_msa_v2.txt"),
            "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        parsed = json.loads(proc.stdout)
        self.assertEqual(parsed["summary"]["findings_total"], 5)


if __name__ == "__main__":
    unittest.main()
