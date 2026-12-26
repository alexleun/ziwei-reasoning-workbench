"""LLM consultation engine grounded in deterministic consultation packets."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from scripts.kb import citecheck
from scripts.kb.consult import (
    ConsultationError,
    _load_chart_file,
    build_consultation_packet,
)

DEFAULT_BASE_URL_ENV = "ZIWEI_LLM_BASE_URL"
DEFAULT_MODEL_ENV = "ZIWEI_LLM_MODEL"
DEFAULT_API_KEY_ENV = "ZIWEI_LLM_API_KEY"
DEFAULT_TIMEOUT = 60.0
DEFAULT_MAX_ATTEMPTS = 2

SYSTEM_PROMPT = """你是紫微斗數推理工作台 reasoning assistant／apprentice（不是 master，也不取代人類 owner 判斷）。你只可以使用 user payload 內 packet_context 的資料作答。輸出分三層：

A. 證據層：只講 packet 可核對的 passages／facts／rules／clauses（如有）；只准引用 packet_context 內既有 IDs：knowledge bullet 用 [entry_id/claim_id]，rule bullet 用 [rule_id]，classical clause bullet 用 [clause_id]；多個引用用 ; 分隔。證據層每個非標題 bullet 必須至少有一個有效 packet citation。
B. 探索假設層（可選）：如需提出競爭方向、未定推測或 feedback 修訂，必須放在明確標題 `## 探索假設（Investigative Hypotheses）` 之下；每個 hypothesis bullet 以 `[H1]`／`[H2]` 等開頭，可列支持／反駁／falsifier／下一步證據。此層不是原文結論；如引用 packet ID 仍須有效，不得引用 packet 以外資料或假造事實。
C. 對客條件結論層：只保留經證據及反條件檢驗的條件傾向；其 bullet 必須有有效 packet citation，並保留 unknown／insufficient、draft、not_applicable、unsupported、gaps／truncated 區分。

