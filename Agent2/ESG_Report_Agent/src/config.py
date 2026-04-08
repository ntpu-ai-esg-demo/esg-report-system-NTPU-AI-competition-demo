import os
from pathlib import Path

# ==========================================
# 1. 目錄與路徑設定 (Directory & Path Setup)
# ==========================================
# 定義專案根目錄 (假設 src/ 與 data/ 位於同一層級)
BASE_DIR = Path(__file__).resolve().parent.parent

# 定義主要資料夾路徑
DATA_DIR = BASE_DIR / "data"
SRC_DIR = BASE_DIR / "src"
RESULTS_DIR = BASE_DIR / "results"

# 確保輸出與資料夾存在，若無則自動建立
DATA_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# 定義靜態資料檔案路徑
FACT_DATA_PATH = DATA_DIR / "fact_data.json"
STYLE_KB_PATH = BASE_DIR.parent / "style_kb" / "style_kb_2026.04.07.json"
SASB_CHECKLIST_PATH = DATA_DIR / "sasb_checklist.json"

# ==========================================
# 2. 系統核心與 LLM 設定 (System & LLM Setup)
# ==========================================
# API Key：從環境變數讀取（請在 .env 或系統環境中設定）
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# 生成模型：更新為最新的 Claude Sonnet 4.6
GENERATOR_MODEL = "claude-sonnet-4-6"

# 檢索與評估模型：維持使用 OpenAI 體系
EMBEDDING_MODEL = "text-embedding-3-large"
EVALUATOR_MODEL = "gpt-4o"