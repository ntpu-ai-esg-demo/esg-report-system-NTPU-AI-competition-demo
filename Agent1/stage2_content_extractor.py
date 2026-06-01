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
from openai import OpenAI

# ── 設定區 ────────────────────────────────────────────────────────
_HERE         = os.path.dirname(os.path.abspath(__file__))
PDF_DIR       = os.path.join(_HERE, "esg_report_pdf")
STAGE1_DIR    = os.path.join(_HERE, "stage1_results")
OUTPUT_DIR    = os.path.join(_HERE, "stage2_results")
CKPT_DIR      = os.path.join(OUTPUT_DIR, "checkpoint")
FIELD_SPECS   = os.path.join(_HERE, "demo_field_specs.json")

MAX_CHAR_PAGE = 3000    # Stage 2 給更多字元（指標頁面數量少，可放寬）
SLEEP_BETWEEN = 0.5     # 每次 API 呼叫後等待
PAGE_WINDOW   = 2       # Stage 1 找到的頁面前後各擴展 N 頁（避免頁面定位稍有偏差）
MAX_PAGES     = 20      # 每次 LLM 呼叫最多傳入的頁數上限（取分布最集中的區段）

# API Key：從環境變數讀取（請在 .env 或系統環境中設定）
API_KEY           = os.getenv("OPENAI_API_KEY", "")
GOOGLE_API_KEY    = os.getenv("GOOGLE_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OLLAMA_BASE_URL   = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1")

COMPANY_FILE_KEYWORDS = {
    "TSMC":    "台積電", "UMC":     "聯電",
    "ASE":     "日月光", "Realtek": "瑞昱",
    "Cathay":  "國泰金", "Mega":    "兆豐金", "ESun":    "玉山金",
    "Foxconn": "鴻海",   "Quanta":  "廣達",   "Compal":  "仁寶",
}
COMPANY_NAMES = {
    "TSMC": "台積電", "UMC": "聯電",
    "ASE": "日月光投控", "Realtek": "瑞昱",
    "Cathay": "國泰金控", "Mega": "兆豐金控", "ESun": "玉山金控",
    "Foxconn": "鴻海精密", "Quanta": "廣達電腦", "Compal": "仁寶電腦",
}
COMPANY_INDUSTRY = {
    "TSMC": "semiconductor", "UMC": "semiconductor",
    "ASE": "semiconductor",  "Realtek": "semiconductor",
    "Cathay": "finance",     "Mega": "finance",       "ESun": "finance",
    "Foxconn": "ems",        "Quanta": "ems",         "Compal": "ems",
}

INDICATORS = ["E1","E2","E3","E4","S1","S2","S3","S4","G1","G2","G3","G4"]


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

# ── 單位換算輔助說明（嵌入 Prompt，引導 LLM 主動換算） ────────────────
UNIT_CONVERSION_HINTS = """
請直接回傳報告書中的原始數值與原始單位，不需要換算。
"""

# ─────────────────────────────────────────────────────────────────

def find_pdf(company_id: str) -> str:
    keyword = COMPANY_FILE_KEYWORDS[company_id]
    for fname in os.listdir(PDF_DIR):
        if keyword in fname and fname.endswith(".pdf"):
            return os.path.join(PDF_DIR, fname)
    raise FileNotFoundError(f"找不到 {company_id} 的PDF")


def load_gt_skeleton(company_id: str) -> dict:
    """從 demo_field_specs.json 取得指標的 field_specs。
    優先匹配 company_id，找不到則 fallback 到 industry，再找不到用 'default'。
    """
    with open(FIELD_SPECS, encoding="utf-8") as f:
        data = json.load(f)
    industry = COMPANY_INDUSTRY.get(company_id, "default")
    # 建立三層查找表
    by_company = {}
    by_industry = {}
    by_default = {}
    for record in data["records"]:
        cid = record.get("company_id", "default")
        ind = record["indicator"]
        if cid == company_id:
            by_company[ind] = record
        elif cid == industry:
            by_industry[ind] = record
        elif cid == "default":
            by_default[ind] = record
    # 合併，優先順序：company > industry > default
    result = {**by_default, **by_industry, **by_company}
    return result