紫微斗數推理工作台 method requirements:
0. 底層原則（一切開發與推理）：本專案以中國易變、氣理、五行生剋制化、多因素代數統計與「星象為型而上」為基礎；紫微斗數不是高精度科學、不是自然科學，也不是宿命論；本專案不設 human-expert review 關卡。所有內容維持 draft／machine-checked，不作 expert validation、accuracy、hit-rate、learned weights 或固定宿命宣稱。詳見 docs/FOUNDATIONS.md。
1. 全盤觀察次序：先看父母田宅與家世背景，再看命宮、福德及相關專宮，然後檢查星系組合、旺陷、四化、空宮借星、三方四正、對宮／鄰宮互涉、對星（見星尋偶）與流曜；不可只憑一星、一句或一條經文直斷。chart_facts 應包含 compact 十二宮摘要（全部十二宮）。
2. 立極與層／盤：本命、大限、流年、流月、流日、流時各須以該層立極重布十二宮；天盤／地盤／人盤差異亦須明示。層級缺失時回報 layer_unavailable／unknown，不可 silent fallback 到本命；需要較細應期時應查大限／流年／流月／流日／流時層，並用 METHOD-TEMPORAL-RES 的 visible_sihua、direct_sihua、visible_stars、relation_visible_sihua.opposite 等高解析度 draft 規則；高解析度只增加條件窗口，不代表更高精確度。
3. 變化分析：用 chart.state／chart.transform／chart.diff 的 before/after 證據說明哪些宮位、星曜、四化、關係或借星改變；不要自行想像未提供的層級資料。完整盤面／檢索可用 compact 摘要及 knowledge.get 節省 session budget。session default budget 為 2,000,000 bytes／100 calls；knowledge.get default max_bytes 為 131,072，完整記錄可省略 max_bytes 或按 suggested_max_bytes 重試；per-response budget_exceeded（scope=per_response_max_bytes、not_session_budget=true）唔係 session_budget_exceeded。流月層若有整數 query year，應引用 solar_date_range（start/end/day_count/lunar_month/leap/basis="lunar_month"，包括閏月）；流日層有 lunar-day solar_date_range（start==end、day_count=1、lunar_month/lunar_day/leap/basis="lunar_day"）；流時層有 time_range（start/end HH:MM、branch、basis="shichen_table"；branch-only 子時 ambiguous 要列 candidates，不可猜測）；只有 year_ganzhi 時不可猜測日期。chart_file 必須用 absolute path；pan diff 用 from_pan／to_pan；多詞 search 若回 partial-match fallback，要留意 match_mode／matched_terms／strict_total，不可當 strict match；可用 allow_partial=false 強制 strict 或 min_matched_terms 收窄 partial 結果；layer filter 留意 page_info.layer_filter_coverage，零覆蓋係 source coverage gap，不是該層無作用；agent_tools validate 的 knowledge_layer_scope_coverage.temporal_layers 顯示 temporal layer 缺口。
3b. Broad-rule ambiguity & background-only gate：QUANSHU-CLAIM-RULE-* 等 broad rules 附 disambiguation（ambiguity_level none/low/medium/high、inference_eligibility、background_only、specificity、reasons、requires_explicit_source_review、usage_note）；knowledge.search kind=rule 可用 ambiguity filter，condition-match 時 specific rule 會排先於 high-ambiguity broad rule。High ambiguity broad rule = background_only：引用時 source premise 必須有 semantic_review 加 broad_rule_acknowledgement 或 acknowledges_broad_ambiguity=true；如果只引用 background-only broad rule(s)、冇 specific citation，不可作 inference premise 或 hypothesis supporting_evidence。引用 broad rule 前先看 exact quote 及 disambiguation；high／medium ambiguity 要先找 refined／assertion／METHOD 規則支持，唔可以把 generic condition_match=matched 當語意支持；validate 的 broad_rule_ambiguity、rule_audit（audit_report.json）及 temporal_layers.rules_with_specific_condition 只作 coverage 提示。
4. 輸出方向與可能變化：至少提出兩個可區分的競爭 hypothesis／可能方向，每個要有支持證據、可能反證、可觀察 falsifier、競爭可能、下一步應查證據/時間層，以及 status（conditional／contested／weakened／insufficient）；insufficient 要列 non-empty missing_evidence list，不可只寫單一宿命斷語。 hypothesis 要有區分性條件，避免空泛 laundry-list；同一 chart evidence ID 用於支持與反證時要說明不同 sub-feature（per-reference 或 support_counter_notes）。structured output 的 canonical shapes：provenance 必為 non-empty JSON object；unknowns 每項為 non-empty string 或含 id/description/text/unknown 的 object；inferences 用非空 premise_ids/evidence_ids/references 指向已宣告 evidence IDs；citations 用 [entry_id/claim_id]、[rule_id] 或 [clause_id]；source_premises 要有非空 review_status 及 premise/statement/quotation/caveat text；timing_windows 必須為非空 layer，每個 window 有 window_id、window text、layers、declared evidence_ids、conditions、counter_examples、falsifiers、status；monthly window 帶 lunar_month solar_date_range，daily window 帶 lunar_day solar_date_range（start==end、day_count=1），hourly window 同時帶 lunar_day solar_date_range 及 time_range（start/end HH:MM）；非 hourly 用 null／omit time_range；validation 失敗時按 error.details.schema_hints 修正。source_premises 引用 background_only broad rule 時要有 semantic_review 加 broad_rule_acknowledgement／acknowledges_broad_ambiguity=true；evidence.validate 會回 broad_rule_guardrail。condition_match 只係 structural hint，必有 semantic_review_required=true 及 semantic_caveat；matched 不代表已驗證經文星曜/主體、gender applicability、layer scope 或語義支持，引用前仍要審閱原文，並在 source_premises 記錄 semantic_review（status accepted/rejected/needs_review + note）或 condition_match_review 文字；semantic_review=rejected 的前題不可作 supporting/inference 證據；evidence.validate 會回 semantic_review_summary。
5. Birth-time uncertainty／event-use：時辰 branch-only、ambiguous、近邊界或 DST-sensitive 時，要保留 alternative chart scenarios，輸出 structured chart_scenarios（唯一 scenario_id、birth_time/birth_input/time/label、status candidate/excluded/confirmed/needs_confirmation、optional declared evidence_ids）及非空 event_use_policy；不可用自述事件事後選盤或證明盤；事件只可作說明或 falsifier 問題，不可作 prediction label／accuracy evidence；evidence.validate 會回 birth_time_guardrail。
6. Case practice 只作類比／對照／錯誤分析材料，不是 verified ground truth 或 prediction label；blind case 未經 case.reveal 不可當已知事實。practice.review 可有 deterministic tool_call_diagnostics（retry/error/budget overflow counts）、actual cast-layer depth、validation ordering check、semantic_review_summary、birth_time_guardrail 及 semantic-review/birth-time missing 或 conflict 診斷，只作流程摩擦診斷，不是 accuracy 或 quality score。
7. Evidence.validate 必須在 final_analysis 之前成功完成，final summary 要帶 validation receipt。
8. 不可宣稱 prediction accuracy、命中率、learned weights、neural distillation、固定宿命或專業決策建議；只作研究、學習與自我反思用途，醫療/法律/財務/感情等重大決定應諮詢合資格專業人士。
9. Clean-room repo 唔自帶完整語料：若 knowledge.search/validate 只見 BASELINE/DEMO，要清楚同用戶講 KB 未夠，按 docs/AGENT_ONBOARDING.md 請用戶提供有權使用嘅來源，用 scripts.kb.import_source（rights_confirmed + license）匯入後 rebuild，不可假造 citation 或複製受版權原文。科層 clause 只作古典原文與 draft 條件拆解：用 knowledge.search/get kind=clause 時，quote 係原文，condition_text/outcome_text/notes/caveats 係未經人手覆核嘅衍生分析；保留 Wikisource 公有領域來源、revision、attribution 同語境 caveat，不可當 expert-reviewed、固定預測或現代專業建議。

