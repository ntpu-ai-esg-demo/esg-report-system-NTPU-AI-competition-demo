"""
stage1_page_locator.py
實驗一 Stage 1：ESG PDF 頁面定位 Pipeline

架構：
  1. 用 pymupdf 逐頁提取文字
  2. 分批（BATCH_SIZE 頁/次）呼叫 LLM
  3. 每批詢問：「這些頁面中哪幾頁含有以下 12 個 IFRS 指標的資料？」
  4. 聚合結果 → { indicator: [page_nums], is_disclosed: bool }
  5. 斷點續傳（checkpoint）

輸出格式：相容 gt_skeleton.json 的 stage1 欄位

執行範例：
  python stage1_page_locator.py --model gpt-4o --company TSMC
  python stage1_page_locator.py --model gpt-4o --all
"""

import json
import os
import re
import time
import argparse
import pymupdf as fitz
from openai import OpenAI

# ── 設定區 ────────────────────────────────────────────────────────
_HERE         = os.path.dirname(os.path.abspath(__file__))
PDF_DIR       = os.path.join(_HERE, "esg_report_pdf")
OUTPUT_DIR    = os.path.join(_HERE, "stage1_results")
CKPT_DIR      = os.path.join(OUTPUT_DIR, "checkpoint")
BATCH_SIZE    = 25      # 每次送給 LLM 的頁數（25頁 ≈ 25K 字元，約 6K tokens）
MAX_CHAR_PAGE = 2000    # 每頁文字上限（截斷過長頁面，避免超出 context）
SLEEP_BETWEEN = 13.0    # API 呼叫間隔（秒）：Claude 30K TPM / ~5700 tokens/批 ≈ 5批/分鐘 → 13秒/批

# API Key：從環境變數讀取（請在 .env 或系統環境中設定）
API_KEY           = os.getenv("OPENAI_API_KEY", "")
GOOGLE_API_KEY    = os.getenv("GOOGLE_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OLLAMA_BASE_URL    = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")


# 公司 ID → 報告書檔名關鍵字
COMPANY_FILE_KEYWORDS = {
    "TSMC":    "台積電",
    "UMC":     "聯電",
    "ASE":     "日月光",
    "Realtek": "瑞昱",
    "Cathay":  "國泰金",
    "Mega":    "兆豐金",
    "ESun":    "玉山金",
    "Foxconn": "鴻海",
    "Quanta":  "廣達",
    "Compal":  "仁寶",
}

COMPANY_INDUSTRY = {
    "TSMC": "semiconductor", "UMC": "semiconductor",
    "ASE": "semiconductor",  "Realtek": "semiconductor",
    "Cathay": "finance",     "Mega": "finance",       "ESun": "finance",
    "Foxconn": "ems",        "Quanta": "ems",         "Compal": "ems",
}

