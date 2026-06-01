import json
import sys
from pathlib import Path
from anthropic import Anthropic  

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

#  從 config 讀取 Claude 的 Key 和模型設定
from src.config import ANTHROPIC_API_KEY, GENERATOR_MODEL

class ShadowQueryAgent:
    def __init__(self, fact_db: dict):
        #  初始化 Anthropic (Claude) 客戶端
        self.client = Anthropic(api_key=ANTHROPIC_API_KEY)
        self.model = GENERATOR_MODEL  # 這裡會自動讀取到 "claude-sonnet-4-6"

        # 事實資料庫由 ESGPipeline 直接傳入，不讀磁碟
        self.fact_db = fact_db

    def generate_shadow_query(self, company_name: str, topic: str) -> str:
        """
        根據公司與特定主題的事實數據，生成 1~2 句的影子查詢 (產業特徵描述)。
        找不到 fact_db 資料時，以主題名稱生成通用描述（不中斷流程）。
        """
        # 1. 確定性檢索 (Deterministic Retrieval)：精準抽出該公司該主題的數據
        company_data = self.fact_db.get(company_name, {})
        facts = company_data.get(topic, {})

        # 無 CSV 資料時，回傳通用 shadow query（仍可驅動向量檢索）
        if not facts:
            print(f"  [Shadow Query] 無 fact_db 資料，使用通用描述（{topic}）")
            return f"半導體製造業在{topic}主題下的永續管理實踐與績效揭露。"
        
        # 將 Dict 轉為排版好的 JSON 字串，方便 LLM 閱讀
        facts_str = json.dumps(facts, ensure_ascii=False, indent=2)

        # 2. 建構 Prompt
        system_prompt = """
        你是一位專業的 ESG 永續報告數據分析師。
        你的任務是根據輸入的真實 ESG 數據，用 1 到 2 句話總結該公司的「產業排放/能耗特徵與管理風格」。
        
        【重要規則】：
        1. 輸出的文字將作為 Vector Search 的 Query，用來檢索相似產業風格的報告段落。

        2. 【產業定位優先】：
        - 請務必在句首明確標示其營運型態及產業類型，例如「具備實體廠房與高耗能製程的半導體製造業」或「無實體工廠的 IC 設計業」等。

        3. 【語意轉換】：
        請將原始資料中的「數據與描述」轉化為高層次語意特徵，例如：
        - 電力佔比極高 → 「以外購電力為主要排放來源」
        - 製程氣體 → 「涉及含氟氣體之製程排放」
        - 再生能源比例提升 → 「逐步提升低碳能源使用比例」

        請避免保留具體數值。

        4. 【策略泛化】：
        對於管理策略，請用歸納性中文詞彙描述（例如「積極參與國際減碳倡議與綠電採購」），
        並避免直接列出特定英文縮寫（如 RE100, SBTi, PPA），以避免檢索過度擬合。

        5. 請一律使用繁體中文輸出，並嚴格限制在 1 到 2 句話以內。
        """

        user_prompt = f"""
        請為以下資料生成影子查詢 (Shadow Query)：
        公司名稱：{company_name}
        ESG 主題：{topic}
        真實數據包：
        {facts_str}
        """

        # 3. 呼叫 Claude API 
        print(f" 正在為 {company_name} 的 [{topic}] 生成影子查詢...")
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=300,
                temperature=0.3,
                system=system_prompt,
                messages=[
                    {"role": "user", "content": user_prompt}
                ]
            )
            shadow_query = response.content[0].text.strip()
            return shadow_query
            
        except Exception as e:
            print(f" 生成影子查詢失敗: {e}")
            return ""

