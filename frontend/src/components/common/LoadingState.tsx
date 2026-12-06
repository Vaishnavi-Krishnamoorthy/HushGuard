import { Loader2 } from 'lucide-react'

interface LoadingStateProps {
  label?: string
  compact?: boolean
}

export function LoadingState({ label = 'Loading...', compact = false }: LoadingStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center text-zinc-400 ${
        compact ? 'py-6 gap-2' : 'py-14 gap-3'
      }`}
      role="status"
      aria-live="polite"
    >
      <Loader2 className="h-6 w-6 animate-spin text-red-400" />
      <p className="text-sm font-medium text-zinc-400">{label}</p>
    </div>
  )
}
