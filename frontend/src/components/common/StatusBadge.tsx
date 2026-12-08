import type { ReactNode } from 'react'

export type BadgeTone = 'neutral' | 'success' | 'warning' | 'danger' | 'info'

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'bg-zinc-800/80 text-zinc-300 border-zinc-700/70',
  success: 'bg-emerald-500/12 text-emerald-300 border-emerald-500/30',
  warning: 'bg-amber-500/12 text-amber-300 border-amber-500/30',
  danger: 'bg-red-500/15 text-red-300 border-red-500/35',
  info: 'bg-sky-500/12 text-sky-300 border-sky-500/30',
}

interface StatusBadgeProps {
  tone?: BadgeTone
  pulse?: boolean
  children: ReactNode
  className?: string
}

export function StatusBadge({
  tone = 'neutral',
  pulse = false,
  children,
  className = '',
}: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border tracking-wide ${TONE_CLASSES[tone]} ${className}`}
    >
      {pulse ? (
        <span
          className={`h-1.5 w-1.5 rounded-full animate-pulse ${
            tone === 'danger'
              ? 'bg-red-400'
              : tone === 'success'
                ? 'bg-emerald-400'
                : tone === 'warning'
                  ? 'bg-amber-400'
                  : 'bg-zinc-400'
          }`}
        />
      ) : null}
      {children}
    </span>
  )
}

export function getRiskTone(riskLevel: string): BadgeTone {
  switch (riskLevel) {
    case 'CRITICAL':
    case 'HIGH':
      return 'danger'
    case 'ELEVATED':
      return 'warning'
    case 'LOW':
      return 'info'
    default:
      return 'success'
  }
}

export function getEmergencyStatusTone(status: string): BadgeTone {
  switch (status) {
    case 'OPEN':
      return 'danger'
    case 'ACKNOWLEDGED':
      return 'warning'
    case 'RESOLVED':
      return 'success'
    case 'CANCELLED':
      return 'neutral'
    default:
      return 'neutral'
  }
}

export function getNotificationTone(status: string): BadgeTone {
  switch (status) {
    case 'DELIVERED':
    case 'SENT':
      return 'success'
    case 'QUEUED':
      return 'info'
    case 'FAILED':
      return 'danger'
    case 'DISABLED':
      return 'warning'
    default:
      return 'neutral'
  }
}
