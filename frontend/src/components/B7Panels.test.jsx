import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import AppointmentsPanel from './AppointmentsPanel';
import CheckInPanel from './CheckInPanel';
import ShareLinkPanel from './ShareLinkPanel';
import ActivityTimelinePanel from './ActivityTimelinePanel';
import EmergencyContactsPanel from './EmergencyContactsPanel';
import CaregiverCollaborationPanel from './CaregiverCollaborationPanel';

vi.mock('../lib/api', () => ({
  apiFetch: vi.fn(),
}));

import { apiFetch } from '../lib/api';

describe('B7 Caregiver Panels', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders AppointmentsPanel with fetched appointment', async () => {
    apiFetch.mockResolvedValueOnce([
      {
        id: 'appt-1',
        patient_id: 'pat-1',
        title: 'Memory Clinic Visit',
        location_name: 'Room 102',
        scheduled_at: '2026-12-01T10:00:00Z',
        remind_minutes_before: 60,
        notes: 'Bring list',
        status: 'SCHEDULED',
      },
    ]);

    render(<AppointmentsPanel patientId="pat-1" />);
    await waitFor(() => {
      expect(screen.getByText('Memory Clinic Visit')).toBeInTheDocument();
      expect(screen.getByText('Room 102')).toBeInTheDocument();
    });
  });

  it('renders CheckInPanel with ping button and recent check-ins', async () => {
    apiFetch.mockResolvedValueOnce([
      {
        id: 'chk-1',
        prompt_message: 'Are you OK?',
        status: 'CONFIRMED',
        created_at: '2026-11-25T10:00:00Z',
        responded_at: '2026-11-25T10:01:00Z',
      },
    ]);

    render(<CheckInPanel patientId="pat-1" patientName="Alice" />);
    await waitFor(() => {
      expect(screen.getByText('Ping Location Now')).toBeInTheDocument();
      expect(screen.getByText('CONFIRMED')).toBeInTheDocument();
    });
  });

  it('renders ShareLinkPanel with share links and ID card form', async () => {
    apiFetch
      .mockResolvedValueOnce([
        {
          id: 'link-1',
          label: 'Family View',
          expires_at: '2026-12-01T10:00:00Z',
          is_active: true,
        },
      ])
      .mockResolvedValueOnce({
        id: 'card-1',
        public_display_name: 'Alice B.',
        ice_contact_name: 'Bob',
        ice_contact_phone: '+15551112222',
      });

    render(<ShareLinkPanel patientId="pat-1" patientName="Alice" />);
    await waitFor(() => {
      expect(screen.getByText('Family View')).toBeInTheDocument();
      expect(screen.getByDisplayValue('Alice B.')).toBeInTheDocument();
    });
  });

  it('renders ActivityTimelinePanel with 7-day report and timeline events', async () => {
    apiFetch
      .mockResolvedValueOnce([
        {
          id: 'ev-1',
          kind: 'checkin',
          title: 'Check-in: CONFIRMED',
          description: 'All good',
          occurred_at: '2026-11-25T10:00:00Z',
        },
      ])
      .mockResolvedValueOnce({
        medication_adherence_pct: 95,
        doses_taken: 19,
        doses_missed: 1,
        estimated_distance_km: 2.4,
        location_points_count: 14,
        checkins_confirmed: 3,
        checkins_missed: 0,
        alerts_total: 1,
        sos_events_count: 0,
      });

    render(<ActivityTimelinePanel patientId="pat-1" />);
    await waitFor(() => {
      expect(screen.getByText('95%')).toBeInTheDocument();
      expect(screen.getByText('Check-in: CONFIRMED')).toBeInTheDocument();
    });
  });

  it('renders EmergencyContactsPanel with contacts', async () => {
    apiFetch.mockResolvedValueOnce([
      {
        id: 'ec-1',
        contact_name: 'Dr. Patel',
        relationship_to_patient: 'Doctor',
        phone: '+15559990000',
      },
    ]);

    render(<EmergencyContactsPanel patientId="pat-1" />);
    await waitFor(() => {
      expect(screen.getByText(/Dr\. Patel/)).toBeInTheDocument();
      expect(screen.getByText('+15559990000')).toBeInTheDocument();
    });
  });

  it('renders CaregiverCollaborationPanel with members and invitations', async () => {
    apiFetch
      .mockResolvedValueOnce([
        { user_id: 'u-1', name: 'Primary Owner', email: 'owner@example.com', role: 'OWNER' },
      ])
      .mockResolvedValueOnce([
        {
          id: 'inv-1',
          invitee_email: 'viewer@example.com',
          role: 'VIEWER',
          status: 'PENDING',
          expires_at: '2026-12-01T10:00:00Z',
        },
      ]);

    render(<CaregiverCollaborationPanel patientId="pat-1" />);
    await waitFor(() => {
      expect(screen.getByText('Primary Owner')).toBeInTheDocument();
      expect(screen.getByText(/viewer@example\.com/)).toBeInTheDocument();
    });
  });
});
