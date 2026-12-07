import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowLeft, ShieldCheck, MapPin, Eye, Lock, FileText, Smartphone, AlertCircle } from 'lucide-react';

export default function PrivacyPermissionsPage() {
  const navigate = useNavigate();

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800 pb-12 pt-[env(safe-area-inset-top)]">
      {/* Top Header */}
      <header className="sticky top-0 z-30 bg-white/90 backdrop-blur-md border-b border-slate-200">
        <div className="max-w-2xl mx-auto px-4 h-16 flex items-center gap-3">
          <button
            onClick={() => navigate(-1)}
            className="p-2 -ml-2 text-slate-600 hover:text-slate-900 rounded-xl hover:bg-slate-100 transition-colors min-h-[44px] min-w-[44px] flex items-center justify-center"
            aria-label="Back"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-teal-600" />
            <h1 className="font-bold text-lg text-slate-900">Privacy &amp; Permissions</h1>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-2xl mx-auto px-4 py-6 space-y-6">
        {/* Transparency Banner */}
        <div className="p-4 rounded-2xl bg-teal-50 border border-teal-200 text-teal-900 flex items-start gap-3">
          <Lock className="w-5 h-5 text-teal-700 flex-shrink-0 mt-0.5" />
          <div className="text-sm">
            <p className="font-semibold text-teal-950">Your Privacy is Protected</p>
            <p className="mt-1 text-teal-800 text-xs leading-relaxed">
              SmartAssist is engineered specifically for vulnerable individuals. We never sell data, never track for advertising, and only share telemetry with explicitly linked, authorized caregivers.
            </p>
          </div>
        </div>

        {/* Section 1: What is collected */}
        <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
          <div className="flex items-center gap-2.5 text-slate-900 font-bold">
            <MapPin className="w-5 h-5 text-teal-600" />
            <h2>What We Collect</h2>
          </div>
          <ul className="text-sm text-slate-600 space-y-2 list-disc list-inside leading-relaxed">
            <li>
              <strong className="text-slate-800">GPS Coordinates &amp; Accuracy:</strong> Used to render your live pin on the authorized caretaker map and evaluate geofence boundaries.
            </li>
            <li>
              <strong className="text-slate-800">Battery Level &amp; State:</strong> Sent with heartbeats so caregivers know when the device requires charging.
            </li>
            <li>
              <strong className="text-slate-800">Medication Acknowledgments:</strong> Records whether reminders were taken, snoozed, or missed.
            </li>
            <li>
              <strong className="text-slate-800">Voice Notes:</strong> Temporary audio messages sent between the patient and designated caregivers.
            </li>
          </ul>
        </section>

        {/* Section 2: Who sees it */}
        <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
          <div className="flex items-center gap-2.5 text-slate-900 font-bold">
            <Eye className="w-5 h-5 text-teal-600" />
            <h2>Who Sees Your Data</h2>
          </div>
          <p className="text-sm text-slate-600 leading-relaxed">
            Access is strictly gated. Telemetry is accessible only to authenticated caregivers who have an active link to your patient record. Patient IDs are never trusted from the client and are verified through server-side JWT cryptographic signatures.
          </p>
        </section>

        {/* Section 3: How to stop sharing */}
        <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
          <div className="flex items-center gap-2.5 text-slate-900 font-bold">
            <Smartphone className="w-5 h-5 text-teal-600" />
            <h2>How to Stop Sharing</h2>
          </div>
          <p className="text-sm text-slate-600 leading-relaxed">
            You can turn off location sharing at any time by toggling the "Location Sharing" switch on the Patient Home screen, or by logging out of the patient application. You can also revoke location permissions in Android System Settings at any time.
          </p>
        </section>

        {/* Section 4: Non-Medical Safety Disclaimer */}
        <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
          <div className="flex items-center gap-2.5 text-slate-900 font-bold">
            <AlertCircle className="w-5 h-5 text-teal-600" />
            <h2>Safety &amp; Non-Medical Disclaimer</h2>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600 leading-relaxed space-y-1.5">
            <p>
              SmartAssist is a technical assistance and monitoring software system designed to aid caregivers in locating lost individuals.
            </p>
            <p className="font-semibold text-slate-800">
              NOT A MEDICAL DEVICE: This system does not diagnose medical conditions, provide medical treatment, or calculate pharmacological dosages. Medication features are strictly reminder aids.
            </p>
            <p>
              NOT A GUARANTEED EMERGENCY DISPATCHER: In life-threatening emergencies, always dial local emergency services (e.g. 911, 112, 999) directly.
            </p>
          </div>
        </section>
      </main>
    </div>
  );
}
