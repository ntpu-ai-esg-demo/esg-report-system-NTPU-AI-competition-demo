import { useMemo } from 'react'
import './ResultsView.css'

// ── Sub-components ─────────────────────────────────────────────────────────

function StatusBadge({ status }) {
  return (
    <span className={`status-badge status-badge--${status}`}>
      {status === 'Pass' ? '✓ 通過' : '✕ 不符'}
    </span>
  )
}

function RecordCard({ record }) {
  const { indicator, metric_code, topic, generated_text, compliance } = record
  const failedCheckpoints = compliance?.failed_checkpoints ?? []
  const passedCheckpoints = compliance?.passed_checkpoints ?? []

  return (
    <article className="record-card">
      <header className="record-card__header">
        <div className="record-card__codes">
          <span className="indicator-tag">{indicator}</span>
          <span className="metric-code">{metric_code}</span>
        </div>
        <h3 className="record-card__topic">{topic}</h3>
        {compliance && <StatusBadge status={compliance.status} />}
      </header>

      <div className="record-card__body">
        <p className="record-card__text">{generated_text}</p>
      </div>

      {compliance && (passedCheckpoints.length > 0 || failedCheckpoints.length > 0) && (
        <div className="record-card__checkpoints">
          {passedCheckpoints.length > 0 && (
            <div className="checkpoint-group checkpoint-group--pass">
              <h4 className="checkpoint-group__title">通過查核點 ({passedCheckpoints.length})</h4>
              <ul className="checkpoint-list">
                {passedCheckpoints.map((cp) => (
                  <li key={cp} className="checkpoint-item checkpoint-item--pass">
                    <span className="checkpoint-item__icon">✓</span>
                    {cp}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {failedCheckpoints.length > 0 && (
            <div className="checkpoint-group checkpoint-group--fail">
              <h4 className="checkpoint-group__title">未通過查核點 ({failedCheckpoints.length})</h4>
              <ul className="checkpoint-list">
                {failedCheckpoints.map((cp) => (
                  <li key={cp} className="checkpoint-item checkpoint-item--fail">
                    <span className="checkpoint-item__icon">✕</span>
                    {cp}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </article>
  )
}

// ── ResultsView ────────────────────────────────────────────────────────────

export default function ResultsView({ jobData, companyContext, onReset, onBackToEdit }) {
  const completedAt = jobData?.completed_at

  // Join agent2 + agent3 records by metric_code
  const mergedRecords = useMemo(() => {
    const a2 = jobData?.agent2_records ?? []
    const a3 = jobData?.agent3_records ?? []
    const a3Map = {}
    for (const r of a3) {
      a3Map[r.metric_code] = r
    }
    return a2.map((r) => ({
      ...r,
      compliance: a3Map[r.metric_code] ?? null,
    }))
  }, [jobData])

  const agent2Records = jobData?.agent2_records ?? []
  const agent3Records = jobData?.agent3_records ?? []

  // Summary counts
  const passCount = agent3Records.filter((r) => r.status === 'Pass').length
  const failCount = agent3Records.filter((r) => r.status === 'Fail').length
  const totalCount = agent2Records.length

  // Format date
  const generatedDate = completedAt
    ? new Date(completedAt).toLocaleString('zh-TW', {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit',
      })
    : '—'

  function handleDownload() {
    window.location.href = `/api/reports/${encodeURIComponent(companyContext.id)}/download`
  }

  return (
    <section className="results-section">

      {/* Company header */}
      <div className="results-header">
        <div className="results-header__main">
          <h2 className="results-header__company">{companyContext.name}</h2>
          <span className="results-header__id">{companyContext.id}</span>
        </div>
        <div className="results-header__meta">
          <span>產業：半導體</span>
          <span className="results-header__sep">·</span>
          <span>標準：SASB TC-SC</span>
          <span className="results-header__sep">·</span>
          <span>生成時間：{generatedDate}</span>
        </div>
      </div>

      {/* Summary bar */}
      <div className="results-summary">
        <span className="summary-stat summary-stat--pass">
          <span className="summary-stat__num">{passCount}</span> 項通過
        </span>
        {failCount > 0 && (
          <span className="summary-stat summary-stat--fail">
            <span className="summary-stat__num">{failCount}</span> 項不符
          </span>
        )}
        <span className="summary-stat summary-stat--total">
          <span className="summary-stat__num">{totalCount}</span> 項指標
        </span>
      </div>

      {/* Per-indicator records */}
      <div className="results-records">
        {mergedRecords.map((record) => (
          <RecordCard
            key={`${record.indicator}-${record.metric_code}`}
            record={record}
          />
        ))}
      </div>

      {/* Action bar */}
      <div className="results-actions">
        <button className="btn btn--secondary" onClick={onReset}>
          重新生成報告
        </button>
        <button className="btn btn--secondary" onClick={onBackToEdit}>
          返回編輯
        </button>
        <button className="btn btn--primary" onClick={handleDownload}>
          下載完整報告 ZIP
        </button>
      </div>

    </section>
  )
}
