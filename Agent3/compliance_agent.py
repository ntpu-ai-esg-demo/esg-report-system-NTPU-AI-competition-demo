import json
import re
import os
import anthropic
import math

class ComplianceAgent:

    UNIT_SYNONYMS = {
        "t-co2e": ["公噸co₂當量", "公噸co2當量", "tco2e", "公噸二氧化碳當量", "mt co2e", "公噸 co2e"],
        "gj":     ["gigajoule", "十億焦耳"],
        "1000 m3":["千立方公尺", "千m³", "千立方米", "1,000 m3", "thousand m3", "thousand cubic metre"],
    }

    MAX_EXTRA_METRICS = 2

    def __init__(self, checklist_path, api_key=None, model="claude-sonnet-4-6"):
        """
        初始化 Compliance Agent
        :param api_key: Anthropic API Key（預設從環境變數 ANTHROPIC_API_KEY 讀取）
        :param model: 預設使用 claude-sonnet-4-6
        """
        key = api_key or os.getenv("ANTHROPIC_API_KEY", "")
        self.client = anthropic.Anthropic(api_key=key)
        self.model = model

        # 載入 Checklist 規則
        with open(checklist_path, 'r', encoding='utf-8') as f:
            self.checklist = json.load(f)

    def _unit_is_acceptable(self, expected_unit: str, actual_unit: str) -> bool:
        """[輔助函式] 判斷實際單位是否符合預期，支援中英文同義詞。"""
        actual_lower = str(actual_unit).lower()
        # 1. 原本的 case-insensitive substring match
        if expected_unit.lower() in actual_lower:
            return True
        # 2. 同義詞查找
        for key, synonyms in self.UNIT_SYNONYMS.items():
            if key in expected_unit.lower():
                return any(s in actual_lower for s in synonyms)
        return False

    def _extract_with_llm(self, text, metric_code, allowed_fields):
        """[Stage 1] 使用 LLM 從生成文字中結構化抽取數值，並偵測幻覺指標。"""
        system_prompt = (
            "You are an expert ESG Data Auditor. "
            "Extract structured data from the provided text based STRICTLY on the Allowed Fields. "
            "Return ONLY valid JSON, no markdown."
        )
        user_prompt = f"""Allowed Fields: {allowed_fields}

Instructions:
1. Extract data ONLY for keys listed in Allowed Fields.
   For each item capture: key, value (original string), unit, citation tag.
2. Put into extra_metrics ONLY quantitative metrics that are DISTINCT DATA FIELDS not in Allowed Fields.
   Do NOT include in extra_metrics:
   - Narrative descriptions or strategy statements
   - Performance-against-target percentages that describe Allowed Fields
   - Year-over-year comparisons of Allowed Fields
   - Supporting context or background information

Output format:
{{
  "standard_items": [
    {{"key": "field_name", "value": "val", "unit": "u", "citation": "[Source...]"}}
  ],
  "extra_metrics": ["description..."]
}}

Text:
{text}"""

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=1024,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                temperature=0,
            )
            content = response.content[0].text
            content = re.sub(r"^```(?:json)?\s*", "", content, flags=re.MULTILINE)
            content = re.sub(r"\s*```\s*$", "", content, flags=re.MULTILINE)
            return json.loads(content.strip())
        except Exception as e:
            print(f"LLM Extraction Error: {e}")
            return {"standard_items": [], "extra_metrics": []}

    def _verify_logic(self, extracted_data, metric_code, ground_truth):
        """
        [Stage 2] Python 邏輯驗證 (Checklist)
        """
        report = {
            "status": "Pass",
            "passed_checkpoints": [],
            "failed_checkpoints": [],
            "warnings": [],
            "errors": []
        }

        # 1. 建立查找表 (Map) 以便快速檢索
        # key -> item dict
        data_map = {item['key']: item for item in extracted_data.get('standard_items', [])}

        # 2. 取得該指標的檢查規則
        rules = self.checklist.get(metric_code, {}).get('checkpoints', [])
        optional_fields = self.checklist.get(metric_code, {}).get('optional_fields', [])

        for rule in rules:
            cid = rule['id']
            rule_type = rule['type']
            rule_name = rule['name']

            # --- [T] 完整性檢查 (Completeness) ---
            if "完整性" in rule_name:
                # 推導目標欄位 (簡單邏輯：看規則名稱包含哪個 key 的關鍵字)
                target_key = None
                for field in self.checklist[metric_code]['ground_truth_fields']:
                    if field.lower().replace('_', '') in rule_name.lower().replace(' ', '').replace('_', ''):
                        target_key = field
                        break

                # 如果無法自動對應，嘗試硬編碼 fallback
                if not target_key:
                    if "目標年" in rule_name: target_key = "target_year"
                    elif "基準年" in rule_name: target_key = "base_year"
                    elif "減量目標" in rule_name: target_key = "reduction_goal"
                    elif "取水量" in rule_name: target_key = "total_withdrawn"
                    elif "耗水量" in rule_name: target_key = "total_consumed"
                    elif "壓力區" in rule_name: target_key = "withdrawn_stress_percentage"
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
                    elif target_key in optional_fields:
                        # 選填欄位缺失 → 降級為 Warning，仍視為通過
                        report["passed_checkpoints"].append(cid)
                        report["warnings"].append({
                            "checkpoint_id": cid,
                            "type": "Completeness-Warning",
                            "message": f"選填欄位未揭露: {target_key}",
                            "suggestion": "建議補充此欄位以提升報告完整性。"
                        })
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
                expected_unit = ground_truth.get('unit')
                unit_error = False
                if expected_unit:
                    for item in data_map.values():
                        # 跳過百分比或年份欄位，只檢查主要計量單位
                        if item['key'] in ['target_year', 'base_year', 'reduction_goal',
                                           'grid_electricity_percentage', 'renewable_percentage',
                                           'withdrawn_stress_percentage', 'consumed_stress_percentage',
                                           'recycled_percentage']:
                            continue

                        if not self._unit_is_acceptable(expected_unit, item.get('unit', '')):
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
                source_error = False
                missing_tag = False
                expected_source = ground_truth.get('source_file', '')
                # 從來源檔名取出有意義的關鍵字（公司名、年份）
                source_keywords = [ground_truth.get('company', ''), '2024']

                for item in data_map.values():
                    citation = item.get('citation', '')
                    # 接受任何非空的引用格式（不強制要求括號）
                    if not citation or len(citation.strip()) < 5:
                        missing_tag = True
                    elif "來源正確性" in rule_name:
                        source_match = any(kw and kw in citation for kw in source_keywords)
                        if not source_match:
                            source_error = True
                            report["errors"].append({
                                "checkpoint_id": cid,
                                "type": "Source Correctness",
                                "message": f"Source mismatch for {item['key']}: Expected keywords {source_keywords} in citation, got '{citation}'"
                            })

                if "引用標籤" in rule_name:
                    if missing_tag:
                        report["status"] = "Fail"
                        report["failed_checkpoints"].append(cid)
                        report["errors"].append({
                            "checkpoint_id": cid,
                            "type": "Citation Format",
                            "message": "Missing citation tag for one or more fields."
                        })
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

                        is_match = False
                        if isinstance(gt_val, (int, float)):
                            is_match = self._is_close(extracted_val, gt_val)
                        else:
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
                if len(extra_metrics) == 0:
                    report["passed_checkpoints"].append(cid)
                elif len(extra_metrics) <= self.MAX_EXTRA_METRICS:
                    # 次要補充揭露 → 降級為 Warning，不設為 Fail
                    report["passed_checkpoints"].append(cid)
                    report["warnings"].append({
                        "checkpoint_id": cid,
                        "type": "Hallucination-Warning",
                        "message": f"偵測到 {len(extra_metrics)} 個次要補充揭露: {extra_metrics}",
                        "suggestion": "建議移除非 SASB 標準指標以符合最佳實務。"
                    })
                else:
                    report["status"] = "Fail"
                    report["failed_checkpoints"].append(cid)
                    report["errors"].append({
                        "checkpoint_id": cid,
                        "type": "Hallucination",
                        "message": f"偵測到過多幻覺指標（{len(extra_metrics)} 個）: {extra_metrics}",
                        "suggestion": "請移除非 SASB 標準的量化指標。"
                    })

        return report

    def run(self, record):
        """
        執行單筆驗證
        :param record: 資料集中的一筆記錄 (dict)
        """
        text = record['generated_text']
        metric_code = record['metric_code']
        ground_truth = record['ground_truth_data']
        ground_truth['company'] = record.get('company', '')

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
        """[輔助函式] 清洗數值字串，轉為 float 以便比對"""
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

    def _is_close(self, val1, val2, tol=0.1):
        """[輔助函式] 判斷兩個數值是否足夠接近（容差：0.1% 相對、±0.1 絕對）"""
        v1 = self._clean_number(val1)
        v2 = self._clean_number(val2)
        if v1 is None or v2 is None:
            return False
        return math.isclose(v1, v2, rel_tol=1e-3, abs_tol=tol)

    def _get_allowed_fields(self, metric_code):
        """[輔助函式] 從 Checklist 取得該指標允許的欄位 (白名單)"""
        if metric_code in self.checklist:
            return self.checklist[metric_code].get("ground_truth_fields", [])
        return []


# --- 測試用 (當直接執行此檔案時) ---
if __name__ == "__main__":
    _HERE = os.path.dirname(os.path.abspath(__file__))
    CHECKLIST_FILE = os.path.join(_HERE, "compliance_checklist.json")

    if os.path.exists(CHECKLIST_FILE):
        agent = ComplianceAgent(CHECKLIST_FILE)  # API key 從環境變數讀取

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
