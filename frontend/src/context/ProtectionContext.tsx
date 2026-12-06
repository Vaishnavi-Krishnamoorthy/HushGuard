import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { locationService } from '../services/locationService'
import { systemService } from '../services/systemService'
import type {
  LocationPoint,
  LocationSharingSession,
  PermissionStatusState,
} from '../types/api'
import { formatErrorMessage } from '../utils/errors'

export type BackendConnectionState = 'checking' | 'connected' | 'unreachable'

export interface ProtectionContextValue {
  protectionArmed: boolean
  microphonePermission: PermissionStatusState
  locationPermission: PermissionStatusState
  backendConnection: BackendConnectionState
  /**
   * Always reflects real connectivity: a web browser cannot run Android background
   * foreground-service acoustic monitoring. Never reports connected without an actual service.
   */
  androidMonitoringConnected: boolean
  aiServiceConnected: boolean
  currentCoordinates: LocationPoint | null
  locationError: string | null
  microphoneError: string | null
  isLocating: boolean
  isWatchingLocation: boolean
  activeSharingSession: LocationSharingSession | null
  setActiveSharingSession: (session: LocationSharingSession | null) => void
  refreshEnvironmentStatus: () => Promise<void>
  requestMicrophonePermission: () => Promise<PermissionStatusState>
  requestLocationPermission: () => Promise<LocationPoint | null>
  startLocationWatch: (options?: { reportToBackend?: boolean; eventId?: string; sessionId?: string }) => void
  stopLocationWatch: () => void
  armProtection: () => void
  stopProtection: (stopSharing?: boolean) => Promise<void>
}

export const ProtectionContext = createContext<ProtectionContextValue | null>(null)

async function queryBrowserPermission(name: 'microphone' | 'geolocation'): Promise<PermissionStatusState> {
  if (typeof navigator === 'undefined' || !navigator.permissions?.query) {
    return 'unknown'
  }
  try {
    const status = await navigator.permissions.query({ name: name as PermissionName })
    if (status.state === 'granted' || status.state === 'denied' || status.state === 'prompt') {
      return status.state
    }
    return 'unknown'
  } catch {
    return 'unknown'
  }
}

