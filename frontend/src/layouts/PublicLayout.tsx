import { Link, Outlet } from 'react-router-dom'
import { Shield, ArrowRight } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'

export function PublicLayout() {
  const { isAuthenticated } = useAuth()

  return (
    <div className="min-h-screen bg-[#07080a] text-zinc-100 flex flex-col relative">
      <div className="pointer-events-none fixed inset-0 ambient-grid opacity-50" />
      <div className="pointer-events-none fixed -top-40 left-1/2 -translate-x-1/2 h-96 w-[44rem] rounded-full bg-red-600/10 blur-[140px]" />

      <header className="sticky top-0 z-40 border-b border-white/[0.07] bg-[#07080a]/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5 group">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-zinc-900 border border-white/10 group-hover:border-red-500/40 transition-colors">
              <Shield className="h-4 w-4 text-red-500" />
            </div>
            <div>
              <span className="text-sm font-semibold tracking-tight text-white">HushGuard</span>
              <span className="hidden sm:inline-block ml-2 rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[10px] uppercase tracking-wider text-zinc-400">
                Safety Core
              </span>
            </div>
          </Link>

          <nav className="flex items-center gap-2 sm:gap-3">
            {isAuthenticated ? (
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white hover:bg-red-500 transition-colors"
              >
                Open Command Center
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-xl px-3.5 py-2 text-xs font-medium text-zinc-300 hover:text-white hover:bg-white/5 transition-colors"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-white text-zinc-950 px-4 py-2 text-xs font-semibold hover:bg-zinc-200 transition-colors"
                >
                  Get Started
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>

      <main className="relative z-10 flex-1">
        <Outlet />
      </main>

      <footer className="relative z-10 border-t border-white/[0.06] bg-[#07080a]/90 py-8 px-4 sm:px-6">
        <div className="mx-auto max-w-6xl flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 text-xs text-zinc-500">
          <div className="flex items-center gap-2">
            <Shield className="h-3.5 w-3.5 text-red-500" />
            <span className="text-zinc-300 font-medium">HushGuard</span>
            <span>· Privacy-first acoustic distress &amp; emergency companion</span>
          </div>
          <p>
            Explicit consent required for audio evidence &amp; live GPS. Zero silent continuous
            recording.
          </p>
        </div>
      </footer>
    </div>
  )
}
