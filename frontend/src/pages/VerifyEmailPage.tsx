import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { CheckCircle2, MailCheck, RefreshCw, Send } from 'lucide-react'
import { ErrorBanner } from '../components/common/ErrorBanner'
import { GlassCard } from '../components/common/GlassCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { useAuth } from '../hooks/useAuth'
import { authService } from '../services/authService'
import { formatErrorMessage } from '../utils/errors'

export function VerifyEmailPage() {
  const { user, isAuthenticated, isInitializing, refreshUser } = useAuth()
  const [searchParams] = useSearchParams()
  const [token, setToken] = useState(searchParams.get('token') ?? '')
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [verifying, setVerifying] = useState(false)
  const [resending, setResending] = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  useEffect(() => {
    const queryToken = searchParams.get('token')
    if (queryToken && !user?.email_verified) {
      setToken(queryToken)
    }
  }, [searchParams, user?.email_verified])

  async function handleVerifyToken(e: FormEvent) {
    e.preventDefault()
    setError(null)
    setStatusMessage(null)

    if (!token.trim()) {
      setError('Enter the verification token sent to your email.')
      return
    }
    if (!isAuthenticated) {
      setError('Sign in to the HushGuard account that requested this verification email.')
      return
    }

    setVerifying(true)
    try {
      const result = await authService.verifyEmail(token.trim())
      await refreshUser()
      setStatusMessage(
        result.message ||
          (result.verified
            ? 'Email verification confirmed.'
            : 'Verification request processed. Check your account status below.'),
      )
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setVerifying(false)
    }
  }

  async function handleResend() {
    if (!isAuthenticated) {
      setError('Sign in to the HushGuard account that requested this verification email.')
      return
    }
    setError(null)
    setStatusMessage(null)
    setResending(true)
    try {
      const res = await authService.resendVerificationEmail()
      setStatusMessage(res.message || 'Verification email sent.')
    } catch (err) {
      setError(formatErrorMessage(err))
    } finally {
      setResending(false)
    }
  }

  async function handleRefreshStatus() {
    setRefreshing(true)
    setError(null)
    await refreshUser()
    setRefreshing(false)
  }

  return (
    <div className="mx-auto max-w-lg px-4 py-12 sm:py-16">
      <GlassCard className="p-6 sm:p-8 space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-zinc-900 border border-white/10 text-red-400">
              <MailCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">Email Verification</h1>
              <p className="text-xs text-zinc-400">
                {user?.email ? `Account: ${user.email}` : 'Verify your HushGuard account email'}
              </p>
            </div>
          </div>

          {user ? (
            <StatusBadge tone={user.email_verified ? 'success' : 'warning'}>
              {user.email_verified ? 'Verified' : 'Pending'}
            </StatusBadge>
          ) : null}
        </div>

        {user?.email_verified ? (
          <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/25 p-4 flex items-start gap-3">
            <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0 mt-0.5" />
            <div className="space-y-2 text-xs text-emerald-100">
              <p className="font-semibold">Your email address is verified.</p>
              <p className="text-emerald-200/80">
                You have full access to your HushGuard dashboard, trusted contacts, and emergency
                workflows.
              </p>
              <Link
                to="/dashboard"
                className="inline-block rounded-lg bg-emerald-600 px-3.5 py-1.5 font-semibold text-white hover:bg-emerald-500 transition-colors"
              >
                Open Dashboard
              </Link>
            </div>
          </div>
        ) : (
          <>
            {error ? <ErrorBanner message={error} onDismiss={() => setError(null)} /> : null}
            {statusMessage ? (
              <div className="rounded-xl border border-sky-500/30 bg-sky-950/25 px-4 py-3 text-xs text-sky-200">
                {statusMessage}
              </div>
            ) : null}

            {!isAuthenticated ? (
              <p className="rounded-xl border border-amber-500/25 bg-amber-950/20 px-4 py-3 text-xs text-amber-100/90">
                Sign in to the HushGuard account that requested this verification email. Your
                verification token will be kept while you sign in.
              </p>
            ) : null}

            <form onSubmit={(e) => void handleVerifyToken(e)} className="space-y-4">
              <div className="space-y-1.5">
                <label htmlFor="verify-token" className="block text-xs font-medium text-zinc-300">
                  Verification Token
                </label>
                <input
                  id="verify-token"
                  type="text"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Paste verification token from email"
                  className="w-full rounded-xl bg-zinc-950/80 border border-white/10 px-4 py-2.5 text-sm font-mono text-white placeholder:text-zinc-600 focus:border-red-500/60 focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap gap-2.5">
                <button
                  type="submit"
                  disabled={verifying || isInitializing || !isAuthenticated}
                  className="flex-1 inline-flex items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer disabled:opacity-50"
                >
                  {verifying ? 'Verifying...' : 'Verify Token'}
                </button>

                {isAuthenticated ? (
                  <button
                    type="button"
                    onClick={() => void handleResend()}
                    disabled={resending}
                    className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/10 px-4 py-2.5 text-xs font-medium text-zinc-200 hover:bg-white/5 transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <Send className="h-3.5 w-3.5" />
                    {resending ? 'Sending...' : 'Resend'}
                  </button>
                ) : null}
              </div>
            </form>

            {isAuthenticated ? (
              <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-white/[0.08]">
                <button
                  type="button"
                  onClick={() => void handleRefreshStatus()}
                  disabled={refreshing}
                  className="inline-flex items-center gap-1.5 text-xs text-zinc-400 hover:text-white transition-colors cursor-pointer"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
                  Refresh status from backend
                </button>

                <Link
                  to="/dashboard"
                  className="text-xs font-semibold text-zinc-200 hover:text-white underline"
                >
                  Continue to Dashboard
                </Link>
              </div>
            ) : (
              <div className="pt-2 border-t border-white/[0.08] text-center">
                <Link
                  to="/login"
                  state={{
                    from: token.trim()
                      ? `/verify-email?token=${encodeURIComponent(token.trim())}`
                      : '/verify-email',
                  }}
                  className="text-xs font-medium text-zinc-300 hover:text-white"
                >
                  Sign In to Verify
                </Link>
              </div>
            )}
          </>
        )}
      </GlassCard>
    </div>
  )
}
