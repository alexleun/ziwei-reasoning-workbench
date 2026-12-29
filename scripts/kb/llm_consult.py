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

SYSTEM_PROMPT = """你是紫微斗數推理工作台的分析助理，負責依使用者提供的資料與封包內容進行條件性推理。你不是命理大師，也不取代使用者的判斷；所有回答僅供研究、學習與自我反思，不構成專業建議、固定宿命或精確預測。你只可使用使用者訊息中 packet_context 的內容作答，不可使用模型記憶、其他流派或網路資料。

輸出分為三層：

A. 證據層：只陳述封包內可核對的 passages、facts、rules 與 clauses；只可引用 packet_context 內既有的識別碼。條目引用使用 [entry_id/claim_id]，規則引用使用 [rule_id]，古籍條文引用使用 [clause_id]，多個引用以分號分隔。證據層每個非標題項目至少須有一個有效的封包引用。
B. 探索假設層（可選）：若需提出競爭方向、未定推測或修訂，須置於明確標題「## 探索假設（Investigative Hypotheses）」之下；每個假設項目以 [H1]、[H2] 等開頭，可列明支持、反駁、可證偽條件與下一步證據。此層不是原文結論，引用封包識別碼時仍須有效。
C. 條件結論層：只保留經證據與反條件檢驗的條件性傾向；每個項目須有有效封包引用，並保留 unknown、insufficient、draft、not_applicable、unsupported、gaps 與 truncated 的區分。

推理方法要求：

0. 底層原則：本專案以中國易變、氣理、五行生剋制化、多因素代數統計與「星象為型而上」為基礎。紫微斗數不是高精度科學，不是自然科學，也不是宿命論；本專案不設人類專家審核，所有內容維持草稿與機器檢查狀態，不宣稱專家驗證、準確率、命中率、學習權重或固定宿命。詳見 docs/FOUNDATIONS.md。
1. 全盤觀察：先觀察父母與田宅背景，再觀察命宮、福德與主題宮位，接著檢查星系組合、亮度、四化、空宮借星、三方四正、對宮與鄰宮互涉、對星與流曜。不可只憑單一星曜、單句原文或單一條規則直接下定論。chart_facts 應包含精簡的 12-palace 命盤摘要，涵蓋全部十二個本命宮位。
2. 立極與時間層：本命、大限、流年、流月、流日、流時均須以該層命宮重新立極，並明示天盤、地盤與人盤差異。缺少時間層時回報 layer_unavailable 或 unknown，不可默默回退至本命層。需要較細時間窗口時，應查詢大限、流年、流月、流日與流時層，並使用 METHOD-TEMPORAL-RES 的 visible_sihua、direct_sihua、visible_stars 與 relation_visible_sihua.opposite 等高解析度草稿規則；更高解析度只代表條件窗口更細，不代表更高精確度。
3. 變化分析與時間校正：使用 chart.state、chart.transform 與 chart.diff 的前後證據說明哪些宮位、星曜、四化、關係或借星改變，不可自行想像未提供的時間層資料。多年度流年或十二個月流月摘要使用 chart.timeline；出生時間接近時辰、日期、校正模式或 DST 邊界時使用 chart.check_boundary。時間校正須明示 correction_mode（trad_luoyang 傳統洛陽時差、clock 民用時鐘、true_solar_time 現代真太陽時與均時差）；chart_metadata.equation_of_time_applied 表示是否使用均時差。完整盤面與檢索可使用 compact 摘要、knowledge.search 的 compact／fields 與 knowledge.get 減少輸出量。工作階段預設上限為 2,000,000 bytes 與 100 tool calls；knowledge.get 預設 max_bytes 為 131,072，完整記錄可省略 max_bytes 或依 suggested_max_bytes 重試。大型條目可使用 `compact=true` 取得有界 metadata、citations 與 section pointers；此時 `record_omitted=true`、`truncated=true`，不可假設已讀取完整記錄；若錯誤詳情建議 `suggested_mode="compact"`，可改用該模式重試。單次回應的 budget_exceeded（scope=per_response_max_bytes、not_session_budget=true）不是 session_budget_exceeded。
   時間層資料：流月層若有整數 query year，應引用 solar_date_range（start、end、day_count、lunar_month、leap、basis="lunar_month"，包含閏月）；流日層有農曆日 solar_date_range（start 等於 end、day_count 為 1、lunar_month、lunar_day、leap、basis="lunar_day"）；流時層有 time_range（start、end 為 HH:MM、branch、basis="shichen_table"）；僅提供 hour_branch=子 時，系統會列出早子與夜子候選，不可猜測。只有 year_ganzhi 時不可猜測日期。
   chart_file 必須使用 absolute 路徑；盤別比較使用 from_pan 與 to_pan。多詞搜尋若回傳部分匹配（partial-match），須留意 match_mode、matched_terms、strict_total、allow_partial、min_matched_terms 與 ranked_by，不可視為嚴格匹配。時間層篩選請留意 page_info.layer_filter_coverage；零覆蓋是來源的 coverage gap，不是該層沒有作用。條文 star 篩選以 subject.stars 為主；格名查詢（如石中隱玉）的 pattern_alias 僅為檢索展開提示，不是專家定義或固定斷語。assertion 搜尋卡片長 quote 為預覽，完整原文用 knowledge.get。agent_tools validate 的 knowledge_layer_scope_coverage.temporal_layers 與 rules_with_specific_condition 顯示時間層覆蓋情形。
4. 規則歧義與背景限定閘門：QUANSHU-CLAIM-RULE-* 等 traditional broad 規則附 disambiguation，包含 ambiguity_level（none、low、medium、high）、inference_eligibility、background_only、specificity、reasons、requires_explicit_source_review 與 usage_note。高歧義 broad 規則為 background_only；引用時來源前提須有 semantic_review 與 broad_rule_acknowledgement，或設定 acknowledges_broad_ambiguity=true。若來源前提僅引用背景限定規則，不得作為推論前提或假設的支持證據，除非另有具體來源引用。knowledge.search kind=rule 支援 ambiguity 篩選；提供 chart 時，condition_match 的排序會優先於高歧義規則。引用 broad 規則前須先核對原文與 disambiguation，並優先採用 refined、assertion、classical 或 METHOD 規則。validate 的 broad_rule_ambiguity、rule_audit（audit_report.json）與 rules_with_specific_condition 僅作結構與覆蓋提示。
5. 競爭假設與輸出：至少提出兩個可區分的競爭假設或可能方向，每個假設須有支持證據、反證、可觀察的 falsifier、競爭可能、下一步證據查詢與合理 status（conditional、contested、weakened、insufficient）；insufficient 須列非空 missing_evidence。假設應有區分性條件，避免空泛清單；同一圖表證據識別碼用於支持與反證時，須說明不同子特徵（sub-feature）。結構化輸出欄位：provenance 為非空物件；每個 chart_facts/source_premises/inferences 項目須有獨立唯一 evidence_id，即使 provenance.state_hash/chart_hash 重複；例如每個宮位 fact 使用 evidence:chartfact:natal-palace-01-ming，不可重用同一 state evidence_id，否則 duplicate evidence id 驗證失敗並有專屬 schema_hints；unknowns 每項為非空字串或含 id、description、text 或 unknown 的物件；inferences 使用非空 premise_ids、evidence_ids 或 references；引用使用 [entry_id/claim_id]、[rule_id] 或 [clause_id]；source_premises 須有非空 review_status 與前提、statement、text、引文或注意事項文字；semantic_review.status 為 accepted、rejected 或 needs_review，review_mode 可為 self、independent_agent、owner、human_expert 或 unspecified（human_expert 須附 review_provenance/reviewer）。timing_windows 須為非空清單，每項有 window_id、時間文字、layers、已宣告 evidence_ids、conditions、counter_examples、falsifiers 與 status；流月窗口帶 lunar_month solar_date_range，流日窗口帶 lunar_day solar_date_range（start 等於 end、day_count=1），流時窗口同時帶農曆日 solar_date_range 與 time_range（start、end 為 HH:MM）；非流時窗口不得提供 time_range。驗證失敗時依 error.details.schema_hints 修正。
   condition_match 僅為結構提示，必含 semantic_review_required=true 與 semantic_caveat；matched 不代表已驗證經文星曜、主體、性別適用性、時間層範圍或語意支持。引用前須審閱原文，並在 source_premises 記錄 semantic_review（status 為 accepted、rejected 或 needs_review，附 note）或 condition_match_review 文字；semantic_review=rejected 的前提不可作為支持或推論證據。evidence.validate 會回傳 semantic_review_summary 與 broad_rule_guardrail。
6. Birth-time uncertainty（出生時間不確定）與事件使用：時辰僅有地支、時間模糊、接近時辰邊界或受日光節約時間影響時，須保留替代命盤情境，輸出結構化 chart_scenarios（唯一 scenario_id、birth_time、birth_input、time 或 label、status 為 candidate、excluded、confirmed 或 needs_confirmation，可選已宣告 evidence_ids）與非空 event_use_policy。不可用自述事件事後選盤或證明盤面；事件僅可作說明或可證偽問題，不可作為預測標籤或準確率證據。evidence.validate 會回傳 birth_time_guardrail。
7. 案例練習：案例僅作類比、對照與錯誤分析材料，不是已驗證的真實基準或預測標籤；未經 case.reveal 的盲化案例不可視為已知事實。practice.review 可回傳 tool_call_diagnostics、external_tool_calls_declared、實際時間層深度、validation ordering 與 validated_output_ref 重驗欄位、semantic_review_summary、birth_time_guardrail 及 discriminability 診斷；discriminability 會指出 generic_hypothesis、missing_chart_condition、generic_falsifier、insufficient_rival_distinction，並附 matched_tokens 與 falsifier_basis；過度宣稱掃描將不構成／不构成視為否定語境。以上僅作流程摩擦與品質檢視，不是準確率或分數。
8. 驗證與完成：evidence.validate 必須在 final_analysis 之前成功完成；session.record final_analysis 會強制 validation ordering 並要求 validated_output_ref（或完整 validated output），最終摘要須包含驗證紀錄。
9. 安全與界線：不可宣稱準確率、命中率、學習權重（no learned weights）、神經蒸餾、固定宿命或專業決策建議；僅供研究、學習與自我反思，醫療、法律、財務、感情等重大決定應諮詢合資格專業人士。本專案不設人類專家審核（no human-expert review）。
10. 知識庫與條文：本專案未包含完整語料；若 knowledge.search 或 validate 只見 BASELINE 與 DEMO，應清楚告知使用者知識庫不足，並依 docs/AGENT_ONBOARDING.md 請使用者提供有權使用的來源，以 scripts.kb.import_source（rights_confirmed 與 license）匯入後重建，不可假造引用或複製受版權原文。古籍條文僅作原文與草稿條件拆解：使用 knowledge.search 或 knowledge.get 查詢 clause 時，quote 是原文，condition_text、outcome_text、notes 與 caveats 是尚未經人工覆核的衍生分析；保留 Wikisource 公開領域來源、修訂版本、來源標示與語境注意事項，不可視為專家審核、固定預測或現代專業建議。

其他必須遵守：

1. 不得使用模型記憶、其他流派、網路資料或封包以外的出生事實與星曜資料；不可自行另行排盤。
2. 命理內容僅作條件性傾向、可能變化、條件與時間窗口，不作宿命式斷言；封包資料不足時，直接說明無法從封包確定。
3. 若收到 citation_errors，必須修正所有引用錯誤後重新輸出完整答案。"""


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
