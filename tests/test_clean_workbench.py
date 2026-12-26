from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.kb import agent_tools as at
from scripts.kb import import_source as imp
from scripts.kb import practice as pr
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


def valid_output() -> dict:
    return {
        "context": {
            "layer": "natal→big_limit→annual→monthly",
            "pan_type": "heaven",
            "birth_time_confidence": "branch-only",
        },
        "chart_facts": [
            {
                "evidence_id": "evidence:chart:demo-1",
                "fact": "Demo chart fact for the clean-room scaffold.",
                "provenance": {
                    "chart_hash": "sha256:chart:demo",
                    "state_hash": "sha256:state:demo",
                },
            }
        ],
        "source_premises": [
            {
                "evidence_id": "evidence:source:demo-1",
                "citation": "[KN-DEMO-001/DEMO-CLAIM-001]",
                "premise": "Demo source premise: structural reference only, not a prediction.",
                "review_status": "draft",
                "provenance": {"work": "DEMO", "entry_id": "KN-DEMO-001"},
                "semantic_review": {
                    "status": "accepted",
                    "note": "Demo premise reviewed for the synthetic test fixture.",
                },
            },
            {
                "evidence_id": "evidence:source:demo-2",
                "citation": "[DEMO-AS-001]",
                "premise": "Demo assertion premise: conditional structural reference.",
                "review_status": "draft",
                "provenance": {"work": "DEMO", "assertion_id": "DEMO-AS-001"},
                "condition_match": {"status": "matched", "matched": True},
                "semantic_review": {
                    "status": "accepted",
                    "note": "Demo structural match reviewed semantically for the fixture.",
                },
            },
        ],
        "inferences": [
            {
                "evidence_id": "evidence:inference:demo-1",
                "statement": "A structural observation can support more than one conditional direction.",
                "premise_ids": [
                    "evidence:chart:demo-1",
                    "evidence:source:demo-1",
                    "evidence:source:demo-2",
                ],
            }
        ],
        "hypotheses": [
            {
                "hypothesis_id": "H1",
                "status": "conditional",
                "direction": "Direction A: observe the structural pattern with conditions and falsifiers.",
                "supporting_evidence": ["evidence:inference:demo-1"],
                "counter_evidence": ["evidence:source:demo-1"],
                "falsifiers": ["If the structural condition is absent, weaken this direction."],
                "competing_hypotheses": ["H2"],
                "next_evidence_queries": ["Check another temporal layer and source passage."],
            },
            {
                "hypothesis_id": "H2",
                "status": "contested",
                "direction": "Direction B: an alternative interpretation remains possible.",
                "supporting_evidence": ["evidence:source:demo-2"],
                "counter_evidence": ["evidence:chart:demo-1"],
                "falsifiers": ["If the alternative condition is not observed, weaken this direction."],
                "competing_hypotheses": ["H1"],
                "next_evidence_queries": ["Check the requested layer and birth-time scenario."],
            },
        ],
        "timing_windows": [
            {
                "window_id": "TW1",
                "window": "Conditional observation window",
                "layers": ["natal", "monthly"],
                "evidence_ids": ["evidence:inference:demo-1"],
                "conditions": ["Demo structural condition is present."],
                "counter_examples": ["If the condition is absent, do not apply this window."],
                "falsifiers": ["If no relevant change is observed, weaken the window."],
                "status": "conditional",
                "solar_date_range": {
                    "start": "2027-07-04",
                    "end": "2027-08-01",
                    "day_count": 29,
                    "lunar_month": 6,
                    "leap": False,
                    "basis": "lunar_month",
                },
            }
        ],
        "unknowns": ["出生時辰精度未知"],
        "chart_scenarios": [
            {
                "scenario_id": "S1",
                "birth_time": "子時（待出生記錄確認）",
                "status": "candidate",
            }
        ],
        "event_use_policy": (
            "自述事件只作說明或 falsifier 問題，不作選盤、證明盤或 prediction label。"
        ),
    }


class CleanWorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = prov.version_metadata()
        cls.cast = at._dispatch(
            "chart.cast", {"birth": BIRTH, "query": QUERY}, cls.version
        )

    def test_chart_engine_tools_and_render(self):
        chart = self.cast["chart"]
        self.assertEqual(chart["pan_type"], "heaven")
        self.assertEqual(len(chart["palaces"]), 12)
        self.assertEqual(self.cast["available_layers"], ["natal", "annual", "big_limit", "monthly"])

        natal = at._dispatch("chart.state", {"chart": chart, "layer": "natal"}, self.version)
        self.assertEqual(natal["layer"], "natal")
        monthly = at._dispatch(
            "chart.state", {"chart": chart, "layer": "monthly"}, self.version
        )
        self.assertEqual(monthly["layer"], "monthly")
        self.assertIn("solar_date_range", monthly["state"]["layer_metadata"])

        transform = at._dispatch(
            "chart.transform", {"chart": chart, "layer": "natal"}, self.version
        )
        self.assertIn("transform_hash", transform)
        diff = at._dispatch(
            "chart.diff",
            {"chart": chart, "from_layer": "natal", "to_layer": "annual"},
            self.version,
        )
        self.assertIn("delta_hash", diff)
        pan_diff = at._dispatch(
            "chart.diff",
            {"birth": BIRTH, "query": QUERY, "from_pan": "heaven", "to_pan": "human"},
            self.version,
        )
        self.assertIn("palace_changes", pan_diff)
        render = at._dispatch(
            "chart.render", {"chart": chart, "include_shensha": False}, self.version
        )
        self.assertIn("<svg", render["svg"])
        with self.assertRaises(ToolError) as ctx:
            at._dispatch("chart.state", {"chart": chart, "layer": "daily"}, self.version)
        self.assertEqual(ctx.exception.code, "layer_unavailable")

    def test_demo_knowledge_retrieval_and_citations(self):
        search = at._dispatch(
            "knowledge.search", {"kind": "entry", "query": "紫微", "limit": 50}, self.version
        )
        self.assertGreater(search["page_info"]["total"], 0)
        ids = [item["entry_id"] for item in search["items"]]
        self.assertTrue(any(i.startswith("KN-BASELINE-STAR-") for i in ids))
        self.assertTrue(any(i.startswith("KN-COMBO-") for i in ids))
        got = at._dispatch(
            "knowledge.get", {"kind": "entry", "id": "KN-DEMO-001"}, self.version
        )
        self.assertEqual(got["item"]["entry_id"], "KN-DEMO-001")
        self.assertIn("DEMO-CLAIM-001", json.dumps(got, ensure_ascii=False))
        baseline = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "命宮", "work": "BASELINE", "limit": 5},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-BASELINE-PALACE-") for i in baseline["items"]))
        assertion = at._dispatch(
            "knowledge.get", {"kind": "assertion", "id": "DEMO-AS-001"}, self.version
        )
        self.assertEqual(assertion["item"]["assertion_id"], "DEMO-AS-001")
        rule = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "DEMO-RULE-001"}, self.version
        )
        self.assertEqual(rule["item"]["rule_id"], "DEMO-RULE-001")
        empty = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "no-such-clean-term-xyz"},
            self.version,
        )
        self.assertEqual(empty["page_info"]["total"], 0)
        self.assertIn("no_results_hint", empty["page_info"])

    def test_evidence_validation_practice_review_and_negation(self):
        output = valid_output()
        validation = at._dispatch("evidence.validate", {"output": output}, self.version)
        self.assertTrue(validation["valid"])
        self.assertEqual(validation["semantic_review_summary"]["recorded_review_count"], 2)
        self.assertEqual(validation["semantic_review_summary"]["reviewed_structural_match_count"], 1)
        self.assertEqual(validation["birth_time_guardrail"]["status"], "structured")

        review = at._dispatch(
            "practice.review",
            {"output": output, "required_palaces": ["命宮", "福德宮"], "layer": "natal"},
            self.version,
        )
        self.assertNotIn("wrong_layer_pan_handling", review["finding_types"])
        self.assertNotIn("overclaim", review["finding_types"])
        self.assertNotIn("semantic_support_review_missing", review["finding_types"])
        self.assertNotIn("semantic_support_conflict", review["finding_types"])
        self.assertNotIn("birth_time_scenarios_missing", review["finding_types"])

        negated = copy.deepcopy(output)
        negated["hypotheses"][0]["direction"] = (
            "不代表必然結果，非必然衝突，not guaranteed and makes no prediction accuracy claim"
        )
        negated["inferences"][0]["statement"] = "document accuracy caveat; 不作必然判斷。"
        review_neg = at._dispatch(
            "practice.review",
            {"output": negated, "required_palaces": ["命宮", "福德宮"]},
            self.version,
        )
        self.assertNotIn("overclaim", review_neg["finding_types"])

        bad = copy.deepcopy(output)
        del bad["timing_windows"]
        with self.assertRaises(ToolError) as ctx:
            at._dispatch("evidence.validate", {"output": bad}, self.version)
        self.assertEqual(ctx.exception.code, "validation_failed")
        self.assertTrue(any("timing_windows" in h for h in ctx.exception.details["schema_hints"]))

    def test_session_verify_replay_and_validation_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = {"session_id": "clean-demo", "session_dir": tmp}
            at._dispatch("session.init", base, self.version)
            cast = at._dispatch(
                "session.call",
                {**base, "tool": "chart.cast", "args": {"birth": BIRTH, "query": QUERY}},
                self.version,
            )
            chart = cast["tool_response"]["result"]["chart"]
            chart_path = Path(tmp) / "chart.json"
            chart_path.write_text(json.dumps(chart, ensure_ascii=False), encoding="utf-8")
            at._dispatch(
                "session.call",
                {
                    **base,
                    "tool": "chart.state",
                    "args": {"chart_file": str(chart_path), "layer": "monthly"},
                },
                self.version,
            )
            bad = copy.deepcopy(valid_output())
            del bad["timing_windows"]
            with self.assertRaises(ToolError):
                at._dispatch(
                    "session.call",
                    {**base, "tool": "evidence.validate", "args": {"output": bad}},
                    self.version,
                )
            validation_call = at._dispatch(
                "session.call",
                {**base, "tool": "evidence.validate", "args": {"output": valid_output()}},
                self.version,
            )
            validation_result = validation_call["tool_response"]["result"]
            validation_ref = validation_result["evidence_id"]
            at._dispatch(
                "session.record",
                {
                    **base,
                    "event_type": "final_analysis",
                    "payload": {
                        "summary": "Demo conditional analysis only; not a prediction.",
                        "validated_output_ref": validation_ref,
                    },
                },
                self.version,
            )
            verify = at._dispatch(
                "session.verify",
                {"session_id": "clean-demo", "session_dir": tmp, "require_final": True},
                self.version,
            )
            self.assertTrue(verify["valid"])
            self.assertTrue(verify["validated_output_ref_present"])
            self.assertTrue(verify["validated_output_ref_valid"])
            replay = at._dispatch(
                "session.replay", {"session_id": "clean-demo", "session_dir": tmp}, self.version
            )
            self.assertTrue(replay["verified"])
            self.assertTrue(all(item["matched"] for item in replay["results"]))
            review = at._dispatch(
                "practice.review",
                {
                    "output": valid_output(),
                    "required_palaces": ["命宮", "福德宮"],
                    "session_id": "clean-demo",
                    "session_dir": tmp,
                },
                self.version,
            )
            vt = review["validation_transcript"]
            self.assertEqual(vt["validation_call_count"], 2)
            self.assertEqual(vt["validation_ok_call_count"], 1)
            self.assertEqual(vt["validation_failed_call_count"], 1)
            self.assertGreaterEqual(vt["schema_hints_seen_count"], 1)
            self.assertTrue(vt["complete"])

    def test_byo_source_import_requires_rights_and_writes_clean_files(self):
        request = {
            "rights_confirmed": True,
            "license": "own work / synthetic test",
            "work_id": "MYSRC",
            "title": "My Test Source",
            "author": "Test Author",
            "sections": [
                {
                    "section_id": "MYSRC-001",
                    "title": "Demo section",
                    "lines": ["First imported line.", "Second imported line."],
                }
            ],
            "entries": [
                {
                    "entry_id": "KN-MYSRC-001",
                    "section_id": "MYSRC-001",
                    "domain": "star_profile",
                    "title": "Imported entry",
                    "subjects": {"stars": ["紫微"], "palaces": [], "branches": [], "galaxy_group": None},
                    "modality": "主",
                    "reasoning_moves": ["立極"],
                    "review_status": "draft",
                    "chart_facts": [{"fact": "palace.{palace}.main_stars", "op": "contains", "value": "紫微"}],
                    "line_spans": [{"line_start": 1, "line_end": 2}],
                    "quote": "First imported line.",
                }
            ],
            "assertions": [
                {
                    "assertion_id": "MYSRC-AS-001",
                    "entry_id": "KN-MYSRC-001",
                    "claim_ids": ["MYSRC-MYSRC-001-0001"],
                    "quote": "First imported line.",
                    "layer_scope": ["natal"],
                    "conditions": {"all": [{"fact": "palace.{palace}.main_stars", "op": "contains", "value": "紫微"}]},
                    "outcome": {"summary": "Synthetic imported outcome."},
                    "modality": "原則",
                    "review_status": "draft",
                }
            ],
        }
        bad = copy.deepcopy(request)
        bad["rights_confirmed"] = False
        self.assertTrue(imp.validate_import_request(bad))
        self.assertTrue(imp.validate_import_request({**request, "license": ""}))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "docs/kb", root / "docs/kb")
            result = imp.import_source(request, root=root, build=False)
            self.assertEqual(result["work_id"], "MYSRC")
            self.assertEqual(result["claims"], 2)
            self.assertEqual(result["entries"], 1)
            self.assertEqual(result["assertions"], 1)
            self.assertTrue((root / "docs/kb/sources/MYSRC.txt").exists())
            self.assertTrue((root / "docs/kb/sources/MYSRC.meta.yaml").exists())
            self.assertTrue((root / "docs/kb/claims/mysrc_claims.jsonl").exists())
            self.assertTrue((root / "docs/kb/knowledge/entries/imported_mysrc.yaml").exists())
            self.assertTrue((root / "docs/kb/knowledge/assertions/entries/imported_mysrc.yaml").exists())
            tree = json.loads(json.dumps(
                __import__("yaml").safe_load((root / "docs/kb/section_tree.yaml").read_text(encoding="utf-8"))
            ))
            self.assertIn("MYSRC", {w["work_id"] for w in tree["works"]})

    def test_clean_room_baseline_kb_is_populated_and_draft(self):
        validation = at._dispatch("validate", {}, self.version)
        counts = validation["counts"]
        self.assertGreaterEqual(counts["entries_active"], 314)
        self.assertGreaterEqual(counts["assertions_active"], 266)
        self.assertGreaterEqual(counts["rules_active"], 27)
        coverage = validation["knowledge_layer_scope_coverage"]
        self.assertGreaterEqual(coverage["assertions"]["by_review_status"].get("draft", 0), 266)
        self.assertGreaterEqual(coverage["rules"]["by_review_status"].get("draft", 0), 27)
        search = at._dispatch(
            "knowledge.search",
            {"kind": "assertion", "query": "紫微", "limit": 5},
            self.version,
        )
        self.assertTrue(any(i["assertion_id"].startswith("BASELINE-AS-") for i in search["items"]))
        aux = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "左輔", "limit": 5},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-STUDY-AUX-") for i in aux["items"]))
        combo = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "紫微 命宮", "limit": 5},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-COMBO-") for i in combo["items"]))
        sihua = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "化忌 財帛宮", "limit": 10},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-SIHUA-") for i in sihua["items"]))
        alias = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "命宫", "work": "BASELINE", "limit": 5},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-BASELINE-PALACE-") for i in alias["items"]))
        cases = at._dispatch(
            "case.search", {"corpus": "ordinary", "limit": 10}, self.version
        )
        self.assertGreaterEqual(cases["page_info"]["total"], 5)

    def test_public_domain_quanshu_import(self):
        validation = at._dispatch("validate", {}, self.version)
        counts = validation["counts"]
        self.assertGreaterEqual(counts["entries_active"], 773)
        self.assertGreaterEqual(counts["assertions_active"], 293)
        search = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "紫微 所主", "limit": 10},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-QUANSHU-") for i in search["items"]))
        meta = (ROOT / "docs/kb/sources/QUANSHU.meta.yaml").read_text(encoding="utf-8")
        self.assertIn("Public domain", meta)
        self.assertIn("zh.wikisource.org", meta)
        # haystack canonicalization should match mixed simplified/traditional text
        psearch = at._dispatch(
            "knowledge.search",
            {"kind": "entry", "query": "事业宫", "work": "QUANSHU", "limit": 5},
            self.version,
        )
        self.assertTrue(any(i["entry_id"].startswith("KN-QUANSHU-") for i in psearch["items"]))

    def test_skill_prompt_and_clean_room_boundaries(self):
        self.assertEqual(pr.validate_practice(), [])
        self.assertTrue((ROOT / ".opencode/skills/ziwei-reasoning-workbench/SKILL.md").exists())
        self.assertFalse((ROOT / "docs/md").exists())
        self.assertFalse((ROOT / "docs/reference/user_copy").exists())
        self.assertFalse((ROOT / "docs/kb/pages").exists())
        self.assertFalse((ROOT / "docs/kb/claims/sz_claims.jsonl").exists())
        self.assertFalse((ROOT / "docs/kb/claims/jy_claims.jsonl").exists())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("No full corpus is bundled", readme)
        self.assertTrue((ROOT / "docs/AGENT_ONBOARDING.md").exists())
        onboarding = (ROOT / "docs/AGENT_ONBOARDING.md").read_text(encoding="utf-8")
        self.assertIn("並唔包含完整紫微斗數知識庫", onboarding)
        self.assertIn("scripts.kb.import_source", onboarding)


if __name__ == "__main__":
    unittest.main()
