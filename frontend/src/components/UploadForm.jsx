import { useState, useRef } from 'react'
import './UploadForm.css'

const MODEL_OPTIONS = [
  {
    value:  'claude-sonnet-4-6',
    label:  'Claude Sonnet 4.6',
    desc:   '速度快、成本低，適合一般報告生成',
    badge:  '推薦',
    badgeType: 'recommended',
  },
  {
    value:  'claude-opus-4-5',
    label:  'Claude Opus 4.5',
    desc:   '推理深度強，適合複雜指標或審計需求',
    badge:  '進階',
    badgeType: 'advanced',
  },
]

// ── Indicator catalogue ────────────────────────────────────────────────────
// available: true  → selectable
// available: false → greyed out "即將推出"
const INDICATOR_OPTIONS = [
  {
    id:        'E1',
    topic:     '溫室氣體排放',
    codes:     ['TC-SC-110a.1', 'TC-SC-110a.2'],
    available: true,
  },
  {
    id:        'E2',
    topic:     '能源管理',
    codes:     ['TC-SC-130a.1'],
    available: true,
  },
  {
    id:        'E3',
    topic:     '水資源管理',
    codes:     ['TC-SC-140a.1'],
    available: true,
  },
  {
    id:        'E4',
    topic:     '廢棄物管理',
    codes:     ['TC-SC-150a.1'],
    available: false,
  },
]

// Classify a file by extension → 'pdf' | 'csv' | 'xlsx' | null
function classifyFile(file) {
  const name = (file?.name ?? '').toLowerCase()
  if (name.endsWith('.pdf'))  return 'pdf'
  if (name.endsWith('.csv'))  return 'csv'
  if (name.endsWith('.xlsx')) return 'xlsx'
  return null
}

// csv and xlsx are both tabular — only one allowed at a time
const TABULAR_TYPES = new Set(['csv', 'xlsx'])

function formatSize(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  return `${(bytes / 1024).toFixed(0)} KB`
}

