"""
generation_agent.py — ESG 段落生成（Gemma4 via Ollama）

三條路徑共用同一個 generate() 入口，差異只在是否傳入 style_examples：
  A (Zero-Shot)       : style_examples=None
  B (Naive RAG)       : style_examples=list[dict]（來自原始 JSON 字串檢索）
  C (Proposed RAG)    : style_examples=list[dict]（來自 Shadow Query 語意檢索）
"""

import re
import sys
from pathlib import Path
from openai import OpenAI

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import OLLAMA_BASE_URL, GENERATOR_MODEL

# ── 欄位名稱 → 中文標籤對照表 ────────────────────────────────────
FIELD_LABEL_MAP: dict[str, str] = {
    # E1 溫室氣體排放
    "scope1_tco2e":               "範疇一直接溫室氣體排放量",
    "scope2_tco2e":               "範疇二能源間接溫室氣體排放量",
    "scope3_tco2e":               "範疇三其他間接溫室氣體排放量",
    "pfcs_tco2e":                 "全氟碳化物（PFCs）排放量",
    # E2 能源管理
    "total_energy_gj":            "能源總消耗量",
    "total_energy_gj_or_kwh":     "能源總消耗量",
    "renewable_pct":              "再生能源使用比例",
    "grid_electricity_pct":       "外購電力占總用電比例",
    # E3 水資源管理
    "total_withdrawn_1000m3":     "總取水量",
    "total_consumed_1000m3":      "總用水量",
    # E4 廢棄物管理
    "ewaste_recycled_t":          "電子廢棄物回收量",
    "recycling_rate_pct":         "廢棄物回收率",
    # S1 職業健康安全
    "ltir":                       "失能傷害頻率（LTIR）",
    # S2 人才培育與員工發展
    "avg_training_hours":         "員工平均訓練時數",
    # S3 多元平等與包容
    "female_employee_pct":        "女性員工比例",
    "female_manager_pct":         "女性主管比例",
    "turnover_rate_pct":          "員工離職率",
    # S4 供應鏈勞動標準
    "supplier_audit_coverage_pct": "供應商稽核覆蓋率",
    "major_violation_count":      "供應商重大違規事件數",
    # G1 董事會多元性
    "female_director_pct":        "女性董事比例",
    "independent_director_pct":   "獨立董事比例",
    # G2 商業道德與反貪腐
    "anti_corruption_training_coverage_pct": "反貪腐教育訓練涵蓋率",
    "confirmed_corruption_incident_count":   "經確認貪腐事件數",
    # G3 風險管理與氣候情境
    "scenario_count":             "氣候情境分析情境數",
    # G4 資訊安全與隱私保護
    "customer_data_breach_count": "客戶資料外洩事件數",
}


def _format_quantitative(gt_layer1: dict) -> str:
    """將 gt_layer1 格式化為可讀的量化指標清單（跳過 not_disclosed）。"""
    lines = []
    for key, entry in gt_layer1.items():
        if not isinstance(entry, dict):
            continue
        val  = entry.get("raw_value")
        unit = entry.get("raw_unit") or ""
        if val is None or val == "not_disclosed":
            continue
        label = FIELD_LABEL_MAP.get(key, key)
        lines.append(f"• {label}：{val} {unit}".strip())
    return "\n".join(lines) if lines else "（本主題無已驗證的量化數值）"


def _format_qualitative(csv_qualitative: list, max_items: int = 8) -> str:
    """將 csv_qualitative 格式化為質性素材清單，限制筆數避免 context 過長。"""
    if not csv_qualitative:
        return "（無質性素材）"
    lines = []
    for item in csv_qualitative[:max_items]:
        topic_tag = item.get("項目", item.get("指標", ""))
        data_text = item.get("數據", "")
        if data_text:
            lines.append(f"• {topic_tag}：{data_text}")
    return "\n".join(lines) if lines else "（無質性素材）"


def _format_style_examples(styles: list[dict]) -> str:
    """將 top-k 風格範本格式化為可嵌入 Prompt 的文字。"""
    parts = []
    for i, s in enumerate(styles, 1):
        text = s.get("normalized_text", "").strip()
        if text:
            parts.append(f"【範例 {i}】\n{text}")
    return "\n\n".join(parts) if parts else ""


# ── 共同基底 Prompt 模板 ──────────────────────────────────────────

_BASE_PROMPT = """\
你是一位專業的 ESG 報告撰寫專家。
請根據以下提供的公司資訊與量化數據，撰寫一段 ESG 永續報告段落。

【公司資訊】
公司名稱：{company_name}
產業別：{industry}
報告主題：{indicator_name}

【應揭露的量化指標】（請務必在段落中自然嵌入以下所有數值）
{quantitative_facts}

【補充參考資料】（官方揭露的質性素材，可作為敘述依據）
{qualitative_context}

【GRI 3-3 揭露要求】本段落須完整涵蓋：
1. 政策（Policy）：公司在此主題的管理政策或承諾
2. 行動（Action）：具體執行的措施或計畫
3. 成果（Result）：已達成的具體成效
4. 目標（Target）：可量化的未來目標與時間表

【寫作規則】
- 段落長度：350 至 500 個繁體中文字
- 所有量化指標數值皆須出現在段落中，保留原始單位，不要換算
- 使用正式書面中文，符合企業永續報告書文體
- 不得在段落中出現任何英文欄位名稱或技術代碼

請直接輸出段落內容，不要加標題或編號。"""

_STYLE_ADDON = """\

【風格參考範例】（以下為同主題報告的撰寫風格，
請參考其敘述方式和段落結構，數值已移除請勿使用）
{style_examples}"""


class GenerationAgent:
    def __init__(self):
        self.client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
        self.model  = GENERATOR_MODEL

    def generate(
        self,
        company_name:      str,
        indicator_name:    str,
        industry:          str,
        gt_layer1:         dict,
        csv_qualitative:   list,
        style_examples:    list[dict] | None = None,
    ) -> str:
        """
        根據事實數據與（可選的）風格範本生成 ESG 段落。

        Args:
            company_name    : 公司英文 ID（如 "TSMC"）
            indicator_name  : 長格式指標名稱（如 "氣候變遷與溫室氣體管理"）
            industry        : 產業別（"semiconductor" / "ems" / "finance"）
            gt_layer1       : GT 驗證量化欄位 dict
            csv_qualitative : CSV 平台質化描述 list
            style_examples  : Top-K 風格範本（None = Zero-Shot）
        """
        quant_str = _format_quantitative(gt_layer1)
        qual_str  = _format_qualitative(csv_qualitative)

        prompt = _BASE_PROMPT.format(
            company_name        = company_name,
            industry            = industry,
            indicator_name      = indicator_name,
            quantitative_facts  = quant_str,
            qualitative_context = qual_str,
        )

        if style_examples:
            style_str = _format_style_examples(style_examples)
            if style_str:
                prompt += _STYLE_ADDON.format(style_examples=style_str)

        method_tag = "Zero-Shot" if not style_examples else f"RAG (top-{len(style_examples)})"
        print(f"  生成中：{company_name} [{indicator_name}]（{method_tag}）...")

        try:
            response = self.client.chat.completions.create(
                model      = self.model,
                messages   = [{"role": "user", "content": prompt}],
                temperature= 0.1,
                max_tokens = 4096,
                extra_body = {"think": False},
            )
            text = response.choices[0].message.content or ""
            # 移除 thinking 標籤（以防 think:false 未完全生效）
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
            return text.strip()
        except Exception as e:
            print(f"  [ERROR] Ollama 生成失敗: {e}")
            return f"生成失敗: {e}"
