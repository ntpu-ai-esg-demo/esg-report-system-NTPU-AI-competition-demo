"""
stage2_content_extractor.py
實驗一 Stage 2：ESG 指標內容抽取 Pipeline

架構：
  輸入：Stage 1 結果（relevant_pages）+ 原始 PDF + gt_skeleton（field_specs）
  每一個（公司 × 指標）對呼叫一次 LLM：
    Layer 1：從相關頁面抽取量化數值，轉換至目標單位
    Layer 2：對每個質性問題回答 true / false / "N/A"
  輸出：stage2_results/{company}_stage2_{model}.json
        相容 gt_skeleton.json 格式，可直接與 GT 對比評估

特殊狀況處理：
  - relevant_pages 為空   → layer1 全填 "not_disclosed"，layer2 全填 "N/A"
  - not_material（金融業） → layer1 自動標記，但 layer2 仍抽取（若有頁面）
  - layer2 specs 為空     → 跳過 layer2 部分

執行範例：
  py -3.14 stage2_content_extractor.py --model gpt-4o --company TSMC
  py -3.14 stage2_content_extractor.py --model gpt-4o --all
"""

import json
import os
import re
import time
import argparse
import pymupdf as fitz
from llm_client import LLMClient, _is_ollama

# ── 設定區 ────────────────────────────────────────────────────────
_SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))          # experiment1/
_BASE_DIR     = os.path.dirname(_SCRIPT_DIR)                        # 碩士論文實驗/
PDF_DIR       = os.path.join(_BASE_DIR, "data", "esg_report_pdf")
STAGE1_DIR    = os.path.join(_SCRIPT_DIR, "stage1_results")
OUTPUT_DIR    = os.path.join(_SCRIPT_DIR, "stage2_results")
CKPT_DIR      = os.path.join(OUTPUT_DIR, "checkpoint")
GT_SKELETON   = os.path.join(_SCRIPT_DIR, "gt_skeleton.json")

MAX_CHAR_PAGE        = 3000  # SOTA 雲端模型每頁字元上限
MAX_CHAR_PAGE_OLLAMA = 2000  # Ollama 本地模型每頁字元上限
MAX_PAGES            = 20    # SOTA 雲端模型最多傳入頁數
MAX_PAGES_OLLAMA     = 10    # Ollama 本地模型：滑窗頁數
TAIL_PAGES_OLLAMA    = 5     # Ollama：額外加入 Stage 1 相關頁末段（附錄常有彙整數據表）
PAGE_WINDOW   = 2       # Stage 1 找到的頁面前後各擴展 N 頁（避免頁面定位稍有偏差）

# gt_final.json 已移除的 L1 欄位，不納入抽取（格式："{indicator}.{field_key}"）
EXCLUDED_L1_FIELDS = {
    "E4.hazardous_product_revenue_pct",
    "S1.occupational_disease_rate",
}


COMPANY_FILE_KEYWORDS = {
    "TSMC":     "台積電",  "UMC":      "聯電",
    "ASE":      "日月光",  "Realtek":  "瑞昱",   "MediaTek": "聯發科",
    "Cathay":   "國泰金",  "Mega":     "兆豐金",  "ESun":     "玉山金",
    "CTBC":     "中信金",  "Fubon":    "富邦金",
    "Foxconn":  "鴻海",    "Quanta":   "廣達",    "Compal":   "仁寶",
    "Wistron":  "緯創",    "Inventec": "英業達",
}
COMPANY_NAMES = {
    "TSMC": "台積電",      "UMC": "聯電",
    "ASE": "日月光投控",   "Realtek": "瑞昱",    "MediaTek": "聯發科",
    "Cathay": "國泰金控",  "Mega": "兆豐金控",   "ESun": "玉山金控",
    "CTBC": "中信金控",    "Fubon": "富邦金控",
    "Foxconn": "鴻海精密", "Quanta": "廣達電腦", "Compal": "仁寶電腦",
    "Wistron": "緯創資通", "Inventec": "英業達",
}
COMPANY_INDUSTRY = {
    "TSMC": "semiconductor", "UMC": "semiconductor",
    "ASE": "semiconductor",  "Realtek": "semiconductor", "MediaTek": "semiconductor",
    "Cathay": "finance",     "Mega": "finance",    "ESun": "finance",
    "CTBC": "finance",       "Fubon": "finance",
    "Foxconn": "ems",        "Quanta": "ems",       "Compal": "ems",
    "Wistron": "ems",        "Inventec": "ems",
}

