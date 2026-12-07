import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import React from 'react'

import AlertsPanel from './AlertsPanel'
import NotificationsPanel from './NotificationsPanel'
import AlertDetailDrawer from './AlertDetailDrawer'
import NotificationCenter from './NotificationCenter'
import { normalizeAlertType, isGeofenceAlert, getAlertTitle } from '../lib/alerts'

describe('T6 Alert Type Constants & Normalization', () => {
  it('maps legacy and alternate aliases correctly', () => {
    expect(normalizeAlertType('GEOFENCE_EXIT')).toBe('LEFT_SAFE_ZONE')
    expect(normalizeAlertType('LEFT_SAFE_ZONE')).toBe('LEFT_SAFE_ZONE')
    expect(normalizeAlertType('ANOMALOUS_MOVEMENT')).toBe('ABNORMAL_MOVEMENT')
    expect(normalizeAlertType('ABNORMAL_MOVEMENT')).toBe('ABNORMAL_MOVEMENT')
    expect(normalizeAlertType('SOS')).toBe('SOS')
  })

  it('correctly identifies geofence exit / left safe zone alerts', () => {
    expect(isGeofenceAlert('GEOFENCE_EXIT')).toBe(true)
    expect(isGeofenceAlert('LEFT_SAFE_ZONE')).toBe(true)
    expect(isGeofenceAlert('SOS')).toBe(false)
    expect(isGeofenceAlert('LOW_BATTERY')).toBe(false)
  })

  it('provides friendly titles for all standard alert types', () => {
    expect(getAlertTitle('LEFT_SAFE_ZONE')).toBe('Safe Zone Breach')
    expect(getAlertTitle('GEOFENCE_EXIT')).toBe('Safe Zone Breach')
    expect(getAlertTitle('SOS')).toBe('Emergency SOS Triggered')
    expect(getAlertTitle('LOW_BATTERY')).toBe('Low Battery Warning')
  })
})

describe('T6 AlertsPanel Component', () => {
  const sampleAlerts = [
    {
      id: 'a-1',
      alert_type: 'LEFT_SAFE_ZONE',
      severity: 'HIGH',
      status: 'ACTIVE',
      reason: 'Patient is 120m outside safe zone Home.',
      occurred_at: '2026-11-20T10:00:00Z',
    },
    {
      id: 'a-2',
      alert_type: 'LOW_BATTERY',
      severity: 'MEDIUM',
      status: 'ACKNOWLEDGED',
      reason: 'Battery level at 18%.',
      occurred_at: '2026-11-20T09:30:00Z',
    },
    {
      id: 'a-3',
      alert_type: 'ABNORMAL_MOVEMENT',
      severity: 'LOW',
      status: 'RESOLVED',
      reason: 'Unusual wandering trajectory resolved.',
      occurred_at: '2026-11-20T08:00:00Z',
    },
  ]

  it('renders alert items with formatted titles, severities, and status chips', () => {
    render(<AlertsPanel alerts={sampleAlerts} />)

    expect(screen.getByTestId('alerts-list')).toBeInTheDocument()
    expect(screen.getByText('Safe Zone Breach')).toBeInTheDocument()
    expect(screen.getByText('Low Battery Warning')).toBeInTheDocument()
    expect(screen.getByText('Abnormal Movement')).toBeInTheDocument()
  })

  it('filters alert list by status when filter chip is selected', () => {
    render(<AlertsPanel alerts={sampleAlerts} />)

    // Initially all 3 alerts are visible
    expect(screen.getAllByRole('listitem')).toHaveLength(3)

    // Filter by Active
    fireEvent.click(screen.getByRole('button', { name: /^active/i }))
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText('Safe Zone Breach')).toBeInTheDocument()
    expect(screen.queryByText('Low Battery Warning')).not.toBeInTheDocument()

    // Filter by Resolved / Completed
    fireEvent.click(screen.getByRole('button', { name: /^completed/i }))
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText('Abnormal Movement')).toBeInTheDocument()
  })

  it('calls onAcknowledge and onResolve callbacks when actions are clicked', () => {
    const onAcknowledge = vi.fn()
    const onResolve = vi.fn()
    const onViewDetails = vi.fn()

    render(
      <AlertsPanel
        alerts={sampleAlerts}
        onAcknowledge={onAcknowledge}
        onResolve={onResolve}
        onViewDetails={onViewDetails}
      />,
    )

    // Click Acknowledge on active alert
    const ackBtn = screen.getByRole('button', { name: 'Acknowledge' })
    fireEvent.click(ackBtn)
    expect(onAcknowledge).toHaveBeenCalledWith('a-1')

    // Click Resolve on active/acknowledged alert
    const resolveBtns = screen.getAllByRole('button', { name: 'Resolve' })
    fireEvent.click(resolveBtns[0])
    expect(onResolve).toHaveBeenCalledWith('a-1')

    // Click Details
    const detailBtns = screen.getAllByRole('button', { name: /details/i })
    fireEvent.click(detailBtns[0])
    expect(onViewDetails).toHaveBeenCalledWith(sampleAlerts[0])
  })
})

