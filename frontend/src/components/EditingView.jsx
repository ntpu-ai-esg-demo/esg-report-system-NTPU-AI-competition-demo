import { useState, useRef } from 'react'
import './EditingView.css'

// ── Text-file helpers ──────────────────────────────────────────────────────

function buildTxtContent(records) {
  return records
    .map((r) => `=== ${r.indicator} — ${r.metric_code} ===\n${r.generated_text}`)
    .join('\n\n')
}

function parseTxtContent(text, records) {
  // Split on lines that start a new block header
  const blocks = text.split(/\n(?===)/g)
  const parsed = {}

  for (const block of blocks) {
    const firstLine = block.split('\n')[0]
    // Extract metric_code: everything between " — " and " ==="
    const match = firstLine.match(/===\s+.+?\s+—\s+(.+?)\s+===/)
    if (!match) continue
    const metricCode = match[1].trim()
    // Content is everything after the first line
    const content = block.slice(firstLine.length).replace(/^\n/, '').trimEnd()
    parsed[metricCode] = content
  }

  // Apply parsed values to records; unmatched records keep original text
  return records.map((r) =>
    r.metric_code in parsed
      ? { ...r, generated_text: parsed[r.metric_code] }
      : r
  )
}

// ── EditingView ────────────────────────────────────────────────────────────

export default function EditingView({ records, onRecordsChange, onRunCompliance, companyContext, skipWarning = false }) {
  const [editingEnabled, setEditingEnabled]       = useState(skipWarning)
  const [showCompliancePanel, setShowCompliancePanel] = useState(false)
  const [uploadedRecords, setUploadedRecords]     = useState(null)
  const [uploadedFileName, setUploadedFileName]   = useState('')
  const [complianceSource, setComplianceSource]   = useState('current') // 'current' | 'uploaded'

  const txtInputRef = useRef(null)

  // ── Handlers ──────────────────────────────────────────────────────────────

  function handleTextChange(idx, value) {
    onRecordsChange(records.map((r, i) => (i === idx ? { ...r, generated_text: value } : r)))
  }

  function handleDownload() {
    const content = buildTxtContent(records)
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${companyContext.id || 'esg'}_generated.txt`
    a.click()
    URL.revokeObjectURL(url)
  }

  function handleTxtUpload(e) {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = (ev) => {
      const parsed = parseTxtContent(ev.target.result, records)
      setUploadedRecords(parsed)
      setUploadedFileName(file.name)
      setComplianceSource('uploaded')
    }
    reader.readAsText(file, 'utf-8')
    e.target.value = ''
  }

  function handleConfirmCompliance() {
    const source = complianceSource === 'uploaded' && uploadedRecords
      ? uploadedRecords
      : records
    onRunCompliance(source.map((r) => ({ metric_code: r.metric_code, generated_text: r.generated_text })))
    setShowCompliancePanel(false)
  }

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <section className="section-card editing-section">

      {/* Header */}
      <div className="editing-header">
        <h2 className="editing-header__title">確認生成內容</h2>
        <p className="editing-header__desc">
          檢閱 AI 生成的 ESG 報告段落，可下載文字稿或直接進行合規驗證。
        </p>
      </div>

      {/* Warning banner — shown before editing is enabled */}
      {!editingEnabled && (
        <div className="editing-warning" role="alert">
          <span className="editing-warning__icon">⚠</span>
          <span className="editing-warning__text">
            對內容的修改將覆蓋 AI 原始生成結果。若希望保留原始版本，請先下載文字檔。
          </span>
          <div className="editing-warning__actions">
            <button
              className="btn btn--primary btn--sm"
              onClick={() => setEditingEnabled(true)}
            >
              繼續編輯
            </button>
          </div>
        </div>
      )}

      {/* Record cards */}
      <div className="editing-records">
        {records.map((record, idx) => (
          <div key={`${record.indicator}-${record.metric_code}`} className="editing-card">
            <div className="editing-card__header">
              <span className="indicator-tag">{record.indicator}</span>
              <span className="metric-code">{record.metric_code}</span>
              <span className="editing-card__topic">{record.topic}</span>
              {!editingEnabled && (
                <span className="editing-card__lock" aria-hidden="true" title="唯讀模式">🔒</span>
              )}
            </div>
            <textarea
              className="editing-card__textarea"
              value={record.generated_text}
              readOnly={!editingEnabled}
              onChange={(e) => handleTextChange(idx, e.target.value)}
              rows={8}
            />
          </div>
        ))}
      </div>

      {/* Action bar */}
      <div className="editing-actions">
        <button className="btn btn--secondary" onClick={handleDownload}>
          下載文字檔
        </button>
        <button
          className="btn btn--primary"
          onClick={() => setShowCompliancePanel(true)}
          disabled={showCompliancePanel}
        >
          進行合規驗證
        </button>
      </div>

      {/* Compliance confirmation panel */}
      {showCompliancePanel && (
        <div className="compliance-panel">
          <p className="compliance-panel__title">請選擇要送出驗證的內容來源：</p>

          <label className="compliance-panel__option">
            <input
              type="radio"
              name="compliance-source"
              value="current"
              checked={complianceSource === 'current'}
              onChange={() => setComplianceSource('current')}
            />
            <span>使用目前編輯內容</span>
          </label>

          <label className="compliance-panel__option">
            <input
              type="radio"
              name="compliance-source"
              value="uploaded"
              checked={complianceSource === 'uploaded'}
              onChange={() => setComplianceSource('uploaded')}
            />
            <span>上傳文字檔</span>
          </label>

          {complianceSource === 'uploaded' && (
            <div className="compliance-panel__upload-section">
              <p className="compliance-panel__format-hint">
                預期格式與「下載文字檔」輸出相同（<code>=== E1 — TC-SC-110a.1 ===</code> 段落內容）。
                尚未下載？
                <button
                  type="button"
                  className="compliance-panel__download-link"
                  onClick={handleDownload}
                >
                  立即下載
                </button>
              </p>
              <div className="compliance-panel__upload">
                <button
                  type="button"
                  className="btn btn--secondary btn--sm"
                  onClick={() => txtInputRef.current?.click()}
                >
                  選擇 .txt 檔案
                </button>
                {uploadedFileName && (
                  <span className="compliance-panel__filename">{uploadedFileName}</span>
                )}
                <input
                  ref={txtInputRef}
                  type="file"
                  accept=".txt"
                  className="file-input-hidden"
                  onChange={handleTxtUpload}
                />
              </div>
            </div>
          )}

          <div className="compliance-panel__footer">
            <button
              className="btn btn--secondary"
              onClick={() => {
                setShowCompliancePanel(false)
                setUploadedRecords(null)
                setUploadedFileName('')
                setComplianceSource('current')
              }}
            >
              取消
            </button>
            <button
              className="btn btn--primary"
              onClick={handleConfirmCompliance}
              disabled={complianceSource === 'uploaded' && !uploadedRecords}
            >
              確認送出
            </button>
          </div>
        </div>
      )}

    </section>
  )
}
