from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.kb import agent_tools as at
from scripts.kb import compile_classical_rules as cr
from scripts.kb import provenance as prov
from scripts.kb.provenance import ToolError
from tests.test_clean_workbench import BIRTH, QUERY, valid_output

ROOT = Path(__file__).resolve().parents[1]


class PublicPreviewHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = prov.version_metadata()

    def test_semantic_review_hard_gate_and_rejected_premise(self):
        out = valid_output()
        # matched premise without recorded semantic review must fail
        missing = copy.deepcopy(out)
        del missing["source_premises"][1]["semantic_review"]
        with self.assertRaises(ToolError) as ctx:
            at._dispatch("evidence.validate", {"output": missing}, self.version)
        self.assertEqual(ctx.exception.code, "validation_failed")
        self.assertTrue(any("condition_match=matched" in e for e in ctx.exception.details["errors"]))

        # rejected premise cited as support/inference must fail
        rejected = copy.deepcopy(out)
        rejected["source_premises"][0]["semantic_review"] = {
            "status": "rejected",
            "note": "Synthetic rejected premise for test.",
            "review_mode": "self",
        }
        rejected["inferences"][0]["premise_ids"].append("evidence:source:demo-1")
        with self.assertRaises(ToolError) as ctx2:
            at._dispatch("evidence.validate", {"output": rejected}, self.version)
        self.assertEqual(ctx2.exception.code, "validation_failed")
        self.assertTrue(any("semantically rejected premise" in e for e in ctx2.exception.details["errors"]))

        # human_expert mode requires explicit provenance
        hx = copy.deepcopy(out)
        hx["source_premises"][0]["semantic_review"] = {
            "status": "accepted",
            "note": "Claimed review mode test.",
            "review_mode": "human_expert",
        }
        with self.assertRaises(ToolError) as ctx3:
            at._dispatch("evidence.validate", {"output": hx}, self.version)
        self.assertTrue(any("human_expert requires" in e for e in ctx3.exception.details["errors"]))
        hx["source_premises"][0]["semantic_review"]["review_provenance"] = "synthetic-test-provenance"
        result = at._dispatch("evidence.validate", {"output": hx}, self.version)
        self.assertTrue(result["valid"])
        self.assertEqual(result["semantic_review_summary"]["semantic_review_mode_counts"].get("human_expert"), 1)

    def test_session_final_analysis_requires_validated_output(self):
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as tmp:
            base = {"session_id": "hardening-session", "session_dir": tmp}
            at._dispatch("session.init", base, self.version)
            # final before validation rejected
            with self.assertRaises(ToolError) as err:
                at._dispatch(
                    "session.record",
                    {**base, "event_type": "final_analysis", "payload": {"summary": "too early"}},
                    self.version,
                )
            self.assertEqual(err.exception.code, "validation_ordering")
            validation = at._dispatch(
                "session.call",
                {**base, "tool": "evidence.validate", "args": {"output": valid_output()}},
                self.version,
            )
            ref = validation["tool_response"]["result"]["evidence_id"]
            # wrong ref rejected
            with self.assertRaises(ToolError):
                at._dispatch(
                    "session.record",
                    {**base, "event_type": "final_analysis", "payload": {"summary": "bad ref", "validated_output_ref": "evidence:validation:nope"}},
                    self.version,
                )
            at._dispatch(
                "session.record",
                {**base, "event_type": "final_analysis", "payload": {"summary": "conditional only", "validated_output_ref": ref}},
                self.version,
            )
            verify = at._dispatch(
                "session.verify",
                {"session_id": "hardening-session", "session_dir": tmp, "require_final": True},
                self.version,
            )
            self.assertTrue(verify["valid"])
            self.assertTrue(verify["validated_output_ref_present"])
            self.assertTrue(verify["validated_output_ref_valid"])
            replay = at._dispatch(
                "session.replay",
                {"session_id": "hardening-session", "session_dir": tmp},
                self.version,
            )
            self.assertTrue(replay["verified"])

    def test_original_zhongzhou_inspired_method_rules(self):
        entries = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "work": "METHOD", "query": "紫府", "limit": 10},
            self.version,
        )
        self.assertGreater(entries["page_info"]["total"], 0)
        self.assertTrue(any("METHOD-ZHONGZHOU" in str(i.get("section_id")) for i in entries["items"]))
        rules = at._dispatch(
            "knowledge.search",
            {"kind": "rule", "work": "METHOD", "query": "紫府", "limit": 10},
            self.version,
        )
        self.assertGreater(rules["page_info"]["total"], 0)
        self.assertIn("METHOD-RULE-", rules["items"][0]["rule_id"])
        doc_classical, doc_method, _doc_assert = cr.build_documents()
        self.assertEqual(len(doc_method["rules"]), 156)
        self.assertTrue(all(r["review_status"] == "draft" for r in doc_method["rules"]))
        self.assertEqual(cr.check_documents(), [])

    def test_traditional_chinese_public_positioning_docs(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Agent Skill + Clean-room KB 平台", readme)
        self.assertIn("快速開始", readme)
        skill = (ROOT / ".opencode/skills/ziwei-reasoning-workbench/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("紫微斗數推理工作台", skill)
        self.assertIn("Agent Skill + Clean-room KB 平台", skill)
        self.assertTrue((ROOT / "docs/QUICKSTART.md").exists())
        self.assertIn("繁體中文", readme)
        checklist = (ROOT / "docs/PUBLIC_PREVIEW_CHECKLIST.md").read_text(encoding="utf-8")
        self.assertNotIn("- [ ]", checklist)


if __name__ == "__main__":
    unittest.main()
