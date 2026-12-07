import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import LoginPage from './LoginPage';
import * as api from '../lib/api';
import * as authToken from '../lib/authToken';

describe('LoginPage Error Branches and Flow', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api, 'checkBackendHealth').mockResolvedValue(true);
  });

  const renderComponent = () =>
    render(
      <BrowserRouter>
        <LoginPage />
      </BrowserRouter>
    );

  it('displays network failure error when backend cannot be reached', async () => {
    const netErr = new Error('Cannot reach the server - is the backend running?');
    netErr.isNetworkError = true;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/login')) throw netErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('name@example.com'), {
      target: { value: 'caregiver@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'password123' },
    });
    fireEvent.click(screen.getByRole('button', { name: /log in to dashboard/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/cannot reach the server/i);
    });
  });

  it('displays 401 wrong email or password error', async () => {
    const authErr = new Error('Wrong email or password.');
    authErr.status = 401;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/login')) throw authErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('name@example.com'), {
      target: { value: 'wrong@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'wrongpass' },
    });
    fireEvent.click(screen.getByRole('button', { name: /log in to dashboard/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/wrong email or password/i);
    });
  });

  it('displays 422 validation error message', async () => {
    const valErr = new Error('field error: invalid value');
    valErr.status = 422;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/login')) throw valErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('name@example.com'), {
      target: { value: 'valid-syntax@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /log in to dashboard/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/field error: invalid value/i);
    });
  });

  it('displays 500 server error message', async () => {
    const srvErr = new Error('Server error, please try again.');
    srvErr.status = 500;
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/login')) throw srvErr;
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('name@example.com'), {
      target: { value: 'caregiver@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'password' },
    });
    fireEvent.click(screen.getByRole('button', { name: /log in to dashboard/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/server error, please try again/i);
    });
  });

  it('stores token and logs in successfully', async () => {
    const storeSpy = vi.spyOn(authToken, 'storeAuthToken');
    vi.spyOn(api, 'apiFetch').mockImplementation(async (endpoint) => {
      if (endpoint.includes('/api/auth/login')) {
        return { access_token: 'fake-jwt-token' };
      }
      return {};
    });

    renderComponent();

    fireEvent.change(screen.getByPlaceholderText('name@example.com'), {
      target: { value: 'caregiver@example.com' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'correctpassword' },
    });
    fireEvent.click(screen.getByRole('button', { name: /log in to dashboard/i }));

    await waitFor(() => {
      expect(storeSpy).toHaveBeenCalledWith('fake-jwt-token');
    });
  });
});