INDICATORS = ["E1","E2","E3","E4","S1","S2","S3","S4","G1","G2","G3","G4"]


def build_client(model: str) -> LLMClient:
    """建立 LLMClient（自動依模型名稱路由至對應 SDK）"""
    return LLMClient(model=model, temperature=0.0)


# ── 單位換算輔助說明（嵌入 Prompt，引導 LLM 主動換算） ────────────────
UNIT_CONVERSION_HINTS = """
務必回傳報告書原始單位，不要自行換算。例如報告書寫「千公噸」就填「千公噸」，寫「MWh」就填「MWh」，不得擅自轉換為 tCO₂e、GJ 等參考單位。
"""

# ─────────────────────────────────────────────────────────────────

def find_pdf(company_id: str) -> str:
    keyword = COMPANY_FILE_KEYWORDS[company_id]
    for fname in os.listdir(PDF_DIR):
        if keyword in fname and fname.endswith(".pdf"):
            return os.path.join(PDF_DIR, fname)
    raise FileNotFoundError(f"找不到 {company_id} 的PDF")


def load_gt_skeleton(company_id: str) -> dict:
    """從 gt_skeleton.json 取得該公司所有指標的 field_specs"""
    with open(GT_SKELETON, encoding="utf-8") as f:
        data = json.load(f)
    result = {}
    for record in data["records"]:
        if record["company_id"] == company_id:
            result[record["indicator"]] = record
    return result


def load_stage1_results(company_id: str, model: str) -> dict | None:
    """
    載入 Stage 1 結果，回傳 { "E1": {"relevant_pages": [...], "is_disclosed": bool}, ... }
    若找不到，回傳 None（呼叫端需處理 fallback）
    """
    model_safe = model.replace("/", "_").replace(".", "-")
    path = os.path.join(STAGE1_DIR, f"{company_id}_stage1_{model_safe}.json")
    if not os.path.exists(path):
        # 嘗試其他模型的 Stage 1 結果（評估不同模型組合時使用）
        for fname in os.listdir(STAGE1_DIR):
            if fname.startswith(f"{company_id}_stage1_") and fname.endswith(".json"):
                path = os.path.join(STAGE1_DIR, fname)
                print(f"  [注意] Stage 1 用替代結果：{fname}")
                break
        else:
            return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("stage1", {})


def extract_page_texts(pdf_path: str, page_nums: list[int],
                       total_pages: int,
                       max_char_page: int = MAX_CHAR_PAGE) -> list[dict]:
    """
    從 PDF 提取指定頁面（含前後 PAGE_WINDOW 頁擴展）的文字
    page_nums: 1-indexed
    """
    if not page_nums:
        return []

    expanded = set()
    for p in page_nums:
        for offset in range(-PAGE_WINDOW, PAGE_WINDOW + 1):
            pg = p + offset
            if 1 <= pg <= total_pages:
                expanded.add(pg)

    doc = fitz.open(pdf_path)
    pages = []
    for pg in sorted(expanded):
        page = doc[pg - 1]
        text = page.get_text("text", flags=fitz.TEXT_PRESERVE_WHITESPACE).strip()
        if len(text) > max_char_page:
            text = text[:max_char_page] + "...[截斷]"
        pages.append({"page_num": pg, "text": text})
    doc.close()
    return pages


def get_total_pages(pdf_path: str) -> int:
    doc = fitz.open(pdf_path)
    n = len(doc)
    doc.close()
    return n


