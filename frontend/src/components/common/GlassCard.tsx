import type { HTMLAttributes, ReactNode } from 'react'

interface GlassCardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode
  variant?: 'default' | 'subtle' | 'alert'
}

export function GlassCard({
  children,
  variant = 'default',
  className = '',
  ...rest
}: GlassCardProps) {
  const variantClass =
    variant === 'alert'
      ? 'glass-alert'
      : variant === 'subtle'
        ? 'glass-panel-subtle'
        : 'glass-panel'

  return (
    <div className={`${variantClass} rounded-2xl ${className}`} {...rest}>
      {children}
    </div>
  )
}
