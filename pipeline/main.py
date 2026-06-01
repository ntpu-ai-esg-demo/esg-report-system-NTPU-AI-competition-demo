"""
pipeline/main.py
完整 ESG 報告生成 Pipeline：Agent1 → Agent2 → Agent3

使用方式：
  python pipeline/main.py \\
      --pdf  "input data/2024年永續報告書(中)台積電2330.pdf" \\
      --csv  "input data/2330_台積電_TSMC_esggenplus_2024.csv" \\
      --company_id   TSMC \\
      --company_name 台積電 \\
      --model claude-sonnet-4-6

輸出（儲存在 output/ 資料夾）：
  agent1_output.json      - PDF + CSV 整合後的結構化資料
  agent2_output.json      - 各指標生成的報告段落
  agent3_output.json      - 合規驗證結果
  pipeline_report.json    - 完整流程中間產出（供前端開發參考）
"""

import sys
import os
import json
import argparse
from datetime import datetime
from pathlib import Path

# ── 自動載入 .env（若存在）────────────────────────────────────────
_ROOT = Path(__file__).resolve().parent.parent
_env_path = _ROOT / ".env"
if _env_path.exists():
    for _line in _env_path.read_text(encoding="utf-8").splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip())
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "Agent2" / "ESG_Report_Agent"))

from pipeline.csv_processor import process_csv, INDICATOR_TO_SASB

# ── 指標對應表（Exp1 代碼 → Exp2/3 使用的 SASB 代碼與中文主題名）──
INDICATOR_META = {
    "E1": {"sasb_primary": "TC-SC-110a.1", "sasb_strategy": "TC-SC-110a.2", "topic": "溫室氣體排放"},
    "E2": {"sasb_primary": "TC-SC-130a.1", "sasb_strategy": None,           "topic": "能源管理"},
    "E3": {"sasb_primary": "TC-SC-140a.1", "sasb_strategy": None,           "topic": "水資源管理"},
    "E4": {"sasb_primary": "TC-SC-150a.1", "sasb_strategy": None,           "topic": "廢棄物管理"},
    "S1": {"sasb_primary": "TC-SC-320a.1", "sasb_strategy": None,           "topic": "職業健康安全"},
    "S2": {"sasb_primary": "TC-SC-330a.1", "sasb_strategy": None,           "topic": "人才培育與員工發展"},
    "S3": {"sasb_primary": "GRI-405-1",    "sasb_strategy": None,           "topic": "多元平等與包容"},
    "S4": {"sasb_primary": "TC-SC-430a.1", "sasb_strategy": None,           "topic": "供應鏈勞動標準"},
    "G1": {"sasb_primary": "GRI-405-1b",   "sasb_strategy": None,           "topic": "董事會多元性"},
    "G2": {"sasb_primary": "GRI-205-3",    "sasb_strategy": None,           "topic": "商業道德與反貪腐"},
    "G3": {"sasb_primary": "TCFD-Scenario","sasb_strategy": None,           "topic": "風險管理與氣候情境"},
    "G4": {"sasb_primary": "GRI-418-1",    "sasb_strategy": None,           "topic": "資訊安全與隱私保護"},
}
DEMO_INDICATORS = ["E1", "E2", "E3"]  # default for CLI; API passes selected indicators

OUTPUT_DIR = _ROOT / "output"


# ════════════════════════════════════════════════════════════════════
# Agent 1：PDF 擷取 + CSV 處理 + 合併
# ════════════════════════════════════════════════════════════════════

