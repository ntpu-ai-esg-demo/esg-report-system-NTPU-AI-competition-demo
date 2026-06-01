import pandas as pd
import json
import sys
from pathlib import Path
from typing import Dict, Any

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import DATA_DIR, FACT_DATA_PATH, COMPANY_CSV_FILES, COMPANY_SECTORS


class DataLoader:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = data_dir

    def process_single_csv(self, csv_filename: str, company_name: str) -> Dict[str, Any]:
        file_path = self.data_dir / csv_filename
        if not file_path.exists():
            print(f"  [WARNING] 找不到 CSV 檔案，跳過: {file_path}")
            return {}

        print(f"正在讀取: {file_path}")
        col_names = ["類型", "議題", "指標", "數據", "資料邊界", "確信機構", "確信標準", "確信範圍", "保證等級"]
        df = pd.read_csv(file_path, names=col_names, header=0, index_col=False)
        df = df.fillna("null")

        company_data = {}
        for topic, group in df.groupby("議題"):
            print(f"  -> 議題: {topic} ({len(group)} 個指標)")
            topic_dict = {}
            for _, row in group.iterrows():
                indicator = str(row["指標"]).strip()
                value = str(row["數據"]).strip()
                if value.lower() in ["null", "", "nan", "none"]:
                    value = None
                topic_dict[indicator] = value
            company_data[topic] = topic_dict

        return {company_name: company_data}

    def build_fact_database(
        self,
        companies: list = None,
        output_path: Path = FACT_DATA_PATH,
    ) -> Dict[str, Any]:
        """
        建置事實資料庫。

        Parameters
        ----------
        companies : list, optional
            要處理的公司英文名稱清單（需對應 COMPANY_CSV_FILES 的 key）。
            若為 None，則處理 COMPANY_CSV_FILES 中所有有對應 CSV 的公司。
        """
        if companies is None:
            companies = list(COMPANY_CSV_FILES.keys())

        fact_database = {}
        skipped = []

        for company_name in companies:
            csv_filename = COMPANY_CSV_FILES.get(company_name)
            if csv_filename is None:
                print(f"[WARNING] {company_name} 沒有設定 CSV 檔案，跳過")
                skipped.append(company_name)
                continue

            print(f"\n--- 提取事實數據: {company_name} ({COMPANY_SECTORS.get(company_name, '?')}) ---")
            result = self.process_single_csv(csv_filename, company_name)
            if result:
                fact_database.update(result)
            else:
                skipped.append(company_name)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(fact_database, f, ensure_ascii=False, indent=4)

        print(f"\nFact Database 建置完成！已儲存至: {output_path}")
        if skipped:
            print(f"[WARNING] 以下公司因缺少 CSV 而跳過: {skipped}")
            print("  請從證交所 esggenplus 下載對應 CSV 後放入 data/ 資料夾再重新執行。")
        return fact_database


if __name__ == "__main__":
    loader = DataLoader()

    # 預設處理全部 15 間公司（無 CSV 的會自動跳過並提示）
    loader.build_fact_database()
