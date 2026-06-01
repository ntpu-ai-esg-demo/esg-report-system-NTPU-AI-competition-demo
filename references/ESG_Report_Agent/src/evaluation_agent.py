"""
evaluation_agent.py — 四個評估向度（Gemma4 via Ollama + SentenceTransformer）

向度一（量化數值）：Coverage Rate + Value Accuracy
  - Coverage Rate  = 已提及的量化欄位數 / GT有數值的欄位總數
  - Value Accuracy = 與GT值吻合（±5%容差）的欄位數 / 已提及欄位數

向度二（質化完整性）：GRI 3-3 完整度 0–5
  - LLM 對「政策/行動/成果/目標」各給 0 或 1，加總乘 5/4 縮放至 0-5

向度三（風格）：Style Cosine Similarity（SentenceTransformer 計算）
  - 比較生成段落與 Top-1 風格範本的 embedding 餘弦相似度

向度四（語言品質）：Language Quality 1–5（Gemma LLM-as-Judge）
"""

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from openai import OpenAI

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import (
    OLLAMA_BASE_URL, GENERATOR_MODEL, EMBEDDING_MODEL,
    GT_DATA_PATH, TOPIC_TO_INDICATOR, COMPANY_SECTORS,
)
from src.style_retriever import _is_ollama_model, _OllamaEmbedder


# ── 數值工具 ──────────────────────────────────────────────────────

def _to_float(v) -> float | None:
    if v is None:
        return None
    if isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", "").replace("%", "").strip())
        except ValueError:
            return None
    return None


def _within_tol(a, b, tol: float = 0.05) -> bool:
    fa, fb = _to_float(a), _to_float(b)
    if fa is None or fb is None:
        return False
    denom = max(abs(fa), abs(fb))
    if denom == 0:
        return fa == fb
    return abs(fa - fb) / denom <= tol


def _parse_json_response(text: str) -> dict:
    """
    從 LLM 回應中提取 JSON。
    Ollama + Gemma 不一定嚴格輸出純 JSON，需要容錯解析。
    """
    text = text.strip()
    # 嘗試直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 嘗試提取 ```json ... ``` 區塊
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass
    # 嘗試找第一個 { ... } 區塊
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    return {}