def run_agent1(pdf_path: str, csv_path: str,
               company_id: str, company_name: str,
               model: str) -> dict:
    """
    執行定位與擷取層（Exp1）並與 CSV 資料合併，
    回傳 agent1_output（同時儲存為 output/agent1_output.json）。
    """
    print("\n" + "="*60)
    print("[ Agent 1 ] 定位與擷取層")
    print("="*60)

    # 動態 import（避免路徑問題）
    from Agent1.stage1_page_locator import run_single_pdf as s1_run, build_client
    from Agent1.stage2_content_extractor import run_single_pdf as s2_run

    client = build_client(model)

    # Stage 1：頁面定位
    print("\n▶ Stage 1：頁面定位中...")
    s1_result = s1_run(
        pdf_path=pdf_path,
        company_id=company_id,
        company_name=company_name,
        industry="semiconductor",
        model=model,
        client=client,
    )

    # Stage 2：內容抽取（只跑 Demo 範圍的三個指標）
    print("\n▶ Stage 2：內容抽取中...")
    s2_result = s2_run(
        pdf_path=pdf_path,
        company_id=company_id,
        company_name=company_name,
        industry="semiconductor",
        model=model,
        client=client,
        stage1_result=s1_result,
        target_indicators=DEMO_INDICATORS,
    )

    # CSV 處理
    print("\n▶ CSV 資料處理中...")
    csv_data = process_csv(csv_path, company_name)

    # 合併：整合 PDF 抽取結果與 CSV 事實數據
    agent1_output = {
        "company_id":   company_id,
        "company_name": company_name,
        "industry":     "semiconductor",
        "source_pdf":   os.path.basename(pdf_path),
        "source_csv":   os.path.basename(csv_path),
        # fact_db：供 Agent2 generation_agent 使用（{company_name: {topic: {指標: 值}}}）
        "fact_db":       csv_data["fact_db"],
        # compliance_facts：供 Agent3 驗證使用（{sasb_code: {field: value}}）
        "compliance_facts": csv_data["compliance_facts"],
        # pdf_stage2：PDF 原始抽取結果（輔助參考）
        "pdf_stage2":   s2_result.get("stage2", {}),
    }

    OUTPUT_DIR.mkdir(exist_ok=True)
    out_path = OUTPUT_DIR / "agent1_output.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(agent1_output, f, ensure_ascii=False, indent=2)
    print(f"\n✓ Agent1 輸出已儲存：{out_path}")
    return agent1_output


# ════════════════════════════════════════════════════════════════════
# Agent 2：多代理生成層
# ════════════════════════════════════════════════════════════════════

def run_agent2(agent1_output: dict) -> list[dict]:
    """
    對 E1/E2/E3 各指標呼叫 Exp2 pipeline，生成報告段落。
    回傳 agent2_output（list of paragraph records）。
    """
    print("\n" + "="*60)
    print("[ Agent 2 ] 多代理生成層")
    print("="*60)

    from src.pipeline import ESGPipeline

    company_name = agent1_output["company_name"]
    fact_db      = agent1_output["fact_db"]

    pipeline = ESGPipeline(fact_db=fact_db)
    agent2_output = []

    for indicator in DEMO_INDICATORS:
        meta       = INDICATOR_META[indicator]
        topic      = meta["topic"]
        sasb_codes = [meta["sasb_primary"]]
        if meta["sasb_strategy"]:
            sasb_codes.append(meta["sasb_strategy"])

        for sasb_code in sasb_codes:
            print(f"\n▶ 生成 {indicator} ({sasb_code}) - {company_name} - {topic}...")
            try:
                result = pipeline.run_proposed(
                    company_name=company_name,
                    topic=topic,
                    metric_code=sasb_code,
                    source_file=agent1_output["source_pdf"],
                )
                agent2_output.append({
                    "indicator":            indicator,
                    "metric_code":          sasb_code,
                    "topic":                topic,
                    "company":              company_name,
                    "source_file":          agent1_output["source_pdf"],
                    "generated_text":       result["generated_text"],
                    "ground_truth_facts":   result.get("ground_truth_facts", {}),
                    "shadow_query":         result.get("shadow_query"),
                    "retrieved_style_source": result.get("retrieved_style_source"),
                    "retrieved_style_text": result.get("retrieved_style_text"),
                })
                print(f"  ✓ 生成完成（{len(result['generated_text'])} 字）")
            except Exception as e:
                print(f"  ✗ 生成失敗：{e}")

    out_path = OUTPUT_DIR / "agent2_output.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(agent2_output, f, ensure_ascii=False, indent=2)
    print(f"\n✓ Agent2 輸出已儲存：{out_path}")
    return agent2_output


# ════════════════════════════════════════════════════════════════════
# Agent 3：合規驗證層
# ════════════════════════════════════════════════════════════════════