# ── 12 個 IFRS 指標的搜尋說明 ──────────────────────────────────────
# description: 告訴 LLM 這個指標在報告書裡長什麼樣子
# keywords:    出現這些詞彙時高度相關（輔助判斷）
INDICATORS = {
    "E1": {
        "name": "溫室氣體排放",
        "description": (
            "含溫室氣體（GHG）排放總量數值的頁面。"
            "尋找：範疇一（直接排放）、範疇二（間接排放）的具體數字（單位 tCO₂e 或 公噸CO2當量）。"
            "半導體業還需含全氟化合物（PFCs）排放；EMS業含鹵素冷媒排放。"
            "金融業尋找自身辦公室營運的範疇一二排放數值。"
        ),
        "keywords": ["範疇一", "範疇二", "Scope 1", "Scope 2", "溫室氣體", "GHG",
                     "tCO2e", "CO2當量", "PFC", "全氟化合物", "鹵素冷媒", "碳排放量"],
    },
    "E2": {
        "name": "能源管理",
        "description": (
            "含能源消耗量具體數值的頁面（單位 GJ、MWh、kWh 等）。"
            "尋找：總能源消耗量、再生能源比例（%）、電網電力占比（%）。"
            "可能出現再生能源購電憑證（REC）、RE100 目標等。"
        ),
        "keywords": ["能源消耗", "再生能源", "電力使用", "GJ", "MWh", "kWh",
                     "RE100", "電網電力", "綠電", "太陽能發電", "能源強度"],
    },
    "E3": {
        "name": "水資源管理",
        "description": (
            "含取水量、耗水量具體數值的頁面（單位通常為千立方公尺 1,000 m³）。"
            "尋找：總取水量、總耗水量、高水壓力地區取水比例（%）。"
            "金融業此項目可能不重大，若頁面只有定性描述也應標記。"
        ),
        "keywords": ["取水", "耗水", "用水", "水資源", "1,000 m³", "千立方公尺",
                     "水壓力", "缺水地區", "水資源管理"],
    },
    "E4": {
        "name": "廢棄物管理",
        "description": (
            "含廢棄物數值的頁面。"
            "半導體業：含IEC 62474應申報危害物質之產品收入比例（%）。"
            "EMS業：電子廢棄物回收重量（公噸）、再循環率（%）。"
            "金融業：辦公室廢棄物總量（公噸）、回收率（%）。"
        ),
        "keywords": ["廢棄物", "有害廢棄物", "危害物質", "電子廢棄物", "回收",
                     "IEC 62474", "廢棄物產生量", "廢棄物處理", "再利用", "再循環"],
    },
    "S1": {
        "name": "職業健康安全",
        "description": (
            "含職業安全健康具體數值的頁面。"
            "尋找：失能傷害頻率（LTIR/TRIR）、職業病發生率（每百萬工時）、工作時數。"
            "也尋找：ISO 45001 認證說明、職安管理系統描述。"
        ),
        "keywords": ["失能傷害", "LTIR", "TRIR", "工作傷害", "職業病", "工作時數",
                     "百萬工時", "ISO 45001", "職業安全", "健康安全", "工安"],
    },
    "S2": {
        "name": "多元平等共融",
        "description": (
            "含性別多元數據的頁面。"
            "尋找：女性員工比例（%）、女性管理職/主管比例（%）、性別薪酬差距（%）。"
            "也尋找：DEI政策、多元共融委員會等說明。"
        ),
        "keywords": ["女性員工", "女性比例", "性別", "多元", "DEI", "平等",
                     "薪酬差距", "女性管理", "女性主管", "共融"],
    },
    "S3": {
        "name": "人才培育留任",
        "description": (
            "含員工培訓與留任數值的頁面。"
            "尋找：平均受訓時數（小時/人）、員工離職率（%）、培訓總時數。"
            "也尋找：人才發展計畫、技能轉型策略描述。"
        ),
        "keywords": ["培訓", "訓練", "學習時數", "離職率", "人才", "員工發展",
                     "技能", "教育訓練", "人力資源"],
    },
    "S4": {
        "name": "供應鏈勞動標準",
        "description": (
            "含供應鏈管理數值或政策的頁面。"
            "尋找：供應商稽核覆蓋率（%）、重大違規供應商件數、供應商行為準則。"
            "金融業：融資對象ESG審核政策。"
        ),
        "keywords": ["供應商", "供應鏈", "稽核", "行為準則", "供應商管理",
                     "供應商評估", "勞動標準", "責任採購"],
    },
    "G1": {
        "name": "董事會多元性",
        "description": (
            "含董事會組成數據的頁面。"
            "尋找：獨立董事比例（%）、女性董事比例（%）、董事總人數。"
            "也尋找：董事會多元性政策、技能矩陣。"
        ),
        "keywords": ["董事會", "獨立董事", "女性董事", "董事多元", "董事組成",
                     "技能矩陣", "董事席次", "薪酬委員會", "審計委員會"],
    },
    "G2": {
        "name": "氣候治理機制",
        "description": (
            "含氣候/ESG治理架構說明的頁面。"
            "尋找：董事會討論氣候議題頻率（次/年）、ESG/氣候委員會設置、"
            "氣候績效與高管薪酬連結。"
            "金融業：ESG納入信用分析或投資管理流程。"
        ),
        "keywords": ["氣候治理", "ESG委員會", "永續委員會", "董事會氣候",
                     "氣候風險管理", "TCFD", "高管薪酬", "ESG治理架構"],
    },
    "G3": {
        "name": "風險管理與氣候情境",
        "description": (
            "含氣候情境分析或風險管理具體內容的頁面。"
            "尋找：溫升情境分析（1.5°C、2°C、4°C等）、氣候實體風險、轉型風險、"
            "TCFD情境分析結果、氣候壓力測試。"
        ),
        "keywords": ["情境分析", "氣候情境", "1.5°C", "2°C", "4°C", "實體風險",
                     "轉型風險", "氣候風險", "TCFD", "壓力測試", "風險管理"],
    },
    "G4": {
        "name": "商業道德反貪腐",
        "description": (
            "含反貪腐、商業道德具體數值或政策的頁面。"
            "尋找：舉報/違規案件數、反貪腐培訓覆蓋率（%）、反賄賂政策、匿名舉報管道。"
            "金融業：法律/監管罰款金額。"
        ),
        "keywords": ["反貪腐", "反賄賂", "商業道德", "廉潔", "舉報",
                     "違規", "道德熱線", "匿名檢舉", "誠信", "貪污"],
    },
}

