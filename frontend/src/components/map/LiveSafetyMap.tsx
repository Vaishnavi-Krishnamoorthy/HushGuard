import { useEffect, useRef } from 'react'
import L from 'leaflet'
import { LocateFixed, MapPinOff } from 'lucide-react'
import type { LocationPoint } from '../../types/api'
import { formatAccuracy, formatCoordinates, formatDateTime } from '../../utils/formatters'

interface LiveSafetyMapProps {
  currentLocation: LocationPoint | null
  historyPoints?: LocationPoint[]
  heightClassName?: string
  onRequestLocation?: () => void
  isLocating?: boolean
  isEmergency?: boolean
}

export function LiveSafetyMap({
  currentLocation,
  historyPoints = [],
  heightClassName = 'h-[380px] sm:h-[440px]',
  onRequestLocation,
  isLocating = false,
  isEmergency = false,
}: LiveSafetyMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const markerRef = useRef<L.CircleMarker | null>(null)
  const accuracyCircleRef = useRef<L.Circle | null>(null)
  const polylineRef = useRef<L.Polyline | null>(null)

  const activePoint = currentLocation ?? (historyPoints.length > 0 ? historyPoints[0] : null)

  useEffect(() => {
    const container = containerRef.current
    if (!container || !activePoint) return

    if (!mapRef.current) {
      const map = L.map(container, {
        center: [activePoint.latitude, activePoint.longitude],
        zoom: 15,
        zoomControl: true,
      })

      L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
        attribution: '&copy; OpenStreetMap &copy; CARTO',
        maxZoom: 19,
      }).addTo(map)

      mapRef.current = map
    }

    const map = mapRef.current
    const latLng: [number, number] = [activePoint.latitude, activePoint.longitude]
    const accentColor = isEmergency ? '#ef4444' : '#38bdf8'

    if (markerRef.current) {
      markerRef.current.setLatLng(latLng)
      markerRef.current.setStyle({ color: '#ffffff', fillColor: accentColor })
    } else {
      markerRef.current = L.circleMarker(latLng, {
        radius: 8,
        color: '#ffffff',
        weight: 2,
        fillColor: accentColor,
        fillOpacity: 1,
      }).addTo(map)
    }

    markerRef.current.bindPopup(
      `<div style="font-size:12px;line-height:1.4">
        <strong>${isEmergency ? 'Emergency Location' : 'Current Position'}</strong><br/>
        ${formatCoordinates(activePoint.latitude, activePoint.longitude)}<br/>
        Accuracy: ${formatAccuracy(activePoint.accuracy_m)}<br/>
        Recorded: ${formatDateTime(activePoint.recorded_at)}
      </div>`,
    )

    if (accuracyCircleRef.current) {
      accuracyCircleRef.current.setLatLng(latLng)
      accuracyCircleRef.current.setRadius(Math.max(activePoint.accuracy_m || 15, 5))
      accuracyCircleRef.current.setStyle({ color: accentColor, fillColor: accentColor })
    } else {
      accuracyCircleRef.current = L.circle(latLng, {
        radius: Math.max(activePoint.accuracy_m || 15, 5),
        color: accentColor,
        weight: 1,
        fillColor: accentColor,
        fillOpacity: 0.14,
      }).addTo(map)
    }

    if (polylineRef.current) {
      polylineRef.current.remove()
      polylineRef.current = null
    }
    if (historyPoints.length > 1) {
      const coords = historyPoints.map((pt) => [pt.latitude, pt.longitude] as [number, number])
      polylineRef.current = L.polyline(coords, {
        color: '#ef4444',
        weight: 2.5,
        opacity: 0.65,
        dashArray: '6 6',
      }).addTo(map)
    }

    map.setView(latLng, Math.max(map.getZoom(), 15), { animate: true })
  }, [activePoint, historyPoints, isEmergency])

  useEffect(() => {
    return () => {
      if (mapRef.current) {
        mapRef.current.remove()
        mapRef.current = null
        markerRef.current = null
        accuracyCircleRef.current = null
        polylineRef.current = null
      }
    }
  }, [])

  if (!activePoint) {
    return (
      <div
        className={`${heightClassName} w-full rounded-2xl border border-white/10 bg-[#0b0d12] flex flex-col items-center justify-center text-center px-6`}
      >
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-zinc-900 border border-white/10 text-zinc-400 mb-3">
          <MapPinOff className="h-5 w-5" />
        </div>
        <h3 className="text-sm font-semibold text-white">No Live Coordinates Available</h3>
        <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-zinc-400">
          HushGuard never displays placeholder or hardcoded locations. Request a GPS fix from your
          device or load an active backend location point.
        </p>
        {onRequestLocation ? (
          <button
            type="button"
            onClick={onRequestLocation}
            disabled={isLocating}
            className="mt-4 inline-flex items-center gap-2 rounded-xl bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/15 border border-white/10 transition-colors cursor-pointer disabled:opacity-50"
          >
            <LocateFixed className="h-4 w-4 text-red-400" />
            {isLocating ? 'Acquiring GPS Fix...' : 'Acquire Current Location'}
          </button>
        ) : null}
      </div>
    )
  }

  return (
    <div className={`relative ${heightClassName} w-full overflow-hidden rounded-2xl border border-white/10`}>
      <div ref={containerRef} className="h-full w-full z-0" />
      <div className="pointer-events-none absolute bottom-3 left-3 z-[400] rounded-xl bg-[#0b0d12]/90 backdrop-blur-md border border-white/10 px-3 py-2 text-xs">
        <div className="font-mono text-zinc-100">
          {formatCoordinates(activePoint.latitude, activePoint.longitude)}
        </div>
        <div className="text-[11px] text-zinc-400 mt-0.5">
          Accuracy {formatAccuracy(activePoint.accuracy_m)} · {formatDateTime(activePoint.recorded_at)}
        </div>
      </div>
    </div>
  )
}