def run_agent3(agent2_output: list[dict], agent1_output: dict) -> list[dict]:
    """
    對 Agent2 每個生成段落進行合規驗證。
    ground_truth 來自 Agent1 的 compliance_facts（CSV 的真實數值）。
    """
    print("\n" + "="*60)
    print("[ Agent 3 ] 合規驗證層")
    print("="*60)

    checklist_path = _ROOT / "Agent3" / "compliance_checklist.json"
    from Agent3.compliance_agent import ComplianceAgent
    agent = ComplianceAgent(str(checklist_path))

    compliance_facts = agent1_output["compliance_facts"]
    agent3_output    = []

    for record in agent2_output:
        metric_code = record["metric_code"]
        gt = compliance_facts.get(metric_code, {}).copy()
        gt["source_file"] = record["source_file"]

        print(f"\n▶ 驗證 {record['indicator']} ({metric_code})...")
        verification = agent.run({
            "generated_text":  record["generated_text"],
            "metric_code":     metric_code,
            "ground_truth_data": gt,
            "company":         record["company"],
        })
        agent3_output.append({
            "indicator":   record["indicator"],
            "metric_code": metric_code,
            "status":      verification.get("status"),
            "passed":      verification.get("passed_checkpoints", []),
            "failed":      verification.get("failed_checkpoints", []),
            "warnings":    verification.get("warnings", []),
            "errors":      verification.get("errors", []),
        })
        status_icon = "✓" if verification.get("status") == "Pass" else "✗"
        print(f"  {status_icon} {verification.get('status')} | "
              f"通過 {len(verification.get('passed_checkpoints', []))} / "
              f"失敗 {len(verification.get('failed_checkpoints', []))} 個查核點")

    out_path = OUTPUT_DIR / "agent3_output.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(agent3_output, f, ensure_ascii=False, indent=2)
    print(f"\n✓ Agent3 輸出已儲存：{out_path}")
    return agent3_output


# ════════════════════════════════════════════════════════════════════
# Pipeline Report：完整中間產出彙整（供前端開發參考）
# ════════════════════════════════════════════════════════════════════

def generate_pipeline_report(agent1_output: dict,
                              agent2_output: list[dict],
                              agent3_output: list[dict]) -> dict:
    """
    將三個 Agent 的完整中間產出彙整為一份 pipeline_report.json。

    結構：
    {
      "meta": { 執行時間、公司、來源檔案 },
      "agent1": {
        "page_locations": { 各指標對應的 PDF 頁碼 },
        "pdf_extracted":  { 各指標 Layer1+Layer2 抽取結果 },
        "csv_fact_db":    { 供 Agent2 使用的事實資料庫 },
        "compliance_facts": { 供 Agent3 驗證的數值 }
      },
      "agent2": [
        { indicator, metric_code, shadow_query,
          retrieved_style_source, retrieved_style_text,
          ground_truth_facts, generated_text }
      ],
      "agent3": [
        { indicator, metric_code, status,
          passed_checkpoints, failed_checkpoints, errors }
      ]
    }
    """
    # ── Agent1 整理 ──────────────────────────────────────────────────
    pdf_stage2 = agent1_output.get("pdf_stage2", {})

    # 從 pdf_stage2 裡取出各指標的抽取結果，並整理出來源頁碼列表
    pdf_extracted  = {}
    page_locations = {}
    for indicator, ind_data in pdf_stage2.items():
        if not isinstance(ind_data, dict):
            continue
        layer1 = ind_data.get("layer1", {})
        layer2 = ind_data.get("layer2", {})
        pdf_extracted[indicator] = {"layer1": layer1, "layer2": layer2}
        # 收集所有 source_page 作為頁碼摘要
        pages = set()
        for field_data in layer1.values():
            if isinstance(field_data, dict) and "source_page" in field_data:
                pages.add(field_data["source_page"])
        for field_data in layer2.values():
            if isinstance(field_data, dict) and "source_page" in field_data:
                pages.add(field_data["source_page"])
        page_locations[indicator] = sorted(p for p in pages if p is not None)

    # ── Agent2 整理 ──────────────────────────────────────────────────
    agent2_summary = []
    for rec in agent2_output:
        agent2_summary.append({
            "indicator":              rec["indicator"],
            "metric_code":            rec["metric_code"],
            "topic":                  rec["topic"],
            "shadow_query":           rec.get("shadow_query"),
            "retrieved_style_source": rec.get("retrieved_style_source"),
            "retrieved_style_text":   rec.get("retrieved_style_text"),
            "ground_truth_facts":     rec.get("ground_truth_facts", {}),
            "generated_text":         rec["generated_text"],
        })

    # ── Agent3 整理 ──────────────────────────────────────────────────
    agent3_summary = []
    for rec in agent3_output:
        agent3_summary.append({
            "indicator":          rec["indicator"],
            "metric_code":        rec["metric_code"],
            "status":             rec["status"],
            "passed_checkpoints": rec.get("passed_checkpoints", rec.get("passed", [])),
            "failed_checkpoints": rec.get("failed_checkpoints", rec.get("failed", [])),
            "warnings":           rec.get("warnings", []),
            "errors":             rec.get("errors", []),
        })

    report = {
        "meta": {
            "generated_at":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "company_id":     agent1_output["company_id"],
            "company_name":   agent1_output["company_name"],
            "industry":       agent1_output["industry"],
            "source_pdf":     agent1_output["source_pdf"],
            "source_csv":     agent1_output["source_csv"],
            "demo_indicators": DEMO_INDICATORS,
            "sasb_codes": [
                code
                for ind in DEMO_INDICATORS
                for code in (
                    [INDICATOR_META[ind]["sasb_primary"]]
                    + ([INDICATOR_META[ind]["sasb_strategy"]]
                       if INDICATOR_META[ind]["sasb_strategy"] else [])
                )
            ],
        },
        "agent1": {
            "description":      "定位與擷取層：PDF 頁面定位 + 內容抽取 + CSV 事實資料解析",
            "page_locations":   page_locations,
            "pdf_extracted":    pdf_extracted,
            "csv_fact_db":      agent1_output.get("fact_db", {}),
            "compliance_facts": agent1_output.get("compliance_facts", {}),
        },
        "agent2": {
            "description": "多代理生成層：Shadow Query → Style 檢索 → 報告段落生成",
            "records":     agent2_summary,
        },
        "agent3": {
            "description": "合規驗證層：[T] 完整性 / [G] 正確性 / [H] 幻覺偵測",
            "records":     agent3_summary,
            "overall_pass": all(r["status"] == "Pass" for r in agent3_summary),
        },
    }

    out_path = OUTPUT_DIR / "pipeline_report.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n✓ Pipeline 完整報告已儲存：{out_path}")
    return report


