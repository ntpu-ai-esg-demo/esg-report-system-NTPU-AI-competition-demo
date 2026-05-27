import { useState, useMemo } from 'react'
import {
  Document, Page, View, Text, StyleSheet, Font,
  PDFViewer, PDFDownloadLink,
} from '@react-pdf/renderer'
import './PdfEditorView.css'

// ── Font registration ─────────────────────────────────────────────────────
Font.register({
  family: 'Noto Sans TC',
  fonts: [
    { src: '/fonts/NotoSansTC-Regular.woff2', fontWeight: 400 },
    { src: '/fonts/NotoSansTC-Bold.woff2',    fontWeight: 700 },
  ],
})
Font.registerHyphenationCallback(word => [word])

// ── PDF colour palette (mirrors index.css design tokens) ─────────────────
const C = {
  tealDark:    '#2E6E6F',
  teal:        '#4A8B8C',
  tealLight:   '#EAF4F4',
  sand50:      '#FAF5EE',
  sandBorder:  '#E8D9C4',
  greenDark:   '#3A6B3F',
  green:       '#5A8A5E',
  greenBg:     '#E8F2E9',
  amber:       '#B07A00',
  amberBg:     '#FFF8E6',
  red:         '#8B3A38',
  redBg:       '#F5E8E7',
  textPri:     '#2D2620',
  textSec:     '#6B5F56',
  textMuted:   '#9E918A',
  border:      '#E0D5C8',
  white:       '#FFFFFF',
}

const FONT_SIZES  = { small: 10, medium: 12, large: 14 }
const LINE_HEIGHTS = { compact: 1.3, normal: 1.6, relaxed: 2.0 }