# ─────────────────────────────────────────────────────────────────

def find_pdf(company_id: str) -> str:
    """依公司ID找到對應的PDF檔案路徑"""
    keyword = COMPANY_FILE_KEYWORDS[company_id]
    for fname in os.listdir(PDF_DIR):
        if keyword in fname and fname.endswith(".pdf"):
            return os.path.join(PDF_DIR, fname)
    raise FileNotFoundError(f"找不到 {company_id} 的PDF（關鍵字：{keyword}）")


def extract_pages(pdf_path: str) -> list[dict]:
    """提取PDF所有頁面文字，回傳 [{page_num: int, text: str}, ...]"""
    doc = fitz.open(pdf_path)
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text("text", flags=fitz.TEXT_PRESERVE_WHITESPACE)
        # 截斷過長頁面避免 token 爆炸
        if len(text) > MAX_CHAR_PAGE:
            text = text[:MAX_CHAR_PAGE] + "...[截斷]"
        pages.append({"page_num": i + 1, "text": text.strip()})
    doc.close()
    print(f"  共 {len(pages)} 頁，有文字頁 {sum(1 for p in pages if len(p['text']) > 30)} 頁")
    return pages


def build_indicator_list_str(industry: str) -> str:
    """為 Prompt 構建指標說明清單"""
    lines = []
    for iid, info in INDICATORS.items():
        lines.append(f"- [{iid}] {info['name']}：{info['description']}")
    return "\n".join(lines)


def build_batch_prompt(pages_batch: list[dict], company_name: str,
                       industry: str, batch_idx: int, total_batches: int) -> str:
    """構建單次 API 呼叫的完整 Prompt"""

    # 組合頁面文字區塊
    page_blocks = []
    for p in pages_batch:
        if len(p["text"]) < 30:
            continue  # 跳過幾乎空白的頁面
        page_blocks.append(f"=== 第 {p['page_num']} 頁 ===\n{p['text']}")
    pages_text = "\n\n".join(page_blocks)

    indicator_list = build_indicator_list_str(industry)
    page_range = f"{pages_batch[0]['page_num']}–{pages_batch[-1]['page_num']}"

    prompt = f"""你是一位 ESG 報告書分析專家，專精於 IFRS S1/S2 永續揭露標準。

【任務】
分析以下來自《{company_name} 2023/2024 永續報告書》第 {page_range} 頁的文字內容（第 {batch_idx+1}/{total_batches} 批次），判斷每一頁含有哪些 IFRS 指標的相關資料。

【需判定的 12 個 IFRS 指標】
{indicator_list}

【判斷規則】
1. 只有當頁面包含該指標的**具體量化數值**（數字+單位）或**明確質性揭露**（政策/制度/認證）時，才列入。
2. 僅提到指標名稱但無實質內容的頁面（如目錄、章節標題頁）**不列入**。
3. 一頁可以對應多個指標。
4. 若整批頁面都找不到某指標，對應欄位留空陣列即可。

【輸出格式】
請嚴格回傳以下 JSON 格式，不要加入任何解釋文字：
{{
  "batch_page_range": "{page_range}",
  "indicator_pages": {{
    "E1": [含E1資料的頁碼列表, 如 [45, 46]],
    "E2": [],
    "E3": [],
    "E4": [],
    "S1": [],
    "S2": [],
    "S3": [],
    "S4": [],
    "G1": [],
    "G2": [],
    "G3": [],
    "G4": []
  }}
}}

【待分析頁面文字】
{pages_text}
"""
    return prompt


