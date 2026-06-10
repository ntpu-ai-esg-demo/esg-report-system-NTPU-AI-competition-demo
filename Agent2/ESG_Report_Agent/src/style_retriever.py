import json
import random
import sys
from pathlib import Path

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import STYLE_KB_PATH

class StyleRetriever:
    def __init__(self):
        if not STYLE_KB_PATH.exists():
            raise FileNotFoundError(f"找不到風格知識庫: {STYLE_KB_PATH}")

        with open(STYLE_KB_PATH, 'r', encoding='utf-8') as f:
            self.style_kb = json.load(f)

    def retrieve_best_style(self, shadow_query: str, topic: str) -> dict:
        """
        根據指定主題從 KB 中篩選候選範本，隨機取一筆作為風格參考。
        （不需要 embedding API，適合 Demo 環境）
        """
        candidates = [item for item in self.style_kb if item.get("topic") == topic]

        if not candidates:
            print(f"  [Style KB] 找不到主題 '{topic}' 的範本，跳過風格檢索。")
            return {"normalized_text": "", "source_company": "N/A"}

        print(f"  [Style KB] 在主題 [{topic}] 找到 {len(candidates)} 筆候選範本，隨機取一筆。")
        best_match = random.choice(candidates)
        print(f"  [Style KB] 選用來源: {best_match.get('source_company')}")
        return best_match


# ==========================================
# 測試執行區塊
# ==========================================
if __name__ == "__main__":
    retriever = StyleRetriever()
    test_topic = "溫室氣體排放"
    best_style = retriever.retrieve_best_style("", test_topic)
    print("\n 抽出的風格範本：")
    print(best_style.get("normalized_text"))
