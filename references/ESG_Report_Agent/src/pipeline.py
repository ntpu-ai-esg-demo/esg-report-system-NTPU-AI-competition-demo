"""
pipeline.py — 三條消融路徑主 Pipeline

路徑 A (Zero-Shot)       : 無風格輔助，直接用事實數據生成
路徑 B (Naive RAG)       : 風格輔助，用 gt_layer1 key-value 字串做向量檢索（無質性描述）
路徑 C (Proposed RAG)    : 風格輔助，用 Shadow Query 語意摘要做向量檢索

三條路徑控制變因：
  A vs B → 有無風格輔助
  B vs C → Query 語意豐富度（原始 JSON vs Shadow Query 語意摘要）
  其餘條件（Generation Agent、Facts 輸入、向量檢索機制）完全相同
"""

import json
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import FACT_DATA_PATH, TOPIC_TO_INDICATOR, get_indicator_code
from src.shadow_query_agent import ShadowQueryAgent
from src.style_retriever    import StyleRetriever
from src.generation_agent   import GenerationAgent


class ESGPipeline:
    def __init__(self):
        print("正在初始化 ESG 報告生成 Pipeline...")

        if not FACT_DATA_PATH.exists():
            raise FileNotFoundError(
                f"找不到事實資料庫: {FACT_DATA_PATH}\n"
                "請先執行 experiment2/build_input.py"
            )

        with open(FACT_DATA_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)

        # 建立 unit_id 索引 {unit_id: record}
        self._fact_index: dict[str, dict] = {
            r["unit_id"]: r for r in raw.get("records", [])
        }
        print(f"  事實資料庫載入完成，共 {len(self._fact_index)} 筆")

        self.shadow_agent = ShadowQueryAgent()
        self.retriever    = StyleRetriever()    # 初始化時預算全部 KB embeddings
        self.generator    = GenerationAgent()
        print("Pipeline 初始化完成！\n")

    # ── 內部工具 ──────────────────────────────────────────────────

    def _get_record(self, company_id: str, topic: str) -> dict:
        """根據公司 ID 和 IFRS 短主題名稱，取出 company_facts 記錄。"""
        indicator = TOPIC_TO_INDICATOR.get(topic)
        if indicator is None:
            raise ValueError(f"未知主題: {topic}")
        unit_id = f"{company_id}_{indicator}"
        record  = self._fact_index.get(unit_id)
        if record is None:
            raise ValueError(f"找不到記錄: {unit_id}")
        return record

    def _base_record(self, method: str, record: dict, indicator_code: str, topic: str) -> dict:
        return {
            "method":                 method,
            "company":                record["company_id"],
            "topic":                  topic,                          # config 短名稱（與 Style KB / GT 對齊）
            "indicator_name":         record.get("indicator_name", ""), # Facts 完整名稱（僅供紀錄）
            "indicator":              record.get("indicator", ""),
            "indicator_code":         indicator_code,
            "industry":               record.get("industry", ""),
            "shadow_query":           None,
            "retrieved_style_sources": None,   # list of source_company
            "retrieved_style_industries": None, # list of source_industry
            "retrieved_style_scores": None,    # list of cosine scores
            "retrieved_style_texts":  None,    # list of normalized_text
            "generated_text":         None,
        }

    # ── 路徑 A：Zero-Shot ─────────────────────────────────────────

    def run_zero_shot(self, company_id: str, topic: str) -> dict:
        record         = self._get_record(company_id, topic)
        indicator_code = get_indicator_code(company_id, topic)
        print(f"\n[A: Zero-Shot] {company_id} | {topic}")

        generated_text = self.generator.generate(
            company_name    = company_id,
            indicator_name  = record.get("indicator_name", topic),
            industry        = record.get("industry", ""),
            gt_layer1       = record.get("gt_layer1", {}),
            csv_qualitative = record.get("csv_qualitative", []),
            style_examples  = None,
        )

        result = self._base_record("Zero-Shot", record, indicator_code, topic)
        result["generated_text"] = generated_text
        return result

    # ── 路徑 B：Naive RAG ─────────────────────────────────────────

    def run_naive_rag(self, company_id: str, topic: str, top_k: int = 3) -> dict:
        record         = self._get_record(company_id, topic)
        indicator_code = get_indicator_code(company_id, topic)
        print(f"\n[B: Naive RAG] {company_id} | {topic}")

        # 路徑 B：只用 gt_layer1 的 key-value（有 key 名稱但無質性描述）
        naive_parts = []
        for key, entry in record.get("gt_layer1", {}).items():
            if isinstance(entry, dict) and entry.get("raw_value") is not None:
                val  = entry.get("raw_value")
                unit = entry.get("raw_unit") or ""
                naive_parts.append(f"{key}: {val} {unit}".strip())
        naive_query = "; ".join(naive_parts)

        styles = self.retriever.retrieve_top_k(naive_query, topic, top_k=top_k)

        generated_text = self.generator.generate(
            company_name    = company_id,
            indicator_name  = record.get("indicator_name", topic),
            industry        = record.get("industry", ""),
            gt_layer1       = record.get("gt_layer1", {}),
            csv_qualitative = record.get("csv_qualitative", []),
            style_examples  = styles,
        )

        result = self._base_record("Naive RAG", record, indicator_code, topic)
        result["shadow_query"]              = naive_query
        result["retrieved_style_sources"]   = [s.get("source_company") for s in styles]
        result["retrieved_style_industries"]= [s.get("source_industry") for s in styles]
        result["retrieved_style_scores"]    = [s.get("style_cosine_score") for s in styles]
        result["retrieved_style_texts"]     = [s.get("normalized_text") for s in styles]
        result["generated_text"]            = generated_text
        return result

    # ── 路徑 C：Proposed Modular RAG ──────────────────────────────

    def run_proposed(self, company_id: str, topic: str, top_k: int = 3) -> dict:
        record         = self._get_record(company_id, topic)
        indicator_code = get_indicator_code(company_id, topic)
        print(f"\n[C: Proposed] {company_id} | {topic}")

        # Shadow Query：語意摘要（產業特徵 + 管理風格）
        shadow_query = self.shadow_agent.generate(record)

        styles = self.retriever.retrieve_top_k(shadow_query, topic, top_k=top_k)

        generated_text = self.generator.generate(
            company_name    = company_id,
            indicator_name  = record.get("indicator_name", topic),
            industry        = record.get("industry", ""),
            gt_layer1       = record.get("gt_layer1", {}),
            csv_qualitative = record.get("csv_qualitative", []),
            style_examples  = styles,
        )

        result = self._base_record("Proposed Modular RAG", record, indicator_code, topic)
        result["shadow_query"]              = shadow_query
        result["retrieved_style_sources"]   = [s.get("source_company") for s in styles]
        result["retrieved_style_industries"]= [s.get("source_industry") for s in styles]
        result["retrieved_style_scores"]    = [s.get("style_cosine_score") for s in styles]
        result["retrieved_style_texts"]     = [s.get("normalized_text") for s in styles]
        result["generated_text"]            = generated_text
        return result