def skip_response_format(model: str) -> bool:
    """
    這些模型不支援 response_format=json_object，改用 prompt 指示 + markdown 清洗：
    - Claude：API 只支援 json_schema，不支援 json_object
    - Ollama 本機模型（gemma3:27b 等）：視版本可能不支援，統一用 prompt 指示較穩定
    """
    return model.startswith("claude") or is_ollama_model(model)


def call_llm(client: OpenAI, model: str, prompt: str, retry: int = 3) -> dict:
    """呼叫 LLM，回傳解析後的 JSON dict；失敗時重試。
    Claude / Ollama 不傳 response_format，改用 prompt 指示 + markdown 清洗。
    """
    use_prompt_json = skip_response_format(model)
    actual_prompt = prompt
    if use_prompt_json:
        actual_prompt = prompt + "\n\n重要：請直接輸出純 JSON 物件，不要加任何 markdown 格式（不要用 ```json 包覆）。"

    for attempt in range(retry):
        try:
            kwargs = dict(
                model=model,
                messages=[{"role": "user", "content": actual_prompt}],
                temperature=0,
            )
            if not use_prompt_json:
                kwargs["response_format"] = {"type": "json_object"}

            resp = client.chat.completions.create(**kwargs)
            content = resp.choices[0].message.content
            # 清洗可能殘留的 markdown code block
            content = re.sub(r"```(?:json)?", "", content).strip().strip("`").strip()
            return json.loads(content)

        except Exception as e:
            err_str = str(e)
            if "429" in err_str or "rate_limit" in err_str:
                wait = 65
                print(f"    [Rate Limit] 等待 {wait} 秒後重試...")
            else:
                wait = 5
                print(f"    [警告] 第 {attempt+1} 次失敗：{e}")
            if attempt < retry - 1:
                time.sleep(wait)

    print("    [錯誤] 重試全部失敗，回傳空結果")
    return {"indicator_pages": {iid: [] for iid in INDICATORS}}



def merge_batch_results(all_batch_results: dict) -> dict:
    """
    合併所有批次的 indicator_pages，去重並排序
    all_batch_results: dict，key 為字串 batch_idx
    回傳：{ "E1": [12, 45, 46], "E2": [...], ... }
    """
    merged = {iid: set() for iid in INDICATORS}
    for batch_result in all_batch_results.values():   # .values() 取代直接 iterate
        ip = batch_result.get("indicator_pages", {})
        for iid in INDICATORS:
            pages = ip.get(iid, [])
            if isinstance(pages, list):
                merged[iid].update(int(p) for p in pages if str(p).isdigit())
    return {iid: sorted(pages) for iid, pages in merged.items()}



def load_checkpoint(ckpt_path: str) -> dict:
    """載入斷點（已完成的批次結果）"""
    if os.path.exists(ckpt_path):
        with open(ckpt_path, encoding="utf-8") as f:
            return json.load(f)
    return {"completed_batches": [], "batch_results": {}}


