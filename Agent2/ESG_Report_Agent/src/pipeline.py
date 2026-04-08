import json
import sys
from pathlib import Path

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import FACT_DATA_PATH
from src.shadow_query_agent import ShadowQueryAgent
from src.style_retriever import StyleRetriever
from src.generation_agent import GenerationAgent

class ESGPipeline:
    def __init__(self):
        print(" 正在初始化 ESG 報告生成 Pipeline (載入各模組)...")
        
        # 1. 載入事實資料庫
        if not FACT_DATA_PATH.exists():
            raise FileNotFoundError(f"找不到事實資料庫: {FACT_DATA_PATH}，請先執行 data_loader.py")
        with open(FACT_DATA_PATH, 'r', encoding='utf-8') as f:
            self.fact_db = json.load(f)
            
        # 2. 實例化三大核心 Agent
        self.shadow_agent = ShadowQueryAgent()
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
    # 實驗組 1: Baseline [Zero-shot]
    # ==========================================
    def run_zero_shot(self, company_name: str, topic: str, metric_code: str, source_file: str) -> dict:
        print(f"\n [執行 Baseline: Zero-shot] {company_name} - {metric_code} ({topic})")
        facts = self._get_facts(company_name, topic)
        
        final_text = self.generator.generate_final_report(
            company_name=company_name, 
            topic=topic, 
            fact_data=facts, 
            metric_code=metric_code,
            is_zero_shot=True 
        )
        
        return {
            "method": "Zero-shot",
            "company": company_name,
            "topic": topic,
            "metric_code": metric_code,
            "source_file": source_file,
            "ground_truth_facts": facts,
            "shadow_query": None,
            "retrieved_style_source": None,
            "retrieved_style_text": None,
            "generated_text": final_text
        }

    # ==========================================
    # 實驗組 2: Baseline [Naive RAG]
    # ==========================================
    def run_naive_rag(self, company_name: str, topic: str, metric_code: str, source_file: str) -> dict:
        print(f"\n [執行 Baseline: Naive RAG] {company_name} - {metric_code} ({topic})")
        facts = self._get_facts(company_name, topic)
        
        raw_fact_string = json.dumps(facts, ensure_ascii=False)
        best_style = self.retriever.retrieve_best_style(shadow_query=raw_fact_string, topic=topic)
        
        # 💡 修復 Bug 2：拿掉多餘的 source_file=source_file 傳遞
        final_text = self.generator.generate_final_report(
            company_name=company_name, 
            topic=topic, 
            fact_data=facts, 
            style_template=best_style.get("normalized_text", ""),
            metric_code=metric_code
        )
        
        return {
            "method": "Naive RAG",
            "company": company_name,
            "topic": topic,
            "metric_code": metric_code,
            "source_file": source_file,
            "ground_truth_facts": facts,
            "shadow_query": raw_fact_string,
            "retrieved_style_source": best_style.get("source_company"),
            "retrieved_style_text": best_style.get("normalized_text"),
            "generated_text": final_text
        }

    # ==========================================
    # 實驗組 3: Proposed [Modular RAG with Shadow Query]
    # ==========================================
    def run_proposed(self, company_name: str, topic: str, metric_code: str, source_file: str) -> dict:
        print(f"\n [執行 Proposed: Modular RAG] {company_name} - {metric_code} ({topic})")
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