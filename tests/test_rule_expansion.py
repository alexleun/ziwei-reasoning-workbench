from __future__ import annotations

import copy
import unittest
from pathlib import Path

from scripts.kb import agent_tools as at
from scripts.kb import clauses as cl
from scripts.kb import compile_classical_rules as cr
from scripts.kb import provenance as prov
from scripts.kb.provenance import ToolError

ROOT = Path(__file__).resolve().parents[1]
BIRTH = {
    "calendar": "solar",
    "date": "1990-01-01",
    "time": "12:00",
    "gender": "male",
    "location": "洛陽",
}
QUERY = {"year": 2027, "month": 6}


class RuleExpansionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = prov.version_metadata()
        cls.cast = at._dispatch(
            "chart.cast", {"birth": BIRTH, "query": QUERY}, cls.version
        )

    def test_clause_condition_enrichment_and_compiler_determinism(self):
        clauses = cl.load_clauses()
        self.assertEqual(len(clauses), 190)
        conditioned = [c for c in clauses if c.get("condition_expr") is not None]
        self.assertGreaterEqual(len(conditioned), 130)
        self.assertEqual(cl.validate_clauses(), [])
        self.assertEqual(cr.check_documents(), [])
        classical_doc, method_doc = cr.build_documents()
        self.assertEqual(len(classical_doc["rules"]), 134)
        self.assertEqual(len(method_doc["rules"]), 25)
        self.assertTrue(all(r["review_status"] == "draft" for r in classical_doc["rules"] + method_doc["rules"]))
        classical_by_id = {r["rule_id"]: r for r in classical_doc["rules"]}
        method_by_id = {r["rule_id"]: r for r in method_doc["rules"]}
        self.assertIn("CLS-RULE-QUANSHU-V3-081-01", classical_by_id)
        self.assertEqual(classical_by_id["CLS-RULE-QUANSHU-V3-081-01"]["source"][0]["clause_id"], "CL-QUANSHU-V3-081-01")
        self.assertIn("METHOD-RULE-004", method_by_id)
        self.assertTrue(method_by_id["METHOD-RULE-004"]["knowledge_refs"])

        # clause validation still rejects malformed enriched condition
        bad = copy.deepcopy(clauses[0])
        bad["condition_expr"] = {"all": [{"fact": "unknown.path", "op": "equals", "value": 1}]}
        self.assertTrue(any("condition_expr" in e for e in cl.validate_clauses([bad])))

    def test_rule_and_method_coverage_visible(self):
        validation = at._dispatch("validate", {}, self.version)
        counts = validation["counts"]
        self.assertGreaterEqual(counts["entries_active"], 798)
        self.assertGreaterEqual(counts["assertions_active"], 318)
        self.assertGreaterEqual(counts["rules_active"], 186)
        self.assertEqual(counts["clauses_active"], 190)
        rules_coverage = validation["knowledge_layer_scope_coverage"]["rules"]
        by_layer = rules_coverage["by_layer_scope"]
        for layer in ("natal", "big_limit", "annual", "monthly", "daily", "hourly", "pan_variant"):
            self.assertGreater(by_layer.get(layer, 0), 0, layer)
        self.assertEqual(rules_coverage["by_review_status"], {"draft": 186})
        self.assertEqual(validation["clause_coverage"]["total"], 190)
        self.assertEqual(validation["clause_coverage"]["condition_expr_count"], 134)
        self.assertEqual(validation["clause_coverage"]["orphan_links"], [])

    def test_method_and_derived_rules_searchable(self):
        method_entries = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "work": "METHOD", "limit": 50},
            self.version,
        )
        self.assertEqual(method_entries["page_info"]["total"], 25)
        self.assertTrue(all(i["review_status"] == "draft" for i in method_entries["items"]))

        method_assertions = at._dispatch(
            "knowledge.search",
            {"kind": "assertion", "work": "METHOD", "layer": "pan_variant", "limit": 10},
            self.version,
        )
        self.assertEqual(method_assertions["page_info"]["total"], 3)

        temporal_rules = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "QUANSHU", "layer": "big_limit", "limit": 50},
            self.version,
        )
        self.assertGreaterEqual(temporal_rules["page_info"]["total"], 20)
        self.assertTrue(all("big_limit" in i["layer_scope"] for i in temporal_rules["items"]))
        self.assertTrue(any(i["rule_id"].startswith("CLS-RULE-") for i in temporal_rules["items"]))

        monthly = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "METHOD", "layer": "monthly", "limit": 10},
            self.version,
        )
        self.assertGreaterEqual(monthly["page_info"]["total"], 4)
        self.assertTrue(any(i["rule_id"].startswith("METHOD-RULE-") for i in monthly["items"]))

        lift = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "query": "空宮借星", "limit": 10},
            self.version,
        )
        self.assertTrue(any(i["rule_id"] == "METHOD-RULE-004" for i in lift["items"]))

        clause_rule = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "CLS-RULE-QUANSHU-V3-081-01"},
            self.version,
        )
        self.assertEqual(clause_rule["item"]["source"][0]["clause_id"], "CL-QUANSHU-V3-081-01")
        self.assertEqual(clause_rule["item"]["layer_scope"], ["big_limit"])
        self.assertEqual(clause_rule["item"]["review_status"], "draft")

        method_rule = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "METHOD-RULE-004"},
            self.version,
        )
        self.assertEqual(method_rule["item"]["rule_kind"], "procedure")
        self.assertIn("METHOD-AS-004", {r["assertion_id"] for r in method_rule["item"]["knowledge_refs"]})

    def test_rule_condition_match_remains_structural_hint(self):
        search = at._dispatch(
            "knowledge.search",
            {
                "kind": "rule", "work": "METHOD", "palace": "命宮",
                "chart": self.cast["chart"], "chart_layer": "natal", "limit": 5,
            },
            self.version,
        )
        self.assertTrue(search["items"])
        hints = [i.get("condition_match") for i in search["items"] if i.get("condition_match")]
        self.assertTrue(hints)
        self.assertTrue(any(h["status"] == "matched" for h in hints))
        self.assertTrue(all(h["semantic_review_required"] is True for h in hints))
        with self.assertRaises(ToolError) as err:
            at._dispatch("knowledge.get", {"kind": "rule", "id": "CLS-RULE-NO-SUCH"}, self.version)
        self.assertEqual(err.exception.code, "not_found")


if __name__ == "__main__":
    unittest.main()