def save_checkpoint(ckpt_path: str, data: dict):
    """儲存斷點"""
    with open(ckpt_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def run_company(company_id: str, model: str, client: OpenAI,
                force_rerun: bool = False) -> dict:
    """
    執行單間公司的 Stage 1 頁面定位
    回傳：{ "E1": {"relevant_pages": [...], "is_disclosed": bool}, ... }
    """
    print(f"\n{'='*55}")
    print(f"[Stage 1] {company_id} ({COMPANY_INDUSTRY[company_id]}) | 模型: {model}")
    print(f"{'='*55}")

    os.makedirs(CKPT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    ckpt_path   = os.path.join(CKPT_DIR, f"{company_id}_{model.replace('/', '_')}_ckpt.json")
    output_path = os.path.join(OUTPUT_DIR, f"{company_id}_stage1_{model.replace('/', '_')}.json")

    # 若已有最終結果且不強制重跑，直接載入
    if os.path.exists(output_path) and not force_rerun:
        print(f"  已有結果，跳過（{output_path}）")
        with open(output_path, encoding="utf-8") as f:
            return json.load(f)

    # 1. 提取PDF頁面文字
    pdf_path = find_pdf(company_id)
    print(f"  PDF: {os.path.basename(pdf_path)}")
    pages = extract_pages(pdf_path)

    # 2. 分批
    batches = [pages[i:i+BATCH_SIZE] for i in range(0, len(pages), BATCH_SIZE)]
    print(f"  分為 {len(batches)} 批次，每批 {BATCH_SIZE} 頁")

    # 3. 載入斷點
    ckpt = load_checkpoint(ckpt_path)
    completed = set(ckpt["completed_batches"])
    batch_results = ckpt["batch_results"]

    # 4. 逐批呼叫 LLM
    company_name = {
        "TSMC": "台積電", "UMC": "聯電",
        "ASE": "日月光投控", "Realtek": "瑞昱",
        "Cathay": "國泰金控", "Mega": "兆豐金控", "ESun": "玉山金控",
        "Foxconn": "鴻海精密", "Quanta": "廣達電腦", "Compal": "仁寶電腦",
    }[company_id]
    industry = COMPANY_INDUSTRY[company_id]

    for batch_idx, batch in enumerate(batches):
        if batch_idx in completed:
            print(f"  批次 {batch_idx+1}/{len(batches)} [跳過，已完成]")
            continue

        page_range = f"{batch[0]['page_num']}–{batch[-1]['page_num']}"
        print(f"  批次 {batch_idx+1}/{len(batches)}：第 {page_range} 頁 ...", end=" ", flush=True)

        prompt = build_batch_prompt(batch, company_name, industry, batch_idx, len(batches))


        result = call_llm(client, model, prompt)
        batch_results[str(batch_idx)] = result   # dict 存，key 為字串
        completed.add(batch_idx)
        # 儲存斷點
        save_checkpoint(ckpt_path, {
            "completed_batches": list(completed),
            "batch_results": batch_results,
        })


        print("完成")
        time.sleep(SLEEP_BETWEEN)

    # 5. 合併所有批次結果
    merged = merge_batch_results(batch_results)

    # 6. 構建 stage1 輸出（相容 gt_skeleton.json 格式）
    stage1_output = {}
    for iid in INDICATORS:
        relevant_pages = merged[iid]
        stage1_output[iid] = {
            "relevant_pages": relevant_pages,
            "is_disclosed": len(relevant_pages) > 0,
        }

    # 7. 儲存最終結果
    final = {
        "company_id": company_id,
        "company_name": company_name,
        "industry": industry,
        "model": model,
        "pdf_file": os.path.basename(pdf_path),
        "total_pages": len(pages),
        "stage1": stage1_output,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    print(f"\n  結果儲存至：{output_path}")

    # 印出摘要
    print("\n  【Stage 1 結果摘要】")
    for iid, result in stage1_output.items():
        disclosed = "有揭露" if result["is_disclosed"] else "未發現"
        pages_str = str(result["relevant_pages"]) if result["relevant_pages"] else "—"
        print(f"    {iid} {INDICATORS[iid]['name']:10s}: {disclosed} | 頁碼: {pages_str}")

    return final

def is_ollama_model(model: str) -> bool:
    """判斷是否為 Ollama 本機模型（格式：gemma3:27b、llama3:8b 等）"""
    return ":" in model and not model.startswith("http")


def build_client(model: str) -> OpenAI:
    """依模型名稱建立對應的 API client"""
    if model.startswith("gemini"):
        return OpenAI(
            api_key=GOOGLE_API_KEY,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        )
    elif model.startswith("claude"):
        return OpenAI(
            api_key=ANTHROPIC_API_KEY,
            base_url="https://api.anthropic.com/v1/",
        )
    elif model in ("gpt-4o", "gpt-4o-mini", "gpt-4-turbo"):
        return OpenAI(api_key=API_KEY)
    elif is_ollama_model(model):
        # Ollama 本機部署（需 SSH Tunnel 或直連）
        return OpenAI(
            api_key="ollama",          # Ollama 不需要真實 key
            base_url=OLLAMA_BASE_URL,
        )
    else:
        # OpenRouter（Llama、Mistral 等雲端開源模型）
        return OpenAI(
            api_key=OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
        )
        

def run_single_pdf(pdf_path: str, company_id: str, company_name: str,
                   industry: str, model: str, client: OpenAI,
                   force_rerun: bool = False) -> dict:
    """
    供外部 pipeline 呼叫的介面：直接傳入 pdf_path，不依賴 PDF_DIR。
    回傳格式與 run_company() 相同。
    """
    print(f"\n{'='*55}")
    print(f"[Stage 1] {company_id} ({industry}) | 模型: {model}")
    print(f"{'='*55}")

    os.makedirs(CKPT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    ckpt_path   = os.path.join(CKPT_DIR, f"{company_id}_{model.replace('/', '_')}_ckpt.json")
    output_path = os.path.join(OUTPUT_DIR, f"{company_id}_stage1_{model.replace('/', '_')}.json")

    if os.path.exists(output_path) and not force_rerun:
        print(f"  已有結果，跳過（{output_path}）")
        with open(output_path, encoding="utf-8") as f:
            return json.load(f)

    print(f"  PDF: {os.path.basename(pdf_path)}")
    pages = extract_pages(pdf_path)

    batches = [pages[i:i+BATCH_SIZE] for i in range(0, len(pages), BATCH_SIZE)]
    print(f"  分為 {len(batches)} 批次，每批 {BATCH_SIZE} 頁")

    ckpt = load_checkpoint(ckpt_path)
    completed = set(ckpt["completed_batches"])
    batch_results = ckpt["batch_results"]

    for batch_idx, batch in enumerate(batches):
        if batch_idx in completed:
            print(f"  批次 {batch_idx+1}/{len(batches)} [跳過，已完成]")
            continue
        page_range = f"{batch[0]['page_num']}–{batch[-1]['page_num']}"
        print(f"  批次 {batch_idx+1}/{len(batches)}：第 {page_range} 頁 ...", end=" ", flush=True)
        prompt = build_batch_prompt(batch, company_name, industry, batch_idx, len(batches))
        result = call_llm(client, model, prompt)
        batch_results[str(batch_idx)] = result
        completed.add(batch_idx)
        save_checkpoint(ckpt_path, {"completed_batches": list(completed), "batch_results": batch_results})
        print("完成")
        time.sleep(SLEEP_BETWEEN)

    merged = merge_batch_results(batch_results)
    stage1_output = {
        iid: {"relevant_pages": merged[iid], "is_disclosed": len(merged[iid]) > 0}
        for iid in INDICATORS
    }

    final = {
        "company_id": company_id, "company_name": company_name,
        "industry": industry, "model": model,
        "pdf_file": os.path.basename(pdf_path),
        "total_pages": len(pages), "stage1": stage1_output,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    print(f"\n  結果儲存至：{output_path}")
    return final


def main():
    parser = argparse.ArgumentParser(description="Stage 1 ESG 頁面定位")
    parser.add_argument("--model", default="gpt-4o-mini",
                        help=(
                            "模型名稱。OpenAI: gpt-4o-mini, gpt-4o | "
                            "Gemini: gemini-2.5-pro-preview | "
                            "Claude: claude-sonnet-4-6 | "
                            "OpenRouter: meta-llama/llama-3.3-70b-instruct"
                        ))
    parser.add_argument("--company", default=None,
                        help="單一公司ID (e.g., TSMC)；不指定則搭配 --all")
    parser.add_argument("--all",     action="store_true",
                        help="對全部 9 間公司執行")
    parser.add_argument("--force",   action="store_true",
                        help="強制重新執行，忽略現有結果")
    args = parser.parse_args()

    client = build_client(args.model)

    if args.all:
        companies = list(COMPANY_FILE_KEYWORDS.keys())
    elif args.company:
        companies = [args.company]
    else:
        parser.print_help()
        return

    all_results = {}
    for cid in companies:
        result = run_company(cid, args.model, client, force_rerun=args.force)
        all_results[cid] = result

    # 若跑了全部，輸出彙整檔
    if args.all:
        summary_path = os.path.join(OUTPUT_DIR, f"all_companies_stage1_{args.model.replace('/', '_')}.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        print(f"\n全部公司彙整結果：{summary_path}")


if __name__ == "__main__":
    main()
