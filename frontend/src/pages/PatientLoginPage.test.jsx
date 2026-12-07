import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import PatientLoginPage from './PatientLoginPage';
import * as api from '../lib/api';
import * as authToken from '../lib/authToken';

describe('PatientLoginPage Error Branches and Flow', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, 'checkBackendHealth').mockResolvedValue(true);
  });

  const renderComponent = () =>
    render(
      <BrowserRouter>
        <PatientLoginPage />
      </BrowserRouter>
    );

  it('displays network failure error when backend cannot be reached', async () => {
    const netErr = new Error('Cannot reach the server - is the backend running?');
    netErr.isNetworkError = true;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/patient/login')) throw netErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('patient@example.com'), {
      target: { value: 'patient@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••••••'), {
      target: { value: 'password123' },
    });
    fireEvent.click(screen.getByRole('button', { name: /sign in as patient/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/cannot reach the server/i);
    });
  });

  it('displays 401 wrong email or password error', async () => {
    const authErr = new Error('Wrong email or password.');
    authErr.status = 401;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/patient/login')) throw authErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('patient@example.com'), {
      target: { value: 'wrong@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••••••'), {
      target: { value: 'wrongpass' },
    });
    fireEvent.click(screen.getByRole('button', { name: /sign in as patient/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/wrong email or password/i);
    });
  });

  it('displays 500 server error message', async () => {
    const srvErr = new Error('Server error, please try again.');
    srvErr.status = 500;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/patient/login')) throw srvErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('patient@example.com'), {
      target: { value: 'patient@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••••••'), {
      target: { value: 'password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /sign in as patient/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/server error, please try again/i);
    });
  });

  it('stores patient token and logs in successfully', async () => {
    const storeSpy = vi.spyOn(authToken, 'storePatientToken');
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/patient/login')) {
        return { access_token: 'fake-patient-jwt' };
      }
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('patient@example.com'), {
      target: { value: 'patient@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••••••'), {
      target: { value: 'correctpassword' },
    });
    fireEvent.click(screen.getByRole('button', { name: /sign in as patient/i }));

    await waitFor(() => {
      expect(storeSpy).toHaveBeenCalledWith('fake-patient-jwt');
    });
  });

  it('trims whitespace around email and toggles password visibility', async () => {
    const fetchSpy = vi.spyOn(api, 'apiFetch').mockResolvedValue({ access_token: 'tok-123' });

    renderComponent();

    const emailInput = screen.getByPlaceholderText('patient@example.com');
    const passwordInput = screen.getByPlaceholderText('••••••••••••');
    expect(passwordInput).toHaveAttribute('type', 'password');

    const toggleBtn = screen.getByRole('button', { name: /show password/i });
    fireEvent.click(toggleBtn);
    expect(passwordInput).toHaveAttribute('type', 'text');

    fireEvent.change(emailInput, { target: { value: '  liki@gmail.com  ' } });
    fireEvent.change(passwordInput, { target: { value: 'secret123' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in as patient/i }));

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        '/api/auth/patient/login',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ email: 'liki@gmail.com', password: 'secret123' }),
        }),
      );
    });
  });
});

