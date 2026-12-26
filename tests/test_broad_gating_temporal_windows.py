from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from scripts.kb import agent_tools as at
from scripts.kb import provenance as prov
from scripts.kb import rule_audit as ra
from scripts.kb.provenance import ToolError
from tests.test_clean_workbench import BIRTH, QUERY, valid_output
from zwds.calendar import lunar_day_solar_date_range

ROOT = Path(__file__).resolve().parents[1]


class BroadGatingTemporalWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = prov.version_metadata()
        cls.cast = at._dispatch(
            "chart.cast",
            {
                "birth": BIRTH,
                "query": {"year": 2027, "month": 6, "day": 15, "hour": "12:00"},
            },
            cls.version,
        )

    def _broad_premise_output(self):
        out = valid_output()
        premise = out["source_premises"][0]
        premise["citation"] = "[QUANSHU-CLAIM-RULE-V1-002-0001]"
        premise["provenance"] = {
            "work": "QUANSHU",
            "rule_id": "QUANSHU-CLAIM-RULE-V1-002-0001",
        }
        premise["condition_match"] = {"status": "matched", "matched": True}
        return out

    def test_background_only_eligibility_metadata(self):
        high = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-002-0001"}, self.version
        )["item"]["disambiguation"]
        self.assertEqual(high["ambiguity_level"], "high")
        self.assertEqual(high["inference_eligibility"], "background_only")
        self.assertTrue(high["background_only"])
        medium = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-010-0001"}, self.version
        )["item"]["disambiguation"]
        self.assertEqual(medium["inference_eligibility"], "requires_explicit_review")
        self.assertFalse(medium["background_only"])
        low = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "QUANSHU-CLAIM-RULE-V1-041-0002"}, self.version
        )["item"]["disambiguation"]
        self.assertEqual(low["inference_eligibility"], "structured_broad_candidate")
        structured = at._dispatch(
            "knowledge.get", {"kind": "rule", "id": "METHOD-RULE-099"}, self.version
        )["item"]["disambiguation"]
        self.assertEqual(structured["inference_eligibility"], "structured_candidate")
        self.assertFalse(structured["background_only"])

        validation = at._dispatch("validate", {}, self.version)
        ambiguity = validation["broad_rule_ambiguity"]
        self.assertEqual(ambiguity["background_only_broad_rules"], 1628)
        self.assertEqual(
            ambiguity["by_inference_eligibility"]["background_only"], 1628
        )
        self.assertEqual(
            ambiguity["by_inference_eligibility"]["requires_explicit_review"], 120
        )

    def test_broad_rule_background_only_evidence_gate(self):
        # High-ambiguity broad citation without acknowledgement fails.
        out = self._broad_premise_output()
        with self.assertRaises(ToolError) as err:
            at._dispatch("evidence.validate", {"output": out}, self.version)
        self.assertEqual(err.exception.code, "validation_failed")
        errors = err.exception.details["errors"]
        self.assertTrue(any("broad_rule_acknowledgement" in e for e in errors))
        self.assertTrue(any("background-only" in e for e in errors))
        self.assertTrue(any(
            "broad-rule guardrail" in hint
            for hint in err.exception.details["schema_hints"]
        ))

        # Acknowledged but only background-only premise cannot feed an inference.
        out = self._broad_premise_output()
        out["source_premises"][0]["semantic_review"]["acknowledges_broad_ambiguity"] = True
        with self.assertRaises(ToolError) as err2:
            at._dispatch("evidence.validate", {"output": out}, self.version)
        self.assertTrue(any(
            "background-only broad-rule premise" in e
            for e in err2.exception.details["errors"]
        ))

        # Add a specific citation in the same premise: allowed and audited.
        out = self._broad_premise_output()
        out["source_premises"][0]["semantic_review"]["acknowledges_broad_ambiguity"] = True
        out["source_premises"][0]["citations"] = [
            "[QUANSHU-CLAIM-RULE-V1-002-0001]",
            "[KN-DEMO-001/DEMO-CLAIM-001]",
        ]
        result = at._dispatch("evidence.validate", {"output": out}, self.version)
        guard = result["broad_rule_guardrail"]
        self.assertEqual(guard["status"], "background_only_cited")
        self.assertEqual(guard["cited_by_ambiguity"]["high"], 1)
        self.assertEqual(guard["background_only_rule_ids"], ["QUANSHU-CLAIM-RULE-V1-002-0001"])
        self.assertEqual(guard["background_only_only_premise_count"], 0)
        self.assertEqual(
            guard["acknowledged_background_only_rule_ids"],
            ["QUANSHU-CLAIM-RULE-V1-002-0001"],
        )

        # Acknowledged background-only premise that is not used in inference/supporting is valid.
        out = self._broad_premise_output()
        out["source_premises"][0]["semantic_review"]["acknowledges_broad_ambiguity"] = True
        out["inferences"][0]["premise_ids"].remove("evidence:source:demo-1")
        result2 = at._dispatch("evidence.validate", {"output": out}, self.version)
        self.assertEqual(
            result2["broad_rule_guardrail"]["background_only_only_premise_ids"],
            ["evidence:source:demo-1"],
        )

    def test_rule_audit_report_and_validate_summary(self):
        self.assertTrue((ROOT / "docs/kb/rules/inference/audit_report.json").exists())
        self.assertEqual(ra.check_report(), [])
        report = json.loads((ROOT / "docs/kb/rules/inference/audit_report.json").read_text(encoding="utf-8"))
        summary = report["summary"]
        self.assertEqual(summary["rules_total"], 4066)
        self.assertEqual(summary["background_only_broad_rules"], 1628)
        self.assertEqual(summary["duplicate_condition_groups"], 321)
        self.assertEqual(summary["largest_condition_group_size"], 727)
        self.assertEqual(summary["modality_tension_groups"], 21)
        self.assertEqual(summary["same_claim_broad_refined_overlap_claims"], 971)
        self.assertEqual(summary["broad_rules_with_refined_alternative"], 971)
        self.assertIn("note", summary)
        validation = at._dispatch("validate", {}, self.version)
        self.assertEqual(validation["rule_audit"], summary)

    def test_daily_hourly_layer_time_metadata(self):
        self.assertEqual(
            lunar_day_solar_date_range(2027, 6, 15),
            {
                "start": "2027-07-18",
                "end": "2027-07-18",
                "day_count": 1,
                "lunar_month": 6,
                "lunar_day": 15,
                "leap": False,
                "basis": "lunar_day",
            },
        )
        self.assertIsNone(lunar_day_solar_date_range(2025, 6, 30, True))

        daily = at._dispatch(
            "chart.state", {"chart": self.cast["chart"], "layer": "daily"}, self.version
        )["state"]
        meta = daily["layer_metadata"]
        self.assertEqual(meta["solar_date_range"]["start"], "2027-07-18")
        self.assertEqual(meta["solar_date_range"]["end"], "2027-07-18")
        self.assertEqual(meta["solar_date_range"]["day_count"], 1)
        self.assertEqual(meta["solar_date_range"]["basis"], "lunar_day")
        self.assertEqual(meta["solar_date_range"]["lunar_day"], 15)

        hourly = at._dispatch(
            "chart.state", {"chart": self.cast["chart"], "layer": "hourly"}, self.version
        )["state"]
        hmeta = hourly["layer_metadata"]
        self.assertEqual(hmeta["time_range"]["start"], "11:00")
        self.assertEqual(hmeta["time_range"]["end"], "13:00")
        self.assertEqual(hmeta["time_range"]["branch"], "午")
        self.assertEqual(hmeta["time_range"]["basis"], "shichen_table")
        self.assertTrue(hmeta["time_range"]["resolved"])
        compact = at._dispatch(
            "chart.state",
            {"chart": self.cast["chart"], "layer": "hourly", "compact": True},
            self.version,
        )["state_summary"]
        self.assertEqual(compact["layer_metadata"]["time_range"]["branch"], "午")

        # Branch-only 子 must flag ambiguous day-part instead of guessing.
        zi_cast = at._dispatch(
            "chart.cast",
            {
                "birth": BIRTH,
                "query": {"year": 2027, "month": 6, "day": 15, "hour_branch": "子"},
            },
            self.version,
        )
        zi_state = at._dispatch(
            "chart.state", {"chart": zi_cast["chart"], "layer": "hourly"}, self.version
        )["state"]
        zrange = zi_state["layer_metadata"]["time_range"]
        self.assertFalse(zrange["resolved"])
        self.assertTrue(zrange["ambiguous_day_part"])
        self.assertIsNone(zrange["start"])
        self.assertEqual(
            sorted(r["name"] for r in zrange["candidate_ranges"]), ["夜子", "早子"]
        )

    def test_daily_hourly_timing_window_schema(self):
        def output_with_window(window):
            out = valid_output()
            out["timing_windows"] = [window]
            return out

        daily_tw = {
            "window_id": "D1",
            "window": "2027-07-18 daily conditional window",
            "layers": ["daily"],
            "evidence_ids": ["evidence:inference:demo-1"],
            "conditions": ["conditional observation"],
            "counter_examples": ["if absent, weaken"],
            "falsifiers": ["if no change, weaken"],
            "status": "conditional",
            "solar_date_range": {
                "start": "2027-07-18",
                "end": "2027-07-18",
                "day_count": 1,
                "lunar_month": 6,
                "lunar_day": 15,
                "leap": False,
                "basis": "lunar_day",
            },
        }
        result = at._dispatch(
            "evidence.validate", {"output": output_with_window(daily_tw)}, self.version
        )
        self.assertTrue(result["valid"])

        bad_daily = copy.deepcopy(daily_tw)
        bad_daily["solar_date_range"]["day_count"] = 29
        bad_daily["solar_date_range"]["basis"] = "lunar_month"
        with self.assertRaises(ToolError) as err:
            at._dispatch(
                "evidence.validate", {"output": output_with_window(bad_daily)}, self.version
            )
        self.assertTrue(any("day_count == 1" in e for e in err.exception.details["errors"]))
        self.assertTrue(any("basis must be 'lunar_day'" in e for e in err.exception.details["errors"]))

        hourly_tw = {
            "window_id": "H1",
            "window": "2027-07-18 午時 conditional window",
            "layers": ["hourly"],
            "evidence_ids": ["evidence:inference:demo-1"],
            "conditions": ["conditional observation"],
            "counter_examples": ["if absent, weaken"],
            "falsifiers": ["if no change, weaken"],
            "status": "conditional",
            "solar_date_range": copy.deepcopy(daily_tw["solar_date_range"]),
            "time_range": {
                "start": "11:00",
                "end": "13:00",
                "branch": "午",
                "basis": "shichen_table",
            },
        }
        result2 = at._dispatch(
            "evidence.validate", {"output": output_with_window(hourly_tw)}, self.version
        )
        self.assertTrue(result2["valid"])
        missing_time = copy.deepcopy(hourly_tw)
        del missing_time["time_range"]
        with self.assertRaises(ToolError) as err2:
            at._dispatch(
                "evidence.validate", {"output": output_with_window(missing_time)}, self.version
            )
        self.assertTrue(any("time_range" in e for e in err2.exception.details["errors"]))
        bad_time = copy.deepcopy(hourly_tw)
        bad_time["time_range"]["start"] = "13:00"
        bad_time["time_range"]["end"] = "11:00"
        with self.assertRaises(ToolError) as err3:
            at._dispatch(
                "evidence.validate", {"output": output_with_window(bad_time)}, self.version
            )
        self.assertTrue(any("start earlier than end" in e for e in err3.exception.details["errors"]))
        non_hourly_time = copy.deepcopy(daily_tw)
        non_hourly_time["time_range"] = hourly_tw["time_range"]
        with self.assertRaises(ToolError) as err4:
            at._dispatch(
                "evidence.validate", {"output": output_with_window(non_hourly_time)}, self.version
            )
        self.assertTrue(any("time_range null/omitted" in e for e in err4.exception.details["errors"]))


if __name__ == "__main__":
    unittest.main()