def load_stage1_results(company_id: str, model: str) -> dict | None:
    """
    載入 Stage 1 結果，回傳 { "E1": {"relevant_pages": [...], "is_disclosed": bool}, ... }
    若找不到，回傳 None（呼叫端需處理 fallback）
    """
    model_safe = model.replace("/", "_")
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
                       total_pages: int) -> list[dict]:
    """
    從 PDF 提取指定頁面（含前後 PAGE_WINDOW 頁擴展）的文字
    page_nums: 1-indexed
    """
    if not page_nums:
        return []

    # 擴展頁面範圍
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
        if len(text) > MAX_CHAR_PAGE:
            text = text[:MAX_CHAR_PAGE] + "...[截斷]"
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
    sasb_code: str,
    indicator_name: str,
    l1_specs: list[dict],
    l2_specs: list[dict],
    is_not_material: bool,
) -> str:
    """構建完整的 Stage 2 抽取 Prompt"""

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

    prompt = f"""你是 ESG 報告書數據抽取專家，專精於 IFRS S1/S2 永續揭露標準。

【公司】{company_name}（{industry}）
【指標】{indicator} {indicator_name}（{sasb_code}）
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

{l2_rules}
【輸出格式（嚴格 JSON，不要加任何解釋文字）】
{output_format}

【待分析頁面文字】
{pages_text}
"""
    return prompt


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


def skip_response_format(model: str) -> bool:
    """
    這些模型不支援 response_format=json_object，改用 prompt 指示 + markdown 清洗：
    - Claude：API 只支援 json_schema，不支援 json_object
    - Ollama 本機模型（gemma3:27b 等）：視版本可能不支援，統一用 prompt 指示較穩定
    """
    return model.startswith("claude") or is_ollama_model(model)