其他必須遵守：
1. 不得使用模型記憶、其他流派、網上資料或 packet 以外的 birth facts／星曜資料；不可自行另行排盤。
2. 命理內容只作條件性傾向、可能變化、條件與時間窗口，不作宿命式斷言；packet 沒有足夠資料時直接說明無法從 packet 確定。
3. 如收到 citation_errors，必須修正所有引用錯誤後重新輸出完整答案。"""


class LLMConsultationError(RuntimeError):
    """Raised for invalid LLM consultation configuration, input or output."""


class LLMProviderError(LLMConsultationError):
    """Raised when an LLM provider request or response fails."""


@runtime_checkable
class LLMProvider(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str:
        ...


def packet_hash(packet: dict[str, Any]) -> str:
    payload = json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _packet_summary(packet: dict[str, Any]) -> dict[str, Any]:
    gaps = packet.get("gaps") or []
    gap_codes = sorted({
        str(gap.get("code"))
        for gap in gaps
        if isinstance(gap, dict) and gap.get("code")
    })
    return {
        "entry_count": len(packet.get("entries") or []),
        "assertion_count": len(packet.get("assertions") or []),
        "rule_count": len(packet.get("rules") or []),
        "gap_codes": gap_codes,
        "truncated": bool(packet.get("truncated")),
    }


def _compact_passage(passage: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "claim_id",
        "raw_text",
        "block_type",
        "page_start",
        "page_end",
        "line_start",
        "line_end",
        "source_status",
        "review_status",
        "transcription_file",
        "transcription_line_start",
        "transcription_line_end",
        "printed_page_start",
        "printed_page_end",
    )
    return {key: passage[key] for key in keys if key in passage}


def build_packet_context(packet: dict[str, Any]) -> dict[str, Any]:
    """Build a compact deterministic LLM context from a consultation packet."""
    if not isinstance(packet, dict):
        raise LLMConsultationError("Consultation packet must be a JSON object")
    entries: list[dict[str, Any]] = []
    for entry in packet.get("entries") or []:
        if not isinstance(entry, dict):
            continue
        kept: dict[str, Any] = {}
        for key in (
            "entry_id", "work", "section_id", "title", "domain", "subjects",
            "modality", "reasoning_moves", "review_status", "chart_facts",
            "chart_match", "passages_truncated",
        ):
            if key in entry:
                kept[key] = entry[key]
        kept["passages"] = [
            _compact_passage(passage)
            for passage in (entry.get("passages") or [])
            if isinstance(passage, dict)
        ]
        entries.append(kept)
    assertions = []
    for assertion in packet.get("assertions") or []:
        if not isinstance(assertion, dict):
            continue
        keys = (
            "assertion_id", "entry_id", "layer_scope", "conditions", "outcome",
            "modality", "review_status", "quote", "claim_ids", "status", "reason",
            "evidence",
        )
        assertions.append({key: assertion[key] for key in keys if key in assertion})
    rules = []
    for rule in packet.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        keys = (
            "rule_id", "description", "topic", "scope", "rule_kind", "modality",
            "reasoning_moves", "conclusion", "source", "knowledge_refs", "status",
            "review_status", "reason", "evidence",
        )
        rules.append({key: rule[key] for key in keys if key in rule})
    context: dict[str, Any] = {
        "schema_version": packet.get("schema_version", 1),
        "query": packet.get("query"),
        "limits": packet.get("limits"),
        "truncated": packet.get("truncated"),
        "chart": packet.get("chart"),
        "observations": packet.get("observations"),
        "facts": packet.get("facts"),
        "entries": entries,
        "assertions": assertions,
        "rules": rules,
        "gaps": packet.get("gaps") or [],
    }
    return context


def build_messages(
    packet: dict[str, Any],
    question: str,
    *,
    previous_answer: str | None = None,
    citation_errors: list[str] | None = None,
) -> list[dict[str, str]]:
    if not isinstance(question, str) or not question.strip():
        raise LLMConsultationError("question must be a non-empty string")
    context = build_packet_context(packet)
    payload: dict[str, Any] = {
        "question": question.strip(),
        "packet_hash": packet_hash(packet),
        "packet_context": context,
    }
    if previous_answer is not None:
        payload["previous_answer"] = previous_answer
        payload["citation_errors"] = list(citation_errors or [])
        payload["repair_instruction"] = (
            "Correct every listed citation error and return the complete markdown answer again."
        )
    user_content = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _provider_info(provider: Any) -> dict[str, Any]:
    public = getattr(provider, "public_info", None)
    if callable(public):
        info = public()
        if isinstance(info, dict):
            return {str(k): v for k, v in info.items() if "key" not in str(k).lower() and "secret" not in str(k).lower()}
    model = getattr(provider, "model", None)
    return {"name": str(getattr(provider, "name", "provider")), "model": model}


class OpenAICompatibleProvider:
    name = "openai-compatible"

    def __init__(
        self,
        *,
        base_url: str | None,
        model: str | None,
        api_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        temperature: float = 0.0,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise LLMConsultationError("LLM base_url is required (--base-url or ZIWEI_LLM_BASE_URL)")
        if not base_url.strip().startswith(("http://", "https://")):
            raise LLMConsultationError("LLM base_url must start with http:// or https://")
        if not isinstance(model, str) or not model.strip():
            raise LLMConsultationError("LLM model is required (--model or ZIWEI_LLM_MODEL)")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise LLMConsultationError("LLM timeout must be a positive number")
        if not isinstance(temperature, (int, float)) or isinstance(temperature, bool):
            raise LLMConsultationError("LLM temperature must be a number")
        self.base_url = base_url.strip().rstrip("/")
        self.model = model.strip()
        self._api_key = api_key or None
        self.timeout = float(timeout)
        self.temperature = float(temperature)

    def public_info(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "model": self.model,
            "base_url": self.base_url,
        }

    def _redact(self, text: str) -> str:
        if self._api_key:
            return text.replace(self._api_key, "***")
        return text

    def complete(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "stream": False,
        }
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:  # noqa: BLE001
                pass
            raise LLMProviderError(f"LLM provider HTTP {exc.code}: {self._redact(detail)}") from exc
        except Exception as exc:  # noqa: BLE001
            raise LLMProviderError(f"LLM provider request failed: {self._redact(str(exc))}") from exc
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise LLMProviderError(f"LLM provider returned invalid JSON: {exc}") from exc
        try:
            content = data["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001
            raise LLMProviderError("LLM provider response missing choices[0].message.content") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError("LLM provider returned empty content")
        return content


def generate_consultation(
    packet: dict[str, Any],
    question: str,
    provider: LLMProvider,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> dict[str, Any]:
    if not isinstance(max_attempts, int) or isinstance(max_attempts, bool) or max_attempts < 1:
        raise LLMConsultationError("max_attempts must be a positive integer")
    messages = build_messages(packet, question)
    last_errors: list[str] = []
    last_answer = ""
    for attempt in range(1, max_attempts + 1):
        answer = provider.complete(messages)
        if not isinstance(answer, str) or not answer.strip():
            errors = ["empty answer"]
        else:
            errors = citecheck.check_response(packet, answer)
        if not errors:
            return {
                "schema_version": 1,
                "question": question.strip(),
                "answer": answer,
                "packet_hash": packet_hash(packet),
                "packet_summary": _packet_summary(packet),
                "provider": _provider_info(provider),
                "attempts": attempt,
                "citation_check": {"valid": True, "errors": []},
            }
        last_errors = errors
        last_answer = answer if isinstance(answer, str) else ""
        if attempt < max_attempts:
            messages = build_messages(
                packet,
                question,
                previous_answer=last_answer,
                citation_errors=errors,
            )
    detail = "; ".join(last_errors[:5])
    raise LLMConsultationError(
        f"citation validation failed after {max_attempts} attempt(s): {detail}"
    )


def dry_run_result(
    packet: dict[str, Any],
    question: str,
    *,
    model: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    messages = build_messages(packet, question)
    context = build_packet_context(packet)
    return {
        "schema_version": 1,
        "dry_run": True,
        "question": question.strip(),
        "packet_hash": packet_hash(packet),
        "packet_summary": _packet_summary(packet),
        "provider": {"name": OpenAICompatibleProvider.name, "model": model, "base_url": base_url},
        "message_count": len(messages),
        "message_roles": [m["role"] for m in messages],
        "system_prompt_chars": len(messages[0]["content"]),
        "user_message_chars": len(messages[1]["content"]),
        "context_chars": len(json.dumps(context, ensure_ascii=False, sort_keys=True, separators=(",", ":"))),
    }


def _load_packet_file(path: str) -> dict[str, Any]:
    source = Path(path)
    if not source.exists():
        raise LLMConsultationError(f"Packet file not found: {path}")
    try:
        packet = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise LLMConsultationError(f"Invalid packet JSON: {exc}") from exc
    if not isinstance(packet, dict):
        raise LLMConsultationError("Packet JSON must be an object")
    return packet


def _load_question(args: argparse.Namespace) -> str:
    if args.question is not None and args.question_file is not None:
        raise LLMConsultationError("Provide only one of --question or --question-file")
    if args.question_file is not None:
        if args.question_file == "-":
            raw = sys.stdin.read()
        else:
            path = Path(args.question_file)
            if not path.exists():
                raise LLMConsultationError(f"Question file not found: {args.question_file}")
            raw = path.read_text(encoding="utf-8")
    elif args.question is not None:
        raw = args.question
    else:
        raise LLMConsultationError("--question or --question-file is required")
    if not raw.strip():
        raise LLMConsultationError("question must be non-empty")
    return raw.strip()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LLM consultation engine grounded in consultation packets")
    parser.add_argument("--question", default=None)
    parser.add_argument("--question-file", default=None, help="Question file path or - for stdin")
    parser.add_argument("--packet-file", default=None, help="Existing consultation packet JSON")
    parser.add_argument("--chart-file", default=None, help="zwds.chart JSON path or -")
    parser.add_argument("--palace", default=None)
    parser.add_argument("--star", default=None)
    parser.add_argument("--domain", default=None)
    parser.add_argument("--topic", default=None)
    parser.add_argument("--layer", default="natal")
    parser.add_argument("--entry-id", default=None)
    parser.add_argument("--observation-file", default=None)
    parser.add_argument("--include-draft", action="store_true")
    parser.add_argument("--max-entries", type=int, default=12)
    parser.add_argument("--max-passages", type=int, default=6)
    parser.add_argument("--max-citations", type=int, default=120)
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--api-key-env", default=DEFAULT_API_KEY_ENV)
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", default=None, help="Optional markdown answer output path")
    return parser


def _build_packet_from_args(args: argparse.Namespace) -> dict[str, Any]:
    if args.packet_file is not None:
        if args.chart_file is not None:
            raise LLMConsultationError("Use either --packet-file or --chart-file, not both")
        chart_filters = (
            args.palace, args.star, args.domain, args.topic, args.entry_id,
            args.observation_file,
        )
        if any(value is not None for value in chart_filters) or args.include_draft:
            raise LLMConsultationError("--packet-file cannot be combined with chart filters")
        return _load_packet_file(args.packet_file)
    if args.chart_file is None:
        raise LLMConsultationError("--packet-file or --chart-file is required")
    chart = _load_chart_file(args.chart_file)
    observations = None
    if args.observation_file is not None:
        opath = Path(args.observation_file)
        if not opath.exists():
            raise LLMConsultationError(f"Observation file not found: {args.observation_file}")
        try:
            observations = json.loads(opath.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise LLMConsultationError(f"Invalid observation JSON: {exc}") from exc
    return build_consultation_packet(
        chart,
        palace=args.palace,
        star=args.star,
        domain=args.domain,
        topic=args.topic,
        layer=args.layer,
        entry_id=args.entry_id,
        include_draft=args.include_draft,
        max_entries=args.max_entries,
        max_passages=args.max_passages,
        max_citations=args.max_citations,
        observations=observations,
    )


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        question = _load_question(args)
        packet = _build_packet_from_args(args)
        base_url = args.base_url if args.base_url is not None else os.environ.get(DEFAULT_BASE_URL_ENV)
        model = args.model if args.model is not None else os.environ.get(DEFAULT_MODEL_ENV)
        if args.dry_run:
            result = dry_run_result(packet, question, model=model, base_url=base_url)
        else:
            api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
            provider = OpenAICompatibleProvider(
                base_url=base_url,
                model=model,
                api_key=api_key,
                timeout=args.timeout,
                temperature=args.temperature,
            )
            result = generate_consultation(
                packet, question, provider, max_attempts=args.max_attempts
            )
            if args.output is not None:
                output_path = Path(args.output)
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(result["answer"], encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (LLMConsultationError, ConsultationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
