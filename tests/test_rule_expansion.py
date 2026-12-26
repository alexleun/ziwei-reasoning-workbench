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
        classical_doc, method_doc, assertion_doc = cr.build_documents()
        self.assertEqual(len(classical_doc["rules"]), 134)
        self.assertEqual(len(method_doc["rules"]), 156)
        self.assertEqual(len(assertion_doc["rules"]), 765)
        self.assertTrue(all(
            r["review_status"] == "draft"
            for r in classical_doc["rules"] + method_doc["rules"] + assertion_doc["rules"]
        ))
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
        self.assertGreaterEqual(counts["entries_active"], 929)
        self.assertGreaterEqual(counts["assertions_active"], 449)
        self.assertGreaterEqual(counts["rules_active"], 4066)
        self.assertEqual(counts["clauses_active"], 190)
        rules_coverage = validation["knowledge_layer_scope_coverage"]["rules"]
        by_layer = rules_coverage["by_layer_scope"]
        for layer in ("natal", "big_limit", "annual", "monthly", "daily", "hourly", "pan_variant"):
            self.assertGreater(by_layer.get(layer, 0), 0, layer)
        self.assertGreaterEqual(by_layer["big_limit"], 168)
        self.assertGreaterEqual(by_layer["annual"], 173)
        self.assertGreaterEqual(by_layer["monthly"], 50)
        self.assertGreaterEqual(by_layer["daily"], 42)
        self.assertGreaterEqual(by_layer["hourly"], 41)
        self.assertGreaterEqual(by_layer["pan_variant"], 16)
        self.assertEqual(rules_coverage["by_review_status"], {"draft": 4066})
        self.assertEqual(validation["clause_coverage"]["total"], 190)
        self.assertEqual(validation["clause_coverage"]["condition_expr_count"], 134)
        self.assertEqual(validation["clause_coverage"]["orphan_links"], [])

    def test_method_and_derived_rules_searchable(self):
        method_entries = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "work": "METHOD", "limit": 50},
            self.version,
        )
        self.assertEqual(method_entries["page_info"]["total"], 156)
        self.assertTrue(all(i["review_status"] == "draft" for i in method_entries["items"]))

        method_assertions = at._dispatch(
            "knowledge.search",
            {"kind": "assertion", "work": "METHOD", "layer": "pan_variant", "limit": 10},
            self.version,
        )
        self.assertEqual(method_assertions["page_info"]["total"], 15)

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
            {"kind": "rule", "work": "METHOD", "layer": "monthly", "limit": 20},
            self.version,
        )
        self.assertGreaterEqual(monthly["page_info"]["total"], 16)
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

    def test_clean_room_assertion_rules_expanded_and_searchable(self):
        combos = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "COMBOS", "limit": 50},
            self.version,
        )
        self.assertEqual(combos["page_info"]["total"], 168)
        self.assertTrue(any(i["rule_id"] == "ASSERT-RULE-COMBO-AS-001" for i in combos["items"]))
        self.assertTrue(all(i["review_status"] == "draft" for i in combos["items"]))

        playbook_pan = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "PLAYBOOK", "layer": "pan_variant", "limit": 10},
            self.version,
        )
        self.assertEqual(playbook_pan["page_info"]["total"], 1)
        self.assertEqual(playbook_pan["items"][0]["rule_id"], "ASSERT-RULE-PLAYBOOK-AS-05")

        playbook_daily = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "PLAYBOOK", "layer": "daily", "limit": 10},
            self.version,
        )
        self.assertEqual(playbook_daily["page_info"]["total"], 1)
        self.assertEqual(playbook_daily["items"][0]["rule_id"], "ASSERT-RULE-PLAYBOOK-AS-04")
        self.assertEqual(playbook_daily["items"][0]["rule_kind"], "procedure")

        expanded = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "ASSERT-RULE-QUANSHU-AS-V1-010-MG"},
            self.version,
        )
        self.assertEqual(expanded["item"]["condition"]["all"][0]["value"], "紫微")
        self.assertIn("palace.命宮.main_stars", expanded["item"]["condition"]["all"][0]["fact"])
        self.assertEqual(expanded["item"]["source"][0]["work"], "QUANSHU")
        self.assertEqual(expanded["item"]["knowledge_refs"][0]["assertion_id"], "QUANSHU-AS-V1-010")

        combo_rule = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "ASSERT-RULE-COMBO-AS-001"},
            self.version,
        )
        self.assertEqual(combo_rule["item"]["source"][0]["work"], "COMBOS")
        self.assertEqual(combo_rule["item"]["knowledge_refs"][0]["assertion_id"], "COMBO-AS-001")
        self.assertEqual(combo_rule["item"]["review_status"], "draft")

    def test_quanshu_claim_rules_and_method_matrix(self):
        from scripts.kb import compile_quanshu_claim_rules as qcr

        self.assertEqual(qcr.check_document(), [])
        doc = qcr.build_document()
        self.assertEqual(len(doc["rules"]), 1768)
        self.assertTrue(all(r["review_status"] == "draft" for r in doc["rules"]))

        temporal = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "QUANSHU", "layer": "big_limit", "limit": 20},
            self.version,
        )
        self.assertGreaterEqual(temporal["page_info"]["total"], 100)
        claim_search = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "QUANSHU", "layer": "big_limit", "query": "broad", "limit": 20},
            self.version,
        )
        self.assertGreater(claim_search["page_info"]["total"], 0)
        self.assertTrue(any(i["rule_id"].startswith("QUANSHU-CLAIM-RULE-") for i in claim_search["items"]))

        claim_rule = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-010-0001"},
            self.version,
        )
        self.assertEqual(claim_rule["item"]["source"][0]["work"], "QUANSHU")
        self.assertEqual(claim_rule["item"]["source"][0]["claim_id"], "QUANSHU-V1-010-0001")
        self.assertEqual(claim_rule["item"]["layer_scope"], ["natal"])
        self.assertEqual(claim_rule["item"]["review_status"], "draft")

        for layer, minimum in (("monthly", 16), ("daily", 13), ("hourly", 13), ("pan_variant", 15)):
            result = at._dispatch(
                "knowledge.search",
                {"kind": "rule", "work": "METHOD", "layer": layer, "limit": 50},
                self.version,
            )
            self.assertGreaterEqual(result["page_info"]["total"], minimum, layer)
            self.assertTrue(all(i["review_status"] == "draft" for i in result["items"]), layer)

    def test_refined_quanshu_rules_specificity_and_check(self):
        from scripts.kb import compile_quanshu_refined_rules as qrr

        self.assertEqual(qrr.check_document(), [])
        doc = qrr.build_document()
        self.assertEqual(len(doc["rules"]), 1216)
        self.assertTrue(all(r["review_status"] == "draft" for r in doc["rules"]))
        self.assertTrue(all(len(r["condition"].get("all", [])) >= 2 for r in doc["rules"]))

        search = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "query": "refined_semantic_rule", "limit": 20},
            self.version,
        )
        self.assertGreaterEqual(search["page_info"]["total"], 1200)
        self.assertTrue(all(i["review_status"] == "draft" for i in search["items"]))
        self.assertTrue(any(i["rule_id"].startswith("QUANSHU-REFINED-RULE-") for i in search["items"]))

        branch = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "QUANSHU", "query": "refined_star_branch", "limit": 20},
            self.version,
        )
        self.assertGreaterEqual(branch["page_info"]["total"], 280)
        self.assertTrue(all(i["review_status"] == "draft" for i in branch["items"]))

        got = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "QUANSHU-REFINED-RULE-V1-002-0026-S01"},
            self.version,
        )
        self.assertEqual(got["item"]["source"][0]["work"], "QUANSHU")
        self.assertEqual(got["item"]["source"][0]["claim_id"], "QUANSHU-V1-002-0026")
        self.assertEqual(got["item"]["source"][0]["quote"], "太陽居午，謂之日麗中天，有專權之貴，敵國之富。")
        predicates = got["item"]["condition"]["all"]
        self.assertEqual(predicates[1]["all"][0]["value"], "太陽")
        self.assertEqual(predicates[1]["all"][1]["fact"], "palace.{palace}.branch")
        self.assertEqual(predicates[1]["all"][1]["value"], ["午"])
        self.assertIn("refined_star_branch", got["item"]["conclusion"]["tags"])

        relation = at._dispatch(
            "knowledge.get",
            {"kind": "rule", "id": "QUANSHU-REFINED-RULE-V1-002-0034-S01"},
            self.version,
        )
        cond_text = str(relation["item"]["condition"])
        self.assertIn("palace.事業宮.relation_stars.sanfang_sizheng", cond_text)
        self.assertIn("文昌", cond_text)
        self.assertIn("refined_combo_sanfang", relation["item"]["conclusion"]["tags"])

        shorthand = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "query": "refined_star_shorthand", "limit": 5},
            self.version,
        )
        self.assertGreaterEqual(shorthand["page_info"]["total"], 500)
        stack = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "query": "refined_sihua_stack", "limit": 5},
            self.version,
        )
        self.assertGreaterEqual(stack["page_info"]["total"], 90)
        sanfang = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "query": "refined_combo_sanfang", "limit": 5},
            self.version,
        )
        self.assertGreaterEqual(sanfang["page_info"]["total"], 40)


if __name__ == "__main__":
    unittest.main()
