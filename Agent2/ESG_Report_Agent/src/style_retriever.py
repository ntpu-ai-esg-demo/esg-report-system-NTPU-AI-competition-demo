import json
import sys
import numpy as np
from pathlib import Path
from google import genai

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import STYLE_KB_PATH, EMBEDDING_MODEL, GOOGLE_API_KEY

class StyleRetriever:
    def __init__(self):
        self.client = genai.Client(api_key=GOOGLE_API_KEY)

        if not STYLE_KB_PATH.exists():
            raise FileNotFoundError(f"找不到風格知識庫: {STYLE_KB_PATH}")

        with open(STYLE_KB_PATH, 'r', encoding='utf-8') as f:
            self.style_kb = json.load(f)

    def get_embedding(self, text: str) -> list[float]:
        """呼叫 Gemini text-embedding-004 取得文本的 Embedding 向量"""
        result = self.client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=text,
        )
        return result.embeddings[0].values

    def cosine_similarity(self, vec1: list[float], vec2: list[float]) -> float:
        """計算兩個向量的餘弦相似度 (Cosine Similarity)"""
        v1 = np.array(vec1)
        v2 = np.array(vec2)
        return np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2))

    def retrieve_best_style(self, shadow_query: str, topic: str) -> dict:
        """
        根據 Shadow Query 與指定主題，從 KB 中檢索出最相似的風格範本 (Top-1)
        """
        
        # 1. 為了提高精準度，先過濾出相同「主題」的風格範本
        candidates = [item for item in self.style_kb if item.get("topic") == topic]

        if not candidates:
            # topic 不在 KB 時，回傳空範本讓生成層自主發揮（不中斷流程）
            print(f"  [Style KB] 找不到主題 '{topic}' 的範本，跳過風格檢索。")
            return {"normalized_text": "", "source_company": "N/A"}
            
        print(f" 在 Style KB 中找到 {len(candidates)} 筆 [{topic}] 的候選範本，開始計算相似度...")
        
        # 2. 取得 Shadow Query 的向量
        query_embedding = self.get_embedding(shadow_query)
        
        # 3. 計算並尋找最高相似度的範本
        best_match = None
        highest_score = -1.0
        
        for item in candidates:
            # 取出範本中帶有 [佔位符] 的文本進行比對
            target_text = item.get("normalized_text", "")
            
            # (PoC 實驗階段：即時計算 KB 文本的向量。未來若資料量大，可改從 Vector DB 讀取)
            item_embedding = self.get_embedding(target_text)
                
            score = self.cosine_similarity(query_embedding, item_embedding)
            print(f"   -> 比對來源: {item.get('source_company')} | 相似度得分: {score:.4f}")
            
            if score > highest_score:
                highest_score = score
                best_match = item
                
        print("-" * 50)
        print(f" 檢索完成！最佳風格來源: {best_match.get('source_company')} (得分: {highest_score:.4f})")
        return best_match

# ==========================================
# 測試執行區塊
# ==========================================
if __name__ == "__main__":
    retriever = StyleRetriever()
    
    # 這是你剛剛生成的環球晶 Shadow Query
    test_shadow_query = "GlobalWafers 屬於以外購電力為主要排放源的高耗能半導體材料製造型企業，範疇二占比極高 且範疇三涵蓋多項上游採購與物流活動，呈現供應鏈排放同樣關鍵的特徵。其管理風格以電力減碳為核心，透過 RE100、PPA/RECs、自建再生能源與能效提升並搭配碳抵換/碳清除及供應商分 級與 SBTi 推動，採取目標導向的分階段減量治理。"
    test_topic = "溫室氣體排放"
    
    try:
        best_style = retriever.retrieve_best_style(test_shadow_query, test_topic)
        print("\n 抽出的最佳風格範本 (將提供給生成器填空):")
        print(best_style.get("normalized_text"))
    except Exception as e:
        print(f"執行發生錯誤: {e}")