// ── Static PDF StyleSheet ─────────────────────────────────────────────────
const S = StyleSheet.create({
  // Page
  page: {
    fontFamily: 'Noto Sans TC',
    paddingTop: 48,
    paddingBottom: 56,
    paddingHorizontal: 52,
    backgroundColor: C.white,
    color: C.textPri,
  },

  // Cover – top colour band
  coverBand: {
    backgroundColor: C.tealDark,
    paddingTop: 36,
    paddingBottom: 28,
    paddingHorizontal: 52,
    marginTop: -48,
    marginBottom: 28,
    marginHorizontal: -52,
  },
  coverEyebrow: {
    fontSize: 10,
    letterSpacing: 1.5,
    color: 'rgba(255,255,255,0.70)',
    marginBottom: 10,
  },
  coverCompany: {
    fontSize: 30,
    fontWeight: 700,
    color: C.white,
    lineHeight: 1.2,
    marginBottom: 6,
  },
  coverCompanyId: {
    fontSize: 13,
    color: 'rgba(255,255,255,0.65)',
  },

  // Cover – score card
  coverScoreCard: {
    backgroundColor: C.sand50,
    borderTopWidth: 1,
    borderRightWidth: 1,
    borderBottomWidth: 1,
    borderLeftWidth: 1,
    borderTopColor: C.sandBorder,
    borderRightColor: C.sandBorder,
    borderBottomColor: C.sandBorder,
    borderLeftColor: C.sandBorder,
    borderRadius: 8,
    padding: 20,
    marginBottom: 14,
    flexDirection: 'row',
    alignItems: 'flex-start',
  },
  coverScorePct: {
    fontSize: 44,
    fontWeight: 700,
    color: C.teal,
    lineHeight: 1,
    marginRight: 16,
    flexShrink: 0,
  },
  coverScoreRight: { flex: 1 },
  coverScoreLabel: {
    fontSize: 14,
    fontWeight: 700,
    color: C.textPri,
    marginBottom: 4,
    lineHeight: 1.2,
  },
  coverScoreSub: {
    fontSize: 10,
    color: C.textSec,
    lineHeight: 1.5,
  },
  coverMeta: {
    fontSize: 11,
    color: C.textSec,
    marginBottom: 4,
    lineHeight: 1.4,
  },
  coverFooter: {
    position: 'absolute',
    bottom: 32,
    left: 52,
    right: 52,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  coverFooterText: {
    fontSize: 9,
    color: C.textMuted,
  },

  // Indicator card
  indicatorCard: {
    marginBottom: 14,
    borderTopWidth: 1,
    borderRightWidth: 1,
    borderBottomWidth: 1,
    borderLeftWidth: 4,
    borderTopColor: C.border,
    borderRightColor: C.border,
    borderBottomColor: C.border,
    borderLeftColor: C.teal,
    borderRadius: 4,
    overflow: 'hidden',
    backgroundColor: C.white,
  },
  indicatorHeader: {
    backgroundColor: C.tealLight,
    paddingTop: 7,
    paddingBottom: 7,
    paddingHorizontal: 12,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  indicatorHeaderLeft: {
    flexDirection: 'row',
    alignItems: 'center',
  },
  indicatorTagBox: {
    backgroundColor: C.teal,
    paddingTop: 2,
    paddingBottom: 2,
    paddingLeft: 6,
    paddingRight: 6,
    borderRadius: 3,
    marginRight: 8,
  },
  indicatorTagText: {
    fontSize: 11,
    fontWeight: 700,
    color: C.white,
  },
  indicatorCode: {
    fontSize: 10,
    color: C.tealDark,
  },

  // Compliance badges
  badgePassBox:  { backgroundColor: C.greenBg, paddingTop: 2, paddingBottom: 2, paddingLeft: 7, paddingRight: 7, borderRadius: 3 },
  badgePassText: { fontSize: 9, fontWeight: 700, color: C.greenDark },
  badgeWarnBox:  { backgroundColor: C.amberBg, paddingTop: 2, paddingBottom: 2, paddingLeft: 7, paddingRight: 7, borderRadius: 3 },
  badgeWarnText: { fontSize: 9, fontWeight: 700, color: C.amber },
  badgeFailBox:  { backgroundColor: C.redBg,   paddingTop: 2, paddingBottom: 2, paddingLeft: 7, paddingRight: 7, borderRadius: 3 },
  badgeFailText: { fontSize: 9, fontWeight: 700, color: C.red },

  // Indicator body
  indicatorBody: { padding: 12 },
  indicatorTopic: {
    fontWeight: 700,
    color: C.textPri,
    marginBottom: 6,
    lineHeight: 1.3,
  },

  // Compliance detail section
  complianceSection: {
    marginTop: 10,
    paddingTop: 8,
    borderTopWidth: 1,
    borderTopColor: C.border,
  },
  complianceSectionTitle: {
    fontSize: 9,
    fontWeight: 700,
    color: C.textSec,
    marginBottom: 5,
    letterSpacing: 0.5,
  },
  checkpointGroup: { marginBottom: 5 },
  checkpointGroupLabel: {
    fontSize: 9,
    fontWeight: 700,
    marginBottom: 3,
  },
  checkpointRow: {
    flexDirection: 'row',
    marginBottom: 2,
    paddingLeft: 4,
  },
  checkpointIcon: {
    fontSize: 9,
    flexShrink: 0,
    width: 11,
    marginRight: 3,
  },
  checkpointLabelText: {
    fontSize: 9,
    fontWeight: 700,
  },
  checkpointDetail: {
    paddingLeft: 14,
    marginTop: 1,
    marginBottom: 2,
  },
  checkpointReason: {
    fontSize: 8.5,
    color: C.textSec,
    lineHeight: 1.4,
  },

  // Page number
  pageNum: {
    position: 'absolute',
    bottom: 24,
    right: 52,
    fontSize: 9,
    color: C.textMuted,
  },
})

// ── PDF sub-components ────────────────────────────────────────────────────

function ComplianceBadge({ status, hasWarnings }) {
  const type = status === 'Pass' && hasWarnings ? 'warn' : status === 'Pass' ? 'pass' : 'fail'
  return (
    <View style={type === 'pass' ? S.badgePassBox : type === 'warn' ? S.badgeWarnBox : S.badgeFailBox}>
      <Text style={type === 'pass' ? S.badgePassText : type === 'warn' ? S.badgeWarnText : S.badgeFailText}>
        {type === 'pass' ? '✓ 通過' : type === 'warn' ? '⚠ 通過（含警告）' : '✕ 不符'}
      </Text>
    </View>
  )
}

function IndicatorSection({ record, options }) {
  const fs = FONT_SIZES[options.fontSize]  ?? 12
  const lh = LINE_HEIGHTS[options.lineSpacing] ?? 1.6

  const { indicator, metric_code, topic, generated_text, compliance } = record
  const hasWarnings = (compliance?.warnings?.length ?? 0) > 0
  const passed      = compliance?.passed_checkpoints ?? []
  const failed      = compliance?.failed_checkpoints ?? []
  const warnings    = compliance?.warnings ?? []
  const errors      = compliance?.errors ?? []
  const errorMap    = {}
  for (const e of errors) errorMap[e.checkpoint_id] = e
  const warnedIds   = new Set(warnings.map(w => w.checkpoint_id))
  const cleanPassed = passed.filter(cp => !warnedIds.has(cp))

  const showCompliance = options.includeCompliance && compliance &&
    (cleanPassed.length > 0 || warnings.length > 0 || failed.length > 0)

  return (
    <View style={S.indicatorCard} wrap={false}>
      <View style={S.indicatorHeader}>
        <View style={S.indicatorHeaderLeft}>
          <View style={S.indicatorTagBox}>
            <Text style={S.indicatorTagText}>{indicator}</Text>
          </View>
          <Text style={S.indicatorCode}>{metric_code}</Text>
        </View>
        {compliance && <ComplianceBadge status={compliance.status} hasWarnings={hasWarnings} />}
      </View>

      <View style={S.indicatorBody}>
        <Text style={[S.indicatorTopic, { fontSize: fs + 1 }]}>{topic}</Text>
        <Text style={{ fontSize: fs, lineHeight: lh, color: C.textPri }}>{generated_text}</Text>

        {showCompliance && (
          <View style={S.complianceSection}>
            <Text style={S.complianceSectionTitle}>合規查核結果</Text>

            {cleanPassed.length > 0 && (
              <View style={S.checkpointGroup}>
                <Text style={[S.checkpointGroupLabel, { color: C.greenDark }]}>
                  通過查核點（{cleanPassed.length}）
                </Text>
                {cleanPassed.map(cp => (
                  <View key={cp} style={S.checkpointRow}>
                    <Text style={[S.checkpointIcon, { color: C.green }]}>✓</Text>
                    <Text style={[S.checkpointLabelText, { color: C.greenDark }]}>{cp}</Text>
                  </View>
                ))}
              </View>
            )}

            {warnings.length > 0 && (
              <View style={S.checkpointGroup}>
                <Text style={[S.checkpointGroupLabel, { color: C.amber }]}>
                  警告查核點（{warnings.length}）
                </Text>
                {warnings.map(w => (
                  <View key={w.checkpoint_id} style={S.checkpointRow}>
                    <Text style={[S.checkpointIcon, { color: C.amber }]}>⚠</Text>
                    <View>
                      <Text style={[S.checkpointLabelText, { color: C.amber }]}>{w.checkpoint_id}</Text>
                      {(w.message || w.suggestion) && (
                        <View style={S.checkpointDetail}>
                          {w.message    && <Text style={S.checkpointReason}>{w.message}</Text>}
                          {w.suggestion && <Text style={S.checkpointReason}>建議：{w.suggestion}</Text>}
                        </View>
                      )}
                    </View>
                  </View>
                ))}
              </View>
            )}

            {failed.length > 0 && (
              <View style={S.checkpointGroup}>
                <Text style={[S.checkpointGroupLabel, { color: C.red }]}>
                  未通過查核點（{failed.length}）
                </Text>
                {failed.map(cp => {
                  const err = errorMap[cp]
                  return (
                    <View key={cp} style={S.checkpointRow}>
                      <Text style={[S.checkpointIcon, { color: C.red }]}>✕</Text>
                      <View>
                        <Text style={[S.checkpointLabelText, { color: C.red }]}>{cp}</Text>
                        {(err?.message || err?.suggestion) && (
                          <View style={S.checkpointDetail}>
                            {err.message    && <Text style={S.checkpointReason}>{err.message}</Text>}
                            {err.suggestion && <Text style={S.checkpointReason}>建議：{err.suggestion}</Text>}
                          </View>
                        )}
                      </View>
                    </View>
                  )
                })}
              </View>
            )}
          </View>
        )}
      </View>
    </View>
  )
}

// ── ESGReportDocument ─────────────────────────────────────────────────────

function ESGReportDocument({ mergedRecords, companyContext, complianceStats, completedAt, options }) {
  const { rate, passCount, warnCount, failCount, totalCount, totalPassed, totalCPs } = complianceStats

  const generatedDate = completedAt
    ? new Date(completedAt).toLocaleString('zh-TW', {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit',
      })
    : '—'

  return (
    <Document
      title={`${companyContext.name || 'ESG'} 永續報告`}
      author="NTPU AI Competition Demo"
      language="zh-TW"
    >
      {/* ── Cover ── */}
      {options.includeCover && (
        <Page size="A4" style={S.page}>
          <View style={S.coverBand}>
            <Text style={S.coverEyebrow}>ESG 永續報告摘要</Text>
            <Text style={S.coverCompany}>{companyContext.name || '公司名稱'}</Text>
            {companyContext.id ? <Text style={S.coverCompanyId}>{companyContext.id}</Text> : null}
          </View>

          <View style={S.coverScoreCard}>
            <Text style={S.coverScorePct}>{rate !== null ? `${rate}%` : '—'}</Text>
            <View style={S.coverScoreRight}>
              <Text style={S.coverScoreLabel}>整體合規程度</Text>
              <Text style={S.coverScoreSub}>
                {passCount} 項通過・{warnCount} 項警告・{failCount} 項不符{'\n'}
                共 {totalCount} 項指標，查核點通過 {totalPassed} / {totalCPs} 項
              </Text>
            </View>
          </View>

          <Text style={S.coverMeta}>產業：半導體　標準：SASB TC-SC 半導體產業</Text>

          <View style={S.coverFooter}>
            <Text style={S.coverFooterText}>生成時間：{generatedDate}</Text>
            <Text style={S.coverFooterText}>NTPU AI Competition Demo</Text>
          </View>
        </Page>
      )}

      {/* ── Content ── */}
      <Page size="A4" style={S.page}>
        {mergedRecords.map(record => (
          <IndicatorSection
            key={`${record.indicator}-${record.metric_code}`}
            record={record}
            options={options}
          />
        ))}
        {options.showPageNumbers && (
          <Text
            style={S.pageNum}
            render={({ pageNumber, totalPages }) => `${pageNumber} / ${totalPages}`}
            fixed
          />
        )}
      </Page>
    </Document>
  )
}

// ── PdfEditorView ─────────────────────────────────────────────────────────

const DEFAULT_OPTIONS = {
  fontSize: 'medium',
  lineSpacing: 'normal',
  includeCompliance: true,
  includeCover: true,
  showPageNumbers: true,
}

export default function PdfEditorView({ jobData, companyContext, onBack, onReset }) {
  const [options, setOptions] = useState(DEFAULT_OPTIONS)

  const mergedRecords = useMemo(() => {
    const a2 = jobData?.agent2_records ?? []
    const a3 = jobData?.agent3_records ?? []
    const a3Map = {}
    for (const r of a3) a3Map[r.metric_code] = r
    return a2.map(r => ({ ...r, compliance: a3Map[r.metric_code] ?? null }))
  }, [jobData])

  const complianceStats = useMemo(() => {
    const a3 = jobData?.agent3_records ?? []
    const a2 = jobData?.agent2_records ?? []
    const passCount   = a3.filter(r => r.status === 'Pass' && (r.warnings ?? []).length === 0).length
    const warnCount   = a3.filter(r => r.status === 'Pass' && (r.warnings ?? []).length > 0).length
    const failCount   = a3.filter(r => r.status === 'Fail').length
    const totalCount  = a2.length
    const totalPassed = a3.reduce((s, r) => s + (r.passed_checkpoints?.length ?? 0), 0)
    const totalFailed = a3.reduce((s, r) => s + (r.failed_checkpoints?.length ?? 0), 0)
    const totalCPs    = totalPassed + totalFailed
    const rate        = totalCPs > 0 ? Math.round((totalPassed / totalCPs) * 100) : null
    return { passCount, warnCount, failCount, totalCount, totalPassed, totalFailed, totalCPs, rate }
  }, [jobData])

  function setOpt(key, value) {
    setOptions(prev => ({ ...prev, [key]: value }))
  }

  const docProps = {
    mergedRecords,
    companyContext,
    complianceStats,
    completedAt: jobData?.completed_at,
    options,
  }

  const fileName = `${companyContext.id || 'esg'}_esg_report.pdf`

  return (
    <section className="pdf-editor-section">

      {/* Header */}
      <div className="pdf-editor-header">
        <button className="btn btn--secondary btn--sm" onClick={onBack}>
          ← 返回合規結果
        </button>
        <div className="pdf-editor-header__center">
          <h2 className="pdf-editor-header__title">產生 PDF 報告</h2>
          {companyContext.name && (
            <span className="pdf-editor-header__meta">
              {companyContext.name}
              {complianceStats.rate !== null && (
                <span className="pdf-editor-header__rate"> · {complianceStats.rate}% 合規</span>
              )}
            </span>
          )}
        </div>
        <button className="btn btn--ghost btn--sm" onClick={onReset}>
          重新生成
        </button>
      </div>

      {/* Body: options + preview */}
      <div className="pdf-editor-body">

        {/* Options sidebar */}
        <aside className="pdf-editor-options">

          <div className="pdf-options-group">
            <p className="pdf-options-group__label">字體大小</p>
            <div className="pdf-options-radio-group">
              {[['small','小（10pt）'], ['medium','中（12pt）'], ['large','大（14pt）']].map(([val, label]) => (
                <label key={val} className="pdf-radio-label">
                  <input
                    type="radio"
                    name="fontSize"
                    value={val}
                    checked={options.fontSize === val}
                    onChange={() => setOpt('fontSize', val)}
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="pdf-options-group">
            <p className="pdf-options-group__label">行間距</p>
            <div className="pdf-options-radio-group">
              {[['compact','緊湊（1.3）'], ['normal','標準（1.6）'], ['relaxed','寬鬆（2.0）']].map(([val, label]) => (
                <label key={val} className="pdf-radio-label">
                  <input
                    type="radio"
                    name="lineSpacing"
                    value={val}
                    checked={options.lineSpacing === val}
                    onChange={() => setOpt('lineSpacing', val)}
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="pdf-options-group">
            <p className="pdf-options-group__label">內容選項</p>
            {[
              ['includeCover',      '包含封面頁'],
              ['includeCompliance', '展開合規查核細節'],
              ['showPageNumbers',   '顯示頁碼'],
            ].map(([key, label]) => (
              <label key={key} className="pdf-checkbox-label">
                <input
                  type="checkbox"
                  checked={options[key]}
                  onChange={e => setOpt(key, e.target.checked)}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>

          <div className="pdf-options-download">
            <PDFDownloadLink
              document={<ESGReportDocument {...docProps} />}
              fileName={fileName}
              className="btn btn--primary pdf-download-btn"
            >
              {({ loading, error }) =>
                loading ? '產生中…' : error ? '產生失敗，請重試' : '下載 PDF'
              }
            </PDFDownloadLink>
          </div>
        </aside>

        {/* Preview iframe */}
        <div className="pdf-editor-preview">
          <PDFViewer style={{ width: '100%', height: '100%', border: 'none' }}>
            <ESGReportDocument {...docProps} />
          </PDFViewer>
        </div>
      </div>
    </section>
  )
}
