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
