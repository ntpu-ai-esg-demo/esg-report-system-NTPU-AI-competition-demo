import pandas as pd
import json
import sys
from pathlib import Path
from typing import Dict, Any

# 動態將專案根目錄加入系統路徑
project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import DATA_DIR, FACT_DATA_PATH

class DataLoader:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = data_dir

    def process_single_csv(self, csv_filename: str, company_name: str) -> Dict[str, Any]:
        file_path = self.data_dir / csv_filename
        print(f"正在讀取檔案: {file_path}")
        
        # 💡【關鍵修正】：強制給定 9 個欄位名稱，解決原始 CSV 標題與資料數量不符的「錯位」問題
        col_names = ["類型", "議題", "指標", "數據", "資料邊界", "確信機構", "確信標準", "確信範圍", "保證等級"]
        
        # 使用 names 強制對齊，header=0 代表忽略原本錯誤的標題列，index_col=False 防止欄位被當成索引
        df = pd.read_csv(file_path, names=col_names, header=0, index_col=False)
        df = df.fillna("null")

        company_data = {}

        # 依據「議題」進行分組 (Topic-based Cluster)
        for topic, group in df.groupby("議題"):
            print(f"  -> 正在處理議題: {topic} (共 {len(group)} 個指標)")
            topic_dict = {}
            for _, row in group.iterrows():
                indicator = str(row["指標"]).strip()
                value = str(row["數據"]).strip()

                if value.lower() in ["null", "", "nan", "none"]:
                    value = None
                
                # 正確將指標設為 Key，數值設為 Value
                topic_dict[indicator] = value

            company_data[topic] = topic_dict

        return {company_name: company_data}

    def build_fact_database(self, file_mapping: Dict[str, str], output_path: Path = FACT_DATA_PATH) -> Dict[str, Any]:
        fact_database = {}

        for company_name, csv_filename in file_mapping.items():
            print(f"\n開始提取事實數據: {company_name} ...")
            company_dict = self.process_single_csv(csv_filename, company_name)
            fact_database.update(company_dict)

        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(fact_database, f, ensure_ascii=False, indent=4)

        print(f"\n Fact Database 建置完成！已儲存至: {output_path}")
        return fact_database

if __name__ == "__main__":
    loader = DataLoader()
    
    target_companies = {
        "GlobalWafers": "01_6488_環球晶_GlobalWafers_esggenplus_2024.csv",
        "TSMC": "02_2330_台積電_TSMC_esggenplus_2024.csv",
        "UMC": "03_2303_聯電_UMC_esggenplus_2024.csv",
        "Powerchip": "04_6770_力積電_Powerchip_esggenplus_2024.csv",
        "VIS": "05_5347_世界_VIS_esggenplus_2024.csv",
        "Nanya": "06_2408_南亞科_Nanya Tech.csv",
        "ASE": "07_3711_日月光投控_ASE_esggenplus_2024.csv",
        "KYEC": "08_2449_京元電子_KYEC_esggenplus_2024.csv",
        "MediaTek": "09_2454_聯發科_MediaTek_esggenplus_2024.csv",
        "Realtek": "10_2379_瑞昱_Realtek_esggenplus_2024.csv"
    }
    
    loader.build_fact_database(target_companies)