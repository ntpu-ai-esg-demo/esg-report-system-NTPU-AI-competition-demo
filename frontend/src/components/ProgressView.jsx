import { STAGE_STATUS_LABELS } from '../constants'
import './ProgressView.css'

// ── Sub-components ─────────────────────────────────────────────────────────

function AgentCard({ label, status, duration }) {
  const statusLabel = STAGE_STATUS_LABELS[status] ?? status
  return (
    <div className={`agent-card agent-card--${status}`}>
      <div className="agent-card__dot" aria-hidden="true" />
      <div className="agent-card__body">
        <span className="agent-card__label">{label}</span>
        <span className="agent-card__status">{statusLabel}</span>
        {duration != null && (
          <span className="agent-card__duration">{duration.toFixed(1)}s</span>
        )}
      </div>
    </div>
  )
}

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

// ── ProgressView ───────────────────────────────────────────────────────────

export default function ProgressView({ jobData, jobId, title = '報告生成中…' }) {
  const isConnecting = !jobId

  const pct         = jobData?.progress_pct ?? 0
  const stageLabel  = jobData?.current_stage ?? '正在準備…'
  const stages      = jobData?.stages ?? {
    agent1: { status: 'pending', duration_seconds: null },
    agent2: { status: 'pending', duration_seconds: null },
    agent3: { status: 'pending', duration_seconds: null },
  }
  const agent2Records = jobData?.agent2_records ?? []
  const agent3Records = jobData?.agent3_records ?? []

  return (
    <section className="section-card progress-section">

      {/* Connecting state — shown while waiting for POST /pipeline/run */}
      {isConnecting ? (
        <div className="connecting-state">
          <div className="connecting-dots" aria-hidden="true">
            <span /><span /><span />
          </div>
          <p className="connecting-text">正在上傳資料…</p>
          <p className="connecting-hint">大型檔案可能需要數分鐘，請稍候</p>
        </div>
      ) : (
        <>
          {/* Header */}
          <div className="progress-header">
            <h2 className="progress-header__title">{title}</h2>
            <p className="progress-header__stage">{stageLabel}</p>
          </div>

          {/* Progress bar */}
          <div className="progress-bar-wrap">
            <div className="progress-bar-track">
              <div
                className="progress-bar-fill"
                style={{ width: `${pct}%` }}
                role="progressbar"
                aria-valuenow={pct}
                aria-valuemin={0}
                aria-valuemax={100}
              />
            </div>
            <span className="progress-bar-pct">{pct}%</span>
          </div>

          {/* Agent status cards */}
          <div className="agent-cards">
            <AgentCard
              label="資料擷取"
              status={stages.agent1?.status ?? 'pending'}
              duration={stages.agent1?.duration_seconds}
            />
            <AgentCard
              label="報告生成"
              status={stages.agent2?.status ?? 'pending'}
              duration={stages.agent2?.duration_seconds}
            />
            <AgentCard
              label="合規驗證"
              status={stages.agent3?.status ?? 'pending'}
              duration={stages.agent3?.duration_seconds}
            />
          </div>

          {/* Live generated paragraphs */}
          {agent2Records.length > 0 && (
            <div className="live-records">
              <h3 className="live-records__title">
                已生成段落
                <span className="live-records__count">{agent2Records.length}</span>
              </h3>
              {agent2Records.map((r) => {
                const hasError = !!r.generation_error
                return (
                  <div
                    className={`live-record-card${hasError ? ' live-record-card--error' : ''}`}
                    key={`${r.indicator}-${r.metric_code}`}
                  >
                    <div className="live-record-card__header">
                      <span className="indicator-tag">{r.indicator}</span>
                      <span className="metric-code">{r.metric_code}</span>
                      <span className="live-record-card__topic">{r.topic}</span>
                      {hasError && <span className="error-badge">⚠ 生成失敗</span>}
                    </div>
                    {hasError
                      ? <p className="live-record-card__error">{r.generation_error}</p>
                      : <p className="live-record-card__text">{r.generated_text}</p>
                    }
                  </div>
                )
              })}
            </div>
          )}

          {/* Live compliance results */}
          {agent3Records.length > 0 && (
            <div className="live-compliance">
              <h3 className="live-compliance__title">
                合規驗證結果
                <span className="live-records__count">{agent3Records.length}</span>
              </h3>
              <div className="live-compliance__list">
                {agent3Records.map((r) => (
                  <div className="compliance-row" key={`${r.indicator}-${r.metric_code}`}>
                    <span className="indicator-tag">{r.indicator}</span>
                    <span className="metric-code">{r.metric_code}</span>
                    <StatusBadge status={r.status} hasWarnings={(r.warnings ?? []).length > 0} />
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}

    </section>
  )
}
