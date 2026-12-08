import { MapPin, Mic, ShieldCheck, X } from 'lucide-react'
import { GlassCard } from './GlassCard'

interface PermissionNoticeModalProps {
  open: boolean
  type: 'microphone' | 'location'
  onConfirm: () => void
  onCancel: () => void
  isLoading?: boolean
}

export function PermissionNoticeModal({
  open,
  type,
  onConfirm,
  onCancel,
  isLoading = false,
}: PermissionNoticeModalProps) {
  if (!open) return null

  const isMic = type === 'microphone'

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="permission-modal-title"
    >
      <GlassCard className="w-full max-w-md p-6">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-red-500/15 border border-red-500/30 text-red-400">
              {isMic ? <Mic className="h-5 w-5" /> : <MapPin className="h-5 w-5" />}
            </div>
            <div>
              <h2 id="permission-modal-title" className="text-base font-semibold text-white">
                {isMic ? 'Microphone Permission Disclosure' : 'Location Permission Disclosure'}
              </h2>
              <p className="text-xs text-zinc-400">Explicit browser permission request</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white transition-colors cursor-pointer"
            aria-label="Close disclosure"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-4 space-y-3 text-xs leading-relaxed text-zinc-300">
          {isMic ? (
            <>
              <p>
                HushGuard checks browser microphone access only to verify device readiness while
                this tab is active. The browser stream is immediately closed after the permission
                check and is <strong className="text-white">never recorded continuously</strong>.
              </p>
              <p className="text-zinc-400">
                Always-on background acoustic monitoring requires the HushGuard Android companion
                service. Audio evidence clips are only uploaded during active emergencies with
                explicit <code className="text-zinc-200">AUDIO_EVIDENCE</code> consent.
              </p>
            </>
          ) : (
            <>
              <p>
                HushGuard uses your browser&apos;s Geolocation API only to display your real-time
                coordinates on the safety map and share location during an active emergency when you
                start a sharing session.
              </p>
              <p className="text-zinc-400">
                Location coordinates remain private by default and are only visible to verified
                trusted contacts while an explicit sharing session is active.
              </p>
            </>
          )}
        </div>

        <div className="mt-6 flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onCancel}
            disabled={isLoading}
            className="rounded-xl border border-white/10 px-4 py-2 text-xs font-medium text-zinc-300 hover:bg-white/5 transition-colors cursor-pointer disabled:opacity-50"
          >
            Not Now
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer disabled:opacity-50"
          >
            <ShieldCheck className="h-4 w-4" />
            {isLoading ? 'Requesting...' : 'Continue & Request'}
          </button>
        </div>
      </GlassCard>
    </div>
  )
}
