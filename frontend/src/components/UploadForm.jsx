import { useState, useRef } from 'react'
import './UploadForm.css'

const MODEL_OPTIONS = [
  { value: 'claude-sonnet-4-6', label: 'Claude Sonnet 4.6（建議）' },
  { value: 'claude-opus-4-5',   label: 'Claude Opus 4.5' },
]

// Classify a file by extension → 'pdf' | 'csv' | null
function classifyFile(file) {
  const name = (file?.name ?? '').toLowerCase()
  if (name.endsWith('.pdf')) return 'pdf'
  if (name.endsWith('.csv')) return 'csv'
  return null
}

function formatSize(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`
  return `${(bytes / 1024).toFixed(0)} KB`
}

export default function UploadForm({ onSubmit, isSubmitting }) {
  const [files, setFiles]             = useState([])   // { file, type: 'pdf'|'csv' }[]
  const [companyId, setCompanyId]     = useState('')
  const [companyName, setCompanyName] = useState('')
  const [model, setModel]             = useState('claude-sonnet-4-6')
  const [fieldError, setFieldError]   = useState('')
  const [isDragging, setIsDragging]   = useState(false)

  const inputRef = useRef(null)

  // ── File handling ──────────────────────────────────────────────────────────

  function addFiles(incoming) {
    setFieldError('')
    const next = [...files]
    for (const f of incoming) {
      const type = classifyFile(f)
      if (!type) {
        setFieldError('僅支援 PDF 與 CSV 格式的檔案。')
        continue
      }
      // Replace existing file of the same type
      const idx = next.findIndex((x) => x.type === type)
      if (idx !== -1) {
        next.splice(idx, 1, { file: f, type })
      } else {
        next.push({ file: f, type })
      }
    }
    setFiles(next)
  }

  function removeFile(type) {
    setFiles((prev) => prev.filter((x) => x.type !== type))
  }

  // ── Drag-and-drop ──────────────────────────────────────────────────────────

  function handleDragOver(e) {
    e.preventDefault()
    setIsDragging(true)
  }
  function handleDragLeave(e) {
    if (!e.currentTarget.contains(e.relatedTarget)) setIsDragging(false)
  }
  function handleDrop(e) {
    e.preventDefault()
    setIsDragging(false)
    addFiles(Array.from(e.dataTransfer.files))
  }

  // ── Submit ─────────────────────────────────────────────────────────────────

  function handleSubmit(e) {
    e.preventDefault()
    setFieldError('')

    const pdfEntry = files.find((x) => x.type === 'pdf')
    const csvEntry = files.find((x) => x.type === 'csv')

    if (!pdfEntry || !csvEntry) {
      setFieldError('請上傳至少一份 PDF（永續報告書）及一份 CSV（ESG 資料）。')
      return
    }
    if (!companyId.trim() || !companyName.trim()) {
      setFieldError('請填寫公司代號與公司名稱。')
      return
    }

    const fd = new FormData()
    fd.append('pdf_file',    pdfEntry.file)
    fd.append('csv_file',    csvEntry.file)
    fd.append('company_id',   companyId.trim())
    fd.append('company_name', companyName.trim())
    fd.append('model',        model)
    onSubmit(fd)
  }

  // ── Derived state ──────────────────────────────────────────────────────────

  const hasFiles = files.length > 0

  return (
    <section className="section-card upload-section">
      <div className="upload-section__header">
        <h2 className="upload-section__title">上傳企業資料</h2>
        <p className="upload-section__desc">
          上傳企業永續相關資料檔案，系統將自動識別 PDF 與 CSV 格式。
          可拖曳或點擊選取，支援同時上傳多份檔案。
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
            <span className="file-drop-zone__hint">支援格式：PDF、CSV</span>
          </div>

          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.csv"
            multiple
            className="file-input-hidden"
            onChange={(e) => {
              addFiles(Array.from(e.target.files))
              e.target.value = ''   // allow re-selecting the same file
            }}
          />

          {/* ── Uploaded file list ── */}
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
                  >
                    ×
                  </button>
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
              className="form-input"
              placeholder="例：TSMC"
              value={companyId}
              onChange={(e) => setCompanyId(e.target.value)}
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
              className="form-input"
              placeholder="例：台積電"
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              autoComplete="off"
            />
          </div>
        </div>

        {/* ── Model selector ── */}
        <div className="form-field">
          <label className="form-label" htmlFor="model-select">
            分析模型
            <span className="form-label__optional">選填</span>
          </label>
          <select
            id="model-select"
            className="form-input form-select"
            value={model}
            onChange={(e) => setModel(e.target.value)}
          >
            {MODEL_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>{opt.label}</option>
            ))}
          </select>
        </div>

        {/* ── Validation error ── */}
        {fieldError && (
          <div className="form-error" role="alert">{fieldError}</div>
        )}

        {/* ── Submit ── */}
        <button
          type="submit"
          className="btn btn--primary btn--full upload-form__submit"
          disabled={isSubmitting}
        >
          {isSubmitting ? '提交中…' : '開始生成 ESG 報告'}
        </button>

      </form>

      <div className="upload-section__note">
        <span className="upload-section__note-label">說明：</span>
        本系統使用三階段 AI 管線處理 E1（溫室氣體）、E2（能源）、E3（用水）三項指標，
        生成 SASB TC-SC 合規報告段落，並自動驗證數值準確性。
      </div>
    </section>
  )
}
