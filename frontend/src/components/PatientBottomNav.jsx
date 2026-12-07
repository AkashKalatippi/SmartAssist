import React from 'react';
import { Home, Pill, MessageSquare, HelpCircle } from 'lucide-react';
import { platform } from '../platform';

export default function PatientBottomNav({
  activeTab,
  onTabChange,
  unreadMessagesCount = 0,
  dueMedicinesCount = 0,
}) {
  const tabs = [
    { id: 'home', label: 'Home', icon: Home },
    {
      id: 'medicines',
      label: 'Medicines',
      icon: Pill,
      badge: dueMedicinesCount > 0 ? dueMedicinesCount : null,
    },
    {
      id: 'messages',
      label: 'Messages',
      icon: MessageSquare,
      badge: unreadMessagesCount > 0 ? (unreadMessagesCount > 9 ? '9+' : unreadMessagesCount) : null,
    },
    { id: 'help', label: 'Help', icon: HelpCircle },
  ];

  const handleTabClick = (tabId) => {
    platform.haptics.impact('LIGHT');
    onTabChange(tabId);
  };

  return (
    <nav
      className="fixed bottom-0 left-0 right-0 z-40 bg-white/95 backdrop-blur-md border-t border-slate-200 pb-[env(safe-area-inset-bottom)] shadow-lg"
      aria-label="Patient bottom navigation"
    >
      <div className="flex items-center justify-around h-16 px-2 max-w-md mx-auto">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.id;

          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => handleTabClick(tab.id)}
              data-testid={`patient-nav-${tab.id}`}
              className={`flex-1 flex flex-col items-center justify-center py-1 min-h-[52px] transition-colors relative cursor-pointer ${
                isActive ? 'text-teal-600 font-bold' : 'text-slate-500 hover:text-slate-800'
              }`}
              aria-current={isActive ? 'page' : undefined}
            >
              <div className="relative">
                <Icon className={`w-6 h-6 transition-transform ${isActive ? 'scale-110' : ''}`} />
                {tab.badge != null && (
                  <span className="absolute -top-1.5 -right-2.5 px-1.5 bg-teal-600 text-white text-[10px] font-bold rounded-full border-2 border-white min-w-[18px] text-center">
                    {tab.badge}
                  </span>
                )}
              </div>
              <span className="text-xs mt-1 leading-none">{tab.label}</span>
              {isActive && (
                <span className="absolute bottom-0 w-10 h-1 bg-teal-600 rounded-full" />
              )}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
