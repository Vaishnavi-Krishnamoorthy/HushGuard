import { useContext } from 'react'
import { ProtectionContext, type ProtectionContextValue } from '../context/ProtectionContext'

export function useProtection(): ProtectionContextValue {
  const ctx = useContext(ProtectionContext)
  if (!ctx) {
    throw new Error('useProtection must be used inside ProtectionProvider')
  }
  return ctx
}
