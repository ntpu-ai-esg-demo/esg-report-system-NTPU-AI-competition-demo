import { useMemo, useState, useEffect, useRef } from 'react'
import { CHECKPOINT_DESCRIPTIONS, FIELD_LABELS } from '../constants'
import './ResultsView.css'

// ── Helpers ─────────────────────────────────────────────────────────────────

// Replace technical variable names in error messages with plain Chinese labels
const FIELD_RE = new RegExp(`\\b(${Object.keys(FIELD_LABELS).join('|')})\\b`, 'g')
function formatMessage(msg) {
  if (!msg) return msg
  return msg.replace(FIELD_RE, (m) => FIELD_LABELS[m] ?? m)
}

// ── Sub-components ─────────────────────────────────────────────────────────

function StatusBadge({ status, hasWarnings }) {
  const displayStatus = status === 'Pass' && hasWarnings ? 'Warning' : status
  const label =
    displayStatus === 'Pass'    ? '✓ 通過' :
    displayStatus === 'Warning' ? '⚠ 通過（含警告）' :
                                  '✕ 不符'
  return (
    <span className={`status-badge status-badge--${displayStatus}`}>
      {label}
    </span>
  )
}

function InfoTooltip({ checkpointId }) {
  const desc = CHECKPOINT_DESCRIPTIONS[checkpointId]
  const [open, setOpen] = useState(false)
  const ref = useRef(null)

  useEffect(() => {
    if (!open) return
    const handler = (e) => {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', handler)
    return () => document.removeEventListener('pointerdown', handler)
  }, [open])

  if (!desc) return null
  return (
    <span
      ref={ref}
      className={`info-tooltip${open ? ' info-tooltip--open' : ''}`}
      role="button"
      tabIndex={0}
      aria-expanded={open}
      aria-label={desc}
      onClick={(e) => { e.stopPropagation(); setOpen(v => !v) }}
      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOpen(v => !v) } }}
    >
      <span className="info-tooltip__icon" aria-hidden="true">i</span>
      <span className="info-tooltip__bubble">{desc}</span>
    </span>
  )
}

