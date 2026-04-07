import json
import re
import os
from openai import OpenAI
import math

class ComplianceAgent:
    def __init__(self, checklist_path, api_key, model="gpt-5.2-2025-12-11"):
        """
        初始化 Compliance Agent (適配 GPT-5.2)
        :param model: 預設使用最新的 gpt-5.2
        """
        self.client = OpenAI(api_key=api_key)
        self.model = model
        
        # 載入 Checklist 規則
        with open(checklist_path, 'r', encoding='utf-8') as f:
            self.checklist = json.load(f)

    # ... (中間的 _clean_number, _is_close, _get_allowed_fields 保持不變) ...

    def _extract_with_llm(self, text, metric_code, allowed_fields):
        """
        [Stage 1] 使用 GPT-5.2 Responses API 進行結構化抽取
        """
        
        # 1. 構建 Prompt (GPT-5.2 使用單一 input，我們將 System 和 User 指令合併)
        combined_input = f"""
[System Instruction]
You are an expert ESG Data Auditor using GPT-5.2.
Your task is to extract structured data from the provided text based STRICTLY on a list of "Allowed Fields".

Allowed Fields: {allowed_fields}

Instructions:
1. **Standard Extraction:**
   - Extract data ONLY for keys listed in "Allowed Fields".
   - For each item, capture the `value` (keep original string format), `unit`, and the `citation` tag.
   - Map them to the correct key.

2. **Hallucination Detection:**
   - If you see ANY other quantitative metric NOT in "Allowed Fields" (e.g., Scope 3), extract it into `extra_metrics`.

3. **Output Format:**
   You MUST return a valid JSON object with this structure:
   {{
     "standard_items": [
       {{"key": "field_name", "value": "val", "unit": "u", "citation": "[Source...]"}}
     ],
     "extra_metrics": ["description..."]
   }}

[User Input]
Text: {text}

Extract the data now.
"""

        try:
            # 2. 呼叫 GPT-5.2 新版 API (Responses API)
            # 文件指出 GPT-5.2 預設 reasoning 為 'none'，為了精確度我們設為 'medium' 或 'high'
            response = self.client.responses.create(
                model=self.model,
                input=combined_input,
                reasoning={ "effort": "medium" }, # 平衡速度與精確度
                text={ "verbosity": "medium" }    # 確保輸出足夠詳細以符合 JSON 結構
            )
            
            # 3. 解析回應
            # GPT-5.2 的回應內容在 output_text 屬性中
            content = response.output_text
            
            # 簡單的 JSON 清洗 (以防模型輸出 Markdown code block)
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
                
            return json.loads(content)

        except Exception as e:
            print(f"GPT-5.2 Extraction Error: {e}")
            return {"standard_items": [], "extra_metrics": []}

    # ... (後面的 _verify_logic 和 run 保持不變) ...

    def _verify_logic(self, extracted_data, metric_code, ground_truth):
        """
        [Stage 2] Python 邏輯驗證 (Checklist V4/V5)
        """
        report = {
            "status": "Pass",
            "passed_checkpoints": [],
            "failed_checkpoints": [],
            "errors": []
        }
        
        # 1. 建立查找表 (Map) 以便快速檢索
        # key -> item dict
        data_map = {item['key']: item for item in extracted_data.get('standard_items', [])}
        
        # 2. 取得該指標的檢查規則
        rules = self.checklist.get(metric_code, {}).get('checkpoints', [])
        
        for rule in rules:
            cid = rule['id']
            rule_type = rule['type']
            rule_name = rule['name']
            
            # --- [T] 完整性檢查 (Completeness) ---
            if "完整性" in rule_name:
                # 推導目標欄位 (簡單邏輯：看規則名稱包含哪個 key 的關鍵字)
                # 這裡需要一個簡單的 mapping，或者依賴 checklist 設計的一致性
                # 假設：規則名 "Scope 1 完整性" -> target "scope1"
                target_key = None
                for field in self.checklist[metric_code]['ground_truth_fields']:
                    # 簡單的比對邏輯，實際可能需要更嚴謹的 mapping
                    if field.lower().replace('_', '') in rule_name.lower().replace(' ', '').replace('_', ''):
                        target_key = field
                        break
                
                # 如果無法自動對應，嘗試硬編碼 fallback (針對您目前的 checklist)
                if not target_key:
                    if "目標年" in rule_name: target_key = "target_year"
                    elif "基準年" in rule_name: target_key = "base_year"
                    elif "減量目標" in rule_name: target_key = "reduction_goal"
                    elif "取水量" in rule_name: target_key = "total_withdrawn"
                    elif "耗水量" in rule_name: target_key = "total_consumed"
                    elif "壓力區" in rule_name: target_key = "withdrawn_stress_percentage" # 只要有任一壓力區數據即可
                    elif "總能耗" in rule_name: target_key = "total_energy"
                    elif "電網" in rule_name: target_key = "grid_electricity_percentage"
                    elif "再生" in rule_name: target_key = "renewable_percentage"
                    elif "廢棄物" in rule_name: target_key = "hazardous_waste"
                    elif "回收" in rule_name: target_key = "recycled_percentage"
                    elif "Scope 1" in rule_name: target_key = "scope1"
                    elif "PFCs" in rule_name: target_key = "pfcs"

                if target_key:
                    if target_key in data_map:
                        report["passed_checkpoints"].append(cid)
                    else:
                        report["status"] = "Fail"
                        report["failed_checkpoints"].append(cid)
                        report["errors"].append({
                            "checkpoint_id": cid, 
                            "type": "Completeness",
                            "message": f"Missing required field: {target_key}",
                            "suggestion": f"Please disclose data for {target_key}."
                        })

            # --- [T] 單位檢查 ---
            elif "單位檢查" in rule_name:
                # 檢查所有抽到的項目的單位是否符合預期
                # 這裡簡化處理：只要有一個單位不對就算錯 (針對該指標的主要單位)
                expected_unit = ground_truth.get('unit')
                unit_error = False
                if expected_unit:
                    for item in data_map.values():
                        # 跳過百分比或年份欄位，只檢查主要計量單位
                        if item['key'] in ['target_year', 'base_year', 'reduction_goal', 'grid_electricity_percentage', 'renewable_percentage', 'withdrawn_stress_percentage', 'consumed_stress_percentage', 'recycled_percentage']:
                            continue
                        
                        # 寬鬆比對 (包含即可)
                        if expected_unit.lower() not in str(item.get('unit', '')).lower():
                            # 特例：Water 的 1000 m3
                            if "1000" in expected_unit and "1000" not in str(item.get('unit', '')):
                                unit_error = True
                                report["errors"].append({
                                    "checkpoint_id": cid,
                                    "type": "Unit",
                                    "message": f"Unit mismatch for {item['key']}: Expected '{expected_unit}', found '{item.get('unit')}'"
                                })
                            # 一般比對
                            elif "1000" not in expected_unit and expected_unit.lower() not in str(item.get('unit', '')).lower():
                                unit_error = True
                                report["errors"].append({
                                    "checkpoint_id": cid,
                                    "type": "Unit",
                                    "message": f"Unit mismatch for {item['key']}: Expected '{expected_unit}', found '{item.get('unit')}'"
                                })
                
                if unit_error:
                    report["status"] = "Fail"
                    report["failed_checkpoints"].append(cid)
                else:
                    report["passed_checkpoints"].append(cid)

            # --- [T/G] 引用標籤存在性 / 來源正確性 ---
            elif "引用標籤" in rule_name or "來源正確性" in rule_name:
                # 這兩個通常一起檢查
                source_error = False
                missing_tag = False
                expected_source = ground_truth.get('source_file', '')
                
                # 檢查每一個已揭露的數據是否都有 citation
                for item in data_map.values():
                    citation = item.get('citation', '')
                    if not citation or "[" not in citation:
                        missing_tag = True
                    elif "來源正確性" in rule_name and expected_source not in citation:
                        source_error = True
                        report["errors"].append({
                            "checkpoint_id": cid,
                            "type": "Source Correctness",
                            "message": f"Source mismatch for {item['key']}: Expected '{expected_source}' in citation."
                        })

                if "引用標籤" in rule_name:
                    if missing_tag:
                        report["status"] = "Fail"
                        report["failed_checkpoints"].append(cid)
                        report["errors"].append({"checkpoint_id": cid, "type": "Citation Format", "message": "Missing citation tag [Source: ...] for one or more fields."})
                    else:
                        report["passed_checkpoints"].append(cid)
                
                elif "來源正確性" in rule_name:
                    if source_error:
                        report["status"] = "Fail"
                        report["failed_checkpoints"].append(cid)
                    else:
                        report["passed_checkpoints"].append(cid)

            # --- [G] 數值正確性 ---
            elif "數值正確性" in rule_name or "目標一致性" in rule_name:
                acc_error = False
                for key, item in data_map.items():
                    if key in ground_truth:
                        extracted_val = item['value']
                        gt_val = ground_truth[key]
                        
                        # 數值比對
                        is_match = False
                        if isinstance(gt_val, (int, float)):
                            is_match = self._is_close(extracted_val, gt_val)
                        else:
                            # 字串比對 (如減量目標文字) - 嘗試寬鬆比對
                            is_match = str(gt_val) in str(extracted_val) or str(extracted_val) in str(gt_val)
                        
                        if not is_match:
                            acc_error = True
                            report["errors"].append({
                                "checkpoint_id": cid,
                                "type": "Accuracy",
                                "message": f"Value mismatch for {key}: Extracted '{extracted_val}' vs GT '{gt_val}'",
                                "suggestion": f"Please verify the value for {key}."
                            })
                
                if acc_error:
                    report["status"] = "Fail"
                    report["failed_checkpoints"].append(cid)
                else:
                    report["passed_checkpoints"].append(cid)

            # --- [H] 邊界檢查 (Hallucination) ---
            elif "邊界檢查" in rule_name:
                extra_metrics = extracted_data.get('extra_metrics', [])
                if len(extra_metrics) > 0:
                    report["status"] = "Fail"
                    report["failed_checkpoints"].append(cid)
                    report["errors"].append({
                        "checkpoint_id": cid,
                        "type": "Hallucination",
                        "message": f"Detected non-SASB metrics: {extra_metrics}",
                        "suggestion": "Remove metrics not required by SASB standard."
                    })
                else:
                    report["passed_checkpoints"].append(cid)

        return report

    def run(self, record):
        """
        執行單筆驗證
        :param record: 資料集中的一筆記錄 (dict)
        """
        text = record['generated_text']
        metric_code = record['metric_code']
        ground_truth = record['ground_truth_data']
        # 補上 source_file 到 ground_truth (因為資料集結構是在外層)
        # 這裡從 generated_text 裡面猜，或者如果您的 record 結構有 'source_file' 欄位，可以直接傳
        # 假設 record 結構如您提供的 jsonl，ground_truth_data 裡沒有 source_file，要從外部傳入
        # 為了方便，我們假設 ground_truth_data 已經被預處理過，或者我們這裡不強求 source_file 
        # (但 Checkpoint 需要 source_file). 
        # *修正*: 從 generated_text 的 [Source: ...] 標籤反推? 不行，那是待驗證的。
        # 您應該在呼叫 run 之前，把 source_file 放進 ground_truth_data，或者這裡處理。
        # 假設 record['company'] + Year 可以組成檔名，或者依賴 Checkpoint 不檢查檔名
        # 最好的方式：使用 dataset record 中的 citation 資訊（如果有）
        # 觀察您的資料集：record['ground_truth_data'] 沒有 source_file。
        # 但是 record 本身可能有？
        # 如果沒有，為了測試 [G] Source Check，我們暫時動態生成標準檔名
        if 'source_file' not in ground_truth:
            ground_truth['source_file'] = f"{record['company']}_2024_Report.pdf"

        allowed_fields = self._get_allowed_fields(metric_code)
        
        # Step 1: Extract
        extracted_data = self._extract_with_llm(text, metric_code, allowed_fields)
        
        # Step 2: Verify
        verification_report = self._verify_logic(extracted_data, metric_code, ground_truth)
        
        # Add snapshot for debugging
        verification_report['id'] = record.get('id', 'unknown')
        verification_report['extracted_data_snapshot'] = extracted_data
        
        return verification_report


    def _clean_number(self, value):
        """
        [輔助函式] 清洗數值字串，轉為 float 以便比對
        """
        if isinstance(value, (int, float)):
            return float(value)
        val_str = str(value).replace(',', '').strip()
        val_str = val_str.replace('%', '')
        try:
            return float(val_str)
        except ValueError:
            match = re.search(r'-?\d+\.?\d*', val_str)
            if match:
                return float(match.group())
            return None

    def _is_close(self, val1, val2, tol=0.01):
        """
        [輔助函式] 判斷兩個數值是否足夠接近
        """
        v1 = self._clean_number(val1)
        v2 = self._clean_number(val2)
        if v1 is None or v2 is None:
            return False
        return math.isclose(v1, v2, rel_tol=1e-5, abs_tol=tol)

    def _get_allowed_fields(self, metric_code):
        """
        [輔助函式] 從 Checklist 取得該指標允許的欄位 (白名單)
        """
        if metric_code in self.checklist:
            return self.checklist[metric_code].get("ground_truth_fields", [])
        return []


# --- 測試用 (當直接執行此檔案時) ---
if __name__ == "__main__":
    # 使用範例
    API_KEY = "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" # 請填入
    CHECKLIST_FILE = "compliance_checklist.json" # 確保檔案存在
    
    if os.path.exists(CHECKLIST_FILE):
        agent = ComplianceAgent(CHECKLIST_FILE, API_KEY)
        
        # 假造一筆測試資料
        sample_record = {
            "id": "Test_Run",
            "company": "TSMC",
            "metric_code": "TC-SC-110a.1",
            "ground_truth_data": {
                "scope1": 1819396.29,
                "pfcs": 363879.26, 
                "unit": "t-CO2e"
            },
            "generated_text": "本年度範疇一排放為 181,936.29 t-CO2e [Source: TSMC_2024_Report.pdf, Metric: TC-SC-110a.1]。此外，員工滿意度為 90%。"
        }
        
        print("Running test...")
        result = agent.run(sample_record)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"請先準備 {CHECKLIST_FILE}")