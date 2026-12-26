from __future__ import annotations

import unittest
from pathlib import Path

from scripts.kb import agent_tools as at
from scripts.kb import compile_classical_rules as cr
from scripts.kb import compile_quanshu_claim_rules as qcr
from scripts.kb import provenance as prov
from scripts.kb.provenance import ToolError
from scripts.kb.rule_ambiguity import classify_rule
from tests.test_clean_workbench import BIRTH, QUERY

ROOT = Path(__file__).resolve().parents[1]


class YiFoundationsTemporalDisambiguationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = prov.version_metadata()
        cls.cast = at._dispatch(
            "chart.cast",
            {"birth": BIRTH, "query": {**QUERY, "day": 15, "hour": "12:00"}},
            cls.version,
        )

    def test_yi_wuxing_foundational_principles_recorded_and_searchable(self):
        foundations = (ROOT / "docs/FOUNDATIONS.md").read_text(encoding="utf-8")
        for term in (
            "易變", "氣理", "五行生剋制化", "代數統計", "星象為型而上",
            "不是高精度科學", "不是宿命論", "不設人類專家審核",
        ):
            self.assertIn(term, foundations)
        for rel in ("README.md", "AGENTS.md"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("FOUNDATIONS.md", text)
        skill = (ROOT / ".opencode/skills/ziwei-reasoning-workbench/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("星象為型而上", skill)
        self.assertIn("no human-expert review", skill)
        prompt = __import__("scripts.kb.llm_consult", fromlist=["SYSTEM_PROMPT"]).SYSTEM_PROMPT
        self.assertIn("星象為型而上", prompt)
        self.assertIn("不是宿命論", prompt)

        entries = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "work": "METHOD", "query": "原則筆記", "limit": 30, "max_bytes": 131072},
            self.version,
        )
        self.assertEqual(entries["page_info"]["total"], 18)
        self.assertTrue(all(i["section_id"] == "METHOD-FOUNDATION" for i in entries["items"]))
        self.assertTrue(all(i["review_status"] == "draft" for i in entries["items"]))
        rule = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "METHOD-RULE-099"}, self.version
        )["item"]
        self.assertIn("易變為體", rule["description"])
        self.assertEqual(rule["review_status"], "draft")
        self.assertEqual(rule["layer_scope"], ["natal", "big_limit", "annual", "monthly", "daily", "hourly"])

    def test_temporal_high_resolution_rules_and_coverage(self):
        validation = at._dispatch("validate", {}, self.version)
        counts = validation["counts"]
        self.assertGreaterEqual(counts["entries_active"], 929)
        self.assertGreaterEqual(counts["assertions_active"], 449)
        self.assertGreaterEqual(counts["rules_active"], 4066)
        temporal = validation["knowledge_layer_scope_coverage"]["temporal_layers"]["per_layer"]
        self.assertGreaterEqual(temporal["monthly"]["rules"], 50)
        self.assertGreaterEqual(temporal["daily"]["rules"], 42)
        self.assertGreaterEqual(temporal["hourly"]["rules"], 41)
        self.assertGreaterEqual(temporal["monthly"]["rules_with_specific_condition"], 12)
        self.assertGreaterEqual(temporal["daily"]["rules_with_specific_condition"], 8)
        self.assertGreaterEqual(temporal["hourly"]["rules_with_specific_condition"], 8)
        self.assertGreaterEqual(temporal["big_limit"]["rules_with_specific_condition"], 20)
        self.assertGreaterEqual(temporal["annual"]["rules_with_specific_condition"], 20)

        monthly = at._dispatch(
            "knowledge.search",
            {
                "kind": "rule", "work": "METHOD", "query": "流月高解析規則",
                "limit": 20, "max_bytes": 131072,
            },
            self.version,
        )
        self.assertEqual(monthly["page_info"]["total"], 12)
        self.assertTrue(all(i["review_status"] == "draft" for i in monthly["items"]))
        first = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "METHOD-RULE-117"}, self.version
        )["item"]
        text = str(first["condition"])
        self.assertIn("context.layer", text)
        self.assertIn("palace.命宮.visible_sihua.化祿", text)
        self.assertIn("palace.命宮.visible_sihua.化忌", text)
        self.assertEqual(first["layer_scope"], ["monthly"])

        # Every new temporal rule's layer facts must evaluate without unknown path errors.
        for layer in ("monthly", "daily", "hourly", "annual", "big_limit"):
            result = at._dispatch(
                "knowledge.search",
                {
                    "kind": "rule", "work": "METHOD", "layer": layer,
                    "chart": self.cast["chart"], "chart_layer": layer,
                    "limit": 30, "max_bytes": 131072,
                },
                self.version,
            )
            hints = [i["condition_match"] for i in result["items"] if i.get("condition_match")]
            self.assertTrue(hints, layer)
            self.assertTrue(all(h.get("status") != "unknown" for h in hints), layer)
        self.assertEqual(cr.check_documents(), [])

    def test_broad_rule_ambiguity_metadata_filter_ranking_and_summary(self):
        high = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-002-0001"}, self.version
        )["item"]
        self.assertEqual(high["disambiguation"]["ambiguity_level"], "high")
        self.assertTrue(high["disambiguation"]["requires_explicit_source_review"])
        self.assertIn("palace_stars_not_empty_only", high["disambiguation"]["reasons"])
        medium = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-010-0001"}, self.version
        )["item"]
        self.assertEqual(medium["disambiguation"]["ambiguity_level"], "medium")
        low = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-041-0002"}, self.version
        )["item"]
        self.assertEqual(low["disambiguation"]["ambiguity_level"], "low")

        for level, expected in (("high", 1628), ("medium", 120), ("low", 20)):
            result = at._dispatch(
                "knowledge.search",
                {
                    "kind": "rule", "work": "QUANSHU", "ambiguity": level,
                    "limit": 5, "max_bytes": 131072,
                },
                self.version,
            )
            self.assertEqual(result["page_info"]["total"], expected)
            self.assertTrue(all(
                i["disambiguation"]["ambiguity_level"] == level
                for i in result["items"]
            ))
        with self.assertRaises(ToolError) as err:
            at._dispatch(
                "knowledge.search",
                {"kind": "entry", "ambiguity": "high", "limit": 5},
                self.version,
            )
        self.assertEqual(err.exception.code, "invalid_input")

        # Specific matched rules should rank ahead of matched high-ambiguity broad rules.
        ranked = at._dispatch(
            "knowledge.search",
            {
                "kind": "rule", "work": "QUANSHU", "query": "化祿",
                "chart": self.cast["chart"], "chart_layer": "natal", "palace": "命宮",
                "limit": 20, "max_bytes": 131072,
            },
            self.version,
        )
        matched = [i for i in ranked["items"] if (i.get("condition_match") or {}).get("status") == "matched"]
        non_high = next((idx for idx, i in enumerate(matched)
                         if i["disambiguation"]["ambiguity_level"] != "high"), None)
        high_idx = next((idx for idx, i in enumerate(matched)
                         if i["disambiguation"]["ambiguity_level"] == "high"), None)
        self.assertIsNotNone(non_high)
        if high_idx is not None:
            self.assertLess(non_high, high_idx)
        self.assertTrue(all(
            "rule_ambiguity" in (i.get("condition_match") or {}) for i in matched
        ))

        validation = at._dispatch("validate", {}, self.version)
        summary = validation["broad_rule_ambiguity"]
        self.assertEqual(summary["broad_rules_total"], 1768)
        self.assertEqual(summary["by_level"]["high"], 1628)
        self.assertEqual(summary["by_level"]["medium"], 120)
        self.assertEqual(summary["by_level"]["low"], 20)
        self.assertEqual(summary["ambiguous_broad_rules"], 1748)
        self.assertTrue(0.0 < summary["high_ambiguity_ratio_of_broad"] < 1.0)
        self.assertEqual(qcr.check_document(), [])

        # Non-broad rules classify as ambiguity_level=none.
        method_rule = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "METHOD-RULE-099"}, self.version
        )["item"]
        self.assertEqual(method_rule["disambiguation"]["ambiguity_level"], "none")
        self.assertEqual(classify_rule({"rule_id": "X"})["ambiguity_level"], "none")


if __name__ == "__main__":
    unittest.main()
