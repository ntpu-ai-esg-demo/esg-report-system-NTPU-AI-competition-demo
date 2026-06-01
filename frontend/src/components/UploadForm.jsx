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
const INDICATOR_GROUPS = [
  {
    key:   'E',
    label: '環境 Environmental',
    items: [
      { id: 'E1', topic: '溫室氣體排放', codes: ['TC-SC-110a.1', 'TC-SC-110a.2'] },
      { id: 'E2', topic: '能源管理',     codes: ['TC-SC-130a.1'] },
      { id: 'E3', topic: '水資源管理',   codes: ['TC-SC-140a.1'] },
      { id: 'E4', topic: '廢棄物管理',   codes: ['TC-SC-150a.1'] },
    ],
  },
  {
    key:   'S',
    label: '社會 Social',
    items: [
      { id: 'S1', topic: '職業健康安全',   codes: ['TC-SC-320a.1'] },
      { id: 'S2', topic: '人才培育',       codes: ['TC-SC-330a.1'] },
      { id: 'S3', topic: '多元平等與包容', codes: ['GRI-405-1'] },
      { id: 'S4', topic: '供應鏈勞動標準', codes: ['TC-SC-430a.1'] },
    ],
  },
  {
    key:   'G',
    label: '治理 Governance',
    items: [
      { id: 'G1', topic: '董事會多元性',     codes: ['GRI-405-1b'] },
      { id: 'G2', topic: '商業道德與反貪腐', codes: ['GRI-205-3'] },
      { id: 'G3', topic: '風險管理與氣候情境', codes: ['TCFD'] },
      { id: 'G4', topic: '資訊安全與隱私保護', codes: ['GRI-418-1'] },
    ],
  },
]

// Flat list for validation and summary helpers
const INDICATOR_OPTIONS = INDICATOR_GROUPS.flatMap((g) => g.items)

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
  // Default: E1, E2, E3 pre-selected (the core environmental indicators)
  const [selectedIndicators, setSelectedIndicators] = useState(['E1', 'E2', 'E3'])
  const [examples, setExamples]                 = useState({ E: '', S: '', G: '' })
  const [showExamples, setShowExamples]         = useState(false)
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
    if (examples.E.trim()) fd.append('example_e', examples.E.trim())
    if (examples.S.trim()) fd.append('example_s', examples.S.trim())
    if (examples.G.trim()) fd.append('example_g', examples.G.trim())
    onSubmit(fd)
  }

  const hasFiles = files.length > 0

  return (
    <section className="section-card upload-section">
      <div className="upload-section__header">
        <h2 className="upload-section__title">上傳資料</h2>
        <p className="upload-section__desc">
          上傳公司內部 ESG 文件，至少一份即可開始生成。
          可拖曳或點擊選取，PDF 與表格檔（CSV / XLSX）可同時上傳，系統將合併使用。
        </p>
      </div>

      <form className="upload-form" onSubmit={handleSubmit} noValidate>

        {/* ── Unified file drop zone ── */}
        <div className="form-field">
          <label className="form-label">
            公司內部 ESG 文件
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

          <div className="indicator-groups" role="group" aria-label="選擇生成指標">
            {INDICATOR_GROUPS.map((group) => (
              <div key={group.key} className="indicator-group">
                <div className="indicator-group__label">{group.label}</div>
                <div className="toggle-group">
                  {group.items.map((opt) => {
                    const checked = selectedIndicators.includes(opt.id)
                    return (
                      <label
                        key={opt.id}
                        className={['toggle-chip', checked ? 'toggle-chip--on' : ''].filter(Boolean).join(' ')}
                      >
                        <input
                          type="checkbox"
                          className="sr-only"
                          checked={checked}
                          onChange={() => toggleIndicator(opt.id)}
                          aria-label={`${opt.id} ${opt.topic}`}
                        />
                        <span className="toggle-chip__id">{opt.id}</span>
                        <span className="toggle-chip__topic">{opt.topic}</span>
                      </label>
                    )
                  })}
                </div>
              </div>
            ))}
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

        {/* ── Example paragraphs per ESG dimension (optional one-shot style) ── */}
        {(() => {
          const activeDims = INDICATOR_GROUPS.filter(g =>
            g.items.some(item => selectedIndicators.includes(item.id))
          )
          const hasAnyExample = activeDims.some(g => examples[g.key].trim())
          const DIM_LABELS = { E: '環境面', S: '社會面', G: '治理面' }
          const DIM_HINTS  = {
            E: '例如：溫室氣體排放、能源管理、水資源管理等段落',
            S: '例如：職業健康安全、人才培育、多元共融等段落',
            G: '例如：董事會治理、商業道德、資訊安全等段落',
          }
          return (
            <div className="form-field example-paragraph-field">
              <button
                type="button"
                className="example-toggle"
                onClick={() => setShowExamples(v => !v)}
                aria-expanded={showExamples}
              >
                <span className="example-toggle__icon">{showExamples ? '▾' : '▸'}</span>
                <span className="example-toggle__label">提供風格範例段落</span>
                <span className="example-toggle__badge">選填</span>
                {hasAnyExample && <span className="example-toggle__set">已設定</span>}
              </button>

              {showExamples && (
                <div className="example-panel">
                  <p className="example-panel__desc">
                    貼上貴公司過往 ESG 報告中的段落，系統將自動去識別化後作為各面向的寫作風格參考。
                    依已選指標顯示對應面向，未填寫則自動從內建風格資料庫檢索。
                  </p>
                  {activeDims.map(g => (
                    <div key={g.key} className="example-dim-block">
                      <div className="example-dim-block__header">
                        <span className={`example-dim-badge example-dim-badge--${g.key.toLowerCase()}`}>
                          {g.key}
                        </span>
                        <span className="example-dim-block__label">{DIM_LABELS[g.key]}</span>
                        <span className="example-dim-block__hint">{DIM_HINTS[g.key]}</span>
                      </div>
                      <textarea
                        className="example-panel__textarea"
                        placeholder={`貼上${DIM_LABELS[g.key]}報告段落（建議 100–300 字）…`}
                        value={examples[g.key]}
                        onChange={e => setExamples(prev => ({ ...prev, [g.key]: e.target.value }))}
                        rows={5}
                      />
                      {examples[g.key].trim() && (
                        <p className="example-panel__count">{examples[g.key].trim().length} 字</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )
        })()}

        {/* ── Validation error ── */}
        {fieldError && (
          <div className="form-error" role="alert">{fieldError}</div>
        )}

        {/* ── Submit ── */}
        <div className="upload-form__submit-wrap">
          {selectedIndicators.length > 0 ? (
            <p className="upload-form__indicator-summary">
              已選擇 {selectedIndicators.length} 個指標：{INDICATOR_OPTIONS.filter(o => selectedIndicators.includes(o.id)).map(o => `${o.id} ${o.topic}`).join('、')}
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
        本系統使用三階段 AI Agent，依公司提供的內部 ESG 文件自動生成合規報告段落，並驗證數值準確性。
        支援環境（E1–E4）、社會（S1–S4）、治理（G1–G4）共 12 個主題。PDF 與表格檔（CSV / XLSX）可單獨或合併上傳。
      </div>
    </section>
  )
}
