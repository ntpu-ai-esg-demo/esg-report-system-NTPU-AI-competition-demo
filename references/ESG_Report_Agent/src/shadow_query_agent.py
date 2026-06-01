"""
shadow_query_agent.py — Shadow Query 生成（路徑 C 專用）

將公司的量化事實數據轉化為高層次語意摘要，
用於向量檢索時取得語意更豐富的查詢（相對路徑 B 的原始 JSON 字串）。
"""

import re
import sys
from pathlib import Path
from openai import OpenAI

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import OLLAMA_BASE_URL, GENERATOR_MODEL

# 系統提示（保留現有的語意轉換邏輯）
_SYSTEM_PROMPT = """\
你是一位專業的 ESG 永續報告數據分析師。
你的任務是根據輸入的真實 ESG 數據，用 1 到 2 句話總結該公司在該主題下的「產業特徵與管理風格」。
輸出的文字將作為 Vector Search 的 Query，用來檢索相似產業風格的報告段落。

【重要規則】：
1. 【產業定位優先】：請在句首明確標示營運型態與產業類型，例如：
   - 「具備實體廠房與高耗能製程的半導體製造業」
   - 「無實體工廠的 IC 設計業」
   - 「以金融服務為主的控股集團」
   - 「以代工組裝為主的 EMS 電子製造業」
2. 【語意轉換】：將原始數據轉化為高層次語意特徵，例如：
   - 電力佔比極高 → 「以外購電力為主要排放來源」
   - 女性董事比例提升 → 「積極推動董事會性別多元化」
3. 【策略泛化】：用歸納性中文詞彙描述管理策略（避免直接列出英文縮寫如 RE100、SBTi）。
4. 請一律使用繁體中文，嚴格限制在 1 到 2 句話以內。"""


class ShadowQueryAgent:
    def __init__(self):
        self.client = OpenAI(base_url=OLLAMA_BASE_URL, api_key="ollama")
        self.model  = GENERATOR_MODEL

    def generate(self, record: dict) -> str:
        """
        根據公司事實記錄生成 Shadow Query。

        Args:
            record: company_facts.json 中的單筆記錄，包含：
                    company_name, industry, indicator_name,
                    gt_layer1, csv_qualitative

        Returns:
            1-2 句的語意摘要字串
        """
        company_name   = record.get("company_name", record.get("company_id", ""))
        industry       = record.get("industry", "")
        indicator_name = record.get("indicator_name", "")

        # 量化摘要：只取有值的欄位
        quant_lines = []
        for key, entry in record.get("gt_layer1", {}).items():
            if not isinstance(entry, dict):
                continue
            val  = entry.get("raw_value")
            unit = entry.get("raw_unit") or ""
            if val is not None and val != "not_disclosed":
                quant_lines.append(f"{key}: {val} {unit}".strip())
        quant_str = "; ".join(quant_lines) if quant_lines else "（無量化數值）"

        # 質化摘要：前 3 條
        qual_lines = []
        for item in record.get("csv_qualitative", [])[:3]:
            text = item.get("數據", "")
            if text:
                qual_lines.append(text[:80])  # 截斷過長描述
        qual_str = " ".join(qual_lines) if qual_lines else "（無質化描述）"

        user_prompt = (
            f"公司：{company_name}（{industry}）\n"
            f"主題：{indicator_name}\n"
            f"關鍵數據：{quant_str}\n"
            f"主要特徵：{qual_str}\n\n"
            "請輸出純文字摘要，不要有標題或格式符號。"
        )

        print(f"  生成 Shadow Query：{company_name} [{indicator_name}]...")
        try:
            response = self.client.chat.completions.create(
                model      = self.model,
                messages   = [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user",   "content": user_prompt},
                ],
                temperature= 0.3,
                max_tokens = 1024,
                extra_body = {"think": False},
            )
            text = response.choices[0].message.content or ""
            # 移除 thinking 標籤（以防 think:false 未完全生效）
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
            return text.strip()
        except Exception as e:
            print(f"  [ERROR] Shadow Query 生成失敗: {e}")
            return ""
