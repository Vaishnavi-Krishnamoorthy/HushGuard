import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Lock, Save, ShieldCheck } from 'lucide-react'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { LoadingState } from '../components/common/LoadingState'
import { StatusBadge } from '../components/common/StatusBadge'
import { privacyService } from '../services/privacyService'
import type { ConsentRecord, ConsentType, PrivacySettings } from '../types/api'
import { formatErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/formatters'

const CONSENT_CATALOG: {
  type: ConsentType
  title: string
  description: string
}[] = [
  {
    type: 'AUDIO_EVIDENCE',
    title: 'Short Encrypted Audio Evidence',
    description:
      'Allows short (1–30s) AES-256-GCM encrypted clips during active emergencies. Revoking blocks future uploads and schedules eligible deletion.',
  },
  {
    type: 'LIVE_LOCATION',
    title: 'Emergency Live Location Sharing',
    description:
      'Required before starting event-scoped GPS sharing with verified trusted contacts. Revoking immediately stops active sharing sessions.',
  },
  {
    type: 'EMERGENCY_NOTIFICATIONS',
    title: 'Trusted Contact Emergency Notifications',
    description:
      'Allows HushGuard to dispatch SMS, Push, or Email alert notifications when a distress event is triggered.',
  },
  {
    type: 'PRIVACY_ANALYTICS',
    title: 'Privacy-Preserving Diagnostics',
    description:
      'Optional aggregated reliability diagnostics without personal recordings or precise location coordinates.',
  },
]

export function PrivacySettingsPage() {
  const [settings, setSettings] = useState<PrivacySettings | null>(null)
  const [consents, setConsents] = useState<ConsentRecord[]>([])
  const [audioDays, setAudioDays] = useState(7)
  const [locationDays, setLocationDays] = useState(7)
  const [loading, setLoading] = useState(true)
  const [savingSettings, setSavingSettings] = useState(false)
  const [togglingType, setTogglingType] = useState<ConsentType | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  const loadPrivacy = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [settingsRes, consentsRes] = await Promise.all([
        privacyService.getSettings(),
        privacyService.getConsents(),
      ])
      setSettings(settingsRes)
      setAudioDays(settingsRes.audio_retention_days)
      setLocationDays(settingsRes.location_history_retention_days)
      setConsents(consentsRes.items)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadPrivacy()
  }, [loadPrivacy])

  async function handleSaveRetention(e: FormEvent) {
    e.preventDefault()
    setSavingSettings(true)
    setError(null)
    setSuccessMsg(null)
    try {
      const updated = await privacyService.updateSettings({
        audio_retention_days: Math.min(30, Math.max(0, Number(audioDays))),
        location_history_retention_days: Math.min(30, Math.max(0, Number(locationDays))),
      })
      setSettings(updated)
      setSuccessMsg('Retention preferences updated successfully.')
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setSavingSettings(false)
    }
  }

  async function handleToggleConsent(consentType: ConsentType, nextGranted: boolean) {
    setTogglingType(consentType)
    setError(null)
    setSuccessMsg(null)
    try {
      const existing = consents.find((c) => c.consent_type === consentType)
      const res = await privacyService.setConsent({
        consent_type: consentType,
        granted: nextGranted,
        policy_version: existing?.policy_version ?? '1.0',
        source: 'web',
      })
      setConsents((prev) => {
        const filtered = prev.filter((c) => c.consent_type !== consentType)
        return [
          ...filtered,
          {
            id: res.id,
            consent_type: res.consent_type,
            granted: res.granted,
            policy_version: res.policy_version,
            recorded_at: res.recorded_at,
            revoked_at: res.granted ? null : res.recorded_at,
          },
        ]
      })
      setSuccessMsg(`${consentType} consent ${nextGranted ? 'granted' : 'revoked'}.`)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setTogglingType(null)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">Privacy &amp; Consent</h1>
        <p className="text-xs text-zinc-400 mt-1">
          Control explicit permissions and data retention windows (0–30 days). Setting retention to
          0 schedules eligible data for prompt deletion.
        </p>
      </div>

      {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}
      {successMsg ? (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/25 px-4 py-3 text-xs text-emerald-200 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          <span>{successMsg}</span>
        </div>
      ) : null}

      {loading ? (
        <GlassCard className="p-6">
          <LoadingState label="Loading privacy and consent records..." />
        </GlassCard>
      ) : (
        <div className="grid lg:grid-cols-12 gap-6">
          {/* Consent Controls */}
          <GlassCard className="lg:col-span-7 p-6 space-y-4">
            <div className="flex items-center gap-2">
              <Lock className="h-4 w-4 text-red-400" />
              <h2 className="text-base font-semibold text-white">Explicit Consent Registry</h2>
            </div>

            <div className="space-y-3">
              {CONSENT_CATALOG.map((item) => {
                const record = consents.find((c) => c.consent_type === item.type)
                const granted = record?.granted ?? false
                const busy = togglingType === item.type

                return (
                  <div
                    key={item.type}
                    className="rounded-xl bg-white/[0.03] border border-white/[0.07] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <h3 className="text-sm font-semibold text-white">{item.title}</h3>
                        <StatusBadge tone={granted ? 'success' : 'neutral'}>
                          {granted ? 'GRANTED' : 'REVOKED / UNSET'}
                        </StatusBadge>
                      </div>
                      <p className="text-xs text-zinc-400 leading-relaxed">{item.description}</p>
                      {record ? (
                        <p className="text-[11px] text-zinc-500">
                          Policy v{record.policy_version} · Recorded{' '}
                          {formatDateTime(record.recorded_at)}
                        </p>
                      ) : null}
                    </div>

                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleToggleConsent(item.type, !granted)}
                      className={`shrink-0 rounded-xl px-4 py-2 text-xs font-semibold transition-colors cursor-pointer disabled:opacity-50 ${
                        granted
                          ? 'border border-red-500/35 bg-red-500/12 text-red-200 hover:bg-red-500/20'
                          : 'bg-emerald-600 text-white hover:bg-emerald-500'
                      }`}
                    >
                      {busy ? 'Updating...' : granted ? 'Revoke Consent' : 'Grant Consent'}
                    </button>
                  </div>
                )
              })}
            </div>
          </GlassCard>

          {/* Retention Windows */}
          <GlassCard className="lg:col-span-5 p-6 space-y-5 self-start">
            <div>
              <h2 className="text-base font-semibold text-white">Data Retention Policy</h2>
              <p className="text-xs text-zinc-400 mt-1">
                {settings?.updated_at
                  ? `Last updated ${formatDateTime(settings.updated_at)}`
                  : 'Configure automatic retention limits (0–30 days).'}
              </p>
            </div>

            <form onSubmit={(e) => void handleSaveRetention(e)} className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="audio-retention"
                  className="flex items-center justify-between text-xs font-medium text-zinc-300"
                >
                  <span>Audio Evidence Retention</span>
                  <span className="font-mono text-white">{audioDays} day(s)</span>
                </label>
                <input
                  id="audio-retention"
                  type="range"
                  min={0}
                  max={30}
                  value={audioDays}
                  onChange={(e) => setAudioDays(Number(e.target.value))}
                  className="w-full accent-red-500"
                />
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="location-retention"
                  className="flex items-center justify-between text-xs font-medium text-zinc-300"
                >
                  <span>Location History Retention</span>
                  <span className="font-mono text-white">{locationDays} day(s)</span>
                </label>
                <input
                  id="location-retention"
                  type="range"
                  min={0}
                  max={30}
                  value={locationDays}
                  onChange={(e) => setLocationDays(Number(e.target.value))}
                  className="w-full accent-red-500"
                />
              </div>

              <button
                type="submit"
                disabled={savingSettings}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer disabled:opacity-50"
              >
                <Save className="h-4 w-4" />
                {savingSettings ? 'Saving...' : 'Save Retention Settings'}
              </button>
            </form>
          </GlassCard>
        </div>
      )}
    </div>
  )
}