def select_top_pages(relevant_pages: list[int], max_pages: int = MAX_PAGES) -> list[int]:
    """
    從 Stage 1 相關頁碼中，取密度最高的連續視窗（最多 max_pages 頁）。
    避免頁面過多導致 API token 超限。

    策略：sliding window，分數 = max_pages / (視窗頁碼跨度)，跨度越小分數越高。
    相較於直接取前 N 頁，此方式能抓到正文數據集中的區段，而非封面/目錄。
    """
    if len(relevant_pages) <= max_pages:
        return relevant_pages
    pages = sorted(relevant_pages)
    best_start = 0
    best_score = 0.0
    for i in range(len(pages) - max_pages + 1):
        window = pages[i:i + max_pages]
        span = window[-1] - window[0] + 1
        score = max_pages / span
        if score > best_score:
            best_score = score
            best_start = i
    return pages[best_start:best_start + max_pages]


# ── Prompt 構建 ───────────────────────────────────────────────────

def build_l1_fields_str(l1_specs: list[dict]) -> str:
    """Layer 1 欄位說明字串"""
    lines = []
    for i, spec in enumerate(l1_specs, 1):
        lines.append(f"  {i}. `{spec['key']}`：{spec['desc']}（IFRS參考單位：{spec['unit']}）")
    return "\n".join(lines)


def build_l2_fields_str(l2_specs: list[dict]) -> str:
    """Layer 2 問題說明字串"""
    lines = []
    for i, spec in enumerate(l2_specs, 1):
        lines.append(f"  {i}. `{spec['key']}`：{spec['question']}")
    return "\n".join(lines)


def build_l1_output_template(l1_specs: list[dict]) -> str:
    """Layer 1 輸出 JSON 範本"""
    fields = {}
    for spec in l1_specs:
        fields[spec["key"]] = {
            "value": "<數值（數字型）或 null（找不到）>",
            "unit": "<報告書原始單位（如實填寫）>",
            "source_page": "<頁碼（整數）或 null>",
            "raw_text": "<報告書原始片段（20字以內）>",
            "note": "<備注，無則空字串>"
        }
    return json.dumps({"layer1": fields}, ensure_ascii=False, indent=4)


def build_l2_output_template(l2_specs: list[dict]) -> str:
    """Layer 2 輸出 JSON 範本"""
    fields = {}
    for spec in l2_specs:
        fields[spec["key"]] = {
            "answer": "<true / false / 'N/A'>",
            "evidence": "<true：引用報告書中支持此判斷的完整句子（至少一句，不得只摘錄片語）；false：說明為何判定未揭露；N/A：說明不適用原因>",
            "source_page": "<頁碼（整數）或 null>"
        }
    return json.dumps({"layer2": fields}, ensure_ascii=False, indent=4)