def call_llm(client: OpenAI, model: str, prompt: str, retry: int = 3) -> dict:
    """呼叫 LLM，解析 JSON 回應；失敗時重試。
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
            content = re.sub(r"```(?:json)?", "", content).strip().strip("`").strip()
            return json.loads(content)

        except json.JSONDecodeError as e:
            print(f"    [警告] JSON 解析失敗 (attempt {attempt+1}): {e}")
        except Exception as e:
            print(f"    [警告] API 呼叫失敗 (attempt {attempt+1}): {e}")

        if attempt < retry - 1:
            time.sleep(3)

    print("    [錯誤] 重試全部失敗")
    return {"layer1": {}, "layer2": {}, "extraction_status": "error", "extractor_notes": "API失敗"}


# ── 主流程 ────────────────────────────────────────────────────────

def run_company(company_id: str, model: str, client: OpenAI,
                force_rerun: bool = False) -> dict:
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
        l1_specs = l1_data.get("_field_specs", [])
        l2_specs = l2_data.get("_field_specs", [])
        is_not_material = (l1_data.get("_status") == "not_material")
        sasb_code = gt_rec.get("sasb_code", "—")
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
            selected_pages = select_top_pages(relevant_pages)
            if len(selected_pages) < len(relevant_pages):
                print(f"(截斷 {len(relevant_pages)}→{len(selected_pages)} 頁) ", end="", flush=True)
            page_texts = extract_page_texts(pdf_path, selected_pages, total_pages)

            # not_material 但仍有頁面：只做 L2
            effective_l1_specs = [] if is_not_material else l1_specs

            prompt = build_extraction_prompt(
                page_texts=page_texts,
                company_name=company_name,
                indicator=indicator,
                industry=industry,
                sasb_code=sasb_code,
                indicator_name=indicator_name,
                l1_specs=effective_l1_specs,
                l2_specs=l2_specs,
                is_not_material=is_not_material,
            )

            raw = call_llm(client, model, prompt)

            # 若 not_material，補上 layer1 status
            if is_not_material:
                raw["layer1"] = {"_status": "not_material"}

            results[indicator] = raw
            print(f"→ {raw.get('extraction_status', '?')}")

            time.sleep(SLEEP_BETWEEN)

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


def run_single_pdf(pdf_path: str, company_id: str, company_name: str,
                   industry: str, model: str, client,
                   stage1_result: dict | None = None,
                   target_indicators: list | None = None,
                   force_rerun: bool = False) -> dict:
    """
    供外部 pipeline 呼叫的介面：直接傳入 pdf_path 與 stage1_result，
    不依賴 PDF_DIR / STAGE1_DIR。
    stage1_result: run_single_pdf() 的回傳值（含 stage1 key），None 則 fallback 全部頁面。
    """
    print(f"\n{'='*55}")
    print(f"[Stage 2] {company_id} ({industry}) | 模型: {model}")
    print(f"{'='*55}")

    os.makedirs(CKPT_DIR, exist_ok=True)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    model_safe  = model.replace("/", "_")
    ckpt_path   = os.path.join(CKPT_DIR, f"{company_id}_{model_safe}_s2_ckpt.json")
    output_path = os.path.join(OUTPUT_DIR, f"{company_id}_stage2_{model_safe}.json")

    if os.path.exists(output_path) and not force_rerun:
        print(f"  已有結果，跳過（{output_path}）")
        with open(output_path, encoding="utf-8") as f:
            return json.load(f)

    gt_records   = load_gt_skeleton(company_id)
    stage1       = stage1_result.get("stage1") if stage1_result else None
    total_pages  = get_total_pages(pdf_path)
    print(f"  PDF: {os.path.basename(pdf_path)}（{total_pages} 頁）")

    ckpt    = {"completed": {}}
    results = {}
    indicators_to_run = target_indicators if target_indicators else INDICATORS

    for indicator in indicators_to_run:
        gt_rec         = gt_records.get(indicator, {})
        l1_data        = gt_rec.get("stage2", {}).get("layer1", {})
        l2_data        = gt_rec.get("stage2", {}).get("layer2", {})
        l1_specs       = l1_data.get("_field_specs", [])
        l2_specs       = l2_data.get("_field_specs", [])
        is_not_material = (l1_data.get("_status") == "not_material")
        sasb_code      = gt_rec.get("sasb_code", "—")
        indicator_name = gt_rec.get("indicator_name", indicator)

        relevant_pages = (stage1.get(indicator, {}).get("relevant_pages", [])
                          if stage1 else list(range(1, total_pages + 1)))

        print(f"  [{indicator}] {indicator_name} | 相關頁: {relevant_pages or '無'} ...",
              end=" ", flush=True)

        if not relevant_pages and not is_not_material:
            results[indicator] = not_disclosed_result(l1_specs, l2_specs, is_not_material)
            print("→ not_disclosed")
        elif not relevant_pages and is_not_material:
            results[indicator] = {
                "layer1": {}, "layer2": {
                    s["key"]: {"answer": "N/A", "evidence": "不重大，無相關頁面", "source_page": None}
                    for s in l2_specs
                },
                "extraction_status": "not_material",
                "extractor_notes": "此指標不重大，且 Stage 1 未找到相關頁面"
            }
            print("→ not_material/no_pages")
        else:
            selected_pages = select_top_pages(relevant_pages)
            page_texts = extract_page_texts(pdf_path, selected_pages, total_pages)
            effective_l1_specs = [] if is_not_material else l1_specs
            prompt = build_extraction_prompt(
                page_texts=page_texts, company_name=company_name,
                indicator=indicator, industry=industry,
                sasb_code=sasb_code, indicator_name=indicator_name,
                l1_specs=effective_l1_specs, l2_specs=l2_specs,
                is_not_material=is_not_material,
            )
            raw = call_llm(client, model, prompt)
            if is_not_material:
                raw["layer1"] = {"_status": "not_material"}
            results[indicator] = raw
            print(f"→ {raw.get('extraction_status', '?')}")
            time.sleep(SLEEP_BETWEEN)

    final = {
        "company_id": company_id, "company_name": company_name,
        "industry": industry, "model": model,
        "pdf_file": os.path.basename(pdf_path), "stage2": results,
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(final, f, ensure_ascii=False, indent=2)
    print(f"\n  結果儲存至：{output_path}")
    return final


def main():
    parser = argparse.ArgumentParser(description="Stage 2 ESG 內容抽取")
    parser.add_argument("--model", default="gpt-4o-mini",
                        help=(
                            "模型名稱。OpenAI: gpt-4o-mini, gpt-4o | "
                            "Gemini: gemini-2.5-pro-preview | "
                            "Claude: claude-sonnet-4-6 | "
                            "OpenRouter: meta-llama/llama-3.3-70b-instruct"
                        ))
    parser.add_argument("--company", default=None)
    parser.add_argument("--all",     action="store_true")
    parser.add_argument("--force",   action="store_true")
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

    if args.all:
        summary_path = os.path.join(
            OUTPUT_DIR, f"all_companies_stage2_{args.model.replace('/', '_')}.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        print(f"\n全部彙整：{summary_path}")


if __name__ == "__main__":
    main()
