"""Check that Agent response bullets cite IDs present in a consultation packet."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


class CitationError(RuntimeError):
    pass


def _packet_index(packet: dict[str, Any]) -> tuple[dict[str, set[str]], set[str], set[str]]:
    entry_claims: dict[str, set[str]] = {}
    for entry in packet.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        eid = entry.get("entry_id")
        if not isinstance(eid, str):
            continue
        claims = entry_claims.setdefault(eid, set())
        for passage in entry.get("passages") or []:
            if isinstance(passage, dict) and isinstance(passage.get("claim_id"), str):
                claims.add(passage["claim_id"])
    rule_ids = {
        str(r.get("rule_id"))
        for r in (packet.get("rules") or [])
        if isinstance(r, dict) and r.get("rule_id")
    }
    clause_ids = {
        str(c.get("clause_id"))
        for c in (packet.get("clauses") or [])
        if isinstance(c, dict) and c.get("clause_id")
    }
    return entry_claims, rule_ids, clause_ids


HYPOTHESIS_HEADING_KEYWORDS = (
    "investigative hypotheses",
    "探索假設",
    "偵查假設",
)
HYPOTHESIS_TAG_RE = re.compile(r"^H\d+$")


def _is_hypothesis_heading(title: str) -> bool:
    lowered = title.lower()
    return any(token in lowered or token in title for token in HYPOTHESIS_HEADING_KEYWORDS)


def check_response(packet: dict[str, Any], response_text: str) -> list[str]:
    entry_claims, rule_ids, clause_ids = _packet_index(packet)
    errors: list[str] = []
    in_hypothesis = False
    hypothesis_level: int | None = None
    for lineno, line in enumerate(response_text.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", stripped)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2)
            if in_hypothesis and hypothesis_level is not None and level <= hypothesis_level:
                in_hypothesis = False
                hypothesis_level = None
            if _is_hypothesis_heading(title):
                in_hypothesis = True
                hypothesis_level = level
            continue
        m = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", stripped)
        if not m:
            continue
        bullet = m.group(1).strip()
        bracket_items = re.findall(r"\[([^\[\]]+)\]", bullet)
        valid_count = 0
        hypothesis_tag_count = 0
        for raw in bracket_items:
            for part in raw.split(";"):
                item = part.strip()
                if not item:
                    errors.append(f"line {lineno}: empty citation")
                    continue
                if in_hypothesis and HYPOTHESIS_TAG_RE.match(item):
                    hypothesis_tag_count += 1
                    continue
                if "/" in item:
                    pieces = [p.strip() for p in item.split("/")]
                    if len(pieces) != 2 or not pieces[0] or not pieces[1]:
                        errors.append(f"line {lineno}: invalid citation format [{item}]")
                        continue
                    eid, cid = pieces
                    if eid not in entry_claims:
                        errors.append(f"line {lineno}: unknown or packet-external entry_id {eid}")
                    elif cid not in entry_claims[eid]:
                        errors.append(f"line {lineno}: claim_id {cid} not in packet entry {eid}")
                    else:
                        valid_count += 1
                else:
                    if item in rule_ids or item in clause_ids:
                        valid_count += 1
                    else:
                        errors.append(f"line {lineno}: unknown or packet-external rule_id/clause_id {item}")
        if in_hypothesis:
            if hypothesis_tag_count == 0 and valid_count == 0:
                errors.append(
                    f"line {lineno}: bullet in hypothesis section missing [H#] hypothesis tag or valid packet citation"
                )
        elif valid_count == 0:
            errors.append(f"line {lineno}: bullet missing valid packet citation")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate consultation response citations against packet")
    parser.add_argument("--packet", required=True)
    parser.add_argument("--response", required=True)
    args = parser.parse_args(argv)
    try:
        packet_path = Path(args.packet)
        response_path = Path(args.response)
        if not packet_path.exists():
            raise CitationError(f"Packet file not found: {packet_path}")
        if not response_path.exists():
            raise CitationError(f"Response file not found: {response_path}")
        try:
            packet = json.loads(packet_path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise CitationError(f"Invalid packet JSON: {exc}") from exc
        if not isinstance(packet, dict):
            raise CitationError("Packet JSON must be an object")
        errors = check_response(packet, response_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if errors:
        print(f"citation check failed: {len(errors)} error(s)", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("citation check valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
