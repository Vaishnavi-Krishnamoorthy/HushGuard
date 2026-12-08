import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Activity,
  Cpu,
  MapPin,
  Mic,
  Power,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
} from 'lucide-react'
import { GlassCard } from '../components/common/GlassCard'
import { PermissionNoticeModal } from '../components/common/PermissionNoticeModal'
import { StatusBadge } from '../components/common/StatusBadge'
import { useProtection } from '../hooks/useProtection'
import { privacyService } from '../services/privacyService'
import type { ConsentRecord } from '../types/api'

export function ProtectionModePage() {
  const {
    protectionArmed,
    microphonePermission,
    locationPermission,
    backendConnection,
    androidMonitoringConnected,
    aiServiceConnected,
    currentCoordinates,
    microphoneError,
    locationError,
    isLocating,
    refreshEnvironmentStatus,
    requestMicrophonePermission,
    requestLocationPermission,
    armProtection,
    stopProtection,
  } = useProtection()

  const [consents, setConsents] = useState<ConsentRecord[]>([])
  const [modalType, setModalType] = useState<'microphone' | 'location' | null>(null)
  const [requestingPerm, setRequestingPerm] = useState(false)

  useEffect(() => {
    privacyService
      .getConsents()
      .then((res) => setConsents(res.items))
      .catch(() => {
        // Non-blocking on Protection page
      })
  }, [])

  async function handleConfirmPermission() {
    if (!modalType) return
    setRequestingPerm(true)
    if (modalType === 'microphone') {
      await requestMicrophonePermission()
    } else {
      await requestLocationPermission()
    }
    setRequestingPerm(false)
    setModalType(null)
  }

  function handleToggleProtection() {
    if (protectionArmed) {
      void stopProtection(true)
    } else {
      armProtection()
    }
  }

  const audioConsent = consents.find((c) => c.consent_type === 'AUDIO_EVIDENCE')?.granted ?? false
  const locationConsent = consents.find((c) => c.consent_type === 'LIVE_LOCATION')?.granted ?? false

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Protection Mode</h1>
          <p className="text-xs text-zinc-400 mt-1">
            Interactive readiness &amp; permission control center. Sensor and service connections
            always reflect real status.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void refreshEnvironmentStatus()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-white/[0.07] transition-colors cursor-pointer self-start"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Recheck Services
        </button>
      </div>

      {/* Main Interactive Protection Card */}
      <GlassCard variant={protectionArmed ? 'alert' : 'default'} className="p-6 sm:p-8">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div className="flex items-start gap-4">
            <div
              className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border ${
                protectionArmed
                  ? 'bg-red-500/20 border-red-500/40 text-red-400'
                  : 'bg-zinc-900 border-white/10 text-zinc-400'
              }`}
            >
              {protectionArmed ? (
                <ShieldAlert className="h-7 w-7" />
              ) : (
                <ShieldCheck className="h-7 w-7" />
              )}
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h2 className="text-xl font-bold text-white">
                  {protectionArmed ? 'Web Companion Armed' : 'Protection Disabled'}
                </h2>
                <StatusBadge tone={protectionArmed ? 'danger' : 'neutral'} pulse={protectionArmed}>
                  {protectionArmed ? 'ACTIVE SESSION' : 'DISARMED'}
                </StatusBadge>
              </div>
              <p className="text-xs leading-relaxed text-zinc-300 max-w-2xl">
                {protectionArmed
                  ? 'The web safety companion is armed for manual emergency dispatch, live location tracking, and WebSocket event monitoring. Note: background microphone acoustic monitoring is NOT active in a web browser and requires the HushGuard Android service.'
                  : 'Protection is currently disabled. Arm the web companion to prepare quick emergency dispatch and live GPS tracking, or connect your HushGuard Android app for background acoustic monitoring.'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={handleToggleProtection}
              className={`inline-flex items-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold transition-colors cursor-pointer ${
                protectionArmed
                  ? 'bg-zinc-900 border border-white/15 text-white hover:bg-zinc-800'
                  : 'bg-red-600 text-white hover:bg-red-500'
              }`}
            >
              <Power className="h-4 w-4" />
              {protectionArmed ? 'Stop Protection' : 'Enable Web Protection'}
            </button>
          </div>
        </div>
      </GlassCard>

      {/* Honest Service & Permission Matrix */}
      <div className="grid md:grid-cols-2 gap-4">
        {/* Microphone Permission */}
        <GlassCard className="p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-zinc-900 border border-white/10 text-zinc-200">
                <Mic className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-white">Microphone Permission (Browser)</h3>
                <p className="text-xs text-zinc-400">Foreground permission check only</p>
              </div>
            </div>
            <StatusBadge
              tone={
                microphonePermission === 'granted'
                  ? 'success'
                  : microphonePermission === 'denied'
                    ? 'danger'
                    : 'warning'
              }
            >
              {microphonePermission.toUpperCase()}
            </StatusBadge>
          </div>

          <p className="text-xs text-zinc-400 leading-relaxed">
            Checking browser microphone permission immediately closes the stream after verification.
            No continuous audio is recorded or uploaded.
          </p>

          {microphoneError ? (
            <p className="text-xs text-red-300 bg-red-950/30 border border-red-500/25 rounded-lg px-3 py-2">
              {microphoneError}
            </p>
          ) : null}

          <button
            type="button"
            onClick={() => setModalType('microphone')}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/[0.08] transition-colors cursor-pointer"
          >
            <Mic className="h-3.5 w-3.5" />
            Request Microphone Check
          </button>
        </GlassCard>

        {/* Location Permission */}
        <GlassCard className="p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-zinc-900 border border-white/10 text-sky-400">
                <MapPin className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-white">Location Permission (Browser)</h3>
                <p className="text-xs text-zinc-400">Required for live map &amp; GPS sharing</p>
              </div>
            </div>
            <StatusBadge
              tone={
                locationPermission === 'granted'
                  ? 'success'
                  : locationPermission === 'denied'
                    ? 'danger'
                    : 'warning'
              }
            >
              {locationPermission.toUpperCase()}
            </StatusBadge>
          </div>

          <p className="text-xs text-zinc-400 leading-relaxed">
            {currentCoordinates
              ? `Last GPS fix: ${currentCoordinates.latitude.toFixed(5)}, ${currentCoordinates.longitude.toFixed(5)}`
              : 'No GPS coordinates acquired yet in this session.'}
          </p>

          {locationError ? (
            <p className="text-xs text-red-300 bg-red-950/30 border border-red-500/25 rounded-lg px-3 py-2">
              {locationError}
            </p>
          ) : null}

          <button
            type="button"
            onClick={() => setModalType('location')}
            disabled={isLocating}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3.5 py-2 text-xs font-semibold text-white hover:bg-white/[0.08] transition-colors cursor-pointer disabled:opacity-50"
          >
            <MapPin className="h-3.5 w-3.5" />
            {isLocating ? 'Locating...' : 'Request Location Access'}
          </button>
        </GlassCard>

        {/* Android Monitoring Service Connection */}
        <GlassCard className="p-5 space-y-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-zinc-900 border border-white/10 text-zinc-300">
                <Smartphone className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-white">Android Monitoring Service</h3>
                <p className="text-xs text-zinc-400">Background acoustic foreground service</p>
              </div>
            </div>
            <StatusBadge tone={androidMonitoringConnected ? 'success' : 'warning'}>
              {androidMonitoringConnected ? 'CONNECTED' : 'NOT CONNECTED'}
            </StatusBadge>
          </div>
          <p className="text-xs text-zinc-400 leading-relaxed">
            Background microphone monitoring cannot run inside a standard web browser. Until the
            HushGuard Android companion service is paired and running on your device, background
            acoustic monitoring remains inactive.
          </p>
        </GlassCard>

        {/* AI Detection & Backend Service */}
        <GlassCard className="p-5 space-y-3">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-zinc-900 border border-white/10 text-zinc-300">
                <Cpu className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-white">AI Detection &amp; Backend</h3>
                <p className="text-xs text-zinc-400">Acoustic classification &amp; ingestion API</p>
              </div>
            </div>
            <StatusBadge
              tone={aiServiceConnected ? 'success' : backendConnection === 'connected' ? 'info' : 'warning'}
            >
              {aiServiceConnected
                ? 'STREAMING'
                : backendConnection === 'connected'
                  ? 'API READY / AI IDLE'
                  : 'UNREACHABLE'}
            </StatusBadge>
          </div>
          <p className="text-xs text-zinc-400 leading-relaxed">
            Backend API status is{' '}
            <strong className="text-zinc-200">{backendConnection.toUpperCase()}</strong>. AI
            distress detections are ingested via service credentials when the Android / AI engine
            pipeline is active.
          </p>
          <div className="flex items-center gap-4 text-[11px] text-zinc-400 pt-1">
            <span>
              Audio Consent:{' '}
              <strong className={audioConsent ? 'text-emerald-400' : 'text-zinc-300'}>
                {audioConsent ? 'Granted' : 'Not Granted'}
              </strong>
            </span>
            <span>
              Location Consent:{' '}
              <strong className={locationConsent ? 'text-emerald-400' : 'text-zinc-300'}>
                {locationConsent ? 'Granted' : 'Not Granted'}
              </strong>
            </span>
            <Link to="/privacy" className="text-red-400 hover:text-red-300 underline">
              Edit Consents
            </Link>
          </div>
        </GlassCard>
      </div>

      {/* Clear Protection State Summary */}
      <GlassCard variant="subtle" className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 text-xs text-zinc-300">
          <Activity className="h-4 w-4 text-red-400 shrink-0" />
          <span>
            Current state:{' '}
            <strong className="text-white">
              {protectionArmed
                ? 'Web Companion Armed (Android background monitoring disconnected)'
                : 'Protection Disarmed'}
            </strong>
          </span>
        </div>
        {protectionArmed ? (
          <button
            type="button"
            onClick={() => void stopProtection(true)}
            className="text-xs font-semibold text-red-400 hover:text-red-300 underline cursor-pointer self-start sm:self-auto"
          >
            Immediately Stop Protection &amp; Revoke Active Shares
          </button>
        ) : null}
      </GlassCard>

      <PermissionNoticeModal
        open={modalType !== null}
        type={modalType ?? 'microphone'}
        isLoading={requestingPerm}
        onCancel={() => setModalType(null)}
        onConfirm={() => void handleConfirmPermission()}
      />
    </div>
  )
}