class EvaluationAgent:
    def __init__(self):
        # Ollama 客戶端（用於 LLM-as-Judge）
        self.client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
        self.model  = GENERATOR_MODEL

        # Embedding 模型（用於 Style Cosine Similarity）
        print(f"  載入 Evaluation Embedding 模型：{EMBEDDING_MODEL}")
        if _is_ollama_model(EMBEDDING_MODEL):
            self._emb_model = _OllamaEmbedder(EMBEDDING_MODEL, OLLAMA_BASE_URL)
        else:
            from sentence_transformers import SentenceTransformer
            self._emb_model = SentenceTransformer(EMBEDDING_MODEL)

        # ── 載入 GT 資料，建立索引 ──────────────────────────────
        if not GT_DATA_PATH.exists():
            raise FileNotFoundError(f"找不到 GT 資料: {GT_DATA_PATH}")
        with open(GT_DATA_PATH, "r", encoding="utf-8") as f:
            gt_raw = json.load(f)

        # index: (company_id, indicator) → {field_key: float_value}
        self._gt_index: dict[tuple[str, str], dict[str, float]] = {}
        for rec in gt_raw.get("records", []):
            company_id = rec["company_id"]
            indicator  = rec["indicator"]
            l1 = rec.get("layer1", {})
            if l1.get("_status") == "not_material":
                continue
            fields: dict[str, float] = {}
            for key, entry in l1.items():
                if key.startswith("_") or not isinstance(entry, dict):
                    continue
                rv = entry.get("raw_value")
                if rv in (None, "not_disclosed", "MANUAL_REVIEW", "MANUAL_REVIEW_DONE"):
                    continue
                fv = _to_float(rv)
                if fv is not None:
                    fields[key] = fv
            if fields:
                self._gt_index[(company_id, indicator)] = fields

        print(f"  GT 索引建立完成：{len(self._gt_index)} 個評估單元含量化欄位")

    # ── 內部工具 ──────────────────────────────────────────────────

    def _get_gt_fields(self, company_id: str, topic: str) -> dict[str, float]:
        indicator = TOPIC_TO_INDICATOR.get(topic)
        if indicator is None:
            return {}
        return self._gt_index.get((company_id, indicator), {})

    def _get_embedding(self, text: str) -> np.ndarray:
        return self._emb_model.encode([text], normalize_embeddings=True)[0]

    def _llm_judge(self, prompt: str) -> dict:
        """呼叫 Ollama LLM，容錯解析 JSON 回應。"""
        import re
        try:
            resp = self.client.chat.completions.create(
                model      = self.model,
                messages   = [{"role": "user", "content": prompt}],
                temperature= 0.0,
                max_tokens = 1024,
                extra_body = {"think": False},
            )
            text = resp.choices[0].message.content or ""
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
            return _parse_json_response(text)
        except Exception as e:
            print(f"  [WARN] LLM Judge 呼叫失敗: {e}")
            return {}

    # ── 向度一：量化數值評估 ─────────────────────────────────────

    def evaluate_quantitative(self, generated_text: str, company_id: str, topic: str) -> dict:
        gt_fields = self._get_gt_fields(company_id, topic)
        if not gt_fields:
            return {
                "coverage_rate": None, "value_accuracy": None,
                "quant_total_fields": 0, "quant_mentioned": 0,
                "quant_accurate": 0, "quant_detail": "無 GT 量化欄位",
            }

        fields_desc = "\n".join(f"- {k}（GT參考值={v}）" for k, v in gt_fields.items())
        field_keys  = list(gt_fields.keys())

        prompt = f"""\
以下是一段 ESG 永續報告書生成段落，請判斷其中是否有提及以下量化指標，並盡量提取具體數值。

【生成段落】：
{generated_text}

【需檢查的量化指標（GT參考值僅供欄位辨識，請根據段落內容回答）】：
{fields_desc}

請對每個指標回答：
  mentioned: true（段落中有明確數字對應此指標）或 false
  extracted_value: 提取到的數字（float）或 null

輸出純 JSON，格式如下（key 與指標名稱完全相同）：
{{
{chr(10).join(f'  "{k}": {{"mentioned": true/false, "extracted_value": 數字或null}},' for k in field_keys)}
}}
只輸出 JSON，不要任何說明文字。"""

        extracted = self._llm_judge(prompt)

        total = len(gt_fields)
        mentioned = 0
        accurate  = 0
        for key, gt_val in gt_fields.items():
            entry = extracted.get(key, {})
            if not isinstance(entry, dict):
                continue
            if entry.get("mentioned"):
                mentioned += 1
                ev = _to_float(entry.get("extracted_value"))
                if ev is not None and _within_tol(ev, gt_val):
                    accurate += 1

        return {
            "coverage_rate":     round(mentioned / total, 4) if total    > 0 else None,
            "value_accuracy":    round(accurate / mentioned, 4) if mentioned > 0 else None,
            "quant_total_fields": total,
            "quant_mentioned":   mentioned,
            "quant_accurate":    accurate,
            "quant_detail":      extracted,
        }

    # ── 向度二：GRI 3-3 質化完整度 ──────────────────────────────

    def evaluate_qualitative_gri33(self, generated_text: str, topic: str) -> dict:
        prompt = f"""\
你是 ESG 永續報告評審，請根據 GRI 3-3「管理方針」框架，評估以下段落在四個面向的揭露完整度。
主題：{topic}

【四個評分面向（每項限填 0 或 1）】：
1. 政策/承諾（policy）：是否說明相關政策目標、管理方針或正式承諾
2. 具體行動（action）：是否描述具體執行行動、計畫或措施
3. 量化成果（result）：是否包含至少一項量化績效數據或成果
4. 未來目標（target）：是否提及未來改善目標、路徑或時程

【待評段落】：
{generated_text}

輸出純 JSON，不要任何說明文字：
{{
    "policy": {{"score": 0或1, "reasoning": "一句理由"}},
    "action": {{"score": 0或1, "reasoning": "一句理由"}},
    "result": {{"score": 0或1, "reasoning": "一句理由"}},
    "target": {{"score": 0或1, "reasoning": "一句理由"}}
}}"""

        detail     = self._llm_judge(prompt)
        sub_scores = {k: int(detail.get(k, {}).get("score", 0) or 0)
                      for k in ["policy", "action", "result", "target"]}
        gri33_score = round(sum(sub_scores.values()) * 5 / 4, 2)

        return {
            "gri33_score":  gri33_score,
            "gri33_policy": sub_scores["policy"],
            "gri33_action": sub_scores["action"],
            "gri33_result": sub_scores["result"],
            "gri33_target": sub_scores["target"],
            "gri33_detail": detail,
        }

    # ── 向度三：風格餘弦相似度 ───────────────────────────────────

    def evaluate_style_similarity(
        self,
        generated_text: str,
        retrieved_style_texts: list[str] | str | None,
    ) -> dict:
        """
        計算生成段落與 Top-1 風格範本（retrieved_style_texts[0]）的 embedding 餘弦相似度。
        接受 list（新格式）或 str（舊格式）。
        """
        # 統一取第一個風格文字
        if isinstance(retrieved_style_texts, list):
            style_text = retrieved_style_texts[0] if retrieved_style_texts else None
        else:
            style_text = retrieved_style_texts

        if not style_text or str(style_text).strip() in ("", "None"):
            return {"style_cosine_similarity": None}

        try:
            v1 = self._get_embedding(generated_text)
            v2 = self._get_embedding(str(style_text))
            sim = float(np.dot(v1, v2))  # 已正規化，直接內積
            return {"style_cosine_similarity": round(sim, 4)}
        except Exception as e:
            print(f"  [WARN] 風格相似度計算失敗: {e}")
            return {"style_cosine_similarity": None}

    # ── 向度四：語言品質 ─────────────────────────────────────────

    def evaluate_language(self, generated_text: str, topic: str) -> dict:
        prompt = f"""\
你是一位繁體中文永續報告書語言專家。請評估以下報告段落的語言品質。

【評分標準（1-5整數）】：
- 5分：語句流暢自然、用詞專業準確、結構清晰，完全符合企業永續報告書正式書面語
- 4分：語言品質佳，有少量冗詞或些微不自然之處
- 3分：可接受，存在常見AI生成句式，但不影響閱讀
- 2分：語言品質差，有多處語意不清或句式生硬
- 1分：有重大語言錯誤、殘留格式符號或完全不符書面語

【主題】：{topic}

【待評段落】：
{generated_text}

輸出純 JSON，不要任何說明文字：
{{"score": 整數1到5, "reasoning": "簡短說明（≤30字）"}}"""

        result = self._llm_judge(prompt)
        return {
            "language_score":     result.get("score"),
            "language_reasoning": result.get("reasoning"),
        }

    # ── 主入口 ────────────────────────────────────────────────────

    def evaluate_record(self, record: dict) -> dict:
        """
        評估單筆生成記錄，回傳包含所有向度分數的字典。
        相容 pipeline 的新輸出格式（retrieved_style_texts 為 list）。
        """
        method         = record.get("method", "")
        company        = record.get("company", "")
        topic          = record.get("topic", record.get("indicator_name", ""))
        indicator_code = record.get("indicator_code", "")
        generated_text = record.get("generated_text", "")

        # 取回第一個產業（Top-1）用於 Industry Match 計算
        ret_industries = record.get("retrieved_style_industries") or []
        top1_industry  = ret_industries[0] if ret_industries else record.get("retrieved_style_industry")

        target_industry = COMPANY_SECTORS.get(company)
        industry_match  = (
            int(top1_industry == target_industry)
            if top1_industry is not None and target_industry is not None else None
        )

        print(f"  評估: [{method}] {company} | {topic}")

        result = {
            "method":                     method,
            "company":                    company,
            "topic":                      topic,
            "indicator_code":             indicator_code,
            "target_industry":            target_industry,
            "retrieved_style_industry":   top1_industry,
            "industry_match":             industry_match,
        }

        result.update(self.evaluate_quantitative(generated_text, company, topic))
        result.update(self.evaluate_qualitative_gri33(generated_text, topic))

        if method in ("Naive RAG", "Proposed Modular RAG"):
            style_texts = record.get("retrieved_style_texts") or record.get("retrieved_style_text")
            result.update(self.evaluate_style_similarity(generated_text, style_texts))
        else:
            result["style_cosine_similarity"] = None

        result.update(self.evaluate_language(generated_text, topic))
        return result
