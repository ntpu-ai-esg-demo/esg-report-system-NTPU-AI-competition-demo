// Shared translation maps used by ProgressView and App

export const STATUS_LABELS = {
  queued:                '排隊中',
  agent1_stage1_running: 'Agent1：定位指標頁面',
  agent1_stage2_running: 'Agent1：提取指標內容',
  agent2_running:        'Agent2：生成報告段落',
  agent3_running:        'Agent3：合規性驗證',
  agent2_completed:      '等待確認',
  completed:             '完成',
  failed:                '執行失敗',
}

export const STAGE_STATUS_LABELS = {
  pending: '等待中',
  running: '執行中',
  done:    '已完成',
  error:   '錯誤',
}

// Descriptions for each checkpoint ID — shown in the (i) tooltip
export const CHECKPOINT_DESCRIPTIONS = {
  // TC-SC-110a.1 GHG 排放
  'G1-1': '報告是否明確揭露範疇一（直接）溫室氣體排放量數值？',
  'G1-2': '報告是否明確揭露全氟化碳（PFCs）排放量數值？',
  'G1-3': '溫室氣體排放量的計量單位是否為公噸 CO₂ 當量（t-CO2e）？',
  'G1-4': '報告中的排放數值是否與原始資料（CSV）完全吻合？',
  'G1-5': '報告是否未自行添加 SASB 標準未要求的額外排放指標（例如範疇三排放）？',
  // TC-SC-110a.2 減量策略
  'S2-1': '報告是否揭露溫室氣體減量的目標年份？',
  'S2-2': '報告是否揭露計算減量幅度所用的基準年份？',
  'S2-3': '報告是否揭露具體的溫室氣體減量幅度或百分比目標？',
  'S2-4': '報告中的減量目標描述是否與原始資料一致？',
  'S2-5': '報告是否未自行添加 SASB 標準未要求的額外減碳承諾（例如再生能源採購目標）？',
  // TC-SC-130a.1 能源管理
  'E3-1': '報告是否揭露企業的能源總消耗量？',
  'E3-2': '報告是否揭露從外部電網購入的電力占能源消耗的百分比？',
  'E3-3': '報告是否揭露再生能源占能源消耗的百分比？',
  'E3-4': '能源消耗量的計量單位是否為 GJ（十億焦耳）？',
  'E3-5': '報告中的能源數值（總量、電網比例、再生能源比例）是否與原始資料完全吻合？',
  'E3-6': '報告是否未自行添加 SASB 標準未要求的額外能源數據（例如節能量或碳費）？',
  // TC-SC-140a.1 水資源管理
  'W4-1': '報告是否揭露企業的年度總取水量？',
  'W4-2': '報告是否揭露企業的年度總耗水量（蒸發、產品吸收等不回收的部分）？',
  'W4-3': '報告是否揭露位於高水壓力地區的取水或耗水比例？（此為選填項目，未揭露僅計為警告）',
  'W4-4': '水資源用量的計量單位是否為千立方公尺（1000 m³）？',
  'W4-5': '報告中的水資源數值是否與原始資料完全吻合？',
  'W4-6': '報告是否未自行添加 SASB 標準未要求的額外水資源指標（例如水質監測數據）？',
}

// Plain-language labels for technical field names — used to humanise error messages
export const FIELD_LABELS = {
  scope1:                       '範疇一排放量',
  pfcs:                         '全氟化碳（PFCs）排放量',
  target_year:                  '減量目標年',
  base_year:                    '基準年',
  reduction_goal:               '減量目標',
  total_withdrawn:              '總取水量',
  total_consumed:               '總耗水量',
  withdrawn_stress_percentage:  '高水壓力區域取水比例',
  consumed_stress_percentage:   '高水壓力區域耗水比例',
  total_energy:                 '能源總消耗量',
  grid_electricity_percentage:  '電網電力占比',
  renewable_percentage:         '再生能源占比',
  hazardous_waste:              '有害廢棄物量',
  recycled_percentage:          '回收比例',
}
