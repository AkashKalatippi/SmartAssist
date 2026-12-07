import React from 'react'
import { Battery, BatteryCharging, BatteryWarning, Zap } from 'lucide-react'

export default function BatteryHistorySparkline({ historyItems = [], currentBatteryLevel = null, isCharging = false }) {
  // Extract recent 24h battery data points
  const now = Date.now()
  const TWENTY_FOUR_HOURS = 24 * 60 * 60 * 1000

  const points = (historyItems || [])
    .filter((loc) => loc && loc.timestamp && typeof loc.battery_level === 'number')
    .filter((loc) => now - new Date(loc.timestamp).getTime() <= TWENTY_FOUR_HOURS)
    .map((loc) => ({
      time: new Date(loc.timestamp),
      percent: Math.round(loc.battery_level <= 1 ? loc.battery_level * 100 : loc.battery_level),
      isCharging: Boolean(loc.is_charging),
    }))
    .sort((a, b) => a.time.getTime() - b.time.getTime())

  // If no historical points, but current battery is available, use single current point
  if (points.length === 0 && typeof currentBatteryLevel === 'number') {
    const currPct = Math.round(currentBatteryLevel <= 1 ? currentBatteryLevel * 100 : currentBatteryLevel)
    points.push({
      time: new Date(),
      percent: currPct,
      isCharging: Boolean(isCharging),
    })
  }

  if (points.length === 0) {
    return (
      <div className="p-3 bg-slate-50/80 rounded-xl border border-slate-200/60 text-center">
        <p className="text-[11px] text-slate-400 m-0 italic">
          Battery history unavailable for the last 24 hours.
        </p>
      </div>
    )
  }

  const latestPoint = points[points.length - 1]
  const isSparse = points.length < 5
  const minPct = Math.min(...points.map((p) => p.percent))
  const maxPct = Math.max(...points.map((p) => p.percent))

  // SVG dimensions
  const width = 280
  const height = 48
  const padY = 6

  const coords = points.map((p, idx) => {
    const x = points.length === 1 ? width / 2 : (idx / (points.length - 1)) * (width - 16) + 8
    // clamp y so 100% is at top (padY) and 0% is at bottom (height - padY)
    const y = height - padY - (p.percent / 100) * (height - 2 * padY)
    return { x, y, percent: p.percent, isCharging: p.isCharging }
  })

  const pathD = coords.reduce((acc, c, idx) => {
    return `${acc} ${idx === 0 ? 'M' : 'L'} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`
  }, '')

  const areaD = coords.length > 1
    ? `${pathD} L ${coords[coords.length - 1].x.toFixed(1)} ${height} L ${coords[0].x.toFixed(1)} ${height} Z`
    : ''

  const latestColor =
    latestPoint.percent < 10
      ? '#e11d48'
      : latestPoint.percent < 20
      ? '#f43f5e'
      : latestPoint.percent < 50
      ? '#d97706'
      : '#0d9488'

  return (
    <div className="bg-white rounded-2xl p-3.5 border border-slate-200/80 shadow-xs space-y-2">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          {latestPoint.isCharging ? (
            <Zap className="w-3.5 h-3.5 text-teal-600 animate-pulse" />
          ) : latestPoint.percent < 20 ? (
            <BatteryWarning className="w-3.5 h-3.5 text-rose-500" />
          ) : (
            <Battery className="w-3.5 h-3.5 text-teal-600" />
          )}
          <span className="text-[11px] font-bold text-slate-800">
            24h Battery Trajectory
          </span>
          {isSparse && (
            <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-slate-100 text-slate-500">
              Sparse ({points.length} {points.length === 1 ? 'pt' : 'pts'})
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 text-[10px]">
          <span className="text-slate-400">Min: <strong className="text-slate-700">{minPct}%</strong></span>
          <span className="text-slate-400">Max: <strong className="text-slate-700">{maxPct}%</strong></span>
          <span
            className="px-2 py-0.5 rounded-full font-black text-[10px] text-white"
            style={{ backgroundColor: latestColor }}
          >
            {latestPoint.percent}%
          </span>
        </div>
      </div>

      {/* Sparkline Graphic */}
      {points.length > 1 ? (
        <div className="w-full h-12 overflow-hidden relative">
          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="w-full h-full"
            preserveAspectRatio="none"
          >
            <defs>
              <linearGradient id="batteryGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#0d9488" stopOpacity="0.25" />
                <stop offset="100%" stopColor="#0d9488" stopOpacity="0.0" />
              </linearGradient>
            </defs>

            {/* 20% Low threshold reference line */}
            <line
              x1="0"
              y1={height - padY - 0.2 * (height - 2 * padY)}
              x2={width}
              y2={height - padY - 0.2 * (height - 2 * padY)}
              stroke="#f43f5e"
              strokeDasharray="3 3"
              strokeWidth="0.8"
              opacity="0.4"
            />

            {/* Area Fill */}
            {areaD && <path d={areaD} fill="url(#batteryGrad)" />}

            {/* Stroke Line */}
            <path
              d={pathD}
              fill="none"
              stroke="#0d9488"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />

            {/* End Point Dot */}
            <circle
              cx={coords[coords.length - 1].x}
              cy={coords[coords.length - 1].y}
              r="3.5"
              fill={latestColor}
              stroke="#ffffff"
              strokeWidth="1.5"
            />
          </svg>
        </div>
      ) : (
        <div className="py-2 text-center bg-slate-50 rounded-xl text-[11px] text-slate-500 font-semibold">
          Single report in 24h: {latestPoint.percent}% {latestPoint.isCharging ? '(Charging)' : ''}
        </div>
      )}
    </div>
  )
}

