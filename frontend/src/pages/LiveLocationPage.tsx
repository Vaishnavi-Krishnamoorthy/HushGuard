import { useCallback, useEffect, useState } from 'react'
import { LocateFixed, MapPin, Navigation, Radio, RefreshCw, Share2, Square } from 'lucide-react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { LoadingState } from '../components/common/LoadingState'
import { PermissionNoticeModal } from '../components/common/PermissionNoticeModal'
import { StatusBadge } from '../components/common/StatusBadge'
import { LiveSafetyMap } from '../components/map/LiveSafetyMap'
import { useProtection } from '../hooks/useProtection'
import { useWebSocketChannel } from '../hooks/useWebSocketChannel'
import { contactsService } from '../services/contactsService'
import { emergencyService } from '../services/emergencyService'
import { locationService } from '../services/locationService'
import type {
  EmergencyEvent,
  LocationPoint,
  TrustedContact,
  WsServerMessage,
} from '../types/api'
import { formatErrorMessage } from '../utils/errors'
import { formatAccuracy, formatCoordinates, formatDateTime } from '../utils/formatters'

export function LiveLocationPage() {
  const {
    locationPermission,
    currentCoordinates,
    locationError,
    isLocating,
    isWatchingLocation,
    activeSharingSession,
    setActiveSharingSession,
    requestLocationPermission,
    startLocationWatch,
    stopLocationWatch,
  } = useProtection()

  const [backendCurrent, setBackendCurrent] = useState<LocationPoint | null>(null)
  const [historyPoints, setHistoryPoints] = useState<LocationPoint[]>([])
  const [activeEmergencies, setActiveEmergencies] = useState<EmergencyEvent[]>([])
  const [verifiedContacts, setVerifiedContacts] = useState<TrustedContact[]>([])
  const [selectedEventId, setSelectedEventId] = useState('')
  const [selectedContactIds, setSelectedContactIds] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [permModalOpen, setPermModalOpen] = useState(false)
  const [syncToBackend, setSyncToBackend] = useState(true)
  const [sharingBusy, setSharingBusy] = useState(false)

  const loadLocationData = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [currentRes, historyRes, emergenciesRes, contactsRes] = await Promise.all([
        locationService.getCurrentLocation(),
        locationService.getLocationHistory({ page: 1, page_size: 25 }),
        emergencyService.listEmergencies({ page: 1, page_size: 10 }),
        contactsService.listContacts(1, 25),
      ])

      setBackendCurrent(currentRes)
      setHistoryPoints(historyRes.items)

      const openEvents = emergenciesRes.items.filter(
        (e) => e.status === 'OPEN' || e.status === 'ACKNOWLEDGED',
      )
      setActiveEmergencies(openEvents)
      if (openEvents.length > 0 && !selectedEventId) {
        setSelectedEventId(openEvents[0].id)
      }

      const verified = contactsRes.items.filter((c) => c.verified_channels.length > 0)
      setVerifiedContacts(verified)
      if (verified.length > 0 && selectedContactIds.length === 0) {
        setSelectedContactIds(verified.map((c) => c.id).slice(0, 10))
      }
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [selectedContactIds.length, selectedEventId])

  useEffect(() => {
    void loadLocationData()
  }, [loadLocationData])

  const handleWsLocation = useCallback((msg: WsServerMessage) => {
    if (msg.type === 'location.updated') {
      const point: LocationPoint = {
        latitude: msg.latitude,
        longitude: msg.longitude,
        accuracy_m: msg.accuracy_m,
        recorded_at: msg.recorded_at,
        maps_url: msg.maps_url,
      }
      setBackendCurrent(point)
      setHistoryPoints((prev) => [point, ...prev].slice(0, 50))
    }
  }, [])

  const { status: wsStatus } = useWebSocketChannel(
    'location',
    activeSharingSession?.id,
    Boolean(activeSharingSession && activeSharingSession.status === 'ACTIVE'),
    handleWsLocation,
  )

  async function handleAcquireFix() {
    setPermModalOpen(false)
    const pt = await requestLocationPermission()
    if (pt && syncToBackend) {
      try {
        const saved = await locationService.reportLocation({
          latitude: pt.latitude,
          longitude: pt.longitude,
          accuracy_m: pt.accuracy_m,
          recorded_at: pt.recorded_at,
          ...(selectedEventId ? { event_id: selectedEventId } : {}),
          ...(activeSharingSession?.status === 'ACTIVE'
            ? { sharing_session_id: activeSharingSession.id }
            : {}),
        })
        setBackendCurrent(saved)
        setHistoryPoints((prev) => [saved, ...prev])
      } catch (err) {
        setError(formatErrorMessage(err))
      }
    }
  }

  function handleToggleWatch() {
    if (isWatchingLocation) {
      stopLocationWatch()
    } else {
      startLocationWatch({
        reportToBackend: syncToBackend,
        eventId: selectedEventId || undefined,
        sessionId: activeSharingSession?.status === 'ACTIVE' ? activeSharingSession.id : undefined,
      })
    }
  }

  async function handleStartSharing() {
    if (!selectedEventId) {
      return setError('An active (OPEN or ACKNOWLEDGED) emergency event is required to share location.')
    }
    if (selectedContactIds.length === 0) {
      return setError('Select at least one verified trusted contact.')
    }
    setSharingBusy(true)
    setError(null)
    try {
      const session = await locationService.startLocationSharing({
        event_id: selectedEventId,
        contact_ids: selectedContactIds,
        expires_in_seconds: 3600,
      })
      setActiveSharingSession(session)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setSharingBusy(false)
    }
  }

  async function handleStopSharing() {
    if (!activeSharingSession) return
    setSharingBusy(true)
    setError(null)
    try {
      const stopped = await locationService.stopLocationSharing(activeSharingSession.id)
      setActiveSharingSession(stopped)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setSharingBusy(false)
    }
  }

  const displayedPoint = currentCoordinates ?? backendCurrent

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Live Location Tracking</h1>
          <p className="text-xs text-zinc-400 mt-1">
            Private by default. Coordinates update only from real browser geolocation or verified
            backend points.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void loadLocationData()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.07] cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>

          <button
            type="button"
            onClick={() => setPermModalOpen(true)}
            disabled={isLocating}
            className="inline-flex items-center gap-1.5 rounded-xl bg-white/10 border border-white/10 px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/15 cursor-pointer disabled:opacity-50"
          >
            <LocateFixed className="h-3.5 w-3.5 text-sky-400" />
            {isLocating ? 'Locating...' : 'Acquire GPS Fix'}
          </button>

          <button
            type="button"
            onClick={handleToggleWatch}
            className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold transition-colors cursor-pointer ${
              isWatchingLocation
                ? 'bg-red-600 text-white hover:bg-red-500'
                : 'bg-sky-600 text-white hover:bg-sky-500'
            }`}
          >
            {isWatchingLocation ? (
              <>
                <Square className="h-3.5 w-3.5" />
                Stop Live Watch
              </>
            ) : (
              <>
                <Navigation className="h-3.5 w-3.5" />
                Start Live Watch
              </>
            )}
          </button>
        </div>
      </div>

      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}
      {locationError ? <ErrorBanner message={locationError} /> : null}

      {/* Map + Telemetry */}
      <div className="grid lg:grid-cols-12 gap-6">
        <GlassCard className="lg:col-span-8 p-4 sm:p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 flex-wrap">
              <StatusBadge tone={locationPermission === 'granted' ? 'success' : 'warning'}>
                Permission: {locationPermission.toUpperCase()}
              </StatusBadge>
              <StatusBadge tone={isWatchingLocation ? 'info' : 'neutral'} pulse={isWatchingLocation}>
                {isWatchingLocation ? 'LIVE WATCHING' : 'WATCH IDLE'}
              </StatusBadge>
              {activeSharingSession?.status === 'ACTIVE' ? (
                <StatusBadge tone="danger" pulse>
                  <Radio className="h-3 w-3" />
                  SHARING ACTIVE (WS: {wsStatus.toUpperCase()})
                </StatusBadge>
              ) : null}
            </div>

            <label className="inline-flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
              <input
                type="checkbox"
                checked={syncToBackend}
                onChange={(e) => setSyncToBackend(e.target.checked)}
                className="rounded border-white/20 bg-zinc-900 accent-red-500"
              />
              Sync GPS fixes to backend
            </label>
          </div>

          <LiveSafetyMap
            currentLocation={displayedPoint}
            historyPoints={historyPoints}
            onRequestLocation={() => setPermModalOpen(true)}
            isLocating={isLocating}
            isEmergency={activeSharingSession?.status === 'ACTIVE'}
          />
        </GlassCard>

        {/* Emergency Sharing Panel */}
        <div className="lg:col-span-4 space-y-6">
          <GlassCard className="p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Share2 className="h-4 w-4 text-red-400" />
              <h2 className="text-sm font-semibold text-white">Emergency Location Sharing</h2>
            </div>

            {activeSharingSession?.status === 'ACTIVE' ? (
              <div className="space-y-3 rounded-xl border border-red-500/35 bg-red-950/25 p-4 text-xs">
                <p className="font-semibold text-red-200">Live sharing session is ACTIVE</p>
                <p className="text-zinc-300">
                  Shared with {activeSharingSession.contact_ids.length} verified contact(s). Expires{' '}
                  {formatDateTime(activeSharingSession.expires_at)}.
                </p>
                <button
                  type="button"
                  disabled={sharingBusy}
                  onClick={() => void handleStopSharing()}
                  className="w-full rounded-xl bg-red-600 px-4 py-2 font-semibold text-white hover:bg-red-500 cursor-pointer disabled:opacity-50"
                >
                  {sharingBusy ? 'Stopping...' : 'Stop Sharing Session'}
                </button>
              </div>
            ) : activeEmergencies.length === 0 ? (
              <p className="text-xs text-zinc-400 leading-relaxed">
                Emergency location sharing can only be started for an active{' '}
                <code className="text-zinc-200">OPEN</code> or{' '}
                <code className="text-zinc-200">ACKNOWLEDGED</code> emergency event with verified
                trusted contacts.
              </p>
            ) : (
              <div className="space-y-3 text-xs">
                <div className="space-y-1">
                  <label htmlFor="share-event" className="text-zinc-300 font-medium block">
                    Active Emergency Event
                  </label>
                  <select
                    id="share-event"
                    value={selectedEventId}
                    onChange={(e) => setSelectedEventId(e.target.value)}
                    className="w-full rounded-xl bg-zinc-950 border border-white/10 px-3 py-2 text-xs text-white"
                  >
                    {activeEmergencies.map((ev) => (
                      <option key={ev.id} value={ev.id}>
                        {ev.detection.risk_level} · {ev.detection.classification} ({ev.status})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <span className="text-zinc-300 font-medium block">Verified Recipients</span>
                  {verifiedContacts.length === 0 ? (
                    <p className="text-amber-300">
                      No verified contacts available yet. Contacts must verify at least one channel.
                    </p>
                  ) : (
                    <div className="space-y-1.5 max-h-36 overflow-y-auto">
                      {verifiedContacts.map((c) => {
                        const checked = selectedContactIds.includes(c.id)
                        return (
                          <label
                            key={c.id}
                            className="flex items-center gap-2 rounded-lg bg-white/[0.03] px-2.5 py-1.5 cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setSelectedContactIds((prev) =>
                                  checked ? prev.filter((id) => id !== c.id) : [...prev, c.id],
                                )
                              }
                              className="accent-red-500"
                            />
                            <span className="text-zinc-200 truncate">{c.display_name}</span>
                          </label>
                        )
                      })}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  disabled={sharingBusy || verifiedContacts.length === 0}
                  onClick={() => void handleStartSharing()}
                  className="w-full rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 cursor-pointer disabled:opacity-50"
                >
                  {sharingBusy ? 'Starting Share...' : 'Start Emergency GPS Share'}
                </button>
              </div>
            )}
          </GlassCard>

          {/* Recent Location Trail */}
          <GlassCard className="p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Location Trail</h2>
              <span className="text-xs text-zinc-400">{historyPoints.length} points</span>
            </div>

            {loading ? (
              <LoadingState compact label="Loading trail..." />
            ) : historyPoints.length === 0 ? (
              <EmptyState
                icon={<MapPin className="h-4 w-4" />}
                title="No Saved Points"
                description="Acquired GPS points synced to the backend appear here."
              />
            ) : (
              <div className="space-y-2 max-h-60 overflow-y-auto">
                {historyPoints.slice(0, 10).map((pt, idx) => (
                  <div
                    key={pt.id ?? `${pt.recorded_at}-${idx}`}
                    className="rounded-xl bg-white/[0.03] border border-white/[0.06] px-3 py-2 text-xs"
                  >
                    <div className="font-mono text-zinc-100">
                      {formatCoordinates(pt.latitude, pt.longitude)}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-0.5">
                      {formatAccuracy(pt.accuracy_m)} · {formatDateTime(pt.recorded_at)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </GlassCard>
        </div>
      </div>

      <PermissionNoticeModal
        open={permModalOpen}
        type="location"
        isLoading={isLocating}
        onCancel={() => setPermModalOpen(false)}
        onConfirm={() => void handleAcquireFix()}
      />
    </div>
  )
}