# ════════════════════════════════════════════════════════════════════
# 主程式
# ════════════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(description="ESG 報告生成完整 Pipeline")
    parser.add_argument("--pdf",          required=True,  help="輸入 PDF 路徑")
    parser.add_argument("--csv",          required=True,  help="輸入 CSV 路徑（TWSE ESG 平台格式）")
    parser.add_argument("--company_id",   required=True,  help="公司代碼（如 TSMC）")
    parser.add_argument("--company_name", required=True,  help="公司名稱（如 台積電）")
    parser.add_argument("--model",        default="claude-sonnet-4-6",
                        help="Agent1 使用的 LLM 模型（預設 claude-sonnet-4-6）")
    parser.add_argument("--skip_agent1",  action="store_true",
                        help="跳過 Agent1，直接讀取已有的 output/agent1_output.json")
    args = parser.parse_args()

    # Agent 1
    if args.skip_agent1:
        agent1_path = OUTPUT_DIR / "agent1_output.json"
        print(f"[跳過 Agent1] 讀取：{agent1_path}")
        with open(agent1_path, encoding="utf-8") as f:
            agent1_output = json.load(f)
    else:
        agent1_output = run_agent1(
            pdf_path=args.pdf,
            csv_path=args.csv,
            company_id=args.company_id,
            company_name=args.company_name,
            model=args.model,
        )

    # Agent 2
    agent2_output = run_agent2(agent1_output)

    # Agent 3
    agent3_output = run_agent3(agent2_output, agent1_output)

    # Pipeline Report（完整中間產出）
    generate_pipeline_report(agent1_output, agent2_output, agent3_output)

    # 最終摘要
    print("\n" + "="*60)
    print("[ 完成 ] Pipeline 執行結果摘要")
    print("="*60)
    for item in agent3_output:
        icon = "✓" if item["status"] == "Pass" else "✗"
        print(f"  {icon} {item['indicator']} ({item['metric_code']}): {item['status']}")
    print(f"\n輸出檔案位於：{OUTPUT_DIR}/")


if __name__ == "__main__":
    main()
