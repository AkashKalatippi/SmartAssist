import React, { useState } from 'react';
import { ShieldCheck, MapPin, Bell, BatteryCharging, ChevronRight, X, Info } from 'lucide-react';
import { platform } from '../platform';

export default function LocationPermissionModal({ isOpen, onClose, onAccept }) {
  const [showOemHelp, setShowOemHelp] = useState(false);

  if (!isOpen) return null;

  const handleAccept = async () => {
    await platform.haptics.impact('MEDIUM');
    onAccept();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm animate-fade-in">
      <div
        className="w-full max-w-lg bg-white rounded-3xl shadow-2xl border border-slate-200 overflow-hidden flex flex-col max-h-[90vh]"
        role="dialog"
        aria-labelledby="permission-disclosure-title"
        aria-modal="true"
      >
        {/* Header */}
        <div className="p-6 pb-4 bg-teal-50 border-b border-teal-100 flex items-start gap-4">
          <div className="w-12 h-12 rounded-2xl bg-teal-600 text-white flex items-center justify-center flex-shrink-0 shadow-md">
            <ShieldCheck className="w-7 h-7" />
          </div>
          <div className="flex-1">
            <h2 id="permission-disclosure-title" className="text-xl font-bold text-slate-900 leading-tight">
              Location &amp; Safety Sharing
            </h2>
            <p className="text-xs text-teal-800 font-medium mt-1">
              Prominent Disclosure &bull; How SmartAssist keeps you safe
            </p>
          </div>
          <button
            onClick={onClose}
            className="p-1 text-slate-400 hover:text-slate-600 rounded-lg min-h-[44px] min-w-[44px] flex items-center justify-center"
            aria-label="Close disclosure"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content list */}
        <div className="p-6 overflow-y-auto space-y-4 text-sm text-slate-700">
          <p className="text-slate-600 text-xs leading-relaxed">
            To assist your caretaker in locating you safely if you ever get lost or need assistance, SmartAssist requires the following permissions:
          </p>

          {/* Item 1: Foreground & Background Location */}
          <div className="flex items-start gap-3 p-3.5 rounded-2xl bg-slate-50 border border-slate-200">
            <div className="w-9 h-9 rounded-xl bg-teal-100 text-teal-700 flex items-center justify-center flex-shrink-0 mt-0.5">
              <MapPin className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-900 text-sm">Background Location ("Allow all the time")</h3>
              <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">
                Allows SmartAssist to collect your location even when the app is closed or in your pocket, so your designated caretakers can always see you on the live safety map.
              </p>
            </div>
          </div>

          {/* Item 2: Notifications */}
          <div className="flex items-start gap-3 p-3.5 rounded-2xl bg-slate-50 border border-slate-200">
            <div className="w-9 h-9 rounded-xl bg-sky-100 text-sky-700 flex items-center justify-center flex-shrink-0 mt-0.5">
              <Bell className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-900 text-sm">Notifications &amp; Exact Alarms</h3>
              <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">
                Needed to ring local medication reminders at exact times and show a persistent notification confirming location sharing is active.
              </p>
            </div>
          </div>

          {/* Item 3: Battery Optimization */}
          <div className="flex items-start gap-3 p-3.5 rounded-2xl bg-slate-50 border border-slate-200">
            <div className="w-9 h-9 rounded-xl bg-emerald-100 text-emerald-700 flex items-center justify-center flex-shrink-0 mt-0.5">
              <BatteryCharging className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold text-slate-900 text-sm">Battery Optimization Exemption</h3>
              <p className="text-xs text-slate-500 mt-0.5 leading-relaxed">
                Prevents Android from stopping background safety tracking when the phone screen turns off.
              </p>
            </div>
          </div>

          {/* OEM Instructions Drawer/Toggle */}
          <div className="pt-1">
            <button
              type="button"
              onClick={() => setShowOemHelp(!showOemHelp)}
              className="text-xs font-medium text-teal-700 hover:text-teal-800 flex items-center gap-1 min-h-[44px]"
            >
              <Info className="w-4 h-4 text-teal-600" />
              <span>Using a Xiaomi, Oppo, Vivo, or Realme phone?</span>
              <ChevronRight className={`w-3.5 h-3.5 transition-transform ${showOemHelp ? 'rotate-90' : ''}`} />
            </button>
            {showOemHelp && (
              <div className="p-3 mt-2 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-1.5 animate-in fade-in duration-150">
                <p className="font-semibold">Important Device Settings:</p>
                <p>1. Open your device <strong>Settings &gt; Apps &gt; SmartAssist</strong>.</p>
                <p>2. Enable <strong>Autostart</strong> or <strong>Background Launch</strong>.</p>
                <p>3. Set Battery Saver to <strong>No Restrictions</strong>.</p>
              </div>
            )}
          </div>
        </div>

        {/* Footer buttons */}
        <div className="p-4 px-6 bg-slate-50 border-t border-slate-200 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2.5 text-sm font-medium text-slate-600 hover:text-slate-800 hover:bg-slate-200/50 rounded-xl transition-colors min-h-[48px]"
          >
            Not Now
          </button>
          <button
            type="button"
            onClick={handleAccept}
            className="px-6 py-2.5 text-sm font-semibold text-white bg-teal-600 hover:bg-teal-700 active:bg-teal-800 rounded-xl shadow-md transition-colors min-h-[48px] flex items-center gap-2"
          >
            <span>Allow &amp; Start Sharing</span>
          </button>
        </div>
      </div>
    </div>
  );
}
