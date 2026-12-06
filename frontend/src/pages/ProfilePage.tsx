import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, Save, ShieldCheck, Trash2, UserCircle } from 'lucide-react'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { LoadingState } from '../components/common/LoadingState'
import { StatusBadge } from '../components/common/StatusBadge'
import { useAuth } from '../hooks/useAuth'
import { userService } from '../services/userService'
import { formatErrorMessage } from '../utils/errors'
import { formatDateTime } from '../utils/formatters'
import { validateDisplayName, validateE164Phone } from '../utils/validators'

export function ProfilePage() {
  const { user, refreshUser, clearSession } = useAuth()
  const navigate = useNavigate()

  const [displayName, setDisplayName] = useState('')
  const [phone, setPhone] = useState('')
  const [locale, setLocale] = useState('en')
  const [timezone, setTimezone] = useState(
    Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
  )
  const [updatedAt, setUpdatedAt] = useState<string | null>(null)

  const [deletePassword, setDeletePassword] = useState('')
  const [deleteConfirm, setDeleteConfirm] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [successMsg, setSuccessMsg] = useState<string | null>(null)

  const loadProfile = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await userService.getProfile()
      setDisplayName(profile.display_name)
      setPhone(profile.phone_number_e164 ?? '')
      setLocale(profile.locale)
      setTimezone(profile.timezone)
      setUpdatedAt(profile.updated_at)
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadProfile()
  }, [loadProfile])

  async function handleSave(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setSuccessMsg(null)

    const nameErr = validateDisplayName(displayName)
    if (nameErr) return setError(nameErr)

    const phoneErr = validateE164Phone(phone)
    if (phoneErr) return setError(phoneErr)

    setSaving(true)
    try {
      const updated = await userService.updateProfile({
        display_name: displayName.trim(),
        phone_number_e164: phone.trim() || null,
        locale: locale.trim() || 'en',
        timezone: timezone.trim() || 'UTC',
      })
      setUpdatedAt(updated.updated_at)
      await refreshUser()
      setSuccessMsg('Profile updated successfully.')
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  async function handleDeleteAccount(e: FormEvent) {
    e.preventDefault()
    setError(null)
    if (!deletePassword) return setError('Current password is required to delete your account.')
    if (deleteConfirm !== 'DELETE') {
      return setError('Type DELETE exactly in the confirmation box.')
    }

    setDeleting(true)
    try {
      await userService.deleteAccount({
        password: deletePassword,
        confirmation: 'DELETE',
      })
      clearSession()
      navigate('/', { replace: true })
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-white">User Profile</h1>
        <p className="text-xs text-zinc-400 mt-1">
          Manage your HushGuard identity, localization, and account security.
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
          <LoadingState label="Loading profile..." />
        </GlassCard>
      ) : (
        <div className="grid lg:grid-cols-12 gap-6">
          <GlassCard className="lg:col-span-7 p-6 space-y-5">
            <div className="flex items-center justify-between gap-3 border-b border-white/[0.07] pb-4">
              <div className="flex items-center gap-3">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-zinc-900 border border-white/10 text-zinc-200">
                  <UserCircle className="h-6 w-6" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-white">Account Identity</h2>
                  <p className="text-xs text-zinc-400">{user?.email}</p>
                </div>
              </div>
              <StatusBadge tone={user?.email_verified ? 'success' : 'warning'}>
                {user?.email_verified ? 'Email Verified' : 'Email Unverified'}
              </StatusBadge>
            </div>

            <form onSubmit={(e) => void handleSave(e)} className="space-y-4">
              <div className="space-y-1.5">
                <label htmlFor="profile-name" className="block text-xs font-medium text-zinc-300">
                  Display Name
                </label>
                <input
                  id="profile-name"
                  type="text"
                  required
                  maxLength={80}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2.5 text-sm text-white focus:border-red-500/60 focus:outline-none"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="profile-phone" className="block text-xs font-medium text-zinc-300">
                  Phone Number (E.164)
                </label>
                <input
                  id="profile-phone"
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+14155550123"
                  className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2.5 text-sm font-mono text-white focus:border-red-500/60 focus:outline-none"
                />
              </div>

              <div className="grid sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label
                    htmlFor="profile-locale"
                    className="block text-xs font-medium text-zinc-300"
                  >
                    Locale
                  </label>
                  <input
                    id="profile-locale"
                    type="text"
                    minLength={2}
                    maxLength={16}
                    value={locale}
                    onChange={(e) => setLocale(e.target.value)}
                    className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2.5 text-sm text-white focus:border-red-500/60 focus:outline-none"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="profile-timezone"
                    className="block text-xs font-medium text-zinc-300"
                  >
                    IANA Timezone
                  </label>
                  <input
                    id="profile-timezone"
                    type="text"
                    value={timezone}
                    onChange={(e) => setTimezone(e.target.value)}
                    className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-3.5 py-2.5 text-sm font-mono text-white focus:border-red-500/60 focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex items-center justify-between pt-2">
                <span className="text-[11px] text-zinc-500">
                  {updatedAt ? `Updated ${formatDateTime(updatedAt)}` : ''}
                </span>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-red-500 cursor-pointer disabled:opacity-50"
                >
                  <Save className="h-4 w-4" />
                  {saving ? 'Saving...' : 'Save Profile'}
                </button>
              </div>
            </form>
          </GlassCard>

          {/* Danger Zone: Account Deletion */}
          <GlassCard variant="alert" className="lg:col-span-5 p-6 space-y-4 self-start">
            <div className="flex items-center gap-2.5 text-red-300">
              <AlertTriangle className="h-5 w-5" />
              <h2 className="text-base font-semibold text-white">Delete Account</h2>
            </div>
            <p className="text-xs text-zinc-300 leading-relaxed">
              Immediately locks your account, revokes active sessions, and schedules personal data
              and encrypted evidence for purge within 30 days. Requires recent authentication within
              5 minutes.
            </p>

            <form onSubmit={(e) => void handleDeleteAccount(e)} className="space-y-3">
              <div className="space-y-1">
                <label
                  htmlFor="delete-password"
                  className="block text-xs font-medium text-zinc-300"
                >
                  Current Password
                </label>
                <input
                  id="delete-password"
                  type="password"
                  autoComplete="current-password"
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  className="w-full rounded-xl bg-black/50 border border-red-500/30 px-3.5 py-2 text-sm text-white focus:outline-none"
                />
              </div>

              <div className="space-y-1">
                <label htmlFor="delete-confirm" className="block text-xs font-medium text-zinc-300">
                  Type <code className="text-red-300">DELETE</code> to confirm
                </label>
                <input
                  id="delete-confirm"
                  type="text"
                  value={deleteConfirm}
                  onChange={(e) => setDeleteConfirm(e.target.value)}
                  placeholder="DELETE"
                  className="w-full rounded-xl bg-black/50 border border-red-500/30 px-3.5 py-2 text-sm font-mono text-white focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={deleting}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl bg-red-700 px-4 py-2.5 text-xs font-semibold text-white hover:bg-red-600 cursor-pointer disabled:opacity-50"
              >
                <Trash2 className="h-4 w-4" />
                {deleting ? 'Scheduling Deletion...' : 'Schedule Account Deletion'}
              </button>
            </form>
          </GlassCard>
        </div>
      )}
    </div>
  )
}