function RecordCard({ record }) {
  const { indicator, metric_code, topic, generated_text, compliance } = record
  const failedCheckpoints  = compliance?.failed_checkpoints ?? []
  const passedCheckpoints  = compliance?.passed_checkpoints ?? []
  const warnings           = compliance?.warnings ?? []

  // Build fast lookup: checkpoint_id → error detail
  const errorMap = useMemo(() => {
    const m = {}
    for (const e of (compliance?.errors ?? [])) m[e.checkpoint_id] = e
    return m
  }, [compliance])

  // Passed checkpoints that triggered a warning are shown in the warning group
  const warnedIds            = new Set(warnings.map((w) => w.checkpoint_id))
  const cleanPassCheckpoints = passedCheckpoints.filter((cp) => !warnedIds.has(cp))
  const hasWarnings          = warnings.length > 0

  return (
    <article className="record-card">
      <header className="record-card__header">
        <div className="record-card__codes">
          <span className="indicator-tag">{indicator}</span>
          <span className="metric-code">{metric_code}</span>
        </div>
        <h3 className="record-card__topic">{topic}</h3>
        {compliance && <StatusBadge status={compliance.status} hasWarnings={hasWarnings} />}
      </header>

      <div className="record-card__body">
        <p className="record-card__text">{generated_text}</p>
      </div>

      {compliance && (cleanPassCheckpoints.length > 0 || warnings.length > 0 || failedCheckpoints.length > 0) && (
        <div className="record-card__checkpoints">

          {/* ── Passed ── */}
          {cleanPassCheckpoints.length > 0 && (
            <div className="checkpoint-group checkpoint-group--pass">
              <h4 className="checkpoint-group__title">通過查核點 ({cleanPassCheckpoints.length})</h4>
              <ul className="checkpoint-list">
                {cleanPassCheckpoints.map((cp) => (
                  <li key={cp} className="checkpoint-item checkpoint-item--pass">
                    <span className="checkpoint-item__icon">✓</span>
                    <span className="checkpoint-item__label">{cp}</span>
                    <InfoTooltip checkpointId={cp} />
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* ── Warning ── */}
          {warnings.length > 0 && (
            <div className="checkpoint-group checkpoint-group--warning">
              <h4 className="checkpoint-group__title">警告查核點 ({warnings.length})</h4>
              <ul className="checkpoint-list">
                {warnings.map((w) => (
                  <li key={w.checkpoint_id} className="checkpoint-item checkpoint-item--warning">
                    <span className="checkpoint-item__icon">⚠</span>
                    <span className="checkpoint-item__body">
                      <span className="checkpoint-item__label">
                        {w.checkpoint_id}
                        <InfoTooltip checkpointId={w.checkpoint_id} />
                      </span>
                      <span className="checkpoint-item__reason">
                        {formatMessage(w.message)}
                        {w.suggestion && <span className="checkpoint-item__suggestion"> — {formatMessage(w.suggestion)}</span>}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* ── Failed ── */}
          {failedCheckpoints.length > 0 && (
            <div className="checkpoint-group checkpoint-group--fail">
              <h4 className="checkpoint-group__title">未通過查核點 ({failedCheckpoints.length})</h4>
              <ul className="checkpoint-list">
                {failedCheckpoints.map((cp) => {
                  const err = errorMap[cp]
                  return (
                    <li key={cp} className="checkpoint-item checkpoint-item--fail">
                      <span className="checkpoint-item__icon">✕</span>
                      <span className="checkpoint-item__body">
                        <span className="checkpoint-item__label">
                          {cp}
                          <InfoTooltip checkpointId={cp} />
                        </span>
                        {err && (
                          <span className="checkpoint-item__reason">
                            {formatMessage(err.message)}
                            {err.suggestion && <span className="checkpoint-item__suggestion"> — {formatMessage(err.suggestion)}</span>}
                          </span>
                        )}
                      </span>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}

        </div>
      )}
    </article>
  )
}

// ── ResultsView ────────────────────────────────────────────────────────────

export default function ResultsView({ jobData, companyContext, onReset, onBackToEdit, onOpenFinalReport }) {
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

  // Summary counts (record-level)
  const passCount  = agent3Records.filter((r) => r.status === 'Pass' && (r.warnings ?? []).length === 0).length
  const warnCount  = agent3Records.filter((r) => r.status === 'Pass' && (r.warnings ?? []).length > 0).length
  const failCount  = agent3Records.filter((r) => r.status === 'Fail').length
  const totalCount = agent2Records.length

  // Compliance rate — checkpoint level: passed (incl. warning) / (passed + failed)
  const totalPassed = agent3Records.reduce((s, r) => s + (r.passed_checkpoints?.length ?? 0), 0)
  const totalFailed = agent3Records.reduce((s, r) => s + (r.failed_checkpoints?.length ?? 0), 0)
  const totalCPs    = totalPassed + totalFailed
  const complianceRate = totalCPs > 0 ? Math.round((totalPassed / totalCPs) * 100) : null
  const complianceLevel =
    complianceRate === null ? 'none' :
    complianceRate >= 80    ? 'high' :
    complianceRate >= 50    ? 'mid'  : 'low'

  // Format date
  const generatedDate = completedAt
    ? new Date(completedAt).toLocaleString('zh-TW', {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit',
      })
    : '—'

  return (
    <>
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

      {/* Compliance score */}
      {complianceRate !== null && (
        <div className={`compliance-score compliance-score--${complianceLevel}`}>
          <div className="compliance-score__left">
            <span className="compliance-score__label">合規程度</span>
            <span className="compliance-score__sub">查核點通過率（通過 + 警告）</span>
          </div>
          <div className="compliance-score__right">
            <span className="compliance-score__pct">{complianceRate}%</span>
            <span className="compliance-score__detail">{totalPassed} / {totalCPs} 項</span>
          </div>
          <div className="compliance-score__bar-wrap">
            <div
              className="compliance-score__bar-fill"
              style={{ width: `${complianceRate}%` }}
              role="progressbar"
              aria-valuenow={complianceRate}
              aria-valuemin={0}
              aria-valuemax={100}
            />
          </div>
        </div>
      )}

      {/* Flow connector */}
      {complianceRate !== null && (
        <div className="results-flow-connector" aria-hidden="true">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M8 2v12M3 10l5 5 5-5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
          </svg>
        </div>
      )}

      {/* Summary bar */}
      <div className="results-summary">
        {passCount > 0 && (
          <span className="summary-stat summary-stat--pass">
            <span className="summary-stat__num">{passCount}</span> 項通過
          </span>
        )}
        {warnCount > 0 && (
          <span className="summary-stat summary-stat--warning">
            <span className="summary-stat__num">{warnCount}</span> 項含警告
          </span>
        )}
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


    </section>

    <div className="page-footer no-print">
      <div className="page-footer__inner">
        <button className="btn btn--secondary" onClick={onReset}>
          重新生成報告
        </button>
        <button className="btn btn--secondary" onClick={onBackToEdit}>
          上一步
        </button>
        <button className="btn btn--primary" onClick={onOpenFinalReport}>
          編輯並匯出正式報告
        </button>
      </div>
    </div>
  </>
  )
}