def build_extraction_prompt(
    page_texts: list[dict],
    company_name: str,
    indicator: str,
    industry: str,
    std_code: str,
    indicator_name: str,
    l1_specs: list[dict],
    l2_specs: list[dict],
    is_not_material: bool,
    simplified: bool = False,
) -> str:
    """構建 Stage 2 抽取 Prompt。
    simplified=True 時使用 flat JSON 格式（適合本地小模型，避免複雜 schema 混淆）。
    """

    # 組合頁面文字
    page_blocks = []
    for p in page_texts:
        if len(p["text"]) < 20:
            continue
        page_blocks.append(f"=== 第 {p['page_num']} 頁 ===\n{p['text']}")
    pages_text = "\n\n".join(page_blocks) if page_blocks else "（無可用頁面文字）"

    # 決定需要做什麼
    do_l1 = (not is_not_material) and (len(l1_specs) > 0)
    do_l2 = len(l2_specs) > 0

    if simplified:
        return _build_simplified_prompt(
            pages_text, company_name, indicator, industry,
            std_code, indicator_name, l1_specs, is_not_material, do_l1,
        )

    # 建立任務描述
    tasks = []
    if do_l1:
        tasks.append(f"**Layer 1（量化抽取）**：從頁面文字中抽取以下 {len(l1_specs)} 個量化欄位的數值：\n"
                     + build_l1_fields_str(l1_specs))
    if is_not_material:
        tasks.append("**Layer 1 說明**：此指標對金融業不重大，Layer 1 不需抽取數值，直接輸出空物件 `{}`。")
    if do_l2:
        tasks.append(f"**Layer 2（質性判定）**：回答以下 {len(l2_specs)} 個是非題（true/false/'N/A'）：\n"
                     + build_l2_fields_str(l2_specs))

    tasks_str = "\n\n".join(tasks)

    # 輸出格式
    l1_template = build_l1_output_template(l1_specs) if do_l1 else '  "layer1": {}'
    l2_template = build_l2_output_template(l2_specs) if do_l2 else '  "layer2": {}'

    output_format = f"""
{{
{l1_template.split('{', 1)[1].rstrip('}')},
{l2_template.split('{', 1)[1].rstrip('}')},
  "extraction_status": "<complete / partial / not_disclosed>",
  "extractor_notes": "<整體備注，如有資料疑問等，無則空字串>"
}}"""

    # Layer 2 判斷標準
    l2_rules = """
【Layer 2 判斷標準】
- `true`：報告書中有明確正面陳述、已實施、已取得認證
- `false`：報告書明確說明未採用，或這些頁面中完全未提及此事項
- `"N/A"`：此問題對該公司明顯不適用（如無相關業務），或頁面完全找不到任何相關資訊

【Layer 2 evidence 填寫規則】
- `true` 時：必須引用報告書中支持此判斷的**完整句子**，不得只摘錄片語或關鍵字。
- `false` 時：簡短說明判定理由，例如「這些頁面中未提及相關內容」或「報告書明確說明尚未導入」。
- `"N/A"` 時：說明為何不適用，例如「金融業無此業務型態」。
- `source_page` 填引用句子所在頁碼；若為 false/N/A 且無特定頁碼，填 null。
""" if do_l2 else ""

    prompt = f"""你是 ESG 報告書數據抽取專家，專精於 GRI / IFRS S1/S2 永續揭露標準。請只分析**最新報告年度**的數據（通常為報告書主要揭露年度），忽略比較年欄位。

【公司】{company_name}（{industry}）
【指標】{indicator} {indicator_name}（{std_code}）
【分析頁面】以下為 Stage 1 定位到的相關頁面文字

{'【' + str(len(page_texts)) + ' 頁待分析】'}

【任務說明】
{tasks_str}

【抽取規則】
1. 只抽取**最新報告年度**的數據（通常是報告書的主要揭露年度，非比較年）。
2. **直接填報告書的原始數值與原始單位，不需進行任何換算。**
3. `raw_text` 填入報告書中數值附近的原始片段（用於人工驗證）。
4. 若目標欄位在頁面中確實找不到，`value` 填 `null`，`unit` 填 `null`。
5. `extraction_status` 規則：
   - `"complete"`：所有 Layer 1 欄位都找到值
   - `"partial"`：部分欄位找到，部分為 null
   - `"not_disclosed"`：所有欄位都找不到（頁面文字不含相關數值）
6. **僅抽取報告書直接揭露的數值**，不得自行加總、推算或換算。若數值需經計算才能得出（例如：各子類加總、比例換算、不同單位折算），一律視同未揭露，`value` 填 `null`。
7. **多業務範圍優先順序**：若報告書同時揭露不同地理範圍（國內/國際）或多個子業務，優先取**全公司合計（合併報表邊界）**；若無合計值而僅有各子類，視同未揭露（`null`），不得自行加總。範疇二（Scope 2）溫室氣體排放優先取**市場基準法（market-based）**數值，其次才取地點基準法（location-based）。
8. **缺合計值即為未揭露**：若欄位有多個層級（如不同廠區、子公司），但頁面無整體合計值，`value` 填 `null`，不自行加總。
9. **指標定義精確性**：
   - 再生能源佔比（`renewable_pct`）：指再生能源占**總能源消耗量**的百分比，非僅指可再生電力占電力使用量的比例。
   - 氣候情境數（`scenario_count`）：計入所有情境類型（**實體風險情境＋轉型風險情境**）的總數，非單一類型。

{l2_rules}
【輸出格式（嚴格 JSON，不要加任何解釋文字）】
{output_format}

【待分析頁面文字】
{pages_text}
"""
    return prompt


