import json
import sys
from pathlib import Path

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.shadow_query_agent import ShadowQueryAgent
from src.style_retriever import StyleRetriever
from src.generation_agent import GenerationAgent

class ESGPipeline:
    def __init__(self, fact_db: dict):
        print(" 正在初始化 ESG 報告生成 Pipeline (載入各模組)...")

        # 1. 事實資料庫由呼叫方（API pipeline 或 CLI）直接傳入，不讀磁碟
        self.fact_db = fact_db

        # 2. 實例化三大核心 Agent，直接傳入 fact_db 避免重複讀檔
        self.shadow_agent = ShadowQueryAgent(fact_db=self.fact_db)
        self.retriever = StyleRetriever()
        self.generator = GenerationAgent()
        print(" Pipeline 初始化完成！\n")

    def _get_facts(self, company_name: str, topic: str) -> dict:
        """內部方法：安全地提取事實數據"""
        if company_name not in self.fact_db:
            raise ValueError(f"Fact Database 中找不到公司: {company_name}")
        if topic not in self.fact_db[company_name]:
            raise ValueError(f"公司 {company_name} 中找不到主題: {topic}")
        return self.fact_db[company_name][topic]

    # ==========================================
    # One-Shot: Company-Provided Custom Style
    # ==========================================
    def run_with_custom_style(self, company_name: str, topic: str, metric_code: str,
                               source_file: str, custom_style_text: str) -> dict:
        """
        使用公司自提的去識別化範例段落作為風格模板，跳過向量檢索。
        適合有既有報告書風格的公司（one-shot learning）。
        """
        print(f"\n [執行 One-Shot Custom Style] {company_name} - {metric_code} ({topic})")
        facts = self._get_facts(company_name, topic)

        shadow_query = self.shadow_agent.generate_shadow_query(company_name, topic)

        final_text = self.generator.generate_final_report(
            company_name=company_name,
            topic=topic,
            fact_data=facts,
            style_template=custom_style_text,
            metric_code=metric_code,
        )

        return {
            "method": "One-Shot Custom Style",
            "company": company_name,
            "topic": topic,
            "metric_code": metric_code,
            "source_file": source_file,
            "ground_truth_facts": facts,
            "shadow_query": shadow_query,
            "retrieved_style_source": "公司自提範例（去識別化）",
            "retrieved_style_text": custom_style_text,
            "generated_text": final_text,
        }

    # ==========================================
    # Proposed: Modular RAG with Shadow Query
    # ==========================================
    def run_proposed(self, company_name: str, topic: str, metric_code: str, source_file: str) -> dict:
        print(f"\n [執行 Modular RAG] {company_name} - {metric_code} ({topic})")
        facts = self._get_facts(company_name, topic)
        
        shadow_query = self.shadow_agent.generate_shadow_query(company_name, topic)
        best_style = self.retriever.retrieve_best_style(shadow_query=shadow_query, topic=topic)
        
        # 💡 修復 Bug 2：拿掉多餘的 source_file=source_file 傳遞
        final_text = self.generator.generate_final_report(
            company_name=company_name, 
            topic=topic, 
            fact_data=facts, 
            style_template=best_style.get("normalized_text", ""),
            metric_code=metric_code
        )
        
        return {
            "method": "Proposed Modular RAG",
            "company": company_name,
            "topic": topic,
            "metric_code": metric_code,
            "source_file": source_file,
            "ground_truth_facts": facts,
            "shadow_query": shadow_query,
            "retrieved_style_source": best_style.get("source_company"),
            "retrieved_style_text": best_style.get("normalized_text"),
            "generated_text": final_text
        }