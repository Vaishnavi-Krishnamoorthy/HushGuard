import { useEffect, useRef, useState } from 'react'
import { connectAuthorizedWebSocket } from '../services/wsService'
import type { WsScope, WsServerMessage } from '../types/api'

export type WsConnectionStatus = 'idle' | 'connecting' | 'open' | 'closed' | 'error'

export function useWebSocketChannel(
  scope: WsScope,
  resourceId: string | undefined,
  enabled: boolean,
  onMessage: (message: WsServerMessage) => void,
) {
  const [status, setStatus] = useState<WsConnectionStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const onMessageRef = useRef(onMessage)
  onMessageRef.current = onMessage

  useEffect(() => {
    if (!enabled) {
      setStatus('idle')
      return
    }
    if ((scope === 'emergency' || scope === 'location') && !resourceId) {
      setStatus('idle')
      return
    }

    let cleanup: (() => void) | null = null
    let cancelled = false

    async function connect() {
      setError(null)
      try {
        const disconnect = await connectAuthorizedWebSocket(scope, resourceId, {
          onMessage: (msg) => onMessageRef.current(msg),
          onStatusChange: (next) => {
            if (!cancelled) setStatus(next)
          },
        })
        if (cancelled) {
          disconnect()
        } else {
          cleanup = disconnect
        }
      } catch (err) {
        if (!cancelled) {
          setStatus('error')
          setError(err instanceof Error ? err.message : 'Unable to establish live WebSocket stream.')
        }
      }
    }

    void connect()

    return () => {
      cancelled = true
      cleanup?.()
    }
  }, [scope, resourceId, enabled])

  return { status, error }
}
