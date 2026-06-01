import os
from pathlib import Path

# ==========================================
# 1. 目錄與路徑設定
# ==========================================
BASE_DIR    = Path(__file__).resolve().parent.parent   # ESG_Report_Agent/
INPUT_DIR   = BASE_DIR.parent / "input"                # experiment2/input/
RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

FACT_DATA_PATH = INPUT_DIR / "company_facts.json"
STYLE_KB_PATH  = BASE_DIR.parent / "style_kb_results" / "style_kb_draft.json"
GT_DATA_PATH   = BASE_DIR.parent.parent / "experiment1" / "gt_final.json"

# ==========================================
# 2. Ollama 模型設定（本地，無需商用 API）
# ==========================================
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")
GENERATOR_MODEL = os.getenv("GEMMA_MODEL",     "gemma4:31b")   # 生成 + 評估 + Shadow Query
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")
# 若 EMBEDDING_MODEL 是 Ollama 模型名稱（含冒號，如 qwen3-embedding:8b），
# style_retriever 會改用 Ollama /v1/embeddings API；否則走 SentenceTransformer。

# ==========================================
# 3. 公司清單與產業別對應
# ==========================================
COMPANY_SECTORS = {
    # 半導體（Semiconductor）
    "TSMC":     "semiconductor",
    "UMC":      "semiconductor",
    "ASE":      "semiconductor",
    "MediaTek": "semiconductor",
    "Realtek":  "semiconductor",
    # 金融保險（Finance）
    "Cathay":   "finance",
    "Fubon":    "finance",
    "CTBC":     "finance",
    "Mega":     "finance",
    "ESun":     "finance",
    # EMS 電子製造（EMS）
    "Foxconn":  "ems",
    "Quanta":   "ems",
    "Wistron":  "ems",
    "Compal":   "ems",
    "Inventec": "ems",
}

# ==========================================
# 4. 12 個 IFRS 主題 × 產業別指標代碼
# ==========================================
IFRS_TOPIC_INDICATORS = {
    "溫室氣體排放":      {"semiconductor": "TC-SC-110a.1",  "ems": "TC-ES-110a.1",  "finance": "IFRS S1/S2 General"},
    "能源管理":          {"semiconductor": "TC-SC-130a.1",  "ems": "TC-ES-130a.1",  "finance": "IFRS S1/S2 General"},
    "水資源管理":        {"semiconductor": "TC-SC-140a.1",  "ems": "TC-ES-140a.1",  "finance": "IFRS S1/S2 General"},
    "廢棄物管理":        {"semiconductor": "TC-SC-410a.1",  "ems": "TC-ES-410a.1",  "finance": "IFRS S1/S2 General"},
    "職業健康安全":      {"semiconductor": "TC-SC-320a.1",  "ems": "IFRS S1 Core",  "finance": "IFRS S1 Core"},
    "人才培育與員工發展": {"semiconductor": "GRI 404-1",    "ems": "GRI 404-1",     "finance": "GRI 404-1"},
    "多元平等與包容":    {"semiconductor": "GRI 405-1",     "ems": "GRI 405-1",     "finance": "GRI 405-1"},
    "供應鏈勞動標準":    {"semiconductor": "TC-SC-430a.1",  "ems": "IFRS S1 General","finance": "IFRS S1 General"},
    "董事會多元性":      {"semiconductor": "IFRS S1 Governance","ems": "IFRS S1 Governance","finance": "IFRS S1 Governance"},
    "商業道德與反貪腐":  {"semiconductor": "GRI 205-2/3",   "ems": "GRI 205-2/3",   "finance": "GRI 205-2/3"},
    "風險管理與氣候情境": {"semiconductor": "IFRS S2 Risk", "ems": "IFRS S2 Risk",  "finance": "FN-IN-450a.3 / FN-IB-410a.3"},
    "資訊安全與隱私保護": {"semiconductor": "GRI 418-1",   "ems": "GRI 418-1",     "finance": "GRI 418-1"},
}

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

IFRS_TOPICS = list(IFRS_TOPIC_INDICATORS.keys())


def get_indicator_code(company_name: str, topic: str) -> str:
    sector   = COMPANY_SECTORS.get(company_name)
    topic_map = IFRS_TOPIC_INDICATORS.get(topic)
    if sector is None or topic_map is None:
        return "IFRS S1/S2 General"
    return topic_map.get(sector, "IFRS S1/S2 General")
