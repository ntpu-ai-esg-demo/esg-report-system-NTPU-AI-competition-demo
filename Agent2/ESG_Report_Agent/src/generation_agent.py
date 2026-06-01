import json
import sys
from pathlib import Path
from anthropic import Anthropic  # 改用 Anthropic SDK

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import ANTHROPIC_API_KEY, GENERATOR_MODEL, SASB_CHECKLIST_PATH

class GenerationAgent:
    def __init__(self):
        # 初始化 Claude 客戶端
        self.client = Anthropic(api_key=ANTHROPIC_API_KEY)
        # 使用 Claude 3.5 Sonnet (最新版本)
        self.model = GENERATOR_MODEL
        
        # 載入合規檢查表
        self.sasb_rules = self._load_sasb_checklist()

    def _load_sasb_checklist(self):
        if SASB_CHECKLIST_PATH.exists():
            with open(SASB_CHECKLIST_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        return {}
    
    def _get_sasb_guidance(self, metric_code: str) -> str:
        """根據 SASB 代碼，提供專屬的聚焦指令，強迫 LLM 篩選數據"""
        guidance = {
        "TC-SC-110a.1": (
            "【量化指標】：核心任務為揭露「(1)範疇 1 之全球總排放量」及"
            "「(2)來自全氟化合物之總排放量」。請僅挑選與範疇 1 排放量、"
            "全氟化合物排放量及其量化揭露直接相關的事實，勿延伸描述範疇 2、範疇 3、減量策略、目標或管理方針。"
            ),
        "TC-SC-110a.2": (
            "【討論及分析指標】：核心任務為討論「對管理範疇 1 排放之長期及短期策略或計畫、排放減量目標，以及針對該等目標之績效分析」。"
            "請著重於管理方針、減量目標時程、達成機制與績效分析，可說明進展或限制因素，請勿將文章寫成單純的盤查數據羅列。"
            ),
        "TC-SC-130a.1": (
            "【量化指標】：核心任務為揭露「(1)總能源消耗量、(2)電網電力百分比，及(3)再生百分比」。"
            "請專注於能源消耗的具體數值、結構與佔比；若有節能成果可簡要補充，但勿寫成完整減碳策略段落。"
            ),
        "TC-SC-140a.1": (
            "【量化指標】：核心任務為揭露「(1)總取水量，及其於基線水壓力高或極高區域之百分比；(2)總耗水量，及其於基線水壓力高或極高區域之百分比」。"
            "請專注於取水量、耗水量、水源結構，以及高水壓力區域相關百分比之揭露。"
            ),
        "TC-SC-150a.1": (
            "【量化指標】：核心任務為揭露「(1)製造過程中產生之有害廢棄物重量，(2)有害廢棄物之再循環百分比」。請專注於有害廢棄物的產生量、再循環比例，"
            "必要時可補充處理方式，但勿泛化為一般環境政策。"
            ),
        "TC-SC-320a.1": (
            "【量化指標】：核心任務為揭露「(1)失能傷害頻率（LTIR）及(2)總可記錄傷害頻率（TRIR）」（單位：件/百萬工時）。"
            "請聚焦於安全績效數值及主要安全管理措施（如 ISO 45001 認證），勿延伸為一般員工福利描述。"
            ),
        "TC-SC-330a.1": (
            "【量化指標】：核心任務為揭露「每位員工平均年度受訓時數」（小時/人）。"
            "請聚焦於培訓時數及代表性的職涯發展計畫，說明學習投入成效，勿泛化為人才戰略宣言。"
            ),
        "GRI-405-1": (
            "【揭露指標】：核心任務為揭露「(1)女性員工占比、(2)女性管理職（主管）占比、(3)員工自願離職率」。"
            "請聚焦於多元性數據揭露與代表性 DEI 政策成果，勿延伸為薪酬差距估算或未揭露少數族裔數據。"
            ),
        "TC-SC-430a.1": (
            "【管理方式指標】：核心任務為討論供應鏈勞動標準的管理方式，包含「(1)供應商稽核覆蓋率、(2)重大違規件數及處置方式」。"
            "請聚焦於供應商行為準則要求、稽核機制及改善行動，勿泛化為一般採購策略。"
            ),
        "GRI-405-1b": (
            "【揭露指標】：核心任務為揭露「(1)獨立董事比例、(2)女性董事比例、(3)董事會總人數」。"
            "請聚焦於董事會組成的多元性數據與相關政策，可補充技能矩陣說明，勿延伸為薪酬委員會細節。"
            ),
        "GRI-205-3": (
            "【揭露指標】：核心任務為揭露「(1)已接受反貪腐訓練的員工比例、(2)已確認的貪腐事件數」。"
            "請聚焦於反貪腐制度的訓練覆蓋率與事件揭露（含零件數聲明），可補充舉報管道說明，勿編造具體罰款金額。"
            ),
        "TCFD-Scenario": (
            "【討論及分析指標】：核心任務為討論氣候相關風險管理，包含「氣候情境分析框架、實體風險與轉型風險的主要發現」。"
            "請依 TCFD 四大支柱（治理、策略、風險管理、指標與目標）描述，聚焦情境分析方法與重大風險，勿編造具體財務衝擊數字。"
            ),
        "GRI-418-1": (
            "【揭露指標】：核心任務為揭露「客戶資料遺失、失竊或洩露的事件總數（含零件數聲明）」。"
            "請聚焦於資安事件揭露及主要管理措施（如 ISO 27001 認證、隱私保護政策），勿編造具體資安投資金額。"
            ),
        }
        return guidance.get(metric_code, "請根據該主題的常規要求，篩選最相關的數據進行揭露。")


    def generate_final_report(self, company_name: str, topic: str, fact_data: dict, metric_code: str = "Unknown", style_template: str = None) -> str:
            """
            組裝 Prompt 並呼叫 Claude 生成報告段落（Proposed Modular RAG）。
            """
            facts_str = json.dumps(fact_data, ensure_ascii=False, indent=2)
            metric_guidance = self._get_sasb_guidance(metric_code)

            sasb_constraint = ""
            if metric_code in self.sasb_rules:
                checkpoints = [cp["name"] for cp in self.sasb_rules[metric_code].get("checkpoints", [])]
                sasb_constraint = f"\n【SASB 合規要求】: 請確保內容涵蓋以下資訊 (若事實資料有提供): {', '.join(checkpoints)}"

            system_prompt = """
            你是一位專業、嚴謹的 ESG 永續報告撰寫顧問。

            【總體寫作原則】：
            1. 依照【要生成的SASB指標】的指示，從大包數據中「僅篩選」對應的數據來寫。
            2. 事實絕對忠實：你只能使用「真實數據包」中提供的數值與事實，嚴禁捏造、推算、補齊未提供的資訊。
            3. 風格參考與融合：以下有提供特定公司的風格範本，請模仿其正式語氣與句型。
            4. 長度控制：輸出段落約250至350字。
            5. 語言要求：請一律使用繁體中文。
            6. 最終輸出必須是「可直接放入企業永續報告的正式段落」，不得出現任何提示語、說明語或方法論語句。
            7. 嚴禁在輸出中提及指標代碼、SASB、資料包、JSON、佔位符、揭露要求、本題專屬任務、合規要求、本段落、本文等字樣。
            8. 若資料缺漏，請以自然方式省略該資訊，不得解釋「資料未提供」「後續補充」「僅就…揭露」等。

            【風格參考與落地規則】：
            1. 最終輸出應明顯呈現其句型節奏、專業措辭與敘事方式與揭露順序，使段落看起來像來自同類企業永續報告，而非一般性摘要。
            2. 若範本中有 [佔位符] 且事實資料有對應資訊，請精準填入。
            3. 若數據包有 SASB 要求的關鍵資訊但範本中沒有佔位符，請依照參考範本語氣自然補入。
            4. 若 Context 與 Reference 發生衝突，保留 Reference 的寫法風格，但事實內容以 Context 為準，風格範本不僅作為語氣參考，也應作為段落組織方式與揭露順序的參考。
            """

            user_prompt = f"""
            【公司】：{company_name}
            【主題】：{topic}

            【撰寫聚焦】：
            {metric_guidance}
            {sasb_constraint}

            【事實資料】：
            {facts_str}

            【風格參考】：
            {style_template}

            請依據風格參考，輸出約250至350字的最終 ESG 報告段落：
            """

            print(f" 正在使用 Claude 生成 {company_name} 的最終報告 (Metric: {metric_code})...")
            
            # 呼叫 Anthropic Claude API (注意參數結構與 OpenAI 不同)
            try:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=2048,
                    temperature=0.1,
                    system=system_prompt,
                    messages=[
                        {"role": "user", "content": user_prompt}
                    ]
                )
                return response.content[0].text.strip()
            except Exception as e:
                print(f" Claude API 呼叫失敗: {e}")
                raise
        