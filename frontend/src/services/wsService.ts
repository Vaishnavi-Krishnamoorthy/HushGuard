import type { WsScope, WsServerMessage } from '../types/api'
import { API_BASE_URL } from './apiClient'
import { authService } from './authService'

function buildWsBaseUrl(): string {
  const explicit = (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.trim()
  if (explicit) {
    return explicit.replace(/\/+$/, '')
  }
  if (API_BASE_URL) {
    return API_BASE_URL.replace(/^http:\/\//i, 'ws://').replace(/^https:\/\//i, 'wss://')
  }
  if (typeof window !== 'undefined') {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${proto}//${window.location.host}`
  }
  return 'ws://localhost:8000'
}

export function getWsChannelPath(scope: WsScope, resourceId?: string): string {
  if (scope === 'emergency') {
    if (!resourceId) throw new Error('event_id is required for emergency WebSocket channel')
    return `/api/v1/ws/emergencies/${encodeURIComponent(resourceId)}`
  }
  if (scope === 'location') {
    if (!resourceId) throw new Error('session_id is required for location WebSocket channel')
    return `/api/v1/ws/location/${encodeURIComponent(resourceId)}`
  }
  return '/api/v1/ws/notifications'
}

export async function connectAuthorizedWebSocket(
  scope: WsScope,
  resourceId: string | undefined,
  handlers: {
    onMessage: (message: WsServerMessage) => void
    onStatusChange?: (status: 'connecting' | 'open' | 'closed' | 'error') => void
  },
): Promise<() => void> {
  handlers.onStatusChange?.('connecting')
  const { ticket } = await authService.issueWsTicket({
    scope,
    ...(resourceId ? { resource_id: resourceId } : {}),
  })

  const wsUrl = `${buildWsBaseUrl()}${getWsChannelPath(scope, resourceId)}`
  const socket = new WebSocket(wsUrl, ['hushguard.v1', `ticket.${ticket}`])
  let pingTimer: number | null = null

  socket.onopen = () => {
    handlers.onStatusChange?.('open')
    pingTimer = window.setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: 'ping' }))
      }
    }, 25000)
  }

  socket.onmessage = (event) => {
    try {
      const parsed = JSON.parse(String(event.data)) as WsServerMessage
      handlers.onMessage(parsed)
    } catch {
      // Ignore malformed frames
    }
  }

  socket.onerror = () => {
    handlers.onStatusChange?.('error')
  }

  socket.onclose = () => {
    if (pingTimer !== null) {
      window.clearInterval(pingTimer)
    }
    handlers.onStatusChange?.('closed')
  }

  return () => {
    if (pingTimer !== null) {
      window.clearInterval(pingTimer)
    }
    if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
      socket.close(1000, 'Client disconnect')
    }
  }
}