def _build_simplified_prompt(
    pages_text: str,
    company_name: str,
    indicator: str,
    industry: str,
    std_code: str,
    indicator_name: str,
    l1_specs: list[dict],
    is_not_material: bool,
    do_l1: bool,
) -> str:
    """Ollama 專用的簡化輸出 Prompt：只要純數值，避免複雜巢狀 schema 混淆模型。"""
    fields_desc = "\n".join(
        f"  - \"{s['key']}\"：{s['desc']}（參考單位：{s['unit']}）"
        for s in l1_specs
    ) if do_l1 else "  （此指標對金融業不重大，layer1 輸出空物件）"

    if do_l1:
        keys_template = ",\n    ".join(
            f'"{s["key"]}": {{"v": null, "u": null, "p": null}}' for s in l1_specs
        )
        output_example = (
            '{\n  "layer1": {\n    ' + keys_template +
            '\n  },\n  "extraction_status": "complete"\n}'
        )
        rules = (
            "- 每個 key 填一個物件：v（數值，數字，不含單位、千分位逗號；找不到填 null）、"
            "u（報告書原始單位字串，找不到填 null）、p（數值所在頁碼整數，找不到填 null）\n"
            "- 只取最新報告年度；範疇二優先取市場基準法；無合計值一律填 null\n"
            "- extraction_status：complete（全部有值）/ partial（部分有值）/ not_disclosed（全部 null）"
        )
    else:
        output_example = '{\n  "layer1": {},\n  "extraction_status": "not_material"\n}'
        rules = "- 此指標對金融業不重大，layer1 輸出空物件，status 填 not_material"

    return f"""你是 ESG 報告書數據抽取專家。請從以下頁面文字中抽取【{indicator} {indicator_name}】的量化數值。

【公司】{company_name}（{industry}）  【標準】{std_code}

【需抽取的欄位】
{fields_desc}

【抽取規則】
{rules}

【輸出格式（嚴格按此 JSON，不加任何說明）】
{output_example}

【待分析頁面文字】
{pages_text}

【輸出（只輸出以下 JSON，不加任何說明文字）】
{output_example}
"""


def not_disclosed_result(l1_specs: list[dict], l2_specs: list[dict],
                         is_not_material: bool) -> dict:
    """Stage 1 無相關頁面時，直接回傳 not_disclosed 結果"""
    layer1 = {}
    if is_not_material:
        layer1 = {}
    else:
        for spec in l1_specs:
            layer1[spec["key"]] = {
                "value": "not_disclosed",
                "unit": spec["unit"],
                "source_page": None,
                "raw_text": "",
                "note": "Stage 1 未找到相關頁面"
            }
    layer2 = {}
    for spec in l2_specs:
        layer2[spec["key"]] = {
            "answer": "N/A",
            "evidence": "Stage 1 未找到相關頁面，無法判定",
            "source_page": None
        }
    return {
        "layer1": layer1,
        "layer2": layer2,
        "extraction_status": "not_disclosed",
        "extractor_notes": "Stage 1 relevant_pages 為空，跳過 LLM 抽取"
    }


def call_llm(client: LLMClient, prompt: str) -> dict:
    """呼叫 LLM，回傳解析後的 JSON dict。retry 由 LLMClient 內部的 tenacity 處理。"""
    result = client.chat([{"role": "user", "content": prompt}])
    if not result:
        return {"layer1": {}, "layer2": {}, "extraction_status": "error", "extractor_notes": "API失敗"}
    return result


# ── 主流程 ────────────────────────────────────────────────────────

