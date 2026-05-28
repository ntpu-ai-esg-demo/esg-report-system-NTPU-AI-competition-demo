import { useState, useEffect, useCallback } from 'react'
import './App.css'
import UploadForm from './components/UploadForm'
import ProgressView from './components/ProgressView'
import EditingView from './components/EditingView'
import ResultsView from './components/ResultsView'
import FinalReportView from './components/FinalReportView'

// ── Inline ErrorView ───────────────────────────────────────────────────────

function ErrorView({ message, onRetry }) {
  return (
    <>
      <div className="error-view section-card">
        <div className="error-view__icon">✕</div>
        <h2 className="error-view__title">執行失敗</h2>
        {message && (
          <div className="error-view__message-wrap">
            <p className="error-view__message-lead">AI 執行過程發生錯誤，詳細資訊如下：</p>
            <details className="error-view__details">
              <summary className="error-view__details-summary">顯示詳細錯誤訊息</summary>
              <pre className="error-view__message">{message}</pre>
            </details>
          </div>
        )}
      </div>
      <div className="page-footer no-print">
        <div className="page-footer__inner">
          <button className="btn btn--primary" onClick={onRetry}>重新嘗試</button>
        </div>
      </div>
    </>
  )
}

// ── Step strip ──────────────────────────────────────────────────────────────

const FLOW_STEPS = [
  { label: '上傳',   key: 'upload' },
  { label: '生成中', key: 'running' },
  { label: '確認',   key: 'editing' },
  { label: '驗證中', key: 'compliance_running' },
  { label: '結果',   key: 'results' },
  { label: '報告',   key: 'final_report' },
]

const VIEW_TO_STEP = {
  upload:              0,
  running:             1,
  editing:             2,
  compliance_running:  3,
  results:             4,
  final_report:        5,
  error:               -1,
}

