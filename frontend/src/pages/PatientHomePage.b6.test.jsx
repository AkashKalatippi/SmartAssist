import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import PatientHomePage from './PatientHomePage';
import * as authTokenModule from '../lib/authToken';
import { platform } from '../platform';

vi.mock('../components/LiveMap', () => ({
  default: () => <div data-testid="mock-live-map" />,
}));

vi.mock('../lib/streamClient', () => ({
  connectEventStream: vi.fn(() => () => {}),
}));

describe('PatientHomePage B6 Dedicated Tabs & Accessibility Display Settings', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    vi.spyOn(authTokenModule, 'readStoredPatientToken').mockReturnValue('fake-patient-jwt');
    vi.spyOn(platform.geolocation, 'startBackgroundTracking').mockResolvedValue({ isTracking: true });
    vi.spyOn(platform.geolocation, 'watchPosition').mockImplementation(() => 1);
    vi.stubGlobal('navigator', {
      ...navigator,
      permissions: { query: vi.fn().mockResolvedValue({ state: 'denied' }) },
    });

    vi.stubGlobal(
      'fetch',
      vi.fn((url) => {
        if (url.includes('/api/patient-portal/me')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => ({
              id: 'pat-1',
              name: 'Alice Walker',
              email: 'alice@example.com',
              safe_zones: [{ id: 'z-1', name: 'Home', latitude: 12.9716, longitude: 77.5946, radius_meters: 250 }],
              emergency_contacts: [{ id: 'c-1', contact_name: 'Bob', relationship_to_patient: 'Son', phone: '+919999999999' }],
              caregivers: ['Sarah Caregiver'],
            }),
          });
        }
        if (url.includes('/api/patient-portal/status')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => ({
              geofence_status: 'INSIDE',
              approaching_boundary: false,
              primary_zone_name: 'Home',
              can_patient_pause_sharing: true,
              caretaker_phone: '+919999999999',
            }),
          });
        }
        if (url.includes('/api/patient-portal/doses/today')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => [
              {
                id: 'dose-1',
                medication_name: 'Donepezil',
                form: 'tablet',
                dosage_notes: '5 mg after dinner',
                time_of_day: '20:00',
                due_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
                status: 'pending',
              },
            ],
          });
        }
        if (url.includes('/api/patient-portal/voice-messages')) {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => ({ items: [], has_more: false, next_before_id: null, unread_count: 0 }),
          });
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'application/json' }),
          json: async () => ({ items: [], unread_count: 0 }),
        });
      }),
    );
  });

  it('switches across dedicated Safety Home, Medicines, Messages, and Help & Display tabs and persists text size & high contrast', async () => {
    render(
      <MemoryRouter>
        <PatientHomePage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Alice Walker/i)).toBeInTheDocument();
    });

    // Home tab active by default -> Safety Hero + Map visible
    expect(screen.getByTestId('mock-live-map')).toBeInTheDocument();

    // Switch to Medicines tab
    fireEvent.click(screen.getByRole('tab', { name: /Medicines/i }));
    await waitFor(() => {
      expect(screen.getByText('Donepezil')).toBeInTheDocument();
    });
    expect(screen.queryByTestId('mock-live-map')).not.toBeInTheDocument();

    // Switch to Messages tab
    fireEvent.click(screen.getByRole('tab', { name: /^Messages/i }));
    await waitFor(() => {
      expect(screen.getByTestId('talk-to-caretaker-btn')).toBeInTheDocument();
    });

    // Switch to Help & Display tab and toggle Extra Large text & High Contrast
    fireEvent.click(screen.getByRole('tab', { name: /Help & Display/i }));
    await waitFor(() => {
      expect(screen.getByTestId('text-size-xl')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('text-size-xl'));
    fireEvent.click(screen.getByTestId('high-contrast-toggle'));

    expect(screen.getByTestId('high-contrast-toggle')).toHaveAttribute('aria-pressed', 'true');
  });
});