def run_company(company_id: str, model: str, client: LLMClient,
                force_rerun: bool = False, no_layer2: bool = False) -> dict:
    """執行單間公司的 Stage 2 全指標抽取"""
    print(f"\n{'='*55}")
    print(f"[Stage 2] {company_id} ({COMPANY_INDUSTRY[company_id]}) | 模型: {model}")
    print(f"{'='*55}")

    os.makedirs(CKPT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    model_safe   = model.replace("/", "_")
    ckpt_path    = os.path.join(CKPT_DIR, f"{company_id}_{model_safe}_s2_ckpt.json")
    output_path  = os.path.join(OUTPUT_DIR, f"{company_id}_stage2_{model_safe}.json")

    if os.path.exists(output_path) and not force_rerun:
        print(f"  已有結果，跳過（{output_path}）")
        with open(output_path, encoding="utf-8") as f:
            return json.load(f)

    # 載入 GT skeleton（field_specs）
    gt_records = load_gt_skeleton(company_id)

    # 載入 Stage 1 結果
    stage1 = load_stage1_results(company_id, model)
    if stage1 is None:
        print(f"  [警告] 找不到 Stage 1 結果，將使用完整 PDF（所有頁面）作為 fallback")

    # PDF 資訊
    pdf_path    = find_pdf(company_id)
    total_pages = get_total_pages(pdf_path)
    print(f"  PDF: {os.path.basename(pdf_path)}（{total_pages} 頁）")

    # 斷點續傳
    if os.path.exists(ckpt_path) and not force_rerun:
        with open(ckpt_path, encoding="utf-8") as f:
            ckpt = json.load(f)
    else:
        ckpt = {"completed": {}}

    company_name = COMPANY_NAMES[company_id]
    industry     = COMPANY_INDUSTRY[company_id]
    results      = dict(ckpt["completed"])  # {indicator: result_dict}

    for indicator in INDICATORS:
        if indicator in results:
            print(f"  [{indicator}] 跳過（已完成）")
            continue

        gt_rec = gt_records.get(indicator, {})
        l1_data = gt_rec.get("stage2", {}).get("layer1", {})
        l2_data = gt_rec.get("stage2", {}).get("layer2", {})
        # 過濾掉 gt_final.json 已移除的欄位
        l1_specs = [
            s for s in l1_data.get("_field_specs", [])
            if f"{indicator}.{s['key']}" not in EXCLUDED_L1_FIELDS
        ]
        # no_layer2 旗標控制是否執行質化抽取
        l2_specs = [] if no_layer2 else l2_data.get("_field_specs", [])
        is_not_material = (l1_data.get("_status") == "not_material")
        std_code = gt_rec.get("std_code", "—")
        indicator_name = gt_rec.get("indicator_name", indicator)

        # 取得相關頁面
        if stage1:
            relevant_pages = stage1.get(indicator, {}).get("relevant_pages", [])
        else:
            relevant_pages = list(range(1, total_pages + 1))  # fallback: 全部頁面

        print(f"  [{indicator}] {indicator_name} | 相關頁: {relevant_pages if relevant_pages else '無'} ...", end=" ", flush=True)

        # 若無相關頁面，直接標記 not_disclosed
        if not relevant_pages and not is_not_material:
            result = not_disclosed_result(l1_specs, l2_specs, is_not_material)
            results[indicator] = result
            print("→ not_disclosed")
        elif not relevant_pages and is_not_material:
            # not_material + 無頁面：layer1 空，layer2 N/A
            result = {
                "layer1": {},
                "layer2": {s["key"]: {"answer": "N/A", "evidence": "不重大，無相關頁面", "source_page": None}
                           for s in l2_specs},
                "extraction_status": "not_material",
                "extractor_notes": "金融業此指標不重大，且 Stage 1 未找到相關頁面"
            }
            results[indicator] = result
            print("→ not_material/no_pages")
        else:
            # 正常流程：頁面截斷 → 提取文字 → 呼叫 LLM
            effective_l1_specs = [] if is_not_material else l1_specs
            use_simplified = _is_ollama(model)
            page_limit = MAX_PAGES_OLLAMA if use_simplified else MAX_PAGES
            char_limit  = MAX_CHAR_PAGE_OLLAMA if use_simplified else MAX_CHAR_PAGE

            selected_pages = select_top_pages(relevant_pages, max_pages=page_limit)
            if len(selected_pages) < len(relevant_pages):
                print(f"(截斷 {len(relevant_pages)}→{len(selected_pages)} 頁) ", end="", flush=True)
            page_texts = extract_page_texts(pdf_path, selected_pages, total_pages,
                                            max_char_page=char_limit)

            prompt = build_extraction_prompt(
                page_texts=page_texts,
                company_name=company_name,
                indicator=indicator,
                industry=industry,
                std_code=std_code,
                indicator_name=indicator_name,
                l1_specs=effective_l1_specs,
                l2_specs=l2_specs,
                is_not_material=is_not_material,
                simplified=use_simplified,
            )

            raw = call_llm(client, prompt)

            # 防護：LLM 偶爾回傳 list 而非 dict（e.g. Gemini）
            if isinstance(raw, list):
                raw = raw[0] if raw and isinstance(raw[0], dict) else {}
            if not isinstance(raw, dict):
                raw = {}

            # 簡化格式的 layer1 值是 {"v": val, "u": unit, "p": page}，展開成標準格式
            if use_simplified and "layer1" in raw and isinstance(raw["layer1"], dict):
                expanded = {}
                for k, v in raw["layer1"].items():
                    if k.startswith("_"):
                        continue
                    if isinstance(v, dict):
                        expanded[k] = {
                            "value": v.get("v"),
                            "unit": v.get("u"),
                            "source_page": v.get("p"),
                        }
                    else:
                        # fallback：模型回傳舊的純數值格式
                        expanded[k] = {"value": v, "unit": None, "source_page": None}
                raw["layer1"] = expanded

            # 若 not_material，補上 layer1 status
            if is_not_material:
                raw["layer1"] = {"_status": "not_material"}

            results[indicator] = raw
            print(f"→ {raw.get('extraction_status', '?')}")

            time.sleep(client.sleep_time)

        # 儲存斷點
        ckpt["completed"] = results
        with open(ckpt_path, "w", encoding="utf-8") as f:
            json.dump(ckpt, f, ensure_ascii=False, indent=2)

    # 整理最終輸出
    final = {
        "company_id":   company_id,
        "company_name": company_name,
        "industry":     industry,
        "model":        model,
        "pdf_file":     os.path.basename(pdf_path),
        "stage2":       results,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    print(f"\n  結果儲存至：{output_path}")

    # 摘要
    print("\n  【Stage 2 結果摘要】")
    for ind, res in results.items():
        status = res.get("extraction_status", "?")
        l1_found = sum(
            1 for v in res.get("layer1", {}).values()
            if isinstance(v, dict) and v.get("value") not in (None, "not_disclosed", "N/A")
        )
        l2_answered = sum(
            1 for v in res.get("layer2", {}).values()
            if isinstance(v, dict) and v.get("answer") in (True, False, "true", "false")
        )
        print(f"    {ind}: {status:15s} | L1 found: {l1_found} | L2 answered: {l2_answered}")

    return final


def main():
    parser = argparse.ArgumentParser(description="Stage 2 ESG 內容抽取")
    parser.add_argument("--model", default="claude-sonnet-4-6",
                        help=(
                            "模型名稱。OpenAI: gpt-5.4-2026-03-05 | "
                            "Gemini: gemini-3.1-pro-preview | "
                            "Claude: claude-sonnet-4-6 | "
                            "OpenRouter: meta-llama/llama-3.3-70b-instruct"
                        ))
    parser.add_argument("--company",    default=None)
    parser.add_argument("--all",        action="store_true")
    parser.add_argument("--force",      action="store_true")
    parser.add_argument("--no-layer2",  action="store_true", dest="no_layer2",
                        help="跳過 Layer 2 質化抽取（與 gt_final.json 對齊時使用）")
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
        result = run_company(cid, args.model, client,
                             force_rerun=args.force, no_layer2=args.no_layer2)
        all_results[cid] = result

    if args.all:
        summary_path = os.path.join(
            OUTPUT_DIR, f"all_companies_stage2_{args.model.replace('/', '_')}.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        print(f"\n全部彙整：{summary_path}")


if __name__ == "__main__":
    main()