function StepStrip({ view }) {
  const current = VIEW_TO_STEP[view] ?? -1
  if (current <= 0) return null   // 不在 upload 和 error 時顯示，從 running 開始
  return (
    <div className="app-step-strip" role="navigation" aria-label="流程進度">
      <ol className="step-strip__list">
        {FLOW_STEPS.map((step, i) => {
          const done    = i < current
          const active  = i === current
          return (
            <li
              key={step.key}
              className={`step-strip__item${done ? ' is-done' : ''}${active ? ' is-active' : ''}`}
            >
              {/* connecting line before each step (except first) */}
              {i > 0 && <span className="step-strip__line" aria-hidden="true" />}
              <span className="step-strip__circle" aria-hidden="true">
                {done ? '✓' : i + 1}
              </span>
              <span className="step-strip__label">{step.label}</span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}

// ── App ────────────────────────────────────────────────────────────────────

export default function App() {
  const [view, setView]                   = useState('upload')
  // 'upload' | 'running' | 'editing' | 'compliance_running' | 'results' | 'final_report' | 'error'
  const [jobId, setJobId]                 = useState(null)
  const [jobData, setJobData]             = useState(null)
  const [editedRecords, setEditedRecords] = useState([])
  const [errorMessage, setErrorMessage]   = useState('')
  const [companyContext, setCompanyContext] = useState({ id: '', name: '' })
  const [editSkipWarning, setEditSkipWarning] = useState(false)
  const [finalReportHtml, setFinalReportHtml] = useState('')

  // ── Measure header height → set --header-height CSS variable ─────────────
  // Runs once on mount and on window resize so the toolbar sticky offset is exact.

  useEffect(() => {
    const measure = () => {
      const header = document.querySelector('.app-header')
      const strip  = document.querySelector('.app-step-strip')
      const headerH = header?.offsetHeight ?? 60
      const stripH  = strip?.offsetHeight  ?? 0
      document.documentElement.style.setProperty('--header-only-height', `${headerH}px`)
      document.documentElement.style.setProperty('--header-height', `${headerH + stripH}px`)
    }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [view])

  // ── Submit handler ────────────────────────────────────────────────────────

  const handleSubmit = useCallback(async (formData) => {
    // Immediately transition — don't make user wait on the upload
    setJobId(null)
    setJobData(null)
    setEditedRecords([])
    setCompanyContext({
      id: formData.get('company_id') || '',
      name: formData.get('company_name') || '',
    })
    setView('running')

    try {
      const res = await fetch('/api/pipeline/run', {
        method: 'POST',
        body: formData,
        // Do NOT set Content-Type — let browser set multipart boundary
      })

      if (res.status === 409) {
        const data = await res.json()
        throw new Error(data.detail || '已有任務執行中，請稍後再試。')
      }
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.detail || `伺服器錯誤 (${res.status})`)
      }

      const data = await res.json()
      setJobId(data.job_id)
    } catch (err) {
      setErrorMessage(err.message || '無法連接伺服器')
      setView('error')
    }
  }, [])

  // ── Compliance handler (called from EditingView) ──────────────────────────

  const handleRunCompliance = useCallback(async (records) => {
    // records = [{metric_code, generated_text}, ...]
    setView('compliance_running')
    try {
      const res = await fetch(`/api/pipeline/${jobId}/run-compliance`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ records }),
      })
      if (!res.ok) {
        const data = await res.json().catch(() => ({}))
        throw new Error(data.detail || `伺服器錯誤 (${res.status})`)
      }
      // Backend accepted — polling will detect agent3_running → completed
    } catch (err) {
      setErrorMessage(err.message || '無法連接伺服器')
      setView('error')
    }
  }, [jobId])

  // ── Back-to-edit handler (called from ResultsView) ────────────────────────

  const handleBackToEdit = useCallback(() => {
    setEditSkipWarning(true)
    setView('editing')
  }, [])

  // ── Final report editor handlers ──────────────────────────────────────────

  const handleOpenFinalReport = useCallback(() => {
    if (!finalReportHtml) {
      const records = jobData?.agent2_records ?? []
      const name = companyContext.name || '企業'
      let html = `<h1>${name} ESG 永續報告書</h1>`
      for (const rec of records) {
        html += `<h2>${rec.topic}</h2>`
        const paras = rec.generated_text.split(/\n\n+/)
        for (const p of paras) {
          if (p.trim()) html += `<p>${p.trim()}</p>`
        }
      }
      setFinalReportHtml(html)
    }
    setView('final_report')
  }, [finalReportHtml, jobData, companyContext])

  const handleFinalReportHtmlChange = useCallback((html) => {
    setFinalReportHtml(html)
  }, [])

  const handleBackFromFinalReport = useCallback(() => {
    setView('results')
  }, [])

  // ── Polling ───────────────────────────────────────────────────────────────

  useEffect(() => {
    if (!['running', 'compliance_running'].includes(view) || !jobId) return

    const intervalId = setInterval(async () => {
      try {
        const res = await fetch(`/api/pipeline/status/${jobId}`)
        if (!res.ok) throw new Error(`狀態查詢失敗 (${res.status})`)

        const data = await res.json()
        setJobData(data)

        if (data.status === 'agent2_completed') {
          clearInterval(intervalId)
          const failedRecords = (data.agent2_records || []).filter(r => r.generation_error)
          if (failedRecords.length > 0) {
            const details = failedRecords
              .map(r => `${r.indicator} (${r.metric_code}): ${r.generation_error}`)
              .join('\n')
            setErrorMessage(`Agent2 生成失敗，以下指標無法完成生成：\n\n${details}`)
            setView('error')
          } else {
            setEditedRecords([...data.agent2_records])
            setEditSkipWarning(false)
            setView('editing')
          }
        } else if (data.status === 'completed') {
          clearInterval(intervalId)
          setView('results')
        } else if (data.status === 'failed') {
          clearInterval(intervalId)
          setErrorMessage(data.error || '系統執行失敗，請查看伺服器日誌。')
          setView('error')
        }
      } catch (err) {
        clearInterval(intervalId)
        setErrorMessage(err.message || '無法連接伺服器')
        setView('error')
      }
    }, 3000)

    return () => clearInterval(intervalId)
  }, [view, jobId])

  // ── Reset ─────────────────────────────────────────────────────────────────

  const handleReset = useCallback(() => {
    setView('upload')
    setJobId(null)
    setJobData(null)
    setEditedRecords([])
    setErrorMessage('')
    setCompanyContext({ id: '', name: '' })
    setFinalReportHtml('')
  }, [])

  // ── Render ────────────────────────────────────────────────────────────────

  return (
    <div className="app-shell">
      <header className="app-header">
        <span className="app-header__logo">ESG</span>
        <h1 className="app-header__title">永續報告生成系統</h1>
        <span className="app-header__subtitle">NTPU AI Competition Demo</span>
        {view !== 'upload' && view !== 'final_report' && (
          <button className="app-header__home-btn" onClick={handleReset} title="返回首頁">
            <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z"/>
            </svg>
          </button>
        )}
      </header>

      <StepStrip view={view} />

      {/* FinalReportView is full-width, rendered outside app-main */}
      {view === 'final_report' && (
        <FinalReportView
          initialHtml={finalReportHtml}
          onHtmlChange={handleFinalReportHtmlChange}
          onBack={handleBackFromFinalReport}
          onReset={handleReset}
          companyContext={companyContext}
        />
      )}

      {view !== 'final_report' && (
        <main className="app-main">
          {view === 'upload' && (
            <UploadForm onSubmit={handleSubmit} />
          )}
          {view === 'running' && (
            <ProgressView jobData={jobData} jobId={jobId} onReset={handleReset} />
          )}
          {view === 'editing' && (
            <EditingView
              records={editedRecords}
              onRecordsChange={setEditedRecords}
              onRunCompliance={handleRunCompliance}
              companyContext={companyContext}
              skipWarning={editSkipWarning}
            />
          )}
          {view === 'compliance_running' && (
            <ProgressView
              jobData={jobData}
              jobId={jobId}
              title="合規驗證中…"
              onReset={handleReset}
            />
          )}
          {view === 'results' && (
            <ResultsView
              jobData={jobData}
              companyContext={companyContext}
              onReset={handleReset}
              onBackToEdit={handleBackToEdit}
              onOpenFinalReport={handleOpenFinalReport}
            />
          )}
          {view === 'error' && (
            <ErrorView message={errorMessage} onRetry={handleReset} />
          )}
        </main>
      )}
    </div>
  )
}
