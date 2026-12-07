import React from 'react'
import { render, screen, fireEvent } from '@testing-library/react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import RiskPanel from './RiskPanel'

// Mock Leaflet
vi.mock('leaflet', () => {
  return {
    default: {
      map: vi.fn(() => ({
        remove: vi.fn(),
        invalidateSize: vi.fn(),
        fitBounds: vi.fn(),
      })),
      tileLayer: vi.fn(() => ({
        addTo: vi.fn(),
      })),
      circleMarker: vi.fn(() => ({
        addTo: vi.fn(() => ({
          bindPopup: vi.fn(),
        })),
      })),
      circle: vi.fn(() => ({
        addTo: vi.fn(),
      })),
    },
  }
})

describe('RiskPanel Component (T10)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders loading state cleanly', () => {
    render(<RiskPanel loading={true} risk={null} />)
    expect(screen.getByTestId('risk-loading')).toBeInTheDocument()
    expect(screen.getByText(/Evaluating movement patterns/i)).toBeInTheDocument()
  })

  it('renders error state cleanly', () => {
    render(<RiskPanel error="Failed to fetch risk assessment" />)
    expect(screen.getByTestId('risk-error')).toBeInTheDocument()
    expect(screen.getByText('Failed to fetch risk assessment')).toBeInTheDocument()
  })

  it('handles INSUFFICIENT_DATA honestly with progress bar and no NaN', () => {
    const insufficientRisk = {
      patient_id: 'test-p-1',
      ml_status: 'INSUFFICIENT_DATA',
      ml_locations_used: 7,
      ml_min_locations_required: 20,
      time_span_minutes: 42,
      risk_level: 'NORMAL',
      risk_score: 0,
      confidence: 0.3,
      tracking_status: 'LIVE',
      geofence_status: 'INSIDE',
      clusters: [],
      evaluated_at: '2026-11-20T12:00:00Z',
    }

    render(<RiskPanel risk={insufficientRisk} />)

    expect(screen.getByTestId('ml-insufficient-data')).toBeInTheDocument()
    expect(
      screen.getByText(/Need at least 20 location points over 2 hours to learn routine \(have 7 points over 42 min\)/i)
    ).toBeInTheDocument()
    expect(screen.getByText(/7 \/ 20 points/i)).toBeInTheDocument()
    expect(screen.getByTestId('risk-disclaimer')).toBeInTheDocument()
    // Verify no NaN or undefined rendered anywhere
    expect(document.body.textContent).not.toContain('NaN')
    expect(document.body.textContent).not.toContain('undefined')
  })

  it('renders LOW RISK visual state with 0-100 circular gauge and confidence', () => {
    const lowRisk = {
      patient_id: 'test-p-1',
      ml_status: 'OK',
      ml_locations_used: 45,
      ml_min_locations_required: 20,
      time_span_minutes: 180,
      risk_level: 'NORMAL',
      risk_score: 1, // Normalized ~ 17/100
      confidence: 0.85,
      tracking_status: 'LIVE',
      geofence_status: 'INSIDE',
      transport_mode: 'WALKING',
      movement_analysis: {
        tortuosity: 1.12,
        radius_of_gyration_m: 320,
        direction_changes_deg: 14.5,
        speed_kmh: 3.8,
      },
      data_quality: {
        usable_count: 45,
        dropped_teleport: 1,
        time_span_minutes: 180,
      },
      clusters: [
        {
          cluster_id: 0,
          label: 'Frequent place #1',
          centroid_lat: 12.9716,
          centroid_lon: 77.5946,
          dwell_share: 0.72,
          visit_count: 32,
          radius_p90_m: 85,
          radius_p95_m: 110,
          typical_hours: [9, 12, 17],
          is_home_like: true,
        },
      ],
      factor_details: ['Speed 3.8 km/h (walking)', '85 m from Frequent place #1', 'Daytime (14:30 UTC)'],
      evaluated_at: '2026-11-20T14:30:00Z',
    }

    render(<RiskPanel risk={lowRisk} />)

    expect(screen.getByTestId('risk-level')).toHaveTextContent('LOW RISK')
    expect(screen.getByText('85% confidence')).toBeInTheDocument()
    expect(screen.getByText('17')).toBeInTheDocument() // 1/6 * 100 = 17
    expect(screen.getByText('Walking')).toBeInTheDocument()
    expect(screen.getByText('(3.8 km/h)')).toBeInTheDocument()

    // Factors
    expect(screen.getByText('Speed 3.8 km/h (walking)')).toBeInTheDocument()
    expect(screen.getByText('85 m from Frequent place #1')).toBeInTheDocument()

    // Cluster listing
    expect(screen.getByText('Frequent place #1')).toBeInTheDocument()
    expect(screen.getByText('72% dwell')).toBeInTheDocument()
    expect(screen.getByText('32')).toBeInTheDocument() // visits
    expect(screen.getByText('110 m')).toBeInTheDocument() // p95

    // Movement kinematics
    expect(screen.getByText('1.12')).toBeInTheDocument() // tortuosity
    expect(screen.getByText('320 m')).toBeInTheDocument() // gyration
    expect(screen.getByText('15°')).toBeInTheDocument() // 14.5 rounded to 15
  })

  it('renders WARNING visual state correctly', () => {
    const warningRisk = {
      patient_id: 'test-p-2',
      ml_status: 'OK',
      ml_locations_used: 35,
      ml_min_locations_required: 20,
      risk_level: 'WARNING',
      risk_score: 3, // Normalized 50/100
      confidence: 0.78,
      tracking_status: 'LIVE',
      geofence_status: 'INSIDE',
      transport_mode: 'RUNNING',
      movement_analysis: {
        tortuosity: 2.45,
        radius_of_gyration_m: 750,
        direction_changes_deg: 42.0,
        speed_kmh: 8.5,
      },
      factor_details: [
        'Speed 8.5 km/h (running / jogging)',
        '420 m from usual places (far from routine)',
        'Anomalous movement pattern detected',
      ],
      clusters: [],
      evaluated_at: '2026-11-20T16:00:00Z',
    }

    render(<RiskPanel risk={warningRisk} />)

    expect(screen.getByTestId('risk-level')).toHaveTextContent('WARNING')
    expect(screen.getByText('50')).toBeInTheDocument()
    expect(screen.getByText(/Anomalous movement pattern detected/i)).toBeInTheDocument()
    expect(screen.getByText(/420 m from usual places/i)).toBeInTheDocument()
    // Empty clusters message
    expect(screen.getByText('No Habitual Clusters Identified')).toBeInTheDocument()
  })

  it('renders HIGH RISK visual state correctly', () => {
    const highRisk = {
      patient_id: 'test-p-3',
      ml_status: 'OK',
      ml_locations_used: 50,
      ml_min_locations_required: 20,
      risk_level: 'HIGH',
      risk_score: 5, // Normalized 83/100
      confidence: 0.92,
      tracking_status: 'LIVE',
      geofence_status: 'OUTSIDE',
      transport_mode: 'CAR_OR_BUS',
      movement_analysis: {
        tortuosity: 3.1,
        radius_of_gyration_m: 2400,
        direction_changes_deg: 65.0,
        speed_kmh: 48.0,
      },
      factor_details: [
        'Speed 48.0 km/h (vehicle transit)',
        'Outside safe zone',
        'Night hours (02:15 UTC)',
        '1850 m from usual places (far from routine)',
      ],
      clusters: [],
      evaluated_at: '2026-11-20T02:15:00Z',
    }

    render(<RiskPanel risk={highRisk} />)

    expect(screen.getByTestId('risk-level')).toHaveTextContent('HIGH RISK')
    expect(screen.getByText('83')).toBeInTheDocument()
    expect(screen.getByText(/Speed 48.0 km\/h/i)).toBeInTheDocument()
    expect(screen.getByText(/Outside safe zone/i)).toBeInTheDocument()
    expect(screen.getByText(/Night hours/i)).toBeInTheDocument()
  })

  it('invokes onEvaluate callback when Run analysis is clicked', () => {
    const handleEvaluate = vi.fn()
    render(<RiskPanel risk={{ ml_status: 'INSUFFICIENT_DATA', ml_locations_used: 5 }} onEvaluate={handleEvaluate} />)

    const btn = screen.getByTestId('run-analysis-btn')
    fireEvent.click(btn)
    expect(handleEvaluate).toHaveBeenCalledTimes(1)
  })

  it('always displays the non-medical disclaimer prominently', () => {
    render(<RiskPanel risk={{ ml_status: 'INSUFFICIENT_DATA', ml_locations_used: 5 }} />)
    const disclaimer = screen.getByTestId('risk-disclaimer')
    expect(disclaimer).toBeInTheDocument()
    expect(disclaimer).toHaveTextContent(
      /Technical safety monitoring only/i
    )
    expect(disclaimer).toHaveTextContent(
      /NOT a medical diagnosis/i
    )
  })
})

