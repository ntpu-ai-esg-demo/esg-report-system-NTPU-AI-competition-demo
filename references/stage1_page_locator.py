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
  python stage1_page_locator.py --model claude-sonnet-4-6 --company TSMC
  python stage1_page_locator.py --model gpt-5.4-2026-03-05 --all
"""

import json
import os
import re
import time
import argparse
import pymupdf as fitz
from llm_client import LLMClient, get_sleep_time

# ── 設定區 ────────────────────────────────────────────────────────
_SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))          # experiment1/
_BASE_DIR     = os.path.dirname(_SCRIPT_DIR)                        # 碩士論文實驗/
PDF_DIR       = os.path.join(_BASE_DIR, "data", "esg_report_pdf")
OUTPUT_DIR    = os.path.join(_SCRIPT_DIR, "stage1_results")
CKPT_DIR      = os.path.join(OUTPUT_DIR, "checkpoint")
BATCH_SIZE    = 25      # 每次送給 LLM 的頁數（25頁 ≈ 25K 字元，約 6K tokens）
MAX_CHAR_PAGE = 2000    # 每頁文字上限（截斷過長頁面，避免超出 context）
# SLEEP_BETWEEN 依模型動態設定（見 main()）



# 公司 ID → 報告書檔名關鍵字
COMPANY_FILE_KEYWORDS = {
    "TSMC":      "台積電",
    "UMC":       "聯電",
    "ASE":       "日月光",
    "Realtek":   "瑞昱",
    "MediaTek":  "聯發科",
    "Cathay":    "國泰金",
    "Mega":      "兆豐金",
    "ESun":      "玉山金",
    "CTBC":      "中信金",
    "Fubon":     "富邦金",
    "Foxconn":   "鴻海",
    "Quanta":    "廣達",
    "Compal":    "仁寶",
    "Wistron":   "緯創",
    "Inventec":  "英業達",
}

COMPANY_INDUSTRY = {
    "TSMC": "semiconductor", "UMC": "semiconductor",
    "ASE": "semiconductor",  "Realtek": "semiconductor", "MediaTek": "semiconductor",
    "Cathay": "finance",     "Mega": "finance",    "ESun": "finance",
    "CTBC": "finance",       "Fubon": "finance",
    "Foxconn": "ems",        "Quanta": "ems",       "Compal": "ems",
    "Wistron": "ems",        "Inventec": "ems",
}

# ── 12 個 IFRS 指標的搜尋說明 ──────────────────────────────────────
# description: 告訴 LLM 這個指標在報告書裡長什麼樣子
# keywords:    出現這些詞彙時高度相關（輔助判斷）
INDICATORS = {
    "E1": {
        "name": "氣候變遷與溫室氣體管理",
        "description": (
            "含溫室氣體（GHG）排放具體數值的頁面。"
            "尋找：範疇一（直接排放）、範疇二（間接排放）、範疇三（其它間接排放）數字（單位 tCO₂e 或公噸CO2當量）。"
            "三產業皆需尋找全氟化合物（PFCs）排放量。"
            "也尋找：GRI 3-3 溫室氣體管理方式說明（政策、減量計畫、目標、成果）。"
        ),
        "keywords": ["範疇一", "範疇二", "範疇三", "Scope 1", "Scope 2", "Scope 3",
                     "溫室氣體", "GHG", "tCO2e", "CO2當量", "PFC", "全氟化合物",
                     "碳排放量", "溫室氣體管理", "減碳目標"],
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
            "尋找含取水量、耗水量具體數值的頁面（單位通常為 1,000 m³）。"
            "重點：總取水量、總耗水量。"
            "也尋找 GRI 3-3 水資源管理方式說明。"
        ),
        "keywords": ["取水", "耗水", "用水", "水資源", "1,000 m³", "千立方公尺",
                     "水資源管理"],
    },
    "E4": {
        "name": "廢棄物管理",
        "description": (
            "含廢棄物具體數值的頁面。"
            "尋找：含IEC 62474應申報危害物質之產品收入占比（%）、"
            "電子廢棄物回收重量（公噸）、電子廢棄物再循環率（%）。"
            "也尋找：GRI 3-3 廢棄物管理方式說明（廢棄物減量政策、分類回收行動、目標）。"
        ),
        "keywords": ["廢棄物", "有害廢棄物", "危害物質", "電子廢棄物", "回收",
                     "IEC 62474", "廢棄物產生量", "廢棄物處理", "再利用", "再循環",
                     "廢棄物管理"],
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
        "name": "人才培育與員工發展",
        "description": (
            "含員工培訓具體數值的頁面（GRI 404）。"
            "尋找：每名員工每年接受訓練的平均時數（小時/人）、培訓總時數。"
            "也尋找：GRI 3-3 人才培育管理方式說明（訓練政策、職能提升方案、"
            "績效與職涯發展檢核流程、過渡協助方案、成果與目標）。"
        ),
        "keywords": ["培訓", "訓練", "學習時數", "平均受訓", "人才培育", "員工發展",
                     "技能提升", "教育訓練", "職涯發展", "人力資源"],
    },
    "S3": {
        "name": "多元平等與包容",
        "description": (
            "含性別多元具體數值的頁面（GRI 405）。"
            "尋找：女性員工比例（%）、女性管理職比例（%）、員工離職率（%）。"
            "也尋找：GRI 3-3 多元平等管理方式說明（多元化政策、平等機會措施、"
            "薪酬平等審核、成果與目標）。"
        ),
        "keywords": ["女性員工", "女性比例", "性別", "多元", "DEI", "平等",
                     "離職率", "女性管理", "女性主管", "共融", "薪酬平等"],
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
        "name": "商業道德與反貪腐",
        "description": (
            "含反貪腐具體數值或政策說明的頁面（GRI 205）。"
            "尋找：已接受反貪腐訓練的員工/治理單位/商業夥伴百分比（%）、"
            "已確認的貪腐事件數（件）。"
            "也尋找：GRI 3-3 反貪腐管理方式說明（政策、風險評估程序、"
            "溝通訓練、利益衝突管理、已確認事件及行動）。"
        ),
        "keywords": ["反貪腐", "反賄賂", "商業道德", "廉潔", "誠信",
                     "貪腐事件", "反腐訓練", "利益衝突", "道德準則",
                     "GRI 205", "貪污"],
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
        "name": "資訊安全與隱私保護",
        "description": (
            "含資訊安全或隱私保護具體數值的頁面（GRI 418）。"
            "尋找：客戶資料遺失、失竊或洩露事件總數（件）。"
            "也尋找：GRI 3-3 資訊安全管理方式說明（政策、行動、成果、目標）、"
            "資料安全認證（如 ISO 27001）、隱私保護制度。"
        ),
        "keywords": ["資訊安全", "資料安全", "個資保護", "隱私保護", "資料洩露",
                     "資料外洩", "網路安全", "GRI 418", "ISO 27001",
                     "客戶資料", "資安事件", "個人資料"],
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


def call_llm(client: LLMClient, prompt: str) -> dict:
    """呼叫 LLM，回傳解析後的 JSON dict。retry 由 LLMClient 內部的 tenacity 處理。"""
    result = client.chat([{"role": "user", "content": prompt}])
    if not result:
        return {"indicator_pages": {iid: [] for iid in INDICATORS}}
    # 防護：LLM 偶爾回傳 list 而非 dict（e.g. Gemini）
    if isinstance(result, list):
        result = result[0] if result and isinstance(result[0], dict) else {}
    if not isinstance(result, dict):
        return {"indicator_pages": {iid: [] for iid in INDICATORS}}
    return result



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


def run_company(company_id: str, model: str, client: LLMClient,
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

    ckpt_path   = os.path.join(CKPT_DIR, f"{company_id}_{model.replace('/', '_').replace('.', '-')}_ckpt.json")
    output_path = os.path.join(OUTPUT_DIR, f"{company_id}_stage1_{model.replace('/', '_').replace('.', '-')}.json")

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
        "TSMC": "台積電",      "UMC": "聯電",
        "ASE": "日月光投控",   "Realtek": "瑞昱",    "MediaTek": "聯發科",
        "Cathay": "國泰金控",  "Mega": "兆豐金控",   "ESun": "玉山金控",
        "CTBC": "中信金控",    "Fubon": "富邦金控",
        "Foxconn": "鴻海精密", "Quanta": "廣達電腦", "Compal": "仁寶電腦",
        "Wistron": "緯創資通", "Inventec": "英業達",
    }[company_id]
    industry = COMPANY_INDUSTRY[company_id]

    for batch_idx, batch in enumerate(batches):
        if batch_idx in completed:
            print(f"  批次 {batch_idx+1}/{len(batches)} [跳過，已完成]")
            continue

        page_range = f"{batch[0]['page_num']}–{batch[-1]['page_num']}"
        print(f"  批次 {batch_idx+1}/{len(batches)}：第 {page_range} 頁 ...", end=" ", flush=True)

        prompt = build_batch_prompt(batch, company_name, industry, batch_idx, len(batches))


        result = call_llm(client, prompt)
        batch_results[str(batch_idx)] = result   # dict 存，key 為字串
        completed.add(batch_idx)
        # 儲存斷點
        save_checkpoint(ckpt_path, {
            "completed_batches": list(completed),
            "batch_results": batch_results,
        })

        print("完成")
        time.sleep(client.sleep_time)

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

def build_client(model: str) -> LLMClient:
    """建立 LLMClient（自動依模型名稱路由至對應 SDK）"""
    return LLMClient(model=model, temperature=0.0)
        

def main():
    parser = argparse.ArgumentParser(description="Stage 1 ESG 頁面定位")
    parser.add_argument("--model", default="claude-sonnet-4-6",
                        help=(
                            "模型名稱。OpenAI: gpt-5.4-2026-03-05 | "
                            "Gemini: gemini-3.1-pro-preview | "
                            "Claude: claude-sonnet-4-6 | "
                            "OpenRouter: meta-llama/llama-3.3-70b-instruct"
                        ))
    parser.add_argument("--company", default=None,
                        help="單一公司ID (e.g., TSMC)；不指定則搭配 --all")
    parser.add_argument("--all",     action="store_true",
                        help="對全部 15 間公司執行")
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
        summary_path = os.path.join(OUTPUT_DIR, f"all_companies_stage1_{args.model.replace('/', '_').replace('.', '-')}.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        print(f"\n全部公司彙整結果：{summary_path}")


if __name__ == "__main__":
    main()
