import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  Activity,
  AlertOctagon,
  Clock,
  LayoutDashboard,
  Lock,
  LogOut,
  MapPin,
  Menu,
  Power,
  Shield,
  ShieldAlert,
  UserCircle,
  Users,
  X,
} from 'lucide-react'
import { StatusBadge } from '../components/common/StatusBadge'
import { useAuth } from '../hooks/useAuth'
import { useProtection } from '../hooks/useProtection'

interface NavItem {
  to: string
  label: string
  icon: typeof LayoutDashboard
}

const NAV_ITEMS: NavItem[] = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/protection', label: 'Protection Mode', icon: Activity },
  { to: '/emergency', label: 'Emergency Alert', icon: ShieldAlert },
  { to: '/location', label: 'Live Location', icon: MapPin },
  { to: '/contacts', label: 'Trusted Contacts', icon: Users },
  { to: '/history', label: 'Emergency History', icon: Clock },
  { to: '/privacy', label: 'Privacy & Consent', icon: Lock },
  { to: '/profile', label: 'Profile', icon: UserCircle },
]

export function AppLayout() {
  const { user, logout } = useAuth()
  const { protectionArmed, backendConnection, stopProtection } = useProtection()
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const navigate = useNavigate()

  async function handleLogout() {
    await stopProtection(false)
    await logout()
    navigate('/login')
  }

  return (
    <div className="min-h-screen bg-[#07080a] text-zinc-100 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:w-64 lg:flex-col lg:fixed lg:inset-y-0 border-r border-white/[0.07] bg-[#0b0d11]/95 backdrop-blur-xl z-30">
        <div className="flex h-16 items-center gap-2.5 px-5 border-b border-white/[0.06]">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-zinc-900 border border-white/10">
            <Shield className="h-4 w-4 text-red-500" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">HushGuard</div>
            <div className="text-[11px] text-zinc-500">Safety Command</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-3 py-4 overflow-y-auto" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-red-500/12 text-white border border-red-500/25'
                      : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.04] border border-transparent'
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            )
          })}
        </nav>

        <div className="border-t border-white/[0.06] p-4 space-y-3">
          {protectionArmed ? (
            <button
              type="button"
              onClick={() => void stopProtection(true)}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-red-600/20 border border-red-500/40 px-3 py-2 text-xs font-semibold text-red-200 hover:bg-red-600/30 transition-colors cursor-pointer"
            >
              <Power className="h-3.5 w-3.5" />
              Stop Protection
            </button>
          ) : null}

          <div className="flex items-center justify-between gap-2 rounded-xl bg-white/[0.03] px-3 py-2.5 border border-white/[0.06]">
            <div className="min-w-0">
              <div className="truncate text-xs font-medium text-white">
                {user?.display_name ?? 'Account'}
              </div>
              <div className="truncate text-[11px] text-zinc-500">{user?.email}</div>
            </div>
            <button
              type="button"
              onClick={() => void handleLogout()}
              className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white transition-colors cursor-pointer"
              title="Sign out"
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Shell */}
      <div className="flex-1 lg:pl-64 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-white/[0.07] bg-[#07080a]/85 backdrop-blur-xl px-4 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden rounded-xl p-2 text-zinc-300 hover:bg-white/10 transition-colors cursor-pointer"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>

            <div className="flex items-center gap-2 flex-wrap">
              <StatusBadge tone={protectionArmed ? 'danger' : 'neutral'} pulse={protectionArmed}>
                {protectionArmed ? 'Web Companion Armed' : 'Protection Disarmed'}
              </StatusBadge>
              <StatusBadge
                tone={
                  backendConnection === 'connected'
                    ? 'success'
                    : backendConnection === 'checking'
                      ? 'info'
                      : 'warning'
                }
              >
                API:{' '}
                {backendConnection === 'connected'
                  ? 'Connected'
                  : backendConnection === 'checking'
                    ? 'Checking'
                    : 'Offline'}
              </StatusBadge>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {protectionArmed ? (
              <button
                type="button"
                onClick={() => void stopProtection(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-red-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-red-500 transition-colors cursor-pointer"
              >
                <Power className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Stop Protection</span>
              </button>
            ) : null}

            <NavLink
              to="/emergency"
              className="inline-flex items-center gap-1.5 rounded-xl border border-red-500/35 bg-red-500/10 px-3 py-1.5 text-xs font-semibold text-red-300 hover:bg-red-500/20 transition-colors"
            >
              <AlertOctagon className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Emergency</span>
            </NavLink>
          </div>
        </header>

        <main className="flex-1 px-4 sm:px-6 lg:px-8 py-6 max-w-6xl w-full mx-auto pb-24 lg:pb-10">
          {user && !user.email_verified ? (
            <div className="mb-5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-xl border border-amber-500/30 bg-amber-950/25 px-4 py-2.5 text-xs text-amber-200">
              <span>
                Your email address ({user.email}) is not marked verified yet. Verify your account to
                ensure complete alert readiness.
              </span>
              <NavLink
                to="/verify-email"
                className="font-semibold text-amber-300 hover:text-amber-100 underline shrink-0"
              >
                Check Verification
              </NavLink>
            </div>
          ) : null}
          <Outlet />
        </main>
      </div>

      {/* Mobile Navigation Drawer */}
      {mobileMenuOpen ? (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-10 w-72 max-w-[85vw] bg-[#0b0d11] border-r border-white/10 flex flex-col h-full p-4">
            <div className="flex items-center justify-between pb-4 border-b border-white/10">
              <div className="flex items-center gap-2">
                <Shield className="h-5 w-5 text-red-500" />
                <span className="text-sm font-semibold text-white">HushGuard</span>
              </div>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white cursor-pointer"
                aria-label="Close navigation menu"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <nav className="flex-1 space-y-1 py-4 overflow-y-auto">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMobileMenuOpen(false)}
                    className={({ isActive }) =>
                      `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors ${
                        isActive
                          ? 'bg-red-500/15 text-white border border-red-500/30'
                          : 'text-zinc-400 hover:text-white hover:bg-white/5'
                      }`
                    }
                  >
                    <Icon className="h-4 w-4" />
                    <span>{item.label}</span>
                  </NavLink>
                )
              })}
            </nav>

            <button
              type="button"
              onClick={() => void handleLogout()}
              className="mt-auto flex items-center justify-center gap-2 rounded-xl border border-white/10 px-4 py-2.5 text-xs font-semibold text-zinc-200 hover:bg-white/5 cursor-pointer"
            >
              <LogOut className="h-4 w-4" />
              Sign Out
            </button>
          </div>
        </div>
      ) : null}

      {/* Mobile Bottom Quick Bar */}
      <nav
        className="lg:hidden fixed bottom-0 inset-x-0 z-20 border-t border-white/[0.08] bg-[#0b0d11]/95 backdrop-blur-xl grid grid-cols-4 h-16"
        aria-label="Quick mobile navigation"
      >
        {[
          { to: '/dashboard', label: 'Home', icon: LayoutDashboard },
          { to: '/protection', label: 'Protect', icon: Activity },
          { to: '/location', label: 'Map', icon: MapPin },
          { to: '/emergency', label: 'Alert', icon: ShieldAlert },
        ].map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-1 text-[11px] font-medium ${
                  isActive ? 'text-red-400' : 'text-zinc-400'
                }`
              }
            >
              <Icon className="h-4 w-4" />
              <span>{item.label}</span>
            </NavLink>
          )
        })}
      </nav>
    </div>
  )
}
