import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  ArrowUpRight,
  Bell,
  Clock,
  MapPin,
  Mic,
  RefreshCw,
  ShieldAlert,
  Users,
} from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { LoadingState } from '../components/common/LoadingState'
import {
  getEmergencyStatusTone,
  getNotificationTone,
  getRiskTone,
  StatusBadge,
} from '../components/common/StatusBadge'
import { useAuth } from '../hooks/useAuth'
import { useProtection } from '../hooks/useProtection'
import { contactsService } from '../services/contactsService'
import { emergencyService } from '../services/emergencyService'
import { notificationService } from '../services/notificationService'
import type { EmergencyEvent, NotificationItem, TrustedContact } from '../types/api'
import { formatErrorMessage } from '../utils/errors'
import { formatConfidence, formatDateTime, formatRelativeTime } from '../utils/formatters'

export function DashboardPage() {
  const { user } = useAuth()
  const {
    protectionArmed,
    microphonePermission,
    locationPermission,
    backendConnection,
    androidMonitoringConnected,
    refreshEnvironmentStatus,
  } = useProtection()

  const [contacts, setContacts] = useState<TrustedContact[]>([])
  const [emergencies, setEmergencies] = useState<EmergencyEvent[]>([])
  const [notifications, setNotifications] = useState<NotificationItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadDashboard = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [contactsRes, emergenciesRes, notificationsRes] = await Promise.all([
        contactsService.listContacts(1, 10),
        emergencyService.listEmergencies({ page: 1, page_size: 10 }),
        notificationService.listNotifications({ page: 1, page_size: 8 }),
      ])
      setContacts(contactsRes.items)
      setEmergencies(emergenciesRes.items)
      setNotifications(notificationsRes.items)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadDashboard()
  }, [loadDashboard])

  const activeEmergencies = emergencies.filter(
    (e) => e.status === 'OPEN' || e.status === 'ACKNOWLEDGED',
  )

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Safety Command{user?.display_name ? ` — ${user.display_name}` : ''}
          </h1>
          <p className="text-xs text-zinc-400 mt-1">
            Live overview of protection readiness, permissions, contacts, and backend events.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => {
              void refreshEnvironmentStatus()
              void loadDashboard()
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.07] transition-colors cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          <Link
            to="/protection"
            className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 transition-colors"
          >
            <Activity className="h-3.5 w-3.5" />
            Protection Mode
          </Link>
        </div>
      </div>

      {error ? <ErrorBanner message={error} onRetry={() => void loadDashboard()} /> : null}

      {/* Top Status Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <GlassCard className="p-5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-zinc-400">Protection Status</span>
            <Activity className="h-4 w-4 text-red-400" />
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-lg font-semibold text-white">
              {protectionArmed ? 'Armed (Web)' : 'Disarmed'}
            </span>
            <StatusBadge tone={protectionArmed ? 'danger' : 'neutral'} pulse={protectionArmed}>
              {protectionArmed ? 'Armed' : 'Standby'}
            </StatusBadge>
          </div>
          <p className="text-[11px] text-zinc-400">
            Android Background Service:{' '}
            <span className="text-zinc-200">
              {androidMonitoringConnected ? 'Connected' : 'Not connected'}
            </span>
          </p>
        </GlassCard>

        <GlassCard className="p-5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-zinc-400">Monitoring &amp; API</span>
            <Mic className="h-4 w-4 text-zinc-300" />
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-lg font-semibold text-white capitalize">
              Mic: {microphonePermission}
            </span>
            <StatusBadge
              tone={
                backendConnection === 'connected'
                  ? 'success'
                  : backendConnection === 'checking'
                    ? 'info'
                    : 'warning'
              }
            >
              {backendConnection === 'connected' ? 'API Ready' : 'API Offline'}
            </StatusBadge>
          </div>
          <p className="text-[11px] text-zinc-400">
            Background mic monitoring requires the HushGuard Android app.
          </p>
        </GlassCard>

        <GlassCard className="p-5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-zinc-400">Location Permission</span>
            <MapPin className="h-4 w-4 text-sky-400" />
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-lg font-semibold text-white capitalize">
              {locationPermission}
            </span>
            <StatusBadge
              tone={
                locationPermission === 'granted'
                  ? 'success'
                  : locationPermission === 'denied'
                    ? 'danger'
                    : 'warning'
              }
            >
              GPS
            </StatusBadge>
          </div>
          <Link
            to="/location"
            className="inline-flex items-center gap-1 text-[11px] text-sky-400 hover:text-sky-300"
          >
            Open Live Location <ArrowUpRight className="h-3 w-3" />
          </Link>
        </GlassCard>

        <GlassCard className="p-5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-zinc-400">Trusted Contacts</span>
            <Users className="h-4 w-4 text-emerald-400" />
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-lg font-semibold text-white">{contacts.length}</span>
            <StatusBadge tone={contacts.length > 0 ? 'success' : 'warning'}>
              {contacts.filter((c) => c.verified_channels.length > 0).length} verified
            </StatusBadge>
          </div>
          <Link
            to="/contacts"
            className="inline-flex items-center gap-1 text-[11px] text-zinc-300 hover:text-white"
          >
            Manage contacts <ArrowUpRight className="h-3 w-3" />
          </Link>
        </GlassCard>
      </div>

      {loading ? (
        <GlassCard className="p-6">
          <LoadingState label="Loading live data from HushGuard backend..." />
        </GlassCard>
      ) : (
        <div className="grid lg:grid-cols-12 gap-6">
          {/* Active & Recent Emergencies */}
          <GlassCard
            variant={activeEmergencies.length > 0 ? 'alert' : 'default'}
            className="lg:col-span-7 p-6 space-y-4"
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <ShieldAlert
                  className={`h-5 w-5 ${
                    activeEmergencies.length > 0 ? 'text-red-400' : 'text-zinc-400'
                  }`}
                />
                <div>
                  <h2 className="text-base font-semibold text-white">Recent Emergency Events</h2>
                  <p className="text-xs text-zinc-400">
                    {activeEmergencies.length > 0
                      ? `${activeEmergencies.length} active emergency event(s) require attention`
                      : 'No active emergency alerts right now'}
                  </p>
                </div>
              </div>
              <Link
                to="/history"
                className="text-xs font-medium text-zinc-300 hover:text-white inline-flex items-center gap-1"
              >
                Full History <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {emergencies.length === 0 ? (
              <EmptyState
                icon={<Clock className="h-5 w-5" />}
                title="No Emergency Events Recorded"
                description="When the HushGuard AI engine or your companion triggers an emergency, verified event details appear here."
              />
            ) : (
              <div className="space-y-2.5">
                {emergencies.slice(0, 5).map((ev) => (
                  <Link
                    key={ev.id}
                    to={`/emergency/${ev.id}`}
                    className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-xl bg-black/30 border border-white/[0.07] p-3.5 hover:border-white/20 transition-colors"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <StatusBadge tone={getRiskTone(ev.detection.risk_level)}>
                          {ev.detection.risk_level}
                        </StatusBadge>
                        <StatusBadge tone={getEmergencyStatusTone(ev.status)}>
                          {ev.status}
                        </StatusBadge>
                        <span className="text-xs font-semibold text-white capitalize">
                          {ev.detection.classification.replace(/_/g, ' ')}
                        </span>
                      </div>
                      <p className="text-[11px] text-zinc-400">
                        Confidence {formatConfidence(ev.detection.confidence)} ·{' '}
                        {formatDateTime(ev.occurred_at)}
                      </p>
                    </div>
                    <span className="text-xs font-medium text-zinc-300 inline-flex items-center gap-1 shrink-0">
                      Inspect <ArrowUpRight className="h-3.5 w-3.5" />
                    </span>
                  </Link>
                ))}
              </div>
            )}
          </GlassCard>

          {/* Notification Delivery & Contacts Preview */}
          <div className="lg:col-span-5 space-y-6">
            <GlassCard className="p-6 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Bell className="h-4 w-4 text-zinc-300" />
                  <h2 className="text-base font-semibold text-white">Notification Status</h2>
                </div>
                <span className="text-xs text-zinc-400">{notifications.length} recent</span>
              </div>

              {notifications.length === 0 ? (
                <EmptyState
                  title="No Notifications Yet"
                  description="Emergency alert delivery logs (QUEUED, SENT, DELIVERED, FAILED, DISABLED) will appear here."
                />
              ) : (
                <div className="space-y-2">
                  {notifications.slice(0, 4).map((n) => (
                    <div
                      key={n.id}
                      className="flex items-center justify-between rounded-xl bg-white/[0.03] border border-white/[0.06] px-3.5 py-2.5"
                    >
                      <div>
                        <div className="text-xs font-medium text-white uppercase">{n.channel}</div>
                        <div className="text-[11px] text-zinc-500">
                          {formatRelativeTime(n.updated_at)}
                        </div>
                      </div>
                      <StatusBadge tone={getNotificationTone(n.status)}>{n.status}</StatusBadge>
                    </div>
                  ))}
                </div>
              )}
            </GlassCard>

            <GlassCard className="p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-white">Trusted Contacts</h2>
                <Link to="/contacts" className="text-xs text-red-400 hover:text-red-300">
                  Manage
                </Link>
              </div>
              {contacts.length === 0 ? (
                <EmptyState
                  title="No Trusted Contacts Configured"
                  description="Add at least one emergency contact so alerts and live location shares have recipients."
                  action={
                    <Link
                      to="/contacts"
                      className="inline-flex items-center rounded-xl bg-white/10 px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/15"
                    >
                      Add Trusted Contact
                    </Link>
                  }
                />
              ) : (
                <div className="space-y-2">
                  {contacts.slice(0, 4).map((c) => (
                    <div
                      key={c.id}
                      className="flex items-center justify-between rounded-xl bg-white/[0.03] border border-white/[0.06] px-3.5 py-2.5"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-white truncate">
                          {c.display_name}
                        </div>
                        <div className="text-[11px] text-zinc-500 truncate">
                          {c.relationship || 'Trusted Contact'} ·{' '}
                          {c.notification_channels.join(', ').toUpperCase()}
                        </div>
                      </div>
                      <StatusBadge tone={c.verified_channels.length > 0 ? 'success' : 'warning'}>
                        {c.verified_channels.length > 0 ? 'Verified' : 'Unverified'}
                      </StatusBadge>
                    </div>
                  ))}
                </div>
              )}
            </GlassCard>
          </div>
        </div>
      )}
    </div>
  )
}
