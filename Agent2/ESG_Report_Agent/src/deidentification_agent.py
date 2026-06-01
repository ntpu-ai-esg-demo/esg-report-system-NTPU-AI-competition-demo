"""
deidentification_agent.py
將公司提供的 ESG 報告範例段落去識別化，使其成為可供生成層使用的風格範本。

去識別化規則（R1-R8）來自 Style KB 建庫指南：
  R1. 保留原始句型結構、段落邏輯與專業術語
  R2. 公司名稱 → 「本公司」
  R3. 具體數值 → 語義佔位符，格式：[描述(單位)]
  R4. 具體年份 → [目標年份] / [基準年份]
  R5. 保留管理行動描述，刪除專屬計畫名稱
  R6. 刪除或泛化可識別固有名詞
  R7. 輸出長度控制在 120-250 個中文字
  R8. 不得包含可推斷出原始公司身份的資訊
"""

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from anthropic import Anthropic
from src.config import ANTHROPIC_API_KEY, GENERATOR_MODEL


_SYSTEM_PROMPT = """\
你是 ESG 報告書語料庫的去識別化處理專家。

你的任務是將公司提供的永續報告原始段落，依以下規則進行去識別化處理，使其成為可供其他公司參考的風格範本。

【去識別化規則 R1–R8】
R1. 保留原始句型結構、段落邏輯與專業術語，不得改變寫作節奏與敘事順序。
R2. 所有公司名稱（含子公司、品牌名）一律替換為「本公司」。
R3. 所有具體數值（數字）一律替換為語義佔位符，格式為 [描述(單位)]，例如：
    - 1,825,872 公噸CO2e → [具體碳排量(公噸CO2e)]
    - 14.1%            → [再生能源占比(%)]
    - 100 小時/人      → [平均受訓時數(小時/人)]
    - 0.26 件/百萬工時 → [LTIR數值(件/百萬工時)]
R4. 所有具體目標年份或基準年份替換為 [目標年份] 或 [基準年份]。
R5. 保留管理行動與措施描述（如：導入管理系統、推動採購政策、取得國際認證），
    但刪除可識別的專屬計畫名稱。
R6. 刪除或泛化所有可推斷原始公司身份的固有名詞（地名、合作夥伴、客戶名稱等），
    保留通用行業術語（如 ISO 認證號、SASB、GRI 等標準名稱）。
R7. 輸出長度控制在 120–250 個中文字。若原文過長，優先保留最具風格代表性的句子。
R8. 最終輸出不得包含任何可推斷出原始公司身份的資訊。

【輸出要求】
- 只輸出去識別化後的段落文字，不加任何說明、前言或後記。
- 保持繁體中文。\
"""


class DeidentificationAgent:
    def __init__(self):
        self.client = Anthropic(api_key=ANTHROPIC_API_KEY)
        self.model = GENERATOR_MODEL

    def deidentify(self, raw_text: str) -> str:
        """
        對公司提供的 ESG 範例段落套用 R1-R8 規則去識別化。
        回傳含語義佔位符的去識別化段落。
        """
        print("  [去識別化] 正在處理公司自提範例段落...")
        user_prompt = (
            f"請對以下 ESG 報告段落進行去識別化處理：\n\n{raw_text}\n\n去識別化後的段落："
        )
        response = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            temperature=0.0,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
        result = response.content[0].text.strip()
        print(f"  [去識別化] 完成（{len(result)} 字）")
        return result
