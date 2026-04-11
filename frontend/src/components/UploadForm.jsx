import { useState, useRef } from 'react'
import './UploadForm.css'

const MODEL_OPTIONS = [
  { value: 'claude-sonnet-4-6', label: 'Claude Sonnet 4.6（建議）' },
  { value: 'claude-opus-4-5',   label: 'Claude Opus 4.5' },
]

export default function UploadForm({ onSubmit, isSubmitting }) {
  const [pdfFile, setPdfFile]       = useState(null)
  const [csvFile, setCsvFile]       = useState(null)
  const [companyId, setCompanyId]   = useState('')
  const [companyName, setCompanyName] = useState('')
  const [model, setModel]           = useState('claude-sonnet-4-6')
  const [fieldError, setFieldError] = useState('')

  const pdfRef = useRef(null)
  const csvRef = useRef(null)

  function handleSubmit(e) {
    e.preventDefault()
    setFieldError('')

    if (!pdfFile || !csvFile || !companyId.trim() || !companyName.trim()) {
      setFieldError('請填寫所有必填欄位，並上傳 PDF 與 CSV 檔案。')
      return
    }

    const fd = new FormData()
    fd.append('pdf_file',    pdfFile)
    fd.append('csv_file',    csvFile)
    fd.append('company_id',   companyId.trim())
    fd.append('company_name', companyName.trim())
    fd.append('model',        model)
    onSubmit(fd)
  }

  return (
    <section className="section-card upload-section">
      <div className="upload-section__header">
        <h2 className="upload-section__title">上傳報告資料</h2>
        <p className="upload-section__desc">
          請上傳公司永續報告 PDF 與 ESG 資料 CSV，系統將自動生成 SASB 合規報告段落並進行合規驗證。
        </p>
      </div>

      <form className="upload-form" onSubmit={handleSubmit} noValidate>

        {/* File inputs */}
        <div className="form-grid">
          <div className="form-field">
            <label className="form-label">
              永續報告 PDF
              <span className="form-label__required">必填</span>
            </label>
            <div
              className={`file-drop-zone${pdfFile ? ' has-file' : ''}`}
              onClick={() => pdfRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && pdfRef.current?.click()}
              aria-label="選擇 PDF 檔案"
            >
              <span className="file-drop-zone__icon">📄</span>
              <span className="file-drop-zone__text">
                {pdfFile ? pdfFile.name : '點擊選擇 PDF 檔案'}
              </span>
              {pdfFile && (
                <span className="file-drop-zone__size">
                  ({(pdfFile.size / 1024 / 1024).toFixed(1)} MB)
                </span>
              )}
            </div>
            <input
              ref={pdfRef}
              type="file"
              accept=".pdf"
              className="file-input-hidden"
              onChange={(e) => setPdfFile(e.target.files?.[0] ?? null)}
            />
          </div>

          <div className="form-field">
            <label className="form-label">
              ESG 資料 CSV
              <span className="form-label__required">必填</span>
            </label>
            <div
              className={`file-drop-zone${csvFile ? ' has-file' : ''}`}
              onClick={() => csvRef.current?.click()}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && csvRef.current?.click()}
              aria-label="選擇 CSV 檔案"
            >
              <span className="file-drop-zone__icon">📊</span>
              <span className="file-drop-zone__text">
                {csvFile ? csvFile.name : '點擊選擇 CSV 檔案'}
              </span>
              {csvFile && (
                <span className="file-drop-zone__size">
                  ({(csvFile.size / 1024).toFixed(0)} KB)
                </span>
              )}
            </div>
            <input
              ref={csvRef}
              type="file"
              accept=".csv"
              className="file-input-hidden"
              onChange={(e) => setCsvFile(e.target.files?.[0] ?? null)}
            />
          </div>
        </div>

        {/* Company fields */}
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

        {/* Model selector */}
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

        {/* Validation error */}
        {fieldError && (
          <div className="form-error" role="alert">{fieldError}</div>
        )}

        {/* Submit */}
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
