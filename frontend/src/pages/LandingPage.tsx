import { motion } from 'framer-motion'
import {
  Activity,
  ArrowRight,
  BellRing,
  Lock,
  MapPin,
  Radio,
  ShieldCheck,
  Smartphone,
  Users,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { GlassCard } from '../components/common/GlassCard'
import { StatusBadge } from '../components/common/StatusBadge'
import { useAuth } from '../hooks/useAuth'

const CAPABILITIES = [
  {
    icon: Radio,
    title: 'Acoustic Distress Pipeline',
    description:
      'Designed for edge-first Android detection with AI risk scoring (NORMAL to CRITICAL) — zero silent continuous cloud audio recording.',
  },
  {
    icon: MapPin,
    title: 'Scoped Live GPS Sharing',
    description:
      'Coordinates remain private by default and stream over ticketed WebSockets only to verified trusted contacts during active events.',
  },
  {
    icon: Users,
    title: 'Verified Contact Network',
    description:
      'Manage up to 10 trusted contacts with explicit SMS, Push, and Email channel verification and live acknowledgment tracking.',
  },
  {
    icon: Lock,
    title: 'AES-256-GCM Evidence & Consent',
    description:
      'Granular AUDIO_EVIDENCE, LIVE_LOCATION, and EMERGENCY_NOTIFICATIONS consent controls with configurable 0–30 day retention.',
  },
]

export function LandingPage() {
  const { isAuthenticated } = useAuth()

  return (
    <div className="mx-auto max-w-6xl px-4 sm:px-6 py-12 sm:py-20 space-y-20">
      {/* Hero Section */}
      <section className="grid lg:grid-cols-12 gap-10 items-center">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45 }}
          className="lg:col-span-7 space-y-6"
        >
          <StatusBadge tone="danger" pulse>
            Personal Safety Command &amp; Emergency Response
          </StatusBadge>

          <h1 className="text-4xl sm:text-5xl lg:text-6xl font-bold tracking-tight text-white leading-[1.08]">
            Silent protection.{' '}
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-red-400 via-red-500 to-zinc-100">
              Verified response.
            </span>
          </h1>

          <p className="text-base sm:text-lg text-zinc-400 leading-relaxed max-w-2xl">
            HushGuard connects edge acoustic distress detection with encrypted emergency alerts,
            scoped live GPS sharing, and real-time trusted contact acknowledgments—built around
            strict user consent.
          </p>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <Link
              to={isAuthenticated ? '/dashboard' : '/register'}
              className="inline-flex items-center gap-2 rounded-xl bg-red-600 px-6 py-3 text-sm font-semibold text-white hover:bg-red-500 transition-colors shadow-lg shadow-red-950/40"
            >
              {isAuthenticated ? 'Go to Command Center' : 'Create Safety Account'}
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              to={isAuthenticated ? '/protection' : '/login'}
              className="inline-flex items-center gap-2 rounded-xl border border-white/12 bg-white/[0.04] px-6 py-3 text-sm font-semibold text-zinc-100 hover:bg-white/[0.08] transition-colors"
            >
              {isAuthenticated ? 'Open Protection Mode' : 'Sign In'}
            </Link>
          </div>

          <div className="flex flex-wrap items-center gap-6 pt-3 text-xs text-zinc-400">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              JWT + Rotating Refresh Sessions
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Lock className="h-4 w-4 text-zinc-300" />
              No Passwords Stored in Browser
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Smartphone className="h-4 w-4 text-red-400" />
              Android Companion Ready
            </span>
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.1 }}
          className="lg:col-span-5"
        >
          <GlassCard className="p-6 space-y-5 relative overflow-hidden">
            <div className="flex items-center justify-between border-b border-white/[0.08] pb-4">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-zinc-400">
                  Architecture Overview
                </p>
                <h2 className="text-base font-semibold text-white mt-0.5">
                  HushGuard Response Loop
                </h2>
              </div>
              <StatusBadge tone="neutral">v1.0 Contract</StatusBadge>
            </div>

            <div className="space-y-3">
              {[
                {
                  step: '01',
                  title: 'On-Device Companion Monitoring',
                  detail: 'Android foreground service runs acoustic inference only when armed.',
                  icon: Activity,
                },
                {
                  step: '02',
                  title: 'Authenticated Emergency Ingestion',
                  detail: 'Idempotent emergency events persisted with risk level & timestamp.',
                  icon: BellRing,
                },
                {
                  step: '03',
                  title: 'Scoped Live GPS & Alerts',
                  detail: 'Verified contacts receive event-scoped alerts & live map updates.',
                  icon: MapPin,
                },
              ].map((row) => {
                const Icon = row.icon
                return (
                  <div
                    key={row.step}
                    className="flex items-start gap-3.5 rounded-xl bg-white/[0.03] border border-white/[0.06] p-3.5"
                  >
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-red-500/12 border border-red-500/25 text-red-400">
                      <Icon className="h-4 w-4" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-[10px] text-zinc-500">{row.step}</span>
                        <h3 className="text-xs font-semibold text-white">{row.title}</h3>
                      </div>
                      <p className="text-xs text-zinc-400 mt-1 leading-relaxed">{row.detail}</p>
                    </div>
                  </div>
                )
              })}
            </div>
          </GlassCard>
        </motion.div>
      </section>

      {/* Capabilities Grid */}
      <section className="space-y-8">
        <div className="max-w-2xl">
          <h2 className="text-2xl sm:text-3xl font-bold text-white tracking-tight">
            Built for truth, consent, and speed under pressure.
          </h2>
          <p className="mt-2 text-sm text-zinc-400 leading-relaxed">
            Every permission, sensor check, and notification status in HushGuard reflects actual
            verified system state—never simulated metrics.
          </p>
        </div>

        <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {CAPABILITIES.map((cap) => {
            const Icon = cap.icon
            return (
              <GlassCard key={cap.title} className="p-5 flex flex-col justify-between gap-4">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-zinc-900 border border-white/10 text-red-400">
                  <Icon className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-white">{cap.title}</h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">{cap.description}</p>
                </div>
              </GlassCard>
            )
          })}
        </div>
      </section>
    </div>
  )
}