export function ProtectionProvider({ children }: { children: ReactNode }) {
  const [protectionArmed, setProtectionArmed] = useState(false)
  const [microphonePermission, setMicrophonePermission] = useState<PermissionStatusState>('unknown')
  const [locationPermission, setLocationPermission] = useState<PermissionStatusState>('unknown')
  const [backendConnection, setBackendConnection] = useState<BackendConnectionState>('checking')
  const [currentCoordinates, setCurrentCoordinates] = useState<LocationPoint | null>(null)
  const [locationError, setLocationError] = useState<string | null>(null)
  const [microphoneError, setMicrophoneError] = useState<string | null>(null)
  const [isLocating, setIsLocating] = useState(false)
  const [isWatchingLocation, setIsWatchingLocation] = useState(false)
  const [activeSharingSession, setActiveSharingSession] = useState<LocationSharingSession | null>(
    null,
  )

  const watchIdRef = useRef<number | null>(null)
  const activeMediaStreamRef = useRef<MediaStream | null>(null)

  const refreshEnvironmentStatus = useCallback(async () => {
    const [micState, geoState] = await Promise.all([
      typeof navigator !== 'undefined' && navigator.mediaDevices
        ? queryBrowserPermission('microphone')
        : Promise.resolve<PermissionStatusState>('unsupported'),
      typeof navigator !== 'undefined' && 'geolocation' in navigator
        ? queryBrowserPermission('geolocation')
        : Promise.resolve<PermissionStatusState>('unsupported'),
    ])
    setMicrophonePermission(micState)
    setLocationPermission(geoState)

    setBackendConnection('checking')
    try {
      const health = await systemService.checkHealth()
      setBackendConnection(health.status === 'ok' ? 'connected' : 'unreachable')
    } catch {
      setBackendConnection('unreachable')
    }
  }, [])

  useEffect(() => {
    void refreshEnvironmentStatus()
  }, [refreshEnvironmentStatus])

  const stopLocationWatch = useCallback(() => {
    if (watchIdRef.current !== null && typeof navigator !== 'undefined' && navigator.geolocation) {
      navigator.geolocation.clearWatch(watchIdRef.current)
      watchIdRef.current = null
    }
    setIsWatchingLocation(false)
  }, [])

  useEffect(() => {
    return () => {
      stopLocationWatch()
      if (activeMediaStreamRef.current) {
        activeMediaStreamRef.current.getTracks().forEach((t) => t.stop())
        activeMediaStreamRef.current = null
      }
    }
  }, [stopLocationWatch])

  const requestMicrophonePermission = useCallback(async (): Promise<PermissionStatusState> => {
    setMicrophoneError(null)
    if (typeof navigator === 'undefined' || !navigator.mediaDevices) {
      setMicrophonePermission('unsupported')
      setMicrophoneError('This browser does not support Web Audio / MediaDevices microphone access.')
      return 'unsupported'
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      // Immediately release the audio track after verifying permission so we never record silently.
      stream.getTracks().forEach((track) => track.stop())
      setMicrophonePermission('granted')
      return 'granted'
    } catch (err) {
      const state = await queryBrowserPermission('microphone')
      const resolved = state === 'denied' ? 'denied' : 'denied'
      setMicrophonePermission(resolved)
      setMicrophoneError(
        err instanceof Error
          ? err.message
          : 'Microphone permission was denied or no audio input device is available.',
      )
      return resolved
    }
  }, [])

  const requestLocationPermission = useCallback(async (): Promise<LocationPoint | null> => {
    setLocationError(null)
    if (typeof navigator === 'undefined' || !('geolocation' in navigator)) {
      setLocationPermission('unsupported')
      setLocationError('Geolocation is not supported by this browser.')
      return null
    }

    setIsLocating(true)
    return new Promise((resolve) => {
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const point: LocationPoint = {
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy_m: pos.coords.accuracy,
            recorded_at: new Date(pos.timestamp).toISOString(),
          }
          setLocationPermission('granted')
          setCurrentCoordinates(point)
          setIsLocating(false)
          resolve(point)
        },
        (err) => {
          if (err.code === err.PERMISSION_DENIED) {
            setLocationPermission('denied')
            setLocationError('Location permission was denied in browser settings.')
          } else {
            setLocationError(err.message || 'Unable to acquire a GPS fix right now.')
          }
          setIsLocating(false)
          resolve(null)
        },
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 10000 },
      )
    })
  }, [])

  const startLocationWatch = useCallback(
    (options?: { reportToBackend?: boolean; eventId?: string; sessionId?: string }) => {
      if (typeof navigator === 'undefined' || !('geolocation' in navigator)) {
        setLocationPermission('unsupported')
        setLocationError('Geolocation is not supported by this browser.')
        return
      }

      if (watchIdRef.current !== null) {
        navigator.geolocation.clearWatch(watchIdRef.current)
      }

      setLocationError(null)
      setIsWatchingLocation(true)

      watchIdRef.current = navigator.geolocation.watchPosition(
        (pos) => {
          const point: LocationPoint = {
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy_m: pos.coords.accuracy,
            recorded_at: new Date(pos.timestamp).toISOString(),
          }
          setLocationPermission('granted')
          setCurrentCoordinates(point)

          if (options?.reportToBackend) {
            void locationService
              .reportLocation({
                latitude: point.latitude,
                longitude: point.longitude,
                accuracy_m: point.accuracy_m,
                recorded_at: point.recorded_at,
                ...(options.eventId ? { event_id: options.eventId } : {}),
                ...(options.sessionId ? { sharing_session_id: options.sessionId } : {}),
              })
              .catch((err) => {
                setLocationError(formatErrorMessage(err))
              })
          }
        },
        (err) => {
          if (err.code === err.PERMISSION_DENIED) {
            setLocationPermission('denied')
            setLocationError('Location permission denied. Live tracking paused.')
            stopLocationWatch()
          } else {
            setLocationError(err.message || 'Location update failed.')
          }
        },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 5000 },
      )
    },
    [stopLocationWatch],
  )

  const armProtection = useCallback(() => {
    setProtectionArmed(true)
  }, [])

  const stopProtection = useCallback(
    async (stopSharing = true) => {
      setProtectionArmed(false)
      stopLocationWatch()
      if (activeMediaStreamRef.current) {
        activeMediaStreamRef.current.getTracks().forEach((track) => track.stop())
        activeMediaStreamRef.current = null
      }
      if (stopSharing && activeSharingSession && activeSharingSession.status === 'ACTIVE') {
        try {
          const stopped = await locationService.stopLocationSharing(activeSharingSession.id)
          setActiveSharingSession(stopped)
        } catch {
          // Keep state consistent; user can retry on Live Location screen
        }
      }
    },
    [activeSharingSession, stopLocationWatch],
  )

  const value = useMemo<ProtectionContextValue>(
    () => ({
      protectionArmed,
      microphonePermission,
      locationPermission,
      backendConnection,
      androidMonitoringConnected: false,
      aiServiceConnected: false,
      currentCoordinates,
      locationError,
      microphoneError,
      isLocating,
      isWatchingLocation,
      activeSharingSession,
      setActiveSharingSession,
      refreshEnvironmentStatus,
      requestMicrophonePermission,
      requestLocationPermission,
      startLocationWatch,
      stopLocationWatch,
      armProtection,
      stopProtection,
    }),
    [
      protectionArmed,
      microphonePermission,
      locationPermission,
      backendConnection,
      currentCoordinates,
      locationError,
      microphoneError,
      isLocating,
      isWatchingLocation,
      activeSharingSession,
      refreshEnvironmentStatus,
      requestMicrophonePermission,
      requestLocationPermission,
      startLocationWatch,
      stopLocationWatch,
      armProtection,
      stopProtection,
    ],
  )

  return <ProtectionContext.Provider value={value}>{children}</ProtectionContext.Provider>
}
