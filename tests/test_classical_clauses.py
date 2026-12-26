from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts.kb import agent_tools as at
from scripts.kb import clauses as cl
from scripts.kb import index as index_mod
from scripts.kb import provenance as prov
from scripts.kb import review as review_mod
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


class ClassicalClauseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = prov.version_metadata()
        cls.clauses = cl.load_clauses()
        cls.by_id = {c["clause_id"]: c for c in cls.clauses}
        cls.cast = at._dispatch(
            "chart.cast", {"birth": BIRTH, "query": QUERY}, cls.version
        )

    def test_clause_dataset_valid_counts_batches_and_draft(self):
        self.assertEqual(cl.validate_clauses(), [])
        self.assertEqual(len(self.clauses), 190)
        self.assertEqual([c["clause_id"] for c in self.clauses], sorted(self.by_id))
        self.assertTrue(all(c["review_status"] == "draft" for c in self.clauses))
        self.assertTrue(all(c["semantic_review"]["status"] == "needs_review" for c in self.clauses))
        batch_counts: dict[str, int] = {}
        for clause in self.clauses:
            for tag in clause["outcome_tags"]:
                if tag.startswith("batch"):
                    batch_counts[tag] = batch_counts.get(tag, 0) + 1
                    break
        self.assertTrue(40 <= batch_counts["batch1_star_qa"] <= 80)
        self.assertTrue(30 <= batch_counts["batch2_palaces"] <= 60)
        self.assertTrue(25 <= batch_counts["batch3_temporal"] <= 50)
        self.assertTrue(30 <= batch_counts["batch4_verse_method"] <= 60)
        self.assertGreaterEqual(sum(1 for c in self.clauses if c["condition_expr"]), 30)
        self.assertGreaterEqual(sum(1 for c in self.clauses if c["assertion_ids"]), 20)
        meta = (ROOT / "docs/kb/sources/QUANSHU.meta.yaml").read_text(encoding="utf-8")
        self.assertIn("Public domain", meta)
        self.assertIn("zh.wikisource.org", meta)
        for clause in self.clauses:
            self.assertIn("zh.wikisource.org/wiki/紫微斗數全書", clause["source_url"])
            self.assertTrue(str(clause["source_revision"]).isdigit())
            self.assertTrue(clause["quote"].strip())
            self.assertTrue(clause["caveats"])

    def test_validator_rejects_bad_records(self):
        base = copy.deepcopy(self.clauses[0])

        bad_quote = copy.deepcopy(base)
        bad_quote["quote"] = "捏造的原文句子"
        errors = cl.validate_clauses([bad_quote])
        self.assertTrue(any("quote is not an exact substring" in e for e in errors))

        bad_claim = copy.deepcopy(base)
        bad_claim["claim_id"] = "QUANSHU-NOPE-0001"
        errors = cl.validate_clauses([bad_claim])
        self.assertTrue(any("claim_id not found" in e for e in errors))

        bad_section = copy.deepcopy(base)
        bad_section["section_id"] = "V1-999"
        errors = cl.validate_clauses([bad_section])
        self.assertTrue(any("section_id not found" in e for e in errors))

        bad_lines = copy.deepcopy(base)
        bad_lines["line_start"] = int(bad_lines["line_start"]) + 1
        errors = cl.validate_clauses([bad_lines])
        self.assertTrue(any("line anchors" in e for e in errors))

        bad_condition = copy.deepcopy(base)
        bad_condition["condition_expr"] = {
            "all": [{"fact": "bogus.path", "op": "equals", "value": 1}]
        }
        errors = cl.validate_clauses([bad_condition])
        self.assertTrue(any("condition_expr" in e and "unknown fact domain" in e for e in errors))

        bad_link = copy.deepcopy(base)
        bad_link["assertion_ids"] = ["NO-SUCH-ASSERTION"]
        errors = cl.validate_clauses([bad_link])
        self.assertTrue(any("unknown assertion" in e for e in errors))

        errors = cl.validate_clauses([base, copy.deepcopy(base)])
        self.assertTrue(any("duplicate clause_id" in e for e in errors))

        reviewed_no_record = copy.deepcopy(base)
        reviewed_no_record["review_status"] = "reviewed"
        reviewed_no_record["semantic_review"] = {
            "status": "accepted", "note": "Would require a recorded review", "reviewer_type": "human",
        }
        reviewed_no_record["review_record_id"] = "REV-NOT-RECORDED"
        errors = cl.validate_clauses([reviewed_no_record])
        self.assertTrue(any("reviewed status requires an approved hash-bound review record" in e for e in errors))

        rejected_linked = copy.deepcopy(base)
        rejected_linked["review_status"] = "rejected"
        rejected_linked["semantic_review"] = {
            "status": "rejected", "note": "Rejected clause must not link as support", "reviewer_type": "human",
        }
        rejected_linked["assertion_ids"] = ["QUANSHU-AS-V1-010"]
        errors = cl.validate_clauses([rejected_linked])
        self.assertTrue(any("rejected clause must not be linked" in e for e in errors))

        forbidden = copy.deepcopy(base)
        forbidden["accuracy"] = 0.99
        errors = cl.validate_clauses([forbidden])
        self.assertTrue(any("forbidden fixed-prediction" in e for e in errors))

    def test_review_workflow_hash_bound_and_reviewer_type(self):
        reviewed = copy.deepcopy(self.clauses[0])
        reviewed["review_status"] = "reviewed"
        reviewed["semantic_review"] = {
            "status": "accepted",
            "note": "Owner checked quote and fields.",
            "reviewer_type": "owner",
        }
        reviewed["review_record_id"] = "REV-CL-001"
        record = {
            "schema_version": 1,
            "review_id": "REV-CL-001",
            "reviewer": "Project Owner",
            "reviewer_type": "owner",
            "reviewed_at": "2026-12-26",
            "decision": "approved",
            "targets": [{
                "kind": "clause",
                "id": reviewed["clause_id"],
                "content_hash": cl.clause_content_hash(reviewed),
            }],
            "notes": "Quote, line anchor and draft fields checked.",
            "checks": ["quote substring verified", "line anchor verified"],
        }
        self.assertEqual(review_mod.validate_record_format(record), [])
        self.assertEqual(cl.validate_clauses([reviewed], review_records=[record]), [])
        self.assertEqual(
            review_mod.validate_reviewed_item("clause", reviewed, review_records=[record]), []
        )

        missing_type = copy.deepcopy(record)
        missing_type.pop("reviewer_type")
        self.assertTrue(any("reviewer_type" in e for e in review_mod.validate_record_format(missing_type)))

        agent_record = copy.deepcopy(record)
        agent_record["reviewer_type"] = "agent"
        errors = cl.validate_clauses([reviewed], review_records=[agent_record])
        self.assertTrue(any("cannot mark a clause reviewed" in e for e in errors))

        wrong_hash = copy.deepcopy(record)
        wrong_hash["targets"][0]["content_hash"] = "0" * 64
        errors = cl.validate_clauses([reviewed], review_records=[wrong_hash])
        self.assertTrue(any("reviewed status requires an approved hash-bound review record" in e for e in errors))

    def test_index_search_filters_pagination_get_and_condition_match(self):
        validation = at._dispatch("validate", {}, self.version)
        self.assertGreaterEqual(validation["counts"]["clauses_active"], 190)
        coverage = validation["clause_coverage"]
        self.assertEqual(coverage["total"], len(self.clauses))
        self.assertEqual(coverage["by_review_status"].get("draft"), len(self.clauses))
        self.assertEqual(coverage["orphan_links"], [])
        self.assertGreaterEqual(coverage["by_work"]["QUANSHU"]["sections_covered"], 60)
        self.assertGreaterEqual(coverage["condition_expr_count"], 30)

        section_search = at._dispatch(
            "knowledge.search",
            {"kind": "clause", "work": "QUANSHU", "section_id": "V1-010", "limit": 10},
            self.version,
        )
        self.assertTrue(section_search["items"])
        self.assertTrue(all(i["clause_id"].startswith("CL-QUANSHU-V1-010-") for i in section_search["items"]))
        self.assertEqual(section_search["page_info"]["total"], 4)

        star_search = at._dispatch(
            "knowledge.search",
            {"kind": "clause", "work": "QUANSHU", "star": "紫微", "limit": 50},
            self.version,
        )
        self.assertGreater(star_search["page_info"]["total"], 0)
        self.assertLess(star_search["page_info"]["total"], len(self.clauses))

        palace_search = at._dispatch(
            "knowledge.search",
            {"kind": "clause", "work": "QUANSHU", "palace": "命宮", "limit": 10},
            self.version,
        )
        self.assertGreater(palace_search["page_info"]["total"], 0)

        sihua_search = at._dispatch(
            "knowledge.search",
            {"kind": "clause", "work": "QUANSHU", "sihua": "化忌", "limit": 10},
            self.version,
        )
        self.assertGreater(sihua_search["page_info"]["total"], 0)

        layer_search = at._dispatch(
            "knowledge.search",
            {"kind": "clause", "work": "QUANSHU", "layer": "big_limit", "limit": 50},
            self.version,
        )
        self.assertGreater(layer_search["page_info"]["total"], 0)
        self.assertTrue(all("big_limit" in i["subject"]["layer_scope"] for i in layer_search["items"]))
        self.assertIn("layer_filter_coverage", layer_search["page_info"])

        typed_search = at._dispatch(
            "knowledge.search",
            {
                "kind": "clause", "work": "QUANSHU", "modality": "主",
                "polarity": "positive", "review_status": "draft", "limit": 50,
            },
            self.version,
        )
        self.assertGreater(typed_search["page_info"]["total"], 0)
        self.assertTrue(all(i["modality"] == "主" and i["polarity"] == "positive" for i in typed_search["items"]))
        self.assertTrue(all(i["review_status"] == "draft" for i in typed_search["items"]))

        first = at._dispatch(
            "knowledge.search",
            {"kind": "clause", "work": "QUANSHU", "query": "紫微", "limit": 2},
            self.version,
        )
        self.assertIsNotNone(first["page_info"]["next_cursor"])
        second = at._dispatch(
            "knowledge.search",
            {
                "kind": "clause", "work": "QUANSHU", "query": "紫微", "limit": 2,
                "cursor": first["page_info"]["next_cursor"],
            },
            self.version,
        )
        self.assertTrue({i["clause_id"] for i in first["items"]}.isdisjoint({i["clause_id"] for i in second["items"]}))

        clause_id = first["items"][0]["clause_id"]
        got = at._dispatch(
            "knowledge.get", {"kind": "clause", "id": clause_id}, self.version
        )
        self.assertEqual(got["item"]["clause_id"], clause_id)
        self.assertEqual(got["citations"], [f"[{clause_id}]"])
        self.assertEqual(got["item"]["source_passage"]["claim_id"], got["item"]["claim_id"])
        self.assertIn("source_url", got["item"]["source_anchor"])
        self.assertTrue(got["item"]["passages"])
        with self.assertRaises(ToolError) as err:
            at._dispatch("knowledge.get", {"kind": "clause", "id": "CL-NO-SUCH"}, self.version)
        self.assertEqual(err.exception.code, "not_found")

        linked = at._dispatch(
            "knowledge.get", {"kind": "clause", "id": "CL-QUANSHU-V1-010-01"}, self.version
        )
        self.assertIn("QUANSHU-AS-V1-010", linked["item"]["assertion_ids"])

        chart_search = at._dispatch(
            "knowledge.search",
            {
                "kind": "clause", "work": "QUANSHU", "palace": "命宮",
                "chart": self.cast["chart"], "limit": 10,
            },
            self.version,
        )
        self.assertTrue(chart_search["items"])
        hints = [i.get("condition_match") for i in chart_search["items"] if i.get("condition_match")]
        self.assertTrue(hints)
        self.assertTrue(any(h.get("semantic_review_required") for h in hints))
        self.assertTrue(all(
            h.get("status") in {
                "matched", "unmatched", "unknown", "requires_palace",
                "out_of_layer_scope", "not_evaluable",
            }
            for h in hints
        ))

        ctx = at._knowledge_context()
        self.assertIsNone(at._validate_citation("CL-QUANSHU-V1-010-01", ctx))
        self.assertIn("unknown citation id", at._validate_citation("CL-NO-SUCH", ctx))

    def test_index_rebuild_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            summary_a = index_mod.build_index(
                db_path=base / "a.sqlite", summary_path=base / "a.json"
            )
            summary_b = index_mod.build_index(
                db_path=base / "b.sqlite", summary_path=base / "b.json"
            )
            self.assertEqual(summary_a["content_hash"], summary_b["content_hash"])
            self.assertEqual(summary_a["counts"]["clauses"], len(self.clauses))
            self.assertEqual(summary_a["counts"], summary_b["counts"])
            self.assertEqual(
                index_mod.validate_index(db_path=base / "a.sqlite", summary_path=base / "a.json"),
                [],
            )
            self.assertEqual(
                index_mod.validate_index(db_path=base / "b.sqlite", summary_path=base / "b.json"),
                [],
            )
            clauses = index_mod.load_clauses_catalog(base / "a.sqlite")
            self.assertEqual(len(clauses), len(self.clauses))
            self.assertEqual(clauses[0]["clause_id"], self.clauses[0]["clause_id"])

    def test_coverage_and_review_packet_are_draft_only(self):
        coverage = cl.build_coverage()
        self.assertEqual(coverage["total_clauses"], len(self.clauses))
        self.assertEqual(coverage["review_status_counts"], {"draft": len(self.clauses)})
        self.assertEqual(coverage["orphan_links"], [])
        self.assertIn("by_section", coverage)
        packet, summary = cl.build_review_packet(write=False)
        self.assertEqual(packet["target_count"], len(self.clauses))
        self.assertEqual(summary["reviewed_target_count"], 0)
        self.assertEqual(summary["approved_target_count"], 0)
        self.assertEqual(summary["pending_target_count"], len(self.clauses))
        self.assertTrue(all(t["kind"] == "clause" for t in packet["targets"]))


if __name__ == "__main__":
    unittest.main()
