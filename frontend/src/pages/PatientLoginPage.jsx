import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ShieldCheck, ArrowRight, User, Heart, Lock, Eye, EyeOff } from 'lucide-react'
import { motion } from 'framer-motion'
import { apiFetch } from '../lib/api'
import { storePatientToken } from '../lib/authToken'
import ServerStatusBadge from '../components/ServerStatusBadge'

export default function PatientLoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()

  const handleLogin = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)

    try {
      const data = await apiFetch('/api/auth/patient/login', {
        method: 'POST',
        body: JSON.stringify({ email: email.trim(), password }),
      })

      if (data && data.access_token) {
        storePatientToken(data.access_token)
        navigate('/patient/home')
      } else {
        setError('Login succeeded but no patient token was returned.')
      }
    } catch (err) {
      if (err.isNetworkError) {
        setError(err.message)
      } else if (err.status === 401) {
        setError('Wrong email or password.')
      } else if (err.status === 422) {
        setError(err.message || 'Validation error in submitted fields.')
      } else if (err.status >= 500) {
        setError('Server error, please try again.')
      } else {
        setError(err.message || 'Invalid email or password.')
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col font-sans overflow-hidden">
      {/* Background Orbs */}
      <div className="absolute inset-0 z-0 overflow-hidden pointer-events-none">
        <motion.div
          animate={{ rotate: 360 }}
          transition={{ duration: 60, repeat: Infinity, ease: 'linear' }}
          className="absolute -top-[20%] -left-[10%] w-[70vw] h-[70vw] rounded-full bg-emerald-100/40 blur-[130px]"
        />
        <motion.div
          animate={{ rotate: -360 }}
          transition={{ duration: 60, repeat: Infinity, ease: 'linear' }}
          className="absolute top-[40%] -right-[10%] w-[60vw] h-[60vw] rounded-full bg-teal-100/40 blur-[120px]"
        />
      </div>

      <div className="flex-1 flex flex-col z-10 relative">
        <div className="p-6 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2 text-teal-600 w-max">
            <ShieldCheck className="h-8 w-8" />
            <span className="font-extrabold text-xl text-slate-900">
              Smart<span className="text-teal-600">Assist</span>
            </span>
          </Link>
          <ServerStatusBadge />
        </div>

        <div className="flex-1 flex items-center justify-center p-6">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="w-full max-w-md bg-white/80 backdrop-blur-xl border border-slate-200/80 rounded-3xl p-8 shadow-xl shadow-slate-200/50"
          >
            <div className="flex items-center justify-center w-14 h-14 rounded-2xl bg-emerald-100 text-emerald-700 mx-auto mb-5 shadow-sm">
              <Heart className="w-7 h-7" />
            </div>

            <h1 className="text-2xl font-black text-slate-900 text-center tracking-tight m-0 mb-1">
              Patient Portal Login
            </h1>
            <p className="text-sm text-slate-500 text-center mb-6">
              Sign in to view your designated safe area and share your live location with your caregiver.
            </p>

            {error && (
              <motion.div
                role="alert"
                aria-live="polite"
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                className="mb-5 p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-600 text-xs font-semibold text-center"
              >
                {error}
              </motion.div>
            )}

            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1.5 uppercase tracking-wider">
                  Patient Email
                </label>
                <div className="relative">
                  <User className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                  <input
                    type="email"
                    required
                    autoComplete="email"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="patient@example.com"
                    className="w-full pl-10 pr-4 py-3 bg-slate-50/50 border border-slate-200 rounded-xl text-sm focus:outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 text-slate-800 transition-all font-medium"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1.5 uppercase tracking-wider">
                  Password
                </label>
                <div className="relative">
                  <Lock className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    required
                    autoComplete="current-password"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••••••"
                    className="w-full pl-10 pr-12 py-3 bg-slate-50/50 border border-slate-200 rounded-xl text-sm focus:outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-500/20 text-slate-800 transition-all font-medium"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2 top-1/2 -translate-y-1/2 p-2 text-slate-400 hover:text-slate-600 rounded-lg cursor-pointer"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-3.5 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white font-bold rounded-xl shadow-lg shadow-teal-500/25 flex items-center justify-center gap-2 transition-all cursor-pointer mt-2"
              >
                {loading ? 'Signing in...' : 'Sign In as Patient'}
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>

            <div className="mt-8 pt-5 border-t border-slate-100 text-center space-y-2">
              <p className="text-xs text-slate-500">
                Are you a caregiver?{' '}
                <Link to="/login" className="text-teal-600 font-bold hover:underline">
                  Caregiver Login
                </Link>
              </p>
            </div>
          </motion.div>
        </div>

        <div className="p-4 text-center text-[11px] text-slate-400 border-t border-slate-200/50">
          This system provides technical location assistance and is not a substitute for professional medical care.
        </div>
      </div>
    </div>
  )
}