describe('T6 AlertDetailDrawer Component', () => {
  const sampleAlert = {
    id: 'alert-detail-1',
    alert_type: 'LEFT_SAFE_ZONE',
    severity: 'HIGH',
    status: 'ACTIVE',
    reason: 'Patient is 350m outside safe zone North Campus.',
    latitude: 12.9716,
    longitude: 77.5946,
    occurred_at: '2026-11-20T10:15:00Z',
    related_risk_event: 'battery=45;distance=350m',
  }

  const samplePatient = {
    id: 'p-1',
    name: 'Robert Davis',
    emergency_contact_name: 'Sarah Davis (Daughter)',
    emergency_contact_phone: '+1-555-0199',
  }

  it('renders drawer with alert details, technical evidence, and call contact button', () => {
    const onClose = vi.fn()
    const onAcknowledge = vi.fn()
    const onResolve = vi.fn()

    render(
      <AlertDetailDrawer
        alert={sampleAlert}
        patient={samplePatient}
        onClose={onClose}
        onAcknowledge={onAcknowledge}
        onResolve={onResolve}
      />,
    )

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText('Safe Zone Breach')).toBeInTheDocument()
    expect(screen.getByText('HIGH')).toBeInTheDocument()
    expect(screen.getByText('Robert Davis')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /call contact/i })).toHaveAttribute(
      'href',
      'tel:+1-555-0199',
    )
    expect(screen.getByText(/350m/)).toBeInTheDocument()

    // Test acknowledge
    fireEvent.click(screen.getByRole('button', { name: /acknowledge alert/i }))
    expect(onAcknowledge).toHaveBeenCalledWith('alert-detail-1')

    // Test close
    fireEvent.click(screen.getByLabelText(/close alert details/i))
    expect(onClose).toHaveBeenCalled()
  })

  it('renders nothing when alert is null', () => {
    const { container } = render(<AlertDetailDrawer alert={null} onClose={vi.fn()} />)
    expect(container).toBeEmptyDOMElement()
  })
})

describe('T6 NotificationCenter Component', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  const sampleNotifs = [
    {
      id: 'n-1',
      alert_id: 'a-1',
      channel: 'DASHBOARD',
      message: 'Emergency Alert: Patient left safe zone.',
      recipient: 'caregiver@example.com',
      status: 'DELIVERED',
      created_at: '2026-11-20T10:00:00Z',
    },
    {
      id: 'n-2',
      alert_id: null,
      channel: 'WEB_PUSH',
      message: 'Medication dose due: Donepezil 10mg.',
      recipient: 'device-token',
      status: 'SENT',
      created_at: '2026-11-20T09:00:00Z',
    },
  ]

  const sampleAlerts = [
    {
      id: 'a-1',
      alert_type: 'LEFT_SAFE_ZONE',
      severity: 'HIGH',
      status: 'ACTIVE',
      reason: 'Left safe zone.',
    },
  ]

  it('displays unread count badge and opens dropdown on bell click', () => {
    render(<NotificationCenter notifications={sampleNotifs} alerts={sampleAlerts} />)

    // Badge indicates unread items
    const bellBtn = screen.getByRole('button', { name: /open notifications/i })
    expect(bellBtn).toBeInTheDocument()
    expect(screen.getByText('3')).toBeInTheDocument() // 2 unread notifs + 1 active alert

    // Click to open dropdown
    fireEvent.click(bellBtn)
    expect(screen.getByText('Notifications')).toBeInTheDocument()
    expect(screen.getByText(/Patient left safe zone/)).toBeInTheDocument()
  })

  it('marks all as read when Mark all read is clicked', () => {
    render(<NotificationCenter notifications={sampleNotifs} alerts={[]} />)

    fireEvent.click(screen.getByRole('button', { name: /open notifications/i }))
    const markAllBtn = screen.getByRole('button', { name: /mark all read/i })
    fireEvent.click(markAllBtn)

    // Unread badge is cleared
    expect(screen.queryByText('2')).not.toBeInTheDocument()
  })

  it('deep-links to alert drawer when an alert notification item is clicked', () => {
    const onSelectAlert = vi.fn()
    render(
      <NotificationCenter
        notifications={sampleNotifs}
        alerts={sampleAlerts}
        onSelectAlert={onSelectAlert}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: /open notifications/i }))
    const itemBtn = screen.getByText(/Patient left safe zone/).closest('button')
    fireEvent.click(itemBtn)

    expect(onSelectAlert).toHaveBeenCalledWith(sampleAlerts[0])
  })
})

describe('T6 NotificationsPanel Audit Logs', () => {
  const sampleLogs = [
    {
      id: 'log-1',
      channel: 'DASHBOARD',
      recipient: 'admin@example.com',
      status: 'DELIVERED',
      message: 'Critical Battery: phone at 8%.',
      created_at: '2026-11-20T10:00:00Z',
    },
    {
      id: 'log-2',
      channel: 'SMS',
      recipient: '+15551234567',
      status: 'FAILED',
      failure_reason: 'Provider gateway timeout',
      message: 'Safe Zone Breach Alert',
      created_at: '2026-11-20T09:30:00Z',
    },
  ]

  it('renders notification logs with honest delivery notes and channel filters', () => {
    render(<NotificationsPanel notifications={sampleLogs} />)

    expect(screen.getByTestId('notifications-list')).toBeInTheDocument()
    expect(screen.getByText(/Logged only \(In-app\)/i)).toBeInTheDocument()
    expect(screen.getByText(/Provider gateway timeout/i)).toBeInTheDocument()

    // Filter by channel
    const channelSelect = screen.getByRole('combobox', { name: /filter by channel/i })
    fireEvent.change(channelSelect, { target: { value: 'SMS' } })
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    expect(screen.getByText(/\+15551234567/)).toBeInTheDocument()
  })
})
