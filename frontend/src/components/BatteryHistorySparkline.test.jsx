import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import BatteryHistorySparkline from './BatteryHistorySparkline'

describe('BatteryHistorySparkline (T8)', () => {
  it('displays unavailable message when no data is provided and current battery is null', () => {
    render(<BatteryHistorySparkline historyItems={[]} currentBatteryLevel={null} />)

    expect(screen.getByText(/Battery history unavailable for the last 24 hours/i)).toBeInTheDocument()
  })

  it('renders single report fallback when only current battery is available', () => {
    render(<BatteryHistorySparkline historyItems={[]} currentBatteryLevel={0.65} isCharging={true} />)

    expect(screen.getByText(/Single report in 24h: 65% \(Charging\)/i)).toBeInTheDocument()
    expect(screen.getAllByText('65%').length).toBeGreaterThanOrEqual(1)
  })

  it('renders SVG sparkline with min, max, and latest reading when multiple points exist', () => {
    const now = new Date()
    const historyItems = [
      { timestamp: new Date(now.getTime() - 10 * 3600 * 1000).toISOString(), battery_level: 0.85, is_charging: false },
      { timestamp: new Date(now.getTime() - 6 * 3600 * 1000).toISOString(), battery_level: 0.60, is_charging: false },
      { timestamp: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(), battery_level: 0.35, is_charging: false },
      { timestamp: now.toISOString(), battery_level: 0.18, is_charging: false },
    ]

    render(<BatteryHistorySparkline historyItems={historyItems} />)

    expect(screen.getByText(/24h Battery Trajectory/i)).toBeInTheDocument()
    expect(screen.getByText(/Min:/i)).toBeInTheDocument()
    expect(screen.getAllByText('18%').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/Max:/i)).toBeInTheDocument()
    expect(screen.getByText('85%')).toBeInTheDocument()
    expect(screen.getByText(/Sparse \(4 pts\)/i)).toBeInTheDocument()
  })

  it('filters out items older than 24 hours', () => {
    const now = new Date()
    const historyItems = [
      // 30 hours ago (should be excluded)
      { timestamp: new Date(now.getTime() - 30 * 3600 * 1000).toISOString(), battery_level: 0.99, is_charging: false },
      // 5 hours ago
      { timestamp: new Date(now.getTime() - 5 * 3600 * 1000).toISOString(), battery_level: 0.70, is_charging: false },
      // 1 hour ago
      { timestamp: new Date(now.getTime() - 1 * 3600 * 1000).toISOString(), battery_level: 0.50, is_charging: false },
    ]

    render(<BatteryHistorySparkline historyItems={historyItems} />)

    // Max should be 70%, not 99%
    expect(screen.getByText('70%')).toBeInTheDocument()
    expect(screen.queryByText('99%')).not.toBeInTheDocument()
  })
})

