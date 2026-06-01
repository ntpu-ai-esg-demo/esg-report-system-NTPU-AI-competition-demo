"""
experiment3/src/config.py

實驗三設定：
  - Judge 模型：Gemma4:31b（Ollama 本地，不需商用 API）
  - 輸入資料：Proposed Modular RAG 180 筆（來自實驗二）
  - GT 參考：同實驗一 gt_final.json
"""

import os
from pathlib import Path

# ── 目錄設定 ───────────────────────────────────────────────────
BASE_DIR    = Path(__file__).resolve().parent.parent          # experiment3/
RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# 輸入資料（Proposed RAG 180 筆）
INPUT_DATA_PATH = BASE_DIR / "data" / "proposed_rag_180.json"

# GT 參考資料（與實驗一、二共用）
GT_DATA_PATH = BASE_DIR.parent / "experiment1" / "gt_final.json"

# ── 模型設定：Gemma4 via Ollama ───────────────────────────────
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
JUDGE_MODEL     = os.getenv("GEMMA_MODEL",     "gemma4:31b")

# ── 公司產業對應（同實驗二）──────────────────────────────────
COMPANY_SECTORS = {
    "TSMC":     "semiconductor",
    "UMC":      "semiconductor",
    "ASE":      "semiconductor",
    "MediaTek": "semiconductor",
    "Realtek":  "semiconductor",
    "Cathay":   "finance",
    "Fubon":    "finance",
    "CTBC":     "finance",
    "Mega":     "finance",
    "ESun":     "finance",
    "Foxconn":  "ems",
    "Quanta":   "ems",
    "Wistron":  "ems",
    "Compal":   "ems",
    "Inventec": "ems",
}

# ── 主題 → 指標代碼 ────────────────────────────────────────────
TOPIC_TO_INDICATOR = {
    "溫室氣體排放":       "E1",
    "能源管理":           "E2",
    "水資源管理":         "E3",
    "廢棄物管理":         "E4",
    "職業健康安全":       "S1",
    "人才培育與員工發展":  "S2",
    "多元平等與包容":     "S3",
    "供應鏈勞動標準":     "S4",
    "董事會多元性":       "G1",
    "商業道德與反貪腐":   "G2",
    "風險管理與氣候情境":  "G3",
    "資訊安全與隱私保護":  "G4",
}