export default function UploadForm({ onSubmit }) {
  const [files, setFiles]                       = useState([])
  const [companyId, setCompanyId]               = useState('')
  const [companyName, setCompanyName]           = useState('')
  const [model, setModel]                       = useState('claude-sonnet-4-6')
  // Default: all available indicators pre-selected
  const [selectedIndicators, setSelectedIndicators] = useState(
    INDICATOR_OPTIONS.filter((o) => o.available).map((o) => o.id)
  )
  const [fieldError, setFieldError]             = useState('')
  const [isDragging, setIsDragging]             = useState(false)
  const [companyIdError, setCompanyIdError]     = useState(false)
  const [companyNameError, setCompanyNameError] = useState(false)

  const inputRef = useRef(null)

  // ── Indicator toggle ───────────────────────────────────────────────────────

  function toggleIndicator(id) {
    setSelectedIndicators((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    )
    setFieldError('')
  }

  // ── File handling ──────────────────────────────────────────────────────────

  function addFiles(incoming) {
    setFieldError('')
    const next = [...files]
    for (const f of incoming) {
      const type = classifyFile(f)
      if (!type) {
        setFieldError('僅支援 PDF、CSV、XLSX 格式的檔案。')
        continue
      }
      // CSV and XLSX are mutually exclusive — replace whichever tabular file exists
      const idx = TABULAR_TYPES.has(type)
        ? next.findIndex((x) => TABULAR_TYPES.has(x.type))
        : next.findIndex((x) => x.type === type)
      if (idx !== -1) next.splice(idx, 1, { file: f, type })
      else            next.push({ file: f, type })
    }
    setFiles(next)
  }

  function removeFile(type) {
    setFiles((prev) => prev.filter((x) => x.type !== type))
  }

  // ── Drag-and-drop ──────────────────────────────────────────────────────────

  function handleDragOver(e)  { e.preventDefault(); setIsDragging(true) }
  function handleDragLeave(e) { if (!e.currentTarget.contains(e.relatedTarget)) setIsDragging(false) }
  function handleDrop(e)      { e.preventDefault(); setIsDragging(false); addFiles(Array.from(e.dataTransfer.files)) }

  // ── Submit ─────────────────────────────────────────────────────────────────

  function handleSubmit(e) {
    e.preventDefault()
    setFieldError('')

    const pdfEntry     = files.find((x) => x.type === 'pdf')
    const tabularEntry = files.find((x) => TABULAR_TYPES.has(x.type))

    if (!pdfEntry && !tabularEntry) {
      setFieldError('請至少上傳一份 PDF、CSV 或 XLSX 格式的檔案。')
      return
    }
    const idEmpty   = !companyId.trim()
    const nameEmpty = !companyName.trim()
    if (idEmpty || nameEmpty) {
      setCompanyIdError(idEmpty)
      setCompanyNameError(nameEmpty)
      setFieldError('請填寫公司代號與公司名稱。')
      return
    }
    if (selectedIndicators.length === 0) {
      setFieldError('請至少選擇一個生成內容指標。')
      return
    }

    const fd = new FormData()
    if (pdfEntry)     fd.append('pdf_file', pdfEntry.file)
    if (tabularEntry) fd.append('csv_file', tabularEntry.file)
    fd.append('company_id',   companyId.trim())
    fd.append('company_name', companyName.trim())
    fd.append('model',        model)
    fd.append('indicators',   JSON.stringify(selectedIndicators))
    onSubmit(fd)
  }

  const hasFiles = files.length > 0

  return (
    <section className="section-card upload-section">
      <div className="upload-section__header">
        <h2 className="upload-section__title">上傳資料</h2>
        <p className="upload-section__desc">
          上傳 PDF/ CSV/ XLSX 格式的資料檔案，至少一份即可開始生成。
          可拖曳或點擊選取，同時上傳多種格式和多份檔案時系統將合併使用。
        </p>
      </div>

      <form className="upload-form" onSubmit={handleSubmit} noValidate>

        {/* ── Unified file drop zone ── */}
        <div className="form-field">
          <label className="form-label">
            企業資料來源
            <span className="form-label__required">必填</span>
          </label>

          <div
            className={`file-drop-zone file-drop-zone--unified${isDragging ? ' is-dragging' : ''}${hasFiles ? ' has-file' : ''}`}
            onClick={() => inputRef.current?.click()}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => e.key === 'Enter' && inputRef.current?.click()}
            aria-label="選擇或拖曳資料檔案"
          >
            <span className="file-drop-zone__icon">
              {hasFiles ? '✓' : '↑'}
            </span>
            <span className="file-drop-zone__text">
              {hasFiles
                ? `已選取 ${files.length} 個檔案 — 點擊可繼續新增`
                : '點擊選取或將檔案拖曳至此'}
            </span>
            <span className="file-drop-zone__hint">支援格式：PDF、CSV、XLSX</span>
          </div>

          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.csv,.xlsx"
            multiple
            className="file-input-hidden"
            onChange={(e) => { addFiles(Array.from(e.target.files)); e.target.value = '' }}
          />

          {hasFiles && (
            <ul className="file-list">
              {files.map(({ file, type }) => (
                <li key={type} className="file-list__item">
                  <span className={`file-type-badge file-type-badge--${type}`}>
                    {type.toUpperCase()}
                  </span>
                  <span className="file-list__name">{file.name}</span>
                  <span className="file-list__size">{formatSize(file.size)}</span>
                  <button
                    type="button"
                    className="file-list__remove"
                    onClick={(e) => { e.stopPropagation(); removeFile(type) }}
                    aria-label={`移除 ${file.name}`}
                  >×</button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* ── Company fields ── */}
        <div className="form-row">
          <div className="form-field">
            <label className="form-label" htmlFor="company-id">
              公司代號
              <span className="form-label__required">必填</span>
            </label>
            <input
              id="company-id"
              type="text"
              className={`form-input${companyIdError ? ' form-input--error' : ''}`}
              placeholder="例：TSMC"
              value={companyId}
              onChange={(e) => { setCompanyId(e.target.value); setCompanyIdError(false) }}
              autoComplete="off"
            />
          </div>

          <div className="form-field">
            <label className="form-label" htmlFor="company-name">
              公司名稱
              <span className="form-label__required">必填</span>
            </label>
            <input
              id="company-name"
              type="text"
              className={`form-input${companyNameError ? ' form-input--error' : ''}`}
              placeholder="例：台積電"
              value={companyName}
              onChange={(e) => { setCompanyName(e.target.value); setCompanyNameError(false) }}
              autoComplete="off"
            />
          </div>
        </div>

        {/* ── Indicator multi-select ── */}
        <div className="form-field">
          <div className="form-label">
            生成內容指標
            <span className="form-label__required">必填</span>
          </div>

          <div className="toggle-group" role="group" aria-label="選擇生成指標">
            {INDICATOR_OPTIONS.map((opt) => {
              const checked  = selectedIndicators.includes(opt.id)
              const disabled = !opt.available
              return (
                <label
                  key={opt.id}
                  className={[
                    'toggle-chip',
                    checked && !disabled ? 'toggle-chip--on'       : '',
                    disabled             ? 'toggle-chip--disabled' : '',
                  ].filter(Boolean).join(' ')}
                >
                  <input
                    type="checkbox"
                    className="sr-only"
                    checked={checked}
                    disabled={disabled}
                    onChange={() => toggleIndicator(opt.id)}
                    aria-label={`${opt.id} ${opt.topic}`}
                  />
                  <span className="toggle-chip__id">{opt.id}</span>
                  <span className="toggle-chip__topic">{opt.topic}</span>
                  {disabled && <span className="toggle-chip__soon">即將推出</span>}
                </label>
              )
            })}
          </div>
        </div>

        {/* ── Model selector ── */}
        <div className="form-field">
          <div className="form-label">
            分析模型
            <span className="form-label__optional">選填</span>
          </div>
          <div className="model-cards" role="radiogroup" aria-label="選擇分析模型">
            {MODEL_OPTIONS.map((opt) => (
              <label
                key={opt.value}
                className={`model-card${model === opt.value ? ' model-card--selected' : ''}`}
              >
                <input
                  type="radio"
                  className="sr-only"
                  name="model"
                  value={opt.value}
                  checked={model === opt.value}
                  onChange={() => setModel(opt.value)}
                />
                <div className="model-card__top">
                  <span className="model-card__name">{opt.label}</span>
                  <span className={`model-card__badge model-card__badge--${opt.badgeType}`}>{opt.badge}</span>
                </div>
                <p className="model-card__desc">{opt.desc}</p>
              </label>
            ))}
          </div>
        </div>

        {/* ── Validation error ── */}
        {fieldError && (
          <div className="form-error" role="alert">{fieldError}</div>
        )}

        {/* ── Submit ── */}
        <div className="upload-form__submit-wrap">
          {selectedIndicators.length > 0 ? (
            <p className="upload-form__indicator-summary">
              已選擇指標：{INDICATOR_OPTIONS.filter(o => selectedIndicators.includes(o.id)).map(o => `${o.id} ${o.topic}`).join('、')}
            </p>
          ) : (
            <p className="upload-form__indicator-summary upload-form__indicator-summary--empty">
              請至少選擇一個指標
            </p>
          )}
          <button
            type="submit"
            className="btn btn--primary btn--full upload-form__submit"
            disabled={selectedIndicators.length === 0}
          >
            開始生成報告
          </button>
        </div>

      </form>

      <div className="upload-section__note">
        <span className="upload-section__note-label">說明：</span>
        本系統使用三階段 AI agent，依所選指標生成 SASB TC-SC 合規報告段落並自動驗證數值準確性。
        PDF, CSV, XLSX 可單獨或合併上傳；更多指標（E4、S 系列、G 系列）內容的生成功能將陸續推出。
      </div>
    </section>
  )
}
