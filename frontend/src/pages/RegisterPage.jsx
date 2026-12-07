import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ShieldCheck, ArrowRight, UserPlus } from 'lucide-react';
import { motion } from 'framer-motion';
import { apiFetch } from '../lib/api';
import ServerStatusBadge from '../components/ServerStatusBadge';

export default function RegisterPage() {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleRegister = async (e) => {
    e.preventDefault();
    setError('');

    if (password !== confirmPassword) {
      setError('Passwords do not match');
      return;
    }

    if (password.length < 8) {
      setError('Password must be at least 8 characters');
      return;
    }

    setLoading(true);

    try {
      await apiFetch('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({ name, email, password }),
      });

      setSuccess(true);
      setTimeout(() => navigate('/login'), 2000);
    } catch (err) {
      if (err.isNetworkError) {
        setError(err.message);
      } else if (err.status === 409) {
        setError('An account with this email already exists.');
      } else if (err.status === 422) {
        setError(err.message || 'Validation error in submitted fields.');
      } else if (err.status >= 500) {
        setError('Server error, please try again.');
      } else {
        setError(err.message || 'Could not create the account. Check values and try again.');
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col font-sans overflow-hidden">
      {/* Animated Background */}
      <div className="fixed inset-0 z-0 overflow-hidden pointer-events-none">
        <motion.div 
          animate={{ rotate: -360 }} transition={{ duration: 60, repeat: Infinity, ease: "linear" }}
          className="absolute -top-[20%] -right-[10%] w-[60vw] h-[60vw] rounded-full bg-teal-100/40 blur-[120px]"
        />
        <motion.div 
          animate={{ rotate: 360 }} transition={{ duration: 60, repeat: Infinity, ease: "linear" }}
          className="absolute top-[40%] -left-[10%] w-[70vw] h-[70vw] rounded-full bg-sky-100/40 blur-[100px]"
        />
      </div>

      <div className="flex-1 flex flex-col z-10 relative">
        <div className="p-6 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2 text-teal-600 w-max">
            <ShieldCheck className="h-8 w-8" />
            <span className="font-extrabold text-xl text-slate-900">Smart<span className="text-teal-600">Assist</span></span>
          </Link>
          <ServerStatusBadge />
        </div>
        
        <div className="flex-grow flex items-center justify-center p-4 py-8">
          <motion.div 
            initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ type: 'spring' }}
            className="w-full max-w-md bg-white/80 backdrop-blur-xl rounded-3xl shadow-[0_20px_40px_-15px_rgba(0,0,0,0.05)] border border-slate-100 p-10"
          >
            <div className="text-center mb-8">
              <div className="w-16 h-16 bg-teal-50 rounded-2xl flex items-center justify-center mx-auto mb-4 text-teal-600 shadow-sm border border-teal-100">
                <UserPlus size={32} />
              </div>
              <h1 className="text-3xl font-extrabold text-slate-900 mb-2">Create Account</h1>
              <p className="text-slate-500 font-medium">Join us to monitor and protect your loved ones</p>
            </div>
            
            {error && (
              <motion.div 
                role="alert"
                aria-live="polite"
                initial={{ opacity: 0, height: 0 }} 
                animate={{ opacity: 1, height: 'auto' }} 
                className="bg-rose-50 text-rose-600 p-4 rounded-xl mb-6 text-sm font-semibold border border-rose-100"
              >
                {error}
              </motion.div>
            )}

            {success && (
              <motion.div initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} className="bg-emerald-50 text-emerald-600 p-6 rounded-xl mb-6 text-center border border-emerald-100">
                <div className="w-12 h-12 bg-emerald-100 rounded-full flex items-center justify-center mx-auto mb-3 text-emerald-600">
                  <ShieldCheck size={24} />
                </div>
                <h3 className="font-bold text-lg mb-1">Account Created!</h3>
                <p className="text-sm font-medium">Redirecting to login...</p>
              </motion.div>
            )}
            
            {!success && (
              <form onSubmit={handleRegister} className="space-y-4">
                <div>
                  <label className="block text-sm font-bold text-slate-700 mb-1.5">Full Name</label>
                  <input 
                    type="text" required
                    className="w-full px-4 py-3 bg-slate-50 border border-slate-200 rounded-xl focus:ring-4 focus:ring-teal-500/20 focus:border-teal-500 outline-none transition-all font-medium text-slate-900 placeholder:text-slate-400"
                    placeholder="John Doe"
                    value={name} onChange={(e) => setName(e.target.value)}
                  />
                </div>
                <div>
                  <label className="block text-sm font-bold text-slate-700 mb-1.5">Email Address</label>
                  <input 
                    type="email" required
                    className="w-full px-4 py-3 bg-slate-50 border border-slate-200 rounded-xl focus:ring-4 focus:ring-teal-500/20 focus:border-teal-500 outline-none transition-all font-medium text-slate-900 placeholder:text-slate-400"
                    placeholder="name@example.com"
                    value={email} onChange={(e) => setEmail(e.target.value)}
                  />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-bold text-slate-700 mb-1.5">Password</label>
                    <input 
                      type="password" required
                      className="w-full px-4 py-3 bg-slate-50 border border-slate-200 rounded-xl focus:ring-4 focus:ring-teal-500/20 focus:border-teal-500 outline-none transition-all font-medium text-slate-900"
                      placeholder="••••••••"
                      value={password} onChange={(e) => setPassword(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-bold text-slate-700 mb-1.5">Confirm</label>
                    <input 
                      type="password" required
                      className="w-full px-4 py-3 bg-slate-50 border border-slate-200 rounded-xl focus:ring-4 focus:ring-teal-500/20 focus:border-teal-500 outline-none transition-all font-medium text-slate-900"
                      placeholder="••••••••"
                      value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)}
                    />
                  </div>
                </div>
                
                <motion.button 
                  whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }}
                  type="submit" disabled={loading}
                  className="w-full bg-teal-600 text-white font-bold py-3.5 rounded-xl hover:bg-teal-700 shadow-lg shadow-teal-500/30 transition-all disabled:opacity-70 mt-4 flex items-center justify-center gap-2 cursor-pointer"
                >
                  {loading ? 'Creating Account...' : 'Register Account'}
                  {!loading && <ArrowRight size={18} />}
                </motion.button>
              </form>
            )}
            
            <div className="mt-8 text-center text-sm font-medium text-slate-500">
              Already have an account? <Link to="/login" className="text-teal-600 font-bold hover:text-teal-700 underline decoration-2 decoration-teal-600/30 underline-offset-4">Log In</Link>
            </div>
          </motion.div>
        </div>
      </div>
    </div>
  );
}
