import React, { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Shield, ArrowRight, ShieldCheck, UserCheck } from 'lucide-react';
import { motion } from 'framer-motion';
import { platform } from '../platform';
import { readStoredAuthToken, readStoredPatientToken } from '../lib/authToken';

export default function RoleChooserPage() {
  const navigate = useNavigate();

  useEffect(() => {
    // Check if user is already logged in
    const caregiverToken = readStoredAuthToken();
    if (caregiverToken) {
      navigate('/dashboard', { replace: true });
      return;
    }
    const patientToken = readStoredPatientToken();
    if (patientToken) {
      navigate('/patient/home', { replace: true });
      return;
    }
  }, [navigate]);

  const selectRole = async (role) => {
    await platform.haptics.impact('MEDIUM');
    await platform.preferences.set('user_preferred_role', role);
    if (role === 'patient') {
      navigate('/patient/login');
    } else {
      navigate('/login');
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col justify-between p-6 select-none">
      {/* Background Orbs */}
      <div className="fixed inset-0 pointer-events-none overflow-hidden z-0">
        <div className="absolute -top-[10%] -left-[10%] w-[50vw] h-[50vw] rounded-full bg-teal-200/30 blur-[80px]" />
        <div className="absolute top-[40%] -right-[10%] w-[45vw] h-[45vw] rounded-full bg-sky-200/30 blur-[80px]" />
      </div>

      {/* Top Header */}
      <header className="relative z-10 flex items-center justify-between pt-2">
        <div className="flex items-center gap-2">
          <div className="w-10 h-10 rounded-xl bg-teal-600 flex items-center justify-center text-white shadow-sm">
            <ShieldCheck className="w-6 h-6" />
          </div>
          <div>
            <h1 className="font-extrabold text-xl tracking-tight text-slate-900 leading-none">
              Smart<span className="text-teal-600">Assist</span>
            </h1>
            <p className="text-[11px] font-medium text-slate-500 tracking-wide mt-0.5">
              Lost-Person Assistance System
            </p>
          </div>
        </div>

        <button
          onClick={() => {
            platform.haptics.impact('LIGHT');
            navigate('/admin/login');
          }}
          className="flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-600 bg-white hover:bg-slate-100 active:bg-slate-200 rounded-xl border border-slate-200 shadow-sm transition-colors min-h-[44px]"
          aria-label="Admin sign in"
        >
          <Shield className="w-4 h-4 text-teal-600" />
          <span>Admin</span>
        </button>
      </header>

      {/* Main Content */}
      <main className="relative z-10 my-auto py-8 max-w-md mx-auto w-full">
        <div className="text-center mb-8">
          <h2 className="text-2xl sm:text-3xl font-extrabold text-slate-900 tracking-tight">
            Welcome to SmartAssist
          </h2>
          <p className="text-sm text-slate-600 mt-2">
            Please choose how you would like to sign in to continue:
          </p>
        </div>

        <div className="space-y-4">
          {/* Patient Card */}
          <motion.button
            whileTap={{ scale: 0.98 }}
            onClick={() => selectRole('patient')}
            className="w-full text-left p-5 bg-white rounded-2xl border-2 border-slate-200 hover:border-teal-500 focus:border-teal-600 shadow-sm hover:shadow-md transition-all group relative overflow-hidden min-h-[100px] flex items-center gap-4"
          >
            <div className="w-14 h-14 rounded-2xl bg-teal-50 text-teal-600 flex items-center justify-center flex-shrink-0 group-hover:bg-teal-600 group-hover:text-white transition-colors">
              <UserCheck className="w-7 h-7" />
            </div>
            <div className="flex-1 min-w-0 pr-2">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-lg text-slate-900 group-hover:text-teal-700 transition-colors">
                  I am a Patient
                </h3>
                <ArrowRight className="w-5 h-5 text-slate-400 group-hover:text-teal-600 group-hover:translate-x-0.5 transition-all" />
              </div>
              <p className="text-xs text-slate-500 mt-1 leading-relaxed">
                Check medicine times, share location with caretakers, and access one-tap SOS help.
              </p>
            </div>
          </motion.button>

          {/* Caregiver Card */}
          <motion.button
            whileTap={{ scale: 0.98 }}
            onClick={() => selectRole('caregiver')}
            className="w-full text-left p-5 bg-white rounded-2xl border-2 border-slate-200 hover:border-sky-500 focus:border-sky-600 shadow-sm hover:shadow-md transition-all group relative overflow-hidden min-h-[100px] flex items-center gap-4"
          >
            <div className="w-14 h-14 rounded-2xl bg-sky-50 text-sky-600 flex items-center justify-center flex-shrink-0 group-hover:bg-sky-600 group-hover:text-white transition-colors">
              <Shield className="w-7 h-7" />
            </div>
            <div className="flex-1 min-w-0 pr-2">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-lg text-slate-900 group-hover:text-sky-700 transition-colors">
                  I am a Caregiver
                </h3>
                <ArrowRight className="w-5 h-5 text-slate-400 group-hover:text-sky-600 group-hover:translate-x-0.5 transition-all" />
              </div>
              <p className="text-xs text-slate-500 mt-1 leading-relaxed">
                Monitor loved ones on live map, set geofences, view risk insights, and manage medicines.
              </p>
            </div>
          </motion.button>
        </div>
      </main>

      {/* Footer */}
      <footer className="relative z-10 text-center py-4 text-xs text-slate-400">
        <p>SmartAssist &bull; Secure Caregiver &amp; Patient Assistance</p>
        <p className="mt-1 text-[11px] text-slate-400">
          Technical safety monitoring only &bull; Not a medical device or diagnosis service
        </p>
      </footer>
    </div>
  );
}
