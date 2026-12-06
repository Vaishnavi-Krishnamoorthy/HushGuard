import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight, Clock, Filter, RefreshCw } from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { LoadingState } from '../components/common/LoadingState'
import {
  getEmergencyStatusTone,
  getRiskTone,
  StatusBadge,
} from '../components/common/StatusBadge'
import { emergencyService } from '../services/emergencyService'
import type { EmergencyEvent, EmergencyStatus, RiskLevel } from '../types/api'
import { formatErrorMessage } from '../utils/errors'
import { formatConfidence, formatDateTime } from '../utils/formatters'

const STATUS_FILTERS: (EmergencyStatus | '')[] = [
  '',
  'OPEN',
  'ACKNOWLEDGED',
  'RESOLVED',
  'CANCELLED',
]

const RISK_FILTERS: (RiskLevel | '')[] = ['', 'NORMAL', 'LOW', 'ELEVATED', 'HIGH', 'CRITICAL']

export function EmergencyHistoryPage() {
  const [items, setItems] = useState<EmergencyEvent[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [statusFilter, setStatusFilter] = useState<EmergencyStatus | ''>('')
  const [riskFilter, setRiskFilter] = useState<RiskLevel | ''>('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const pageSize = 15

  const loadHistory = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await emergencyService.listEmergencies({
        page,
        page_size: pageSize,
        ...(statusFilter ? { status: statusFilter } : {}),
        ...(riskFilter ? { risk_level: riskFilter } : {}),
      })
      setItems(res.items)
      setTotal(res.total)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [page, riskFilter, statusFilter])

  useEffect(() => {
    void loadHistory()
  }, [loadHistory])

  const totalPages = Math.max(1, Math.ceil(total / pageSize))

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Emergency History</h1>
          <p className="text-xs text-zinc-400 mt-1">
            Auditable record of all detected and manual emergency events (up to 90-day query window).
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadHistory()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.07] cursor-pointer self-start"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      {/* Filters */}
      <GlassCard className="p-4 flex flex-wrap items-center gap-3">
        <div className="inline-flex items-center gap-1.5 text-xs text-zinc-400 mr-1">
          <Filter className="h-3.5 w-3.5" />
          Filters:
        </div>

        <select
          aria-label="Filter by emergency status"
          value={statusFilter}
          onChange={(e) => {
            setPage(1)
            setStatusFilter(e.target.value as EmergencyStatus | '')
          }}
          className="rounded-xl bg-zinc-950 border border-white/10 px-3 py-1.5 text-xs text-white"
        >
          {STATUS_FILTERS.map((s) => (
            <option key={s || 'ALL'} value={s}>
              {s ? `Status: ${s}` : 'All Statuses'}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by risk level"
          value={riskFilter}
          onChange={(e) => {
            setPage(1)
            setRiskFilter(e.target.value as RiskLevel | '')
          }}
          className="rounded-xl bg-zinc-950 border border-white/10 px-3 py-1.5 text-xs text-white"
        >
          {RISK_FILTERS.map((r) => (
            <option key={r || 'ALL'} value={r}>
              {r ? `Risk: ${r}` : 'All Risk Levels'}
            </option>
          ))}
        </select>

        <span className="ml-auto text-xs text-zinc-400">{total} total record(s)</span>
      </GlassCard>

      {error ? <ErrorBanner message={error} onRetry={() => void loadHistory()} /> : null}

      {loading ? (
        <GlassCard className="p-6">
          <LoadingState label="Loading emergency history..." />
        </GlassCard>
      ) : items.length === 0 ? (
        <GlassCard className="p-6">
          <EmptyState
            icon={<Clock className="h-6 w-6" />}
            title="No Matching Emergency Events"
            description="No emergency events match the selected filters, or no emergencies have been logged on your account yet."
          />
        </GlassCard>
      ) : (
        <div className="space-y-3">
          {items.map((ev) => (
            <GlassCard key={ev.id} className="p-4 sm:p-5">
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                <div className="space-y-1.5">
                  <div className="flex items-center gap-2 flex-wrap">
                    <StatusBadge tone={getRiskTone(ev.detection.risk_level)}>
                      {ev.detection.risk_level}
                    </StatusBadge>
                    <StatusBadge tone={getEmergencyStatusTone(ev.status)}>{ev.status}</StatusBadge>
                    <span className="text-sm font-semibold text-white capitalize">
                      {ev.detection.classification.replace(/_/g, ' ')}
                    </span>
                  </div>
                  <div className="text-xs text-zinc-400 flex flex-wrap gap-x-4 gap-y-1">
                    <span>Occurred: {formatDateTime(ev.occurred_at)}</span>
                    <span>Confidence: {formatConfidence(ev.detection.confidence)}</span>
                    <span>Source: {ev.source}</span>
                    <span>
                      Notifications: {ev.notification_summary.queued} queued,{' '}
                      {ev.notification_summary.failed} failed
                    </span>
                  </div>
                </div>

                <Link
                  to={`/emergency/${ev.id}`}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/[0.08] transition-colors self-start md:self-auto shrink-0"
                >
                  View Event
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </GlassCard>
          ))}

          {totalPages > 1 ? (
            <div className="flex items-center justify-between pt-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-xl border border-white/10 px-3.5 py-2 text-xs text-zinc-200 hover:bg-white/5 disabled:opacity-40 cursor-pointer"
              >
                Previous
              </button>
              <span className="text-xs text-zinc-400">
                Page {page} of {totalPages}
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="rounded-xl border border-white/10 px-3.5 py-2 text-xs text-zinc-200 hover:bg-white/5 disabled:opacity-40 cursor-pointer"
              >
                Next
              </button>
            </div>
          ) : null}
        </div>
      )}
    </div>
  )
}
