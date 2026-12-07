import React, { useState, useEffect, useCallback } from 'react'
import {
  Pill,
  Plus,
  Clock,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  RefreshCw,
  Pause,
  Play,
  Calendar,
  Trash2,
  ChevronRight,
  Flame,
  AlertCircle,
  History,
  Sparkles,
} from 'lucide-react'
import { API_BASE_URL, apiFetch } from '../lib/api'
import { formatLocalTime, formatRelativeTime } from '../lib/format'

const ENABLE_DEMO_TOOLS = import.meta.env.VITE_ENABLE_DEMO_TOOLS === 'true'

export default function MedicinesPanel({ patientId, authToken }) {
  const [activeSubTab, setActiveSubTab] = useState('list') // 'list' | 'timeline' | 'upcoming' | 'adherence'
  const [medications, setMedications] = useState([])
  const [timelineDoses, setTimelineDoses] = useState([])
  const [upcomingDoses, setUpcomingDoses] = useState([])
  const [adherence, setAdherence] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [successMsg, setSuccessMsg] = useState('')

  // Drawer / Add Wizard state
  const [isDrawerOpen, setIsDrawerOpen] = useState(false)
  const [formName, setFormName] = useState('')
  const [formType, setFormType] = useState('tablet')
  const [formDosage, setFormDosage] = useState('')
  const [formInstructions, setFormInstructions] = useState('')
  const [formTimes, setFormTimes] = useState(['08:00'])
  const [formDaysMode, setFormDaysMode] = useState('ALL') // 'ALL' | 'CUSTOM'
  const [formCustomDays, setFormCustomDays] = useState(['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'])
  const [formValidity, setFormValidity] = useState('ONGOING') // 'ONGOING' | 'DAYS' | 'DATE'
  const [formDurationDays, setFormDurationDays] = useState(7)
  const [formEndDate, setFormEndDate] = useState('')
  const [formWindowMins, setFormWindowMins] = useState(30)
  const [formMaxSnoozes, setFormMaxSnoozes] = useState(3)
  const [formSnoozeMins, setFormSnoozeMins] = useState(10)
  const [savingMed, setSavingMed] = useState(false)

  // Extension modal
  const [extendingMedId, setExtendingMedId] = useState(null)
  const [extendDays, setExtendDays] = useState(7)

  // Load Medications & Adherence
  const loadData = useCallback(async () => {
    if (!patientId || !authToken) return
    setLoading(true)
    setError('')
    try {
      const [medsRes, adhRes] = await Promise.all([
        apiFetch(`/api/patients/${patientId}/medications`, { token: authToken }),
        apiFetch(`/api/patients/${patientId}/medications/adherence/summary?days=7`, { token: authToken }),
      ])
      setMedications(medsRes)
      setAdherence(adhRes)

      // Also load today timeline
      const timelineRes = await apiFetch(`/api/patients/${patientId}/medications/timeline/today`, { token: authToken })
      setTimelineDoses(timelineRes)

      // Also load upcoming 7 days
      const upcomingRes = await apiFetch(`/api/patients/${patientId}/medications/timeline/upcoming`, { token: authToken })
      setUpcomingDoses(upcomingRes)
    } catch (err) {
      setError(err.message || 'Error loading medication details.')
    } finally {
      setLoading(false)
    }
  }, [patientId, authToken])

  useEffect(() => {
    loadData()
  }, [loadData])

  const flashSuccess = (msg) => {
    setSuccessMsg(msg)
    setTimeout(() => setSuccessMsg(''), 4000)
  }

  // Add / Remove Time row
  const handleAddTimeRow = () => {
    setFormTimes((prev) => [...prev, '12:00'])
  }
  const handleRemoveTimeRow = (idx) => {
    if (formTimes.length <= 1) return
    setFormTimes((prev) => prev.filter((_, i) => i !== idx))
  }
  const handleTimeChange = (idx, val) => {
    setFormTimes((prev) => {
      const copy = [...prev]
      copy[idx] = val
      return copy
    })
  }

  // Toggle Custom Day
  const handleToggleDay = (day) => {
    setFormCustomDays((prev) =>
      prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day]
    )
  }

  // Submit Add Medication
  const handleCreateMedication = async (e) => {
    e.preventDefault()
    if (!formName.trim()) return
    setSavingMed(true)
    setError('')
    try {
      const userTz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
      const payload = {
        name: formName.trim(),
        form: formType,
        dosage_notes: formDosage.trim() || null,
        instructions: formInstructions.trim() || null,
        reminder_times: formTimes,
        days_of_week: formDaysMode === 'ALL' ? 'ALL' : formCustomDays.join(','),
        start_date: new Date().toISOString().split('T')[0],
        duration_days: formValidity === 'DAYS' ? Number(formDurationDays) : null,
        end_date: formValidity === 'DATE' && formEndDate ? formEndDate : null,
        timezone: userTz,
        reminder_window_minutes: Number(formWindowMins),
        max_snoozes: Number(formMaxSnoozes),
        snooze_duration_minutes: Number(formSnoozeMins),
      }

      await apiFetch(`/api/patients/${patientId}/medications`, {
        method: 'POST',
        token: authToken,
        body: JSON.stringify(payload),
      })

      flashSuccess(`Medication reminder "${formName}" created successfully.`)
      setIsDrawerOpen(false)
      // Reset form
      setFormName('')
      setFormDosage('')
      setFormInstructions('')
      setFormTimes(['08:00'])
      await loadData()
    } catch (err) {
      setError(err.message || 'Failed to create medication.')
    } finally {
      setSavingMed(false)
    }
  }

  // Pause / Resume
  const handleTogglePause = async (med) => {
    const isPaused = med.status === 'paused'
    const endpoint = isPaused ? 'resume' : 'pause'
    try {
      await apiFetch(`/api/patients/${patientId}/medications/${med.id}/${endpoint}`, {
        method: 'POST',
        token: authToken,
      })
      flashSuccess(`${med.name} was ${isPaused ? 'resumed' : 'paused'}.`)
      await loadData()
    } catch (err) {
      setError(err.message || 'Could not update status.')
    }
  }

  // Extend
  const handleConfirmExtend = async () => {
    if (!extendingMedId) return
    try {
      await apiFetch(`/api/patients/${patientId}/medications/${extendingMedId}/extend`, {
        method: 'POST',
        token: authToken,
        body: JSON.stringify({ extra_days: Number(extendDays) }),
      })
      flashSuccess(`Schedule extended by ${extendDays} days.`)
      setExtendingMedId(null)
      await loadData()
    } catch (err) {
      setError(err.message || 'Could not extend medication.')
    }
  }

  // Delete
  const handleDeleteMedication = async (med) => {
    if (!window.confirm(`Delete reminder for ${med.name}? Future pending doses will be cancelled.`)) return
    try {
      await apiFetch(`/api/patients/${patientId}/medications/${med.id}`, {
        method: 'DELETE',
        token: authToken,
      })
      flashSuccess(`${med.name} reminder was removed.`)
      await loadData()
    } catch (err) {
      setError(err.message || 'Could not delete medication.')
    }
  }

  // Dev test dose
  const handleTriggerDevTestDose = async () => {
    try {
      await apiFetch(`/api/patients/${patientId}/medications/dev-test-dose`, {
        method: 'POST',
        token: authToken,
      })
      flashSuccess('Created a test alarm dose due in 1 minute! Keep patient app open to hear sound.')
      await loadData()
    } catch (err) {
      setError(err.message || 'Failed to trigger test dose.')
    }
  }

  return (
    <div className="space-y-6">
      {/* Non-medical Disclaimer Banner */}
      <div className="p-3.5 bg-amber-50/80 border border-amber-200/80 rounded-2xl flex items-start gap-3">
        <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
        <div className="text-xs text-amber-900 leading-relaxed">
          <strong>Non-Medical Disclaimer:</strong> This feature is a <em>technical reminder tool only</em>. It does NOT provide medical diagnosis or dosage suggestions. All doses and timings are set solely by the caretaker.
        </div>
      </div>

      {/* Header and Actions */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h3 className="text-sm font-black text-slate-900 flex items-center gap-2 m-0">
            <Pill className="w-4 h-4 text-teal-600" />
            Medication Reminders & Adherence
          </h3>
          <p className="text-xs text-slate-500 mt-0.5 m-0">
            Configure multi-time daily reminders, track patient confirmation, and review logs.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {ENABLE_DEMO_TOOLS && (
            <button
              type="button"
              onClick={handleTriggerDevTestDose}
              className="px-2.5 py-1.5 rounded-xl border border-indigo-200 bg-indigo-50 text-indigo-700 hover:bg-indigo-100 text-xs font-bold transition-all flex items-center gap-1 cursor-pointer"
              title="Dev only: create a test dose due in 1 minute"
            >
              <Sparkles className="w-3.5 h-3.5" /> Test Alarm (1m)
            </button>
          )}

          <button
            type="button"
            onClick={loadData}
            disabled={loading}
            className="p-2 rounded-xl text-slate-500 hover:text-slate-700 hover:bg-slate-100 transition-colors"
            title="Refresh"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>

          <button
            type="button"
            onClick={() => setIsDrawerOpen(true)}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-md shadow-teal-600/20 transition-all cursor-pointer"
          >
            <Plus className="w-4 h-4" />
            Add Medicine
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-2xl bg-rose-50 border border-rose-200 text-xs text-rose-700 font-bold flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {successMsg && (
        <div className="p-3.5 rounded-2xl bg-teal-50 border border-teal-200 text-xs text-teal-800 font-bold flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-teal-600 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {/* View Sub-Tabs */}
      <div className="flex items-center bg-slate-100 p-1 rounded-2xl gap-1">
        <button
          type="button"
          onClick={() => setActiveSubTab('list')}
          className={`flex-1 py-2 px-3 text-xs font-bold rounded-xl transition-all cursor-pointer ${
            activeSubTab === 'list'
              ? 'bg-white text-teal-800 shadow-sm'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          Prescribed Medicines ({medications.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveSubTab('timeline')}
          className={`flex-1 py-2 px-3 text-xs font-bold rounded-xl transition-all cursor-pointer ${
            activeSubTab === 'timeline'
              ? 'bg-white text-teal-800 shadow-sm'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          Today's Timeline ({timelineDoses.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveSubTab('upcoming')}
          className={`flex-1 py-2 px-3 text-xs font-bold rounded-xl transition-all cursor-pointer ${
            activeSubTab === 'upcoming'
              ? 'bg-white text-teal-800 shadow-sm'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          Upcoming 7 Days ({upcomingDoses.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveSubTab('adherence')}
          className={`flex-1 py-2 px-3 text-xs font-bold rounded-xl transition-all cursor-pointer ${
            activeSubTab === 'adherence'
              ? 'bg-white text-teal-800 shadow-sm'
              : 'text-slate-600 hover:text-slate-900'
          }`}
        >
          Adherence & History
        </button>
      </div>

      {/* SUBTAB 1: MEDICATIONS LIST */}
      {activeSubTab === 'list' && (
        <div className="space-y-3">
          {medications.length === 0 ? (
            <div className="text-center py-12 bg-white rounded-3xl border border-dashed border-slate-200">
              <Pill className="w-10 h-10 text-slate-300 mx-auto mb-2" />
              <p className="text-sm font-bold text-slate-700 m-0">No active medication schedules</p>
              <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
                Click &quot;Add Medicine&quot; above to configure tablet, syrup, or capsule reminders with custom timings.
              </p>
            </div>
          ) : (
            medications.map((med) => {
              const isPaused = med.status === 'paused'
              const isCompleted = med.status === 'completed'

              return (
                <div
                  key={med.id}
                  className={`p-4 sm:p-5 bg-white rounded-3xl border transition-all ${
                    isPaused
                      ? 'border-amber-200 bg-amber-50/20'
                      : isCompleted
                      ? 'border-slate-200 opacity-75'
                      : 'border-slate-200/80 shadow-sm'
                  }`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="w-2.5 h-2.5 rounded-full bg-teal-500"></span>
                        <h4 className="text-sm font-black text-slate-900 m-0">{med.name}</h4>
                        <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-md bg-slate-100 text-slate-600">
                          {med.form}
                        </span>
                        <span
                          className={`text-[10px] font-extrabold uppercase px-2.5 py-0.5 rounded-full ${
                            isPaused
                              ? 'bg-amber-100 text-amber-800 border border-amber-300'
                              : isCompleted
                              ? 'bg-slate-100 text-slate-600'
                              : 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                          }`}
                        >
                          {med.status}
                        </span>
                      </div>

                      {med.dosage_notes && (
                        <p className="text-xs font-semibold text-slate-700 m-0 pt-0.5">
                          Dosage: <span className="font-normal text-slate-600">{med.dosage_notes}</span>
                        </p>
                      )}
                      {med.instructions && (
                        <p className="text-xs text-slate-500 m-0">
                          Instructions: <span>{med.instructions}</span>
                        </p>
                      )}

                      {/* Schedule times badges */}
                      <div className="flex flex-wrap items-center gap-1.5 pt-2">
                        <span className="text-[11px] font-bold text-slate-400 uppercase">Times:</span>
                        {med.schedules?.length > 0 ? (
                          med.schedules.map((s) => (
                            <span
                              key={s.id}
                              className="px-2 py-0.5 text-xs font-bold rounded-lg bg-teal-50 border border-teal-200 text-teal-800 flex items-center gap-1"
                            >
                              <Clock className="w-3 h-3 text-teal-600" />
                              {s.time_of_day}
                            </span>
                          ))
                        ) : (
                          <span className="text-xs text-slate-400 italic">No times set</span>
                        )}
                        <span className="text-slate-300">|</span>
                        <span className="text-[11px] text-slate-500 font-medium">
                          Window: {med.reminder_window_minutes}m &bull; Max {med.max_snoozes} snoozes
                        </span>
                      </div>
                    </div>

                    {/* Actions */}
                    <div className="flex items-center gap-1.5 shrink-0 self-end sm:self-auto">
                      <button
                        type="button"
                        onClick={() => handleTogglePause(med)}
                        className={`p-2 rounded-xl text-xs font-bold transition-all flex items-center gap-1 cursor-pointer border ${
                          isPaused
                            ? 'bg-emerald-50 border-emerald-200 text-emerald-700 hover:bg-emerald-100'
                            : 'bg-slate-50 border-slate-200 text-slate-600 hover:bg-slate-100'
                        }`}
                        title={isPaused ? 'Resume reminder schedule' : 'Pause reminder schedule'}
                      >
                        {isPaused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
                        <span className="hidden sm:inline">{isPaused ? 'Resume' : 'Pause'}</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setExtendingMedId(med.id)}
                        className="p-2 rounded-xl text-xs font-bold border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 transition-all flex items-center gap-1 cursor-pointer"
                        title="Extend duration"
                      >
                        <Calendar className="w-3.5 h-3.5" />
                        <span className="hidden sm:inline">Extend</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => handleDeleteMedication(med)}
                        className="p-2 rounded-xl text-xs font-bold border border-rose-200 bg-white hover:bg-rose-50 text-rose-600 transition-all cursor-pointer"
                        title="Delete reminder"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              )
            })
          )}
        </div>
      )}

      {/* SUBTAB 2: TODAY'S TIMELINE */}
      {activeSubTab === 'timeline' && (
        <div className="space-y-3">
          <div className="flex items-center justify-between px-1">
            <span className="text-xs font-bold text-slate-500 uppercase tracking-wider">
              Today's Schedule & Status
            </span>
            <span className="text-xs text-teal-700 font-semibold">
              Live Materialized Doses
            </span>
          </div>

          {timelineDoses.length === 0 ? (
            <div className="text-center py-10 bg-white rounded-3xl border border-slate-200">
              <Clock className="w-8 h-8 text-slate-300 mx-auto mb-2" />
              <p className="text-xs font-bold text-slate-600 m-0">No doses scheduled for today</p>
            </div>
          ) : (
            timelineDoses.map((item) => {
              const isTaken = item.status === 'taken'
              const isMissed = item.status === 'missed'
              const isDue = item.status === 'due'
              const isSnoozed = item.status === 'snoozed'

              return (
                <div
                  key={item.id}
                  className="p-4 bg-white rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between gap-4"
                >
                  <div className="flex items-center gap-3">
                    <div
                      className={`w-10 h-10 rounded-xl font-bold text-xs flex items-center justify-center shrink-0 ${
                        isTaken
                          ? 'bg-emerald-100 text-emerald-800'
                          : isMissed
                          ? 'bg-rose-100 text-rose-800'
                          : isDue
                          ? 'bg-amber-100 text-amber-800 animate-pulse'
                          : 'bg-teal-50 text-teal-700'
                      }`}
                    >
                      {item.time_of_day}
                    </div>

                    <div>
                      <h4 className="text-xs font-black text-slate-900 m-0 flex items-center gap-2">
                        {item.medication_name}
                        <span className="text-[10px] text-slate-400 font-bold uppercase">({item.form})</span>
                      </h4>
                      {item.dosage_notes && (
                        <p className="text-[11px] text-slate-600 m-0">{item.dosage_notes}</p>
                      )}
                      {item.instructions && (
                        <p className="text-[10px] text-slate-400 m-0">{item.instructions}</p>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <span
                      className={`px-3 py-1 rounded-full text-xs font-extrabold uppercase border ${
                        isTaken
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : isMissed
                          ? 'bg-rose-50 text-rose-700 border-rose-200'
                          : isDue
                          ? 'bg-amber-50 text-amber-700 border-amber-300'
                          : isSnoozed
                          ? 'bg-indigo-50 text-indigo-700 border-indigo-200'
                          : 'bg-slate-50 text-slate-600 border-slate-200'
                      }`}
                    >
                      {item.status}
                    </span>
                  </div>
                </div>
              )
            })
          )}
        </div>
      )}

      {/* SUBTAB 3: UPCOMING 7 DAYS */}
      {activeSubTab === 'upcoming' && (
        <div className="space-y-3">
          <span className="text-xs font-bold text-slate-500 uppercase tracking-wider block px-1">
            Scheduled Reminders for the Next 7 Days
          </span>

          {upcomingDoses.length === 0 ? (
            <div className="text-center py-10 bg-white rounded-3xl border border-slate-200">
              <Calendar className="w-8 h-8 text-slate-300 mx-auto mb-2" />
              <p className="text-xs font-bold text-slate-600 m-0">No upcoming doses</p>
            </div>
          ) : (
            <div className="space-y-2 max-h-[500px] overflow-y-auto pr-1">
              {upcomingDoses.map((d) => (
                <div
                  key={d.id}
                  className="p-3 bg-white rounded-2xl border border-slate-200/80 flex items-center justify-between text-xs"
                >
                  <div className="flex items-center gap-2.5">
                    <span className="font-bold text-teal-800 bg-teal-50 px-2 py-1 rounded-lg border border-teal-200 text-[11px]">
                      {new Date(d.due_at).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })}
                    </span>
                    <span className="font-semibold text-slate-700">{d.time_of_day}</span>
                    <span className="font-extrabold text-slate-900">{d.medication_name}</span>
                    {d.dosage_notes && <span className="text-slate-400 italic">({d.dosage_notes})</span>}
                  </div>
                  <span className="text-[10px] font-bold uppercase text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full">
                    {d.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* SUBTAB 4: ADHERENCE & HISTORY */}
      {activeSubTab === 'adherence' && (
        <div className="space-y-6">
          {adherence && (
            <div className="bg-white rounded-3xl p-6 border border-slate-200/80 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h4 className="text-xs font-black uppercase text-slate-400 tracking-wider m-0">
                    7-Day Confirmation Rate
                  </h4>
                  <div className="text-3xl font-black text-slate-900 mt-1">
                    {adherence.adherence_percentage}%
                  </div>
                </div>
                <div className="w-14 h-14 rounded-2xl bg-teal-50 text-teal-600 flex items-center justify-center font-black text-lg shadow-inner">
                  <CheckCircle2 className="w-8 h-8" />
                </div>
              </div>

              {/* Progress Bar */}
              <div className="w-full h-3 bg-slate-100 rounded-full overflow-hidden">
                <div
                  className="h-full bg-teal-500 rounded-full transition-all duration-500"
                  style={{ width: `${Math.min(100, Math.max(0, adherence.adherence_percentage))}%` }}
                />
              </div>

              {/* Counts Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 text-center">
                <div className="bg-slate-50 p-3 rounded-2xl border border-slate-100">
                  <span className="text-[10px] font-bold uppercase text-slate-400 block">Total Due</span>
                  <span className="text-xl font-black text-slate-800">{adherence.total}</span>
                </div>
                <div className="bg-emerald-50/50 p-3 rounded-2xl border border-emerald-100">
                  <span className="text-[10px] font-bold uppercase text-emerald-700 block">Confirmed Taken</span>
                  <span className="text-xl font-black text-emerald-800">{adherence.taken}</span>
                </div>
                <div className="bg-rose-50/50 p-3 rounded-2xl border border-rose-100">
                  <span className="text-[10px] font-bold uppercase text-rose-700 block">Missed</span>
                  <span className="text-xl font-black text-rose-800">{adherence.missed}</span>
                </div>
                <div className="bg-amber-50/50 p-3 rounded-2xl border border-amber-100">
                  <span className="text-[10px] font-bold uppercase text-amber-700 block">Pending / Snoozed</span>
                  <span className="text-xl font-black text-amber-800">{adherence.pending + adherence.snoozed}</span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* EXTEND SCHEDULE MODAL */}
      {extendingMedId && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl p-6 max-w-sm w-full space-y-4 shadow-xl border border-slate-200">
            <h4 className="text-sm font-black text-slate-900 m-0">Extend Medication Schedule</h4>
            <p className="text-xs text-slate-500 m-0">
              Add extra days to this medication's end date and reactivate daily dose generation.
            </p>
            <div>
              <label className="text-xs font-bold text-slate-700 block mb-1">Additional Days:</label>
              <input
                type="number"
                min="1"
                max="365"
                value={extendDays}
                onChange={(e) => setExtendDays(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-bold"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setExtendingMedId(null)}
                className="px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmExtend}
                className="px-4 py-1.5 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold shadow-sm transition-all cursor-pointer"
              >
                Extend Schedule
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ADD MEDICINE DRAWER / WIZARD */}
      {isDrawerOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-sm flex justify-end">
          <div className="bg-white w-full max-w-lg h-full overflow-y-auto p-6 space-y-6 shadow-2xl flex flex-col justify-between">
            <div className="space-y-6">
              {/* Drawer Header */}
              <div className="flex items-center justify-between border-b border-slate-100 pb-4">
                <div>
                  <h3 className="text-base font-black text-slate-900 m-0">Add Medication Reminder</h3>
                  <p className="text-xs text-slate-500 m-0 mt-0.5">Configure schedule and confirmation window</p>
                </div>
                <button
                  type="button"
                  onClick={() => setIsDrawerOpen(false)}
                  className="p-2 text-slate-400 hover:text-slate-600 rounded-xl hover:bg-slate-100 cursor-pointer"
                >
                  &times;
                </button>
              </div>

              <form id="add-med-form" onSubmit={handleCreateMedication} className="space-y-4">
                {/* 1. Medicine Name & Form */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-bold text-slate-700 block mb-1">Medicine Name *</label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. Donepezil, Memantine"
                      value={formName}
                      onChange={(e) => setFormName(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-semibold focus:bg-white outline-none focus:border-teal-500"
                    />
                  </div>

                  <div>
                    <label className="text-xs font-bold text-slate-700 block mb-1">Form</label>
                    <select
                      value={formType}
                      onChange={(e) => setFormType(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-semibold focus:bg-white outline-none focus:border-teal-500"
                    >
                      <option value="tablet">Tablet</option>
                      <option value="capsule">Capsule</option>
                      <option value="syrup">Syrup</option>
                      <option value="injection">Injection</option>
                      <option value="other">Other</option>
                    </select>
                  </div>
                </div>

                {/* 2. Dosage Text (free text typed by caretaker) */}
                <div>
                  <label className="text-xs font-bold text-slate-700 block mb-1">
                    Dosage Note (typed free-text) *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. 1 tablet (10mg), 5ml syrup"
                    value={formDosage}
                    onChange={(e) => setFormDosage(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-semibold focus:bg-white outline-none focus:border-teal-500"
                  />
                  <span className="text-[10px] text-slate-400 mt-0.5 block">
                    The app stores this verbatim and never suggests or validates dosages.
                  </span>
                </div>

                {/* 3. Instructions */}
                <div>
                  <label className="text-xs font-bold text-slate-700 block mb-1">Instructions / Notes</label>
                  <input
                    type="text"
                    placeholder="e.g. After breakfast with a glass of water"
                    value={formInstructions}
                    onChange={(e) => setFormInstructions(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-semibold focus:bg-white outline-none focus:border-teal-500"
                  />
                </div>

                {/* 4. Multiple Reminder Times per Day */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-bold text-slate-700">Reminder Times (per day)</label>
                    <button
                      type="button"
                      onClick={handleAddTimeRow}
                      className="text-xs text-teal-600 font-bold hover:underline cursor-pointer"
                    >
                      + Add Time
                    </button>
                  </div>
                  <div className="space-y-2">
                    {formTimes.map((t, idx) => (
                      <div key={idx} className="flex items-center gap-2">
                        <input
                          type="time"
                          value={t}
                          required
                          onChange={(e) => handleTimeChange(idx, e.target.value)}
                          className="px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-bold flex-1"
                        />
                        {formTimes.length > 1 && (
                          <button
                            type="button"
                            onClick={() => handleRemoveTimeRow(idx)}
                            className="p-2 text-rose-500 hover:text-rose-700 cursor-pointer"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>

                {/* 5. Days of Week */}
                <div className="space-y-2">
                  <label className="text-xs font-bold text-slate-700 block">Days of Week</label>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setFormDaysMode('ALL')}
                      className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-all cursor-pointer ${
                        formDaysMode === 'ALL'
                          ? 'bg-teal-600 text-white border-teal-600'
                          : 'bg-slate-50 text-slate-600 border-slate-200'
                      }`}
                    >
                      Every Day
                    </button>
                    <button
                      type="button"
                      onClick={() => setFormDaysMode('CUSTOM')}
                      className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-all cursor-pointer ${
                        formDaysMode === 'CUSTOM'
                          ? 'bg-teal-600 text-white border-teal-600'
                          : 'bg-slate-50 text-slate-600 border-slate-200'
                      }`}
                    >
                      Select Days
                    </button>
                  </div>

                  {formDaysMode === 'CUSTOM' && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'].map((d) => {
                        const isSelected = formCustomDays.includes(d)
                        return (
                          <button
                            key={d}
                            type="button"
                            onClick={() => handleToggleDay(d)}
                            className={`px-2.5 py-1 rounded-lg text-xs font-bold border transition-all cursor-pointer ${
                              isSelected
                                ? 'bg-teal-50 border-teal-500 text-teal-800'
                                : 'bg-slate-50 border-slate-200 text-slate-500'
                            }`}
                          >
                            {d}
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>

                {/* 6. Validity & Duration */}
                <div className="space-y-2">
                  <label className="text-xs font-bold text-slate-700 block">Validity</label>
                  <div className="flex items-center gap-2">
                    {['ONGOING', 'DAYS', 'DATE'].map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => setFormValidity(mode)}
                        className={`flex-1 py-1.5 text-xs font-bold rounded-xl border transition-all cursor-pointer ${
                          formValidity === mode
                            ? 'bg-teal-600 text-white border-teal-600'
                            : 'bg-slate-50 text-slate-600 border-slate-200'
                        }`}
                      >
                        {mode === 'ONGOING' ? 'Ongoing' : mode === 'DAYS' ? 'For N Days' : 'End Date'}
                      </button>
                    ))}
                  </div>

                  {formValidity === 'DAYS' && (
                    <div className="pt-1">
                      <label className="text-[11px] font-semibold text-slate-600 block mb-1">
                        Number of Days
                      </label>
                      <input
                        type="number"
                        min="1"
                        max="365"
                        value={formDurationDays}
                        onChange={(e) => setFormDurationDays(e.target.value)}
                        className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-bold"
                      />
                    </div>
                  )}

                  {formValidity === 'DATE' && (
                    <div className="pt-1">
                      <label className="text-[11px] font-semibold text-slate-600 block mb-1">
                        End Date
                      </label>
                      <input
                        type="date"
                        value={formEndDate}
                        onChange={(e) => setFormEndDate(e.target.value)}
                        className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-bold"
                      />
                    </div>
                  )}
                </div>

                {/* 7. Reminder Window & Snooze Settings */}
                <div className="grid grid-cols-2 gap-3 pt-2">
                  <div>
                    <label className="text-[11px] font-bold text-slate-700 block mb-1">
                      Window before MISSED
                    </label>
                    <select
                      value={formWindowMins}
                      onChange={(e) => setFormWindowMins(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-semibold"
                    >
                      <option value="15">15 minutes</option>
                      <option value="30">30 minutes</option>
                      <option value="45">45 minutes</option>
                      <option value="60">60 minutes</option>
                    </select>
                  </div>

                  <div>
                    <label className="text-[11px] font-bold text-slate-700 block mb-1">
                      Max Snoozes
                    </label>
                    <select
                      value={formMaxSnoozes}
                      onChange={(e) => setFormMaxSnoozes(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs bg-slate-50 font-semibold"
                    >
                      <option value="1">1 time</option>
                      <option value="2">2 times</option>
                      <option value="3">3 times</option>
                      <option value="5">5 times</option>
                    </select>
                  </div>
                </div>
              </form>
            </div>

            {/* Drawer Footer Actions */}
            <div className="pt-4 border-t border-slate-100 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setIsDrawerOpen(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                form="add-med-form"
                disabled={savingMed}
                className="px-6 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white text-xs font-bold shadow-md shadow-teal-600/20 transition-all cursor-pointer"
              >
                {savingMed ? 'Creating...' : 'Save Medication Schedule'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
