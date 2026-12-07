import { useState, useEffect, useRef, useCallback } from 'react'
import { createPortal } from 'react-dom'
import { motion } from 'framer-motion'
import {
  X,
  UserPlus,
  Key,
  MapPin,
  Phone,
  Eye,
  EyeOff,
  Sparkles,
  Copy,
  Check,
  Printer,
  AlertTriangle,
} from 'lucide-react'
import LocationPicker from './LocationPicker'
import { apiFetch } from '../lib/api'

export default function AddPatientModal({
  isOpen,
  onClose,
  authToken,
  onPatientCreated,
}) {
  const [name, setName] = useState('')
  const [dateOfBirth, setDateOfBirth] = useState('')
  const [patientEmail, setPatientEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [phone, setPhone] = useState('')
  const [address, setAddress] = useState('')

  // Stay area
  const [stayAreaName, setStayAreaName] = useState('Home')
  const [latitude, setLatitude] = useState(12.9716)
  const [longitude, setLongitude] = useState(77.5946)
  const [radiusMeters, setRadiusMeters] = useState(300)

  // Emergency contact
  const [emergencyName, setEmergencyName] = useState('')
  const [emergencyPhone, setEmergencyPhone] = useState('')

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  // One-time credentials display
  const [createdCredentials, setCreatedCredentials] = useState(null)
  const [copied, setCopied] = useState(false)

  const modalRef = useRef(null)

  const handleModalClose = useCallback(() => {
    setCreatedCredentials(null)
    setName('')
    setDateOfBirth('')
    setPatientEmail('')
    setPassword('')
    setPhone('')
    setAddress('')
    setEmergencyName('')
    setEmergencyPhone('')
    setError('')
    onClose()
  }, [onClose])

  // Lock body scroll and handle Escape key
  useEffect(() => {
    if (!isOpen) return
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        handleModalClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)

    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', handleKeyDown)
    }
  }, [isOpen, handleModalClose])

  // Password generator
  const handleGeneratePassword = () => {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%&*'
    let gen = ''
    for (let i = 0; i < 14; i++) {
      gen += chars.charAt(Math.floor(Math.random() * chars.length))
    }
    setPassword(gen)
    setShowPassword(true)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)

    try {
      const payload = {
        name: name.trim(),
        date_of_birth: dateOfBirth || null,
        patient_email: patientEmail.trim(),
        password,
        phone: phone || null,
        address: address || null,
        stay_area_name: stayAreaName.trim(),
        latitude: parseFloat(latitude),
        longitude: parseFloat(longitude),
        radius_meters: parseFloat(radiusMeters),
        emergency_contact_name: emergencyName || null,
        emergency_contact_phone: emergencyPhone || null,
      }

      const creds = await apiFetch('/api/patients/with-account', {
        method: 'POST',
        body: JSON.stringify(payload),
        token: authToken,
      })

      setCreatedCredentials(creds)
      onPatientCreated(creds.patient)
    } catch (err) {
      setError(err.message || 'Could not create patient account.')
    } finally {
      setLoading(false)
    }
  }

  const handleCopy = () => {
    if (!createdCredentials) return
    const text = `Patient Portal URL: ${window.location.origin}/patient/login\nEmail: ${createdCredentials.email}\nPassword: ${createdCredentials.password}`
    navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2500)
  }

  const handlePrint = () => {
    window.print()
  }

  if (!isOpen) return null

  const modalContent = (
    <div
      className="fixed inset-0 z-[1000] overflow-y-auto bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
    >
      <motion.div
        ref={modalRef}
        initial={{ opacity: 0, scale: 0.95, y: 15 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.95 }}
        transition={{ duration: 0.2 }}
        className="relative z-[1010] bg-white rounded-3xl shadow-2xl border border-slate-100 max-w-2xl w-full overflow-hidden flex flex-col max-h-[92vh]"
      >
        {/* Modal Header */}
        <div className="px-6 py-5 border-b border-slate-100 flex items-center justify-between bg-gradient-to-r from-teal-50/60 to-sky-50/60">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-teal-500/10 text-teal-600 flex items-center justify-center font-bold">
              <UserPlus className="w-5 h-5" />
            </div>
            <div>
              <h3 id="modal-title" className="text-lg font-bold text-slate-900">
                {createdCredentials ? 'Patient Account Created' : 'Add New Patient'}
              </h3>
              <p className="text-xs text-slate-500">
                {createdCredentials
                  ? 'One-time secure login credentials for the patient'
                  : 'Create patient profile, login account, and safe boundary'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleModalClose}
            className="w-8 h-8 rounded-full hover:bg-slate-200/60 text-slate-400 hover:text-slate-600 flex items-center justify-center transition-colors cursor-pointer"
            aria-label="Close dialog"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto flex-1">
          {error && (
            <div className="mb-4 p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-medium flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* STEP 2: CREDENTIALS SHOWN ONCE */}
          {createdCredentials ? (
            <div className="space-y-6">
              <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-start gap-3">
                <Key className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <strong className="font-bold">Important Security Notice:</strong>
                  <p className="mt-1">
                    {createdCredentials.message ||
                      'This password is shown only once and cannot be retrieved later. Copy or print it now to give to the patient.'}
                  </p>
                </div>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-2xl p-5 space-y-3 font-mono text-sm">
                <div>
                  <span className="text-xs font-sans text-slate-500 uppercase tracking-wider block">
                    Patient Portal URL
                  </span>
                  <span className="text-slate-800 font-semibold select-all">
                    {window.location.origin}/patient/login
                  </span>
                </div>
                <div>
                  <span className="text-xs font-sans text-slate-500 uppercase tracking-wider block">
                    Login Email
                  </span>
                  <span className="text-teal-700 font-bold select-all">
                    {createdCredentials.email}
                  </span>
                </div>
                <div>
                  <span className="text-xs font-sans text-slate-500 uppercase tracking-wider block">
                    Initial Password
                  </span>
                  <span className="text-rose-600 font-extrabold text-base tracking-wider select-all">
                    {createdCredentials.password}
                  </span>
                </div>
              </div>

              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={handleCopy}
                  className="flex-1 py-3 px-4 rounded-xl font-bold text-sm bg-teal-600 hover:bg-teal-700 text-white shadow-md shadow-teal-600/20 flex items-center justify-center gap-2 cursor-pointer transition-all"
                >
                  {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
                  {copied ? 'Copied to Clipboard!' : 'Copy Credentials'}
                </button>
                <button
                  type="button"
                  onClick={handlePrint}
                  className="py-3 px-4 rounded-xl font-semibold text-sm bg-white hover:bg-slate-50 text-slate-700 border border-slate-200 flex items-center gap-2 cursor-pointer transition-all"
                >
                  <Printer className="w-4 h-4" /> Print
                </button>
              </div>

              <button
                type="button"
                onClick={handleModalClose}
                className="w-full py-2.5 text-xs text-slate-500 hover:text-slate-700 font-medium cursor-pointer"
              >
                Done and close
              </button>
            </div>
          ) : (
            /* STEP 1: CAREGIVER FORM */
            <form onSubmit={handleSubmit} className="space-y-5">
              {/* Section 1: Patient Information */}
              <div>
                <h4 className="text-xs font-bold text-slate-400 uppercase tracking-wider mb-3">
                  1. Patient Information
                </h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Full Name *
                    </label>
                    <input
                      type="text"
                      required
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="e.g. Ramesh Chandra"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 text-sm outline-none transition-all"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Date of Birth (Optional)
                    </label>
                    <input
                      type="date"
                      value={dateOfBirth}
                      onChange={(e) => setDateOfBirth(e.target.value)}
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 text-sm outline-none transition-all"
                    />
                  </div>
                </div>
              </div>

              {/* Section 2: Patient Portal Login Credentials */}
              <div className="p-4 rounded-2xl bg-teal-50/50 border border-teal-100/80 space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold text-teal-800 uppercase tracking-wider flex items-center gap-1.5">
                    <Key className="w-3.5 h-3.5 text-teal-600" /> 2. Patient Login Credentials
                  </h4>
                  <button
                    type="button"
                    onClick={handleGeneratePassword}
                    className="text-[11px] font-bold text-teal-700 hover:text-teal-800 flex items-center gap-1 cursor-pointer hover:underline"
                  >
                    <Sparkles className="w-3.5 h-3.5" /> Generate Password
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Patient Login Email *
                    </label>
                    <input
                      type="email"
                      required
                      value={patientEmail}
                      onChange={(e) => setPatientEmail(e.target.value)}
                      placeholder="patient@example.com"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 bg-white focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 text-sm outline-none transition-all"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Initial Password *
                    </label>
                    <div className="relative">
                      <input
                        type={showPassword ? 'text' : 'password'}
                        required
                        minLength={8}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="At least 8 characters"
                        className="w-full px-3.5 py-2.5 pr-10 rounded-xl border border-slate-200 bg-white focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 text-sm outline-none transition-all"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword(!showPassword)}
                        className="absolute right-3 top-3 text-slate-400 hover:text-slate-600 cursor-pointer"
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                      >
                        {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>
                </div>
              </div>

              {/* Section 3: Safe Area (Geofence) */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold text-slate-400 uppercase tracking-wider flex items-center gap-1.5 m-0">
                    <MapPin className="w-3.5 h-3.5 text-teal-600" /> 3. Primary Safe Area (Where patient stays)
                  </h4>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Area Name / Label
                  </label>
                  <input
                    type="text"
                    value={stayAreaName}
                    onChange={(e) => setStayAreaName(e.target.value)}
                    placeholder="Home / Residence"
                    className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 text-xs outline-none focus:border-teal-500 font-semibold text-slate-800"
                  />
                </div>

                <LocationPicker
                  latitude={latitude}
                  longitude={longitude}
                  radiusMeters={radiusMeters}
                  address={address}
                  onChange={({ latitude: newLat, longitude: newLng, radiusMeters: newRad, address: newAddr }) => {
                    setLatitude(newLat)
                    setLongitude(newLng)
                    setRadiusMeters(newRad)
                    if (newAddr) setAddress(newAddr)
                  }}
                  height="220px"
                  showRadius={true}
                  minRadius={10}
                  maxRadius={50000}
                  label="Pin Patient Stay Location & Safe Radius"
                />
              </div>

              {/* Section 4: Optional Emergency Contact */}
              <div className="pt-2 border-t border-slate-100">
                <h4 className="text-xs font-bold text-slate-400 uppercase tracking-wider mb-2 flex items-center gap-1.5">
                  <Phone className="w-3.5 h-3.5 text-teal-600" /> 4. Emergency Contact (Optional)
                </h4>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    value={emergencyName}
                    onChange={(e) => setEmergencyName(e.target.value)}
                    placeholder="Contact Name"
                    className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs outline-none focus:border-teal-500"
                  />
                  <input
                    type="tel"
                    value={emergencyPhone}
                    onChange={(e) => setEmergencyPhone(e.target.value)}
                    placeholder="Phone number"
                    className="w-full px-3 py-2 rounded-xl border border-slate-200 text-xs outline-none focus:border-teal-500"
                  />
                </div>
              </div>

              {/* Submit Buttons */}
              <div className="pt-3 border-t border-slate-100 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={handleModalClose}
                  className="px-4 py-2.5 rounded-xl text-slate-600 hover:bg-slate-100 text-xs font-semibold transition-colors cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={loading}
                  className="px-6 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-md shadow-teal-600/20 transition-all cursor-pointer flex items-center gap-2"
                >
                  {loading ? 'Creating...' : 'Create Patient & Setup Account'}
                </button>
              </div>
            </form>
          )}
        </div>
      </motion.div>
    </div>
  )

  return createPortal(modalContent, document.body)
}
