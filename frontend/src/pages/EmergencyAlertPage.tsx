import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  AlertOctagon,
  Bell,
  CheckCircle2,
  MapPin,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  XCircle,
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
import { LiveSafetyMap } from '../components/map/LiveSafetyMap'
import { useProtection } from '../hooks/useProtection'
import { useWebSocketChannel } from '../hooks/useWebSocketChannel'
import { contactsService } from '../services/contactsService'
import { emergencyService } from '../services/emergencyService'
import { locationService } from '../services/locationService'
import { notificationService } from '../services/notificationService'
import type {
  EmergencyEvent,
  NotificationItem,
  TrustedContact,
  WsServerMessage,
} from '../types/api'
import { formatErrorMessage } from '../utils/errors'
import {
  createClientUuid,
  formatConfidence,
  formatDateTime,
  formatRelativeTime,
} from '../utils/formatters'

export function EmergencyAlertPage() {
  const { eventId } = useParams<{ eventId: string }>()
  const navigate = useNavigate()
  const {
    currentCoordinates,
    activeSharingSession,
    setActiveSharingSession,
    requestLocationPermission,
    isLocating,
  } = useProtection()

  const [event, setEvent] = useState<EmergencyEvent | null>(null)
  const [notifications, setNotifications] = useState<NotificationItem[]>([])
  const [contacts, setContacts] = useState<TrustedContact[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [ackMessage, setAckMessage] = useState('')
  const [resolutionReason, setResolutionReason] = useState('Reached safety')
  const [showSosConfirm, setShowSosConfirm] = useState(false)

  const loadEmergencyData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [contactsRes, notificationsRes] = await Promise.all([
        contactsService.listContacts(1, 25),
        notificationService.listNotifications({ page: 1, page_size: 25 }),
      ])
      setContacts(contactsRes.items)

      let targetEvent: EmergencyEvent | null = null
      if (eventId) {
        targetEvent = await emergencyService.getEmergency(eventId)
      } else {
        const list = await emergencyService.listEmergencies({ page: 1, page_size: 10 })
        targetEvent =
          list.items.find((item) => item.status === 'OPEN' || item.status === 'ACKNOWLEDGED') ??
          null
      }

      setEvent(targetEvent)
      if (targetEvent) {
        setNotifications(notificationsRes.items.filter((n) => n.event_id === targetEvent.id))
      } else {
        setNotifications([])
      }
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [eventId])

  useEffect(() => {
    void loadEmergencyData()
  }, [loadEmergencyData])

  const isNonTerminal = event?.status === 'OPEN' || event?.status === 'ACKNOWLEDGED'

  const handleEmergencyWsMessage = useCallback(
    (msg: WsServerMessage) => {
      if (msg.type === 'emergency.updated' && event && msg.event_id === event.id) {
        setEvent((prev) => (prev ? { ...prev, status: msg.status } : prev))
      } else if (msg.type === 'notification.updated') {
        setNotifications((prev) =>
          prev.map((n) => (n.id === msg.notification_id ? { ...n, status: msg.status } : n)),
        )
      }
    },
    [event],
  )

  const { status: wsStatus } = useWebSocketChannel(
    'emergency',
    event?.id,
    Boolean(event && isNonTerminal),
    handleEmergencyWsMessage,
  )

  async function handleAcknowledge() {
    if (!event) return
    setActionBusy(true)
    setError(null)
    try {
      const res = await emergencyService.acknowledgeEmergency(event.id, ackMessage.trim() || undefined)
      setEvent((prev) =>
        prev ? { ...prev, status: res.status, acknowledged_at: res.acknowledged_at } : prev,
      )
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function handleResolve(resolution: 'RESOLVED' | 'CANCELLED') {
    if (!event) return
    const reason = resolutionReason.trim() || (resolution === 'RESOLVED' ? 'Reached safety' : 'False alarm')
    setActionBusy(true)
    setError(null)
    try {
      const updated = await emergencyService.resolveEmergency(event.id, resolution, reason)
      setEvent(updated)
      if (activeSharingSession?.event_id === updated.id) {
        setActiveSharingSession(null)
      }
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function handleStartLocationShare() {
    if (!event) return
    const verifiedContactIds = contacts
      .filter((c) => c.verified_channels.length > 0)
      .map((c) => c.id)
      .slice(0, 10)

    if (verifiedContactIds.length === 0) {
      setError(
        'Location sharing requires at least one verified trusted contact. Verify contacts first.',
      )
      return
    }

    setActionBusy(true)
    setError(null)
    try {
      const session = await locationService.startLocationSharing({
        event_id: event.id,
        contact_ids: verifiedContactIds,
        expires_in_seconds: 3600,
      })
      setActiveSharingSession(session)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function handleStopLocationShare() {
    if (!activeSharingSession) return
    setActionBusy(true)
    setError(null)
    try {
      const stopped = await locationService.stopLocationSharing(activeSharingSession.id)
      setActiveSharingSession(stopped)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  async function handleManualSosDispatch() {
    setActionBusy(true)
    setError(null)
    try {
      const now = new Date().toISOString()
      const coords = currentCoordinates ?? (await requestLocationPermission())
      const created = await emergencyService.createEmergency({
        source: 'mobile_app',
        source_event_id: createClientUuid(),
        occurred_at: now,
        detection: {
          timestamp: now,
          classification: 'manual_sos',
          confidence: 1,
          risk_score: 1,
          risk_level: 'CRITICAL',
          events: ['manual_sos'],
          model_version: 'web-manual-1.0',
        },
        location: coords
          ? {
              latitude: coords.latitude,
              longitude: coords.longitude,
              accuracy_m: coords.accuracy_m,
              recorded_at: coords.recorded_at,
            }
          : null,
      })
      setShowSosConfirm(false)
      setEvent(created)
      navigate(`/emergency/${created.id}`, { replace: true })
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setActionBusy(false)
    }
  }

  const verifiedContactsCount = useMemo(
    () => contacts.filter((c) => c.verified_channels.length > 0).length,
    [contacts],
  )

  const mapPoint = event?.location ?? currentCoordinates

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Emergency Alert Center</h1>
          <p className="text-xs text-zinc-400 mt-1">
            Real-time emergency status, risk telemetry, notification delivery, and contact
            acknowledgment.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => void loadEmergencyData()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.07] transition-colors cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setShowSosConfirm(true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer"
          >
            <AlertOctagon className="h-3.5 w-3.5" />
            Manual SOS
          </button>
        </div>
      </div>

      {error ? <ErrorBanner message={error} onRetry={() => void loadEmergencyData()} /> : null}

      {loading ? (
        <GlassCard className="p-6">
          <LoadingState label="Checking backend for active emergencies..." />
        </GlassCard>
      ) : !event ? (
        <GlassCard className="p-6 sm:p-10">
          <EmptyState
            icon={<ShieldCheck className="h-6 w-6 text-emerald-400" />}
            title="No Active Emergency Detected"
            description="There are currently no OPEN or ACKNOWLEDGED emergency events on your account. HushGuard never fabricates alert events. You can review past records in Emergency History or manually dispatch an SOS if you are in danger."
            action={
              <div className="flex flex-wrap items-center justify-center gap-3">
                <Link
                  to="/history"
                  className="rounded-xl border border-white/10 bg-white/[0.04] px-4 py-2 text-xs font-semibold text-white hover:bg-white/[0.08]"
                >
                  View Emergency History
                </Link>
                <Link
                  to="/protection"
                  className="rounded-xl bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/15"
                >
                  Open Protection Mode
                </Link>
              </div>
            }
          />
        </GlassCard>
      ) : (
        <div className="space-y-6">
          {/* Primary Emergency Banner */}
          <GlassCard variant={isNonTerminal ? 'alert' : 'default'} className="p-6 space-y-5">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="space-y-2">
                <div className="flex items-center gap-2 flex-wrap">
                  <StatusBadge tone={getRiskTone(event.detection.risk_level)} pulse={isNonTerminal}>
                    RISK: {event.detection.risk_level}
                  </StatusBadge>
                  <StatusBadge tone={getEmergencyStatusTone(event.status)}>
                    STATUS: {event.status}
                  </StatusBadge>
                  <StatusBadge tone={wsStatus === 'open' ? 'success' : 'neutral'}>
                    <Radio className="h-3 w-3" />
                    WS: {wsStatus.toUpperCase()}
                  </StatusBadge>
                </div>
                <h2 className="text-xl sm:text-2xl font-bold text-white capitalize">
                  {event.detection.classification.replace(/_/g, ' ')} Detected
                </h2>
                <p className="text-xs text-zinc-300">
                  Occurred {formatDateTime(event.occurred_at)} ({formatRelativeTime(event.occurred_at)})
                  · Source: <span className="font-mono">{event.source}</span> · Model{' '}
                  <span className="font-mono">{event.detection.model_version}</span>
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3 shrink-0">
                <div className="rounded-xl bg-black/35 border border-white/10 px-4 py-2.5">
                  <div className="text-[11px] text-zinc-400">Risk Score</div>
                  <div className="text-lg font-bold font-mono text-white">
                    {formatConfidence(event.detection.risk_score)}
                  </div>
                </div>
                <div className="rounded-xl bg-black/35 border border-white/10 px-4 py-2.5">
                  <div className="text-[11px] text-zinc-400">Confidence</div>
                  <div className="text-lg font-bold font-mono text-white">
                    {formatConfidence(event.detection.confidence)}
                  </div>
                </div>
              </div>
            </div>

            {isNonTerminal ? (
              <div className="border-t border-white/10 pt-4 grid md:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <label htmlFor="ack-msg" className="block text-xs font-medium text-zinc-300">
                    Acknowledge Emergency (optional note)
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="ack-msg"
                      type="text"
                      maxLength={240}
                      value={ackMessage}
                      onChange={(e) => setAckMessage(e.target.value)}
                      placeholder="I am safe / checking status"
                      className="flex-1 rounded-xl bg-black/40 border border-white/10 px-3 py-2 text-xs text-white placeholder:text-zinc-500 focus:outline-none focus:border-red-400"
                    />
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => void handleAcknowledge()}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500/20 border border-amber-500/40 px-3.5 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/30 cursor-pointer disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Acknowledge
                    </button>
                  </div>
                </div>

                <div className="space-y-2">
                  <label htmlFor="resolve-reason" className="block text-xs font-medium text-zinc-300">
                    Resolve or Cancel Event
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="resolve-reason"
                      type="text"
                      maxLength={240}
                      value={resolutionReason}
                      onChange={(e) => setResolutionReason(e.target.value)}
                      className="flex-1 rounded-xl bg-black/40 border border-white/10 px-3 py-2 text-xs text-white focus:outline-none focus:border-emerald-400"
                    />
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => void handleResolve('RESOLVED')}
                      className="inline-flex items-center gap-1 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 cursor-pointer disabled:opacity-50"
                    >
                      Resolve
                    </button>
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => void handleResolve('CANCELLED')}
                      className="inline-flex items-center gap-1 rounded-xl border border-white/15 bg-white/5 px-3 py-2 text-xs font-semibold text-zinc-200 hover:bg-white/10 cursor-pointer disabled:opacity-50"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Cancel
                    </button>
                  </div>
                </div>
              </div>
            ) : null}
          </GlassCard>

          <div className="grid lg:grid-cols-12 gap-6">
            {/* Location Sharing & Map */}
            <GlassCard className="lg:col-span-7 p-5 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <MapPin className="h-4 w-4 text-red-400" />
                  <div>
                    <h3 className="text-sm font-semibold text-white">Location Sharing Status</h3>
                    <p className="text-xs text-zinc-400">
                      {activeSharingSession?.status === 'ACTIVE'
                        ? `Active share with ${activeSharingSession.contact_ids.length} contact(s) until ${formatDateTime(activeSharingSession.expires_at)}`
                        : 'Location sharing is currently inactive for this event.'}
                    </p>
                  </div>
                </div>

                {isNonTerminal ? (
                  activeSharingSession?.status === 'ACTIVE' &&
                  activeSharingSession.event_id === event.id ? (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => void handleStopLocationShare()}
                      className="rounded-xl border border-red-500/40 bg-red-500/15 px-3.5 py-2 text-xs font-semibold text-red-200 hover:bg-red-500/25 cursor-pointer disabled:opacity-50"
                    >
                      Stop Location Share
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => void handleStartLocationShare()}
                      className="rounded-xl bg-white/10 border border-white/15 px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/15 cursor-pointer disabled:opacity-50"
                    >
                      Share Live GPS ({verifiedContactsCount} verified)
                    </button>
                  )
                ) : null}
              </div>

              <LiveSafetyMap
                currentLocation={mapPoint}
                heightClassName="h-[320px]"
                isEmergency={isNonTerminal}
                onRequestLocation={() => void requestLocationPermission()}
                isLocating={isLocating}
              />
            </GlassCard>

            {/* Notifications & Contact Acknowledgment */}
            <div className="lg:col-span-5 space-y-6">
              <GlassCard className="p-5 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Bell className="h-4 w-4 text-zinc-300" />
                    <h3 className="text-sm font-semibold text-white">Notification Delivery Status</h3>
                  </div>
                  <StatusBadge tone="neutral">
                    Queued: {event.notification_summary.queued} · Failed:{' '}
                    {event.notification_summary.failed}
                  </StatusBadge>
                </div>

                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-xl bg-white/[0.03] border border-white/[0.06] p-2.5">
                    <div className="text-xs text-zinc-400">Queued</div>
                    <div className="text-base font-bold text-sky-300">
                      {event.notification_summary.queued}
                    </div>
                  </div>
                  <div className="rounded-xl bg-white/[0.03] border border-white/[0.06] p-2.5">
                    <div className="text-xs text-zinc-400">Disabled</div>
                    <div className="text-base font-bold text-amber-300">
                      {event.notification_summary.disabled}
                    </div>
                  </div>
                  <div className="rounded-xl bg-white/[0.03] border border-white/[0.06] p-2.5">
                    <div className="text-xs text-zinc-400">Failed</div>
                    <div className="text-base font-bold text-red-300">
                      {event.notification_summary.failed}
                    </div>
                  </div>
                </div>

                {notifications.length === 0 ? (
                  <p className="text-xs text-zinc-400">
                    No individual notification records returned for this event yet.
                  </p>
                ) : (
                  <div className="space-y-2 max-h-52 overflow-y-auto">
                    {notifications.map((n) => (
                      <div
                        key={n.id}
                        className="flex items-center justify-between rounded-xl bg-white/[0.03] border border-white/[0.06] px-3 py-2 text-xs"
                      >
                        <div>
                          <span className="font-semibold uppercase text-white">{n.channel}</span>
                          <span className="ml-2 text-zinc-500">
                            {formatRelativeTime(n.updated_at)}
                          </span>
                        </div>
                        <StatusBadge tone={getNotificationTone(n.status)}>{n.status}</StatusBadge>
                      </div>
                    ))}
                  </div>
                )}
              </GlassCard>

              <GlassCard className="p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">
                    Trusted Contact Acknowledgment
                  </h3>
                  <StatusBadge
                    tone={event.status === 'ACKNOWLEDGED' ? 'success' : 'neutral'}
                  >
                    {event.status === 'ACKNOWLEDGED' ? 'Acknowledged' : 'Awaiting'}
                  </StatusBadge>
                </div>
                <p className="text-xs text-zinc-400 leading-relaxed">
                  {event.acknowledged_at
                    ? `Event was acknowledged at ${formatDateTime(event.acknowledged_at)}.`
                    : 'No contact or owner acknowledgment recorded yet.'}
                </p>
              </GlassCard>
            </div>
          </div>
        </div>
      )}

      {/* Manual SOS Confirmation Modal */}
      {showSosConfirm ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
        >
          <GlassCard variant="alert" className="w-full max-w-md p-6 space-y-4">
            <div className="flex items-center gap-3">
              <ShieldAlert className="h-6 w-6 text-red-400" />
              <h2 className="text-base font-bold text-white">Confirm Manual SOS Dispatch</h2>
            </div>
            <p className="text-xs leading-relaxed text-zinc-300">
              This sends a real <strong className="text-white">CRITICAL</strong> emergency event to
              the HushGuard backend using your account credentials and current GPS coordinates (if
              granted). Configured notification jobs for verified trusted contacts will be queued.
            </p>
            <div className="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                onClick={() => setShowSosConfirm(false)}
                disabled={actionBusy}
                className="rounded-xl border border-white/15 px-4 py-2 text-xs font-medium text-zinc-200 hover:bg-white/5 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleManualSosDispatch()}
                disabled={actionBusy}
                className="rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 cursor-pointer disabled:opacity-50"
              >
                {actionBusy ? 'Dispatching...' : 'Dispatch Real SOS'}
              </button>
            </div>
          </GlassCard>
        </div>
      ) : null}
    </div>
  )
}
