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
STYLE_KB_PATH = DATA_DIR / "style_kb_2026.03.11.json"
SASB_CHECKLIST_PATH = DATA_DIR / "sasb_checklist.json"

# ==========================================
# 2. 系統核心與 LLM 設定 (System & LLM Setup)
# ==========================================
# 讀取環境變數中的 API Key (混合雙引擎)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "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")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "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") # 💡 新增 Claude API Key

# 生成模型：更新為最新的 Claude Sonnet 4.6
GENERATOR_MODEL = "claude-sonnet-4-6"

# 檢索與評估模型：維持使用 OpenAI 體系
EMBEDDING_MODEL = "text-embedding-3-large"
EVALUATOR_MODEL = "gpt-4o"