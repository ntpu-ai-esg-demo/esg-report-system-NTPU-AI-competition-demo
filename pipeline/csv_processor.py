"""
csv_processor.py
解析從台灣證交所 ESG 數位平台下載的 CSV 檔，
提取 E1（溫室氣體排放）、E2（能源管理）、E3（水管理）相關指標，
輸出兩種格式：
  1. fact_db 格式（供 Agent2 生成層使用）
  2. compliance_facts 格式（供 Agent3 合規驗證使用）
"""

import csv
import io
import re

# ── TWSE CSV 議題名稱 → 指標代碼 的對應 ───────────────────────────
TOPIC_TO_INDICATOR = {
    "溫室氣體排放": "E1",
    "能源管理":     "E2",
    "水資源管理":   "E3",
}

# ── CSV 指標名稱關鍵字 → SASB compliance 欄位 的對應 ─────────────
# 用關鍵字做寬鬆比對，避免各公司 CSV 指標名稱略有差異
CSV_TO_SASB_FIELD = {
    # E1 / TC-SC-110a.1
    "直接(範疇一)溫室氣體排放量":   "scope1",
    "範疇一":                        "scope1",
    "全氟化合物":                    "pfcs",
    "PFC":                           "pfcs",
    # E2 / TC-SC-130a.1
    "能源消耗量":                    "total_energy",
    "電網電力":                      "grid_electricity_percentage",
    "再生能源":                      "renewable_percentage",
    # E3 / TC-SC-140a.1
    "取水量":                        "total_withdrawn",
    "耗水量":                        "total_consumed",
    "取水量來自水壓力高或極高":       "withdrawn_stress_percentage",
    "耗水量來自水壓力高或極高":       "consumed_stress_percentage",
    "高水壓力.*取水":                "withdrawn_stress_percentage",
    "高水壓力.*耗水":                "consumed_stress_percentage",
}

# E1 合規驗證用的主要單位
COMPLIANCE_UNITS = {
    "TC-SC-110a.1": "t-CO2e",
    "TC-SC-130a.1": "GJ",
    "TC-SC-140a.1": "1000 m3",
    "TC-SC-110a.2": None,
}

INDICATOR_TO_SASB = {
    "E1": "TC-SC-110a.1",
    "E2": "TC-SC-130a.1",
    "E3": "TC-SC-140a.1",
}


def _clean_number(value_str: str):
    """把帶有逗號、空白的數字字串轉為 float；無法解析則回傳原始字串。"""
    if not value_str or value_str.strip() in ("", "null", "—", "-"):
        return None
    cleaned = value_str.replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return value_str.strip()


def _match_csv_to_sasb(indicator_name: str) -> str | None:
    """用關鍵字比對 CSV 指標名稱，回傳對應的 SASB 欄位名稱。"""
    for keyword, field in CSV_TO_SASB_FIELD.items():
        if re.search(keyword, indicator_name):
            return field
    return None


def process_csv(csv_path: str, company_name: str) -> dict:
    """
    主函式：解析 TWSE CSV，回傳：
    {
      "fact_db": {company_name: {topic: {indicator_name: value, ...}, ...}},
      "compliance_facts": {
          "TC-SC-110a.1": {"scope1": ..., "pfcs": ..., "unit": "t-CO2e"},
          "TC-SC-130a.1": {"total_energy": ..., ..., "unit": "GJ"},
          "TC-SC-140a.1": {"total_withdrawn": ..., ..., "unit": "1000 m3"},
      }
    }
    """
    # 讀取檔案（CSV 或 XLSX）
    if csv_path.lower().endswith(".xlsx"):
        import pandas as pd
        df = pd.read_excel(csv_path, dtype=str).fillna("")
        rows = df.to_dict(orient="records")
    else:
        with open(csv_path, encoding="utf-8-sig") as f:
            raw = f.read()
        # TWSE esggenplus CSV 可能有一列純 title（如 "2024年-個別公司查詢"）在欄位 header 之前。
        # 真正的 header 列一定含有 "議題"；title 列不含。找到第一個含 "議題" 的列作為 DictReader 的起點。
        # 注意：splitlines() + join 不影響多行引號欄位，csv.DictReader 仍可正確還原。
        # 此外 csv.DictReader 天然容忍欄位數不齊（比 header 多的欄位放 restkey，不 raise），
        # 比 pandas read_csv 更適合 TWSE 的欄位數不整齊格式。
        lines = raw.splitlines()
        header_idx = next(
            (i for i, line in enumerate(lines) if "議題" in line),
            0,  # 找不到時 fallback 到第一列，保持原有行為
        )
        rows = list(csv.DictReader(io.StringIO("\n".join(lines[header_idx:]))))

    reader = iter(rows)

    fact_db_topics = {}       # {topic: {indicator_name: value}}
    compliance_facts = {      # {sasb_code: {field: value}}
        "TC-SC-110a.1": {},
        "TC-SC-130a.1": {},
        "TC-SC-140a.1": {},
    }

    for row in reader:
        topic    = (row.get("議題") or "").strip()
        ind_name = (row.get("指標") or "").strip()
        value    = (row.get("數據") or "").strip()

        if topic not in TOPIC_TO_INDICATOR:
            continue  # 只處理 E1/E2/E3 對應的主題

        # ── fact_db 格式（供 Agent2）──
        if topic not in fact_db_topics:
            fact_db_topics[topic] = {}
        fact_db_topics[topic][ind_name] = value

        # ── compliance_facts 格式（供 Agent3）──
        indicator_code = TOPIC_TO_INDICATOR[topic]
        sasb_code = INDICATOR_TO_SASB[indicator_code]
        sasb_field = _match_csv_to_sasb(ind_name)
        if sasb_field:
            compliance_facts[sasb_code][sasb_field] = _clean_number(value)

    # 補上合規驗證用的單位
    for sasb_code, unit in COMPLIANCE_UNITS.items():
        if sasb_code in compliance_facts and unit:
            compliance_facts[sasb_code]["unit"] = unit

    return {
        "fact_db": {company_name: fact_db_topics},
        "compliance_facts": compliance_facts,
    }


if __name__ == "__main__":
    import json, sys
    if len(sys.argv) < 3:
        print("用法：python csv_processor.py <csv_path> <company_name>")
        sys.exit(1)
    result = process_csv(sys.argv[1], sys.argv[2])
    print(json.dumps(result, ensure_ascii=False, indent=2))
