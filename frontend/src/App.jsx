import React, { useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useNavigate, useLocation } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import DashboardPage from './pages/DashboardPage';
import PatientLoginPage from './pages/PatientLoginPage';
import PatientHomePage from './pages/PatientHomePage';
import RoleChooserPage from './pages/RoleChooserPage';
import PrivacyPermissionsPage from './pages/PrivacyPermissionsPage';
import TrackingPage from './TrackingPage';
import PublicSharePage from './pages/PublicSharePage';
import PublicFoundCardPage from './pages/PublicFoundCardPage';
import AcceptInvitationPage from './pages/AcceptInvitationPage';
import AdminLoginPage from './pages/AdminLoginPage';
import AdminDashboardPage from './pages/AdminDashboardPage';
import OfflineBanner from './components/OfflineBanner';
import { platform } from './platform';
import { initAuthTokens, readStoredAuthToken, readStoredPatientToken } from './lib/authToken';
import { initApiBaseUrl } from './lib/api';
import './index.css';

// Root router resolver for Web vs Native mobile
function RootRouteResolver() {
  const caregiverToken = readStoredAuthToken();
  const patientToken = readStoredPatientToken();

  if (caregiverToken) {
    return <Navigate to="/dashboard" replace />;
  }
  if (patientToken) {
    return <Navigate to="/patient/home" replace />;
  }

  // On native mobile app, default to Role Chooser for first launch
  if (platform.isNative) {
    return <RoleChooserPage />;
  }

  // On web browser, display the full product landing page
  return <LandingPage />;
}

// App shell with native hardware back button handling & lifecycle
function AppShell({ children }) {
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    // Initialize tokens from secure storage & api base url
    initAuthTokens();
    initApiBaseUrl();

    // Create native Android notification channels
    if (platform.isNative && platform.notifications.createDefaultChannels) {
      platform.notifications.createDefaultChannels();
    }

    // Hide splash screen smoothly after app mounts
    platform.splashScreen.hide();

    // Android hardware back button handler
    let lastBackPress = 0;
    const cleanupBack = platform.appLifecycle.onBackButton(() => {
      // 1. Check if any modal dialog is currently visible and close it
      const modalCloseBtn = document.querySelector('[role="dialog"] button[aria-label*="Close" i]');
      if (modalCloseBtn) {
        modalCloseBtn.click();
        return;
      }

      // 2. Navigation handling
      const currentPath = location.pathname;
      const isRootPath = currentPath === '/' || currentPath === '/role-chooser' || currentPath === '/dashboard' || currentPath === '/patient/home';

      if (!isRootPath) {
        navigate(-1);
      } else {
        // Double-tap back within 2s to exit on root
        const now = Date.now();
        if (now - lastBackPress < 2000) {
          platform.appLifecycle.exitApp();
        } else {
          lastBackPress = now;
          platform.haptics.impact('LIGHT');
        }
      }
    });

    return () => {
      if (typeof cleanupBack === 'function') cleanupBack();
    };
  }, [navigate, location]);

  return (
    <div className="flex flex-col min-h-screen">
      <OfflineBanner />
      <div className="flex-1 flex flex-col">{children}</div>
    </div>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AppShell>
        <Routes>
          <Route path="/" element={<RootRouteResolver />} />
          <Route path="/role-chooser" element={<RoleChooserPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/caregiver" element={<Navigate to="/dashboard" replace />} />
          <Route path="/patient/login" element={<PatientLoginPage />} />
          <Route path="/patient/home" element={<PatientHomePage />} />
          <Route path="/privacy" element={<PrivacyPermissionsPage />} />
          <Route path="/track/:token" element={<TrackingPage />} />
          <Route path="/track" element={<TrackingPage />} />
          <Route path="/share/:token" element={<PublicSharePage />} />
          <Route path="/id-card/:token" element={<PublicFoundCardPage />} />
          <Route path="/caregiver-invitations/accept" element={<AcceptInvitationPage />} />
          <Route path="/admin/login" element={<AdminLoginPage />} />
          <Route path="/admin" element={<AdminDashboardPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AppShell>
    </BrowserRouter>
  );
}

export default App;
