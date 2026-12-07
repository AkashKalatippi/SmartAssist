import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, Map, Bell, Shield, ArrowRight, ShieldCheck, HeartPulse, UserCheck, Smartphone, CheckCircle, Clock, Users, ChevronDown } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function LandingPage() {
  const [mousePosition, setMousePosition] = useState({ x: 0, y: 0 });
  const [activeFaq, setActiveFaq] = useState(null);

  useEffect(() => {
    const handleMouseMove = (e) => {
      setMousePosition({
        x: (e.clientX / window.innerWidth) * 30 - 15,
        y: (e.clientY / window.innerHeight) * 30 - 15,
      });
    };
    window.addEventListener("mousemove", handleMouseMove);
    return () => window.removeEventListener("mousemove", handleMouseMove);
  }, []);

  const containerVariants = {
    hidden: { opacity: 0 },
    visible: {
      opacity: 1,
      transition: { staggerChildren: 0.15 }
    }
  };

  const itemVariants = {
    hidden: { y: 30, opacity: 0 },
    visible: {
      y: 0,
      opacity: 1,
      transition: { type: "spring", stiffness: 80 }
    }
  };

  const faqs = [
    { q: "Do patients need to carry a smartphone?", a: "No, patients only need a small dedicated GPS tracker or wearable device that securely transmits their location to our servers." },
    { q: "How fast are the location updates?", a: "Our system polls for location updates every few seconds, providing near real-time tracking for maximum safety." },
    { q: "Can I set multiple safe zones?", a: "Yes, you can draw unlimited custom safe-zone geofences around homes, parks, or care centers." },
    { q: "Is the tracking data secure?", a: "Absolutely. We use bank-level encryption, and patient tracking tokens are completely separated from caregiver login credentials." }
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800 flex flex-col font-sans overflow-x-hidden selection:bg-teal-500/30">
      
      {/* Light Theme Animated Background Orbs */}
      <div className="fixed inset-0 z-0 overflow-hidden pointer-events-none">
        <motion.div 
          animate={{ x: mousePosition.x * -2, y: mousePosition.y * -2 }}
          transition={{ type: "spring", stiffness: 50, damping: 20 }}
          className="absolute -top-[10%] -left-[5%] w-[40vw] h-[40vw] rounded-full bg-teal-300/30 blur-[100px]"
        />
        <motion.div 
          animate={{ x: mousePosition.x * 2, y: mousePosition.y * 2 }}
          transition={{ type: "spring", stiffness: 40, damping: 20 }}
          className="absolute top-[30%] -right-[10%] w-[35vw] h-[35vw] rounded-full bg-sky-300/30 blur-[100px]"
        />
        <div className="absolute inset-0 bg-[url('https://grainy-gradients.vercel.app/noise.svg')] opacity-[0.03]"></div>
      </div>

      {/* Header */}
      <header className="sticky top-0 z-50 bg-white/70 backdrop-blur-xl border-b border-slate-200 shadow-sm">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-20 flex items-center justify-between">
          <motion.div 
            initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }}
            className="flex items-center gap-2"
          >
            <ShieldCheck className="h-9 w-9 text-teal-600" />
            <span className="font-extrabold text-2xl tracking-tight text-slate-900">
              Smart<span className="text-teal-600">Assist</span>
            </span>
          </motion.div>
          <nav className="hidden md:flex gap-8">
            {['Features', 'How It Works', 'Testimonials', 'About'].map((item, i) => (
              <motion.a 
                key={item}
                initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.1 }}
                href={`#${item.toLowerCase().replace(/ /g, '-')}`} 
                className="text-sm font-semibold text-slate-600 hover:text-teal-600 transition-colors"
              >
                {item}
              </motion.a>
            ))}
          </nav>
          <motion.div initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} className="flex gap-4 items-center">
            <Link to="/login" className="text-sm font-bold text-slate-600 hover:text-teal-600 px-4 py-2 transition-colors">
              Log In
            </Link>
            <Link to="/register">
              <motion.button whileHover={{ scale: 1.05 }} whileTap={{ scale: 0.95 }} className="text-sm font-bold bg-teal-600 text-white px-6 py-2.5 rounded-full shadow-lg shadow-teal-500/30 hover:bg-teal-700 hover:shadow-teal-500/50 transition-all">
                Register Free
              </motion.button>
            </Link>
          </motion.div>
        </div>
      </header>

      <main className="flex-grow relative z-10">
        
        {/* Hero Section with 3D Element */}
        <section className="relative pt-24 pb-20 overflow-hidden">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col lg:flex-row items-center gap-16">
            <motion.div 
              initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.8 }}
              className="flex-1 space-y-8 text-center lg:text-left relative z-20"
            >
              <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-teal-50 border border-teal-200 text-teal-700 text-sm font-bold shadow-sm">
                <span className="relative flex h-2.5 w-2.5">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-teal-400 opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-teal-500"></span>
                </span>
                Active GPS Tracking Enabled
              </div>
              <h1 className="text-5xl md:text-7xl font-extrabold leading-[1.1] text-slate-900 tracking-tight">
                Safety & care, <br/>
                <span className="text-transparent bg-clip-text bg-gradient-to-r from-teal-500 to-sky-500">
                  wherever they wander.
                </span>
              </h1>
              <p className="text-xl text-slate-600 max-w-2xl mx-auto lg:mx-0 leading-relaxed font-medium">
                Advanced real-time location tracking and intelligent safety monitoring for Alzheimer's patients. Total peace of mind for you.
              </p>
              <div className="flex flex-col sm:flex-row gap-4 justify-center lg:justify-start pt-6">
                <Link to="/register">
                  <motion.button 
                    whileHover={{ scale: 1.05, y: -2 }} whileTap={{ scale: 0.95 }}
                    className="w-full sm:w-auto flex items-center justify-center gap-2 bg-gradient-to-r from-teal-500 to-teal-600 text-white px-8 py-4 rounded-full font-bold shadow-xl shadow-teal-500/25 hover:shadow-teal-500/40 transition-all"
                  >
                    Start Monitoring Now <ArrowRight className="h-5 w-5" />
                  </motion.button>
                </Link>
                <Link to="/login">
                  <motion.button 
                    whileHover={{ scale: 1.05 }} whileTap={{ scale: 0.95 }}
                    className="w-full sm:w-auto flex items-center justify-center gap-2 bg-white text-slate-700 border-2 border-slate-200 px-8 py-4 rounded-full font-bold shadow-sm hover:border-teal-200 hover:bg-teal-50 transition-colors"
                  >
                    Caregiver Login
                  </motion.button>
                </Link>
              </div>
            </motion.div>
            
            {/* Light Theme 3D Floating Element */}
            <motion.div 
              initial={{ opacity: 0, scale: 0.8, rotateY: 20 }} animate={{ opacity: 1, scale: 1, rotateY: 0 }} transition={{ duration: 1, ease: "easeOut" }}
              style={{ perspective: 1200 }}
              className="flex-1 relative w-full max-w-lg mx-auto z-10"
            >
              <motion.div 
                animate={{ y: [-15, 15, -15], rotateX: [2, -2, 2], rotateY: [-2, 2, -2] }}
                transition={{ duration: 7, repeat: Infinity, ease: "easeInOut" }}
                className="relative bg-white rounded-3xl border border-slate-100 shadow-[0_30px_60px_-15px_rgba(0,0,0,0.15)] overflow-hidden aspect-square flex flex-col transform-gpu"
              >
                {/* 3D Glass overlay */}
                <div className="absolute inset-0 bg-gradient-to-br from-white/60 to-transparent z-20 pointer-events-none"></div>
                
                <div className="h-12 border-b border-slate-100 bg-slate-50/80 flex items-center px-6 gap-3 z-10">
                  <div className="flex gap-1.5">
                    <div className="w-3 h-3 rounded-full bg-slate-300"></div>
                    <div className="w-3 h-3 rounded-full bg-slate-300"></div>
                    <div className="w-3 h-3 rounded-full bg-slate-300"></div>
                  </div>
                  <div className="mx-auto bg-white border border-slate-200 rounded-md px-24 py-1.5 text-xs text-slate-400 font-mono shadow-sm">Tracking Map Live</div>
                </div>
                
                <div className="flex-1 relative bg-slate-50 overflow-hidden flex items-center justify-center">
                  {/* Grid background */}
                  <div className="absolute inset-0 bg-[linear-gradient(rgba(203,213,225,0.4)_1px,transparent_1px),linear-gradient(90deg,rgba(203,213,225,0.4)_1px,transparent_1px)] bg-[size:40px_40px]"></div>
                  
                  {/* Radar sweep */}
                  <motion.div 
                    animate={{ rotate: 360 }} transition={{ duration: 5, repeat: Infinity, ease: "linear" }}
                    className="absolute w-[200%] h-[200%] origin-center"
                    style={{ background: 'conic-gradient(from 0deg, transparent 0deg, rgba(20,184,166,0.15) 90deg, transparent 90deg)' }}
                  ></motion.div>

                  {/* Geofence Ring */}
                  <div className="absolute w-64 h-64 border-2 border-dashed border-teal-400 rounded-full bg-teal-400/5"></div>
                  
                  {/* Animated Markers */}
                  <motion.div 
                    initial={{ scale: 0 }} animate={{ scale: [1, 1.5, 1], opacity: [1, 0, 1] }} transition={{ duration: 2, repeat: Infinity }}
                    className="absolute w-12 h-12 bg-teal-400/30 rounded-full flex items-center justify-center"
                  >
                    <div className="w-4 h-4 bg-teal-500 rounded-full shadow-lg shadow-teal-500/50"></div>
                  </motion.div>
                  
                  {/* Map Pin Icon floating */}
                  <motion.div 
                    animate={{ y: [-5, 5, -5] }} transition={{ duration: 3, repeat: Infinity, ease: "easeInOut" }}
                    className="absolute -top-10 text-teal-600 z-30 drop-shadow-md bg-white p-2 rounded-full border border-teal-100"
                  >
                    <Map size={24} />
                  </motion.div>
                </div>
              </motion.div>
            </motion.div>
          </div>
        </section>

        {/* Stats Section */}
        <section className="py-10 border-y border-slate-200 bg-white">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-8 text-center">
              {[
                { label: "Active Users", value: "10,000+" },
                { label: "Alerts Sent", value: "99.9%" },
                { label: "Response Time", value: "< 2s" },
                { label: "Uptime", value: "24/7" }
              ].map((stat, i) => (
                <div key={i}>
                  <div className="text-3xl font-extrabold text-slate-900 mb-1">{stat.value}</div>
                  <div className="text-sm font-semibold text-teal-600 uppercase tracking-wider">{stat.label}</div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Features Section */}
        <section id="features" className="py-24 relative bg-slate-50">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <motion.div 
              initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}
              className="text-center max-w-3xl mx-auto mb-16"
            >
              <h2 className="text-4xl font-extrabold text-slate-900 mb-6">Comprehensive Safety Tools</h2>
              <p className="text-xl text-slate-600 font-medium">Everything you need to monitor your loved ones effortlessly.</p>
            </motion.div>
            
            <motion.div 
              variants={containerVariants} initial="hidden" whileInView="visible" viewport={{ once: true }}
              className="grid md:grid-cols-3 gap-8"
            >
              {[
                { icon: <Map />, title: "Real-Time Tracking", desc: "View their exact location instantly on a live interactive map." },
                { icon: <Shield />, title: "Dynamic Safe-Zones", desc: "Draw invisible fences that trigger alerts if crossed." },
                { icon: <Activity />, title: "AI Risk Detection", desc: "Smart algorithms detect unusual wandering behavior." },
                { icon: <Bell />, title: "Instant Alerts", desc: "Receive immediate notifications for critical boundary events." },
                { icon: <HeartPulse />, title: "Live Monitoring", desc: "Continuous polling ensures you are never out of the loop." },
                { icon: <ShieldCheck />, title: "Encrypted Data", desc: "Healthcare-grade security protects all patient tracking data." },
              ].map((f, i) => (
                <motion.div 
                  key={i} variants={itemVariants} whileHover={{ y: -5 }}
                  className="p-8 bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-xl hover:border-teal-200 transition-all group"
                >
                  <div className="w-14 h-14 bg-teal-50 text-teal-600 rounded-xl flex items-center justify-center mb-6 group-hover:bg-teal-600 group-hover:text-white transition-colors duration-300 shadow-sm">
                    {f.icon}
                  </div>
                  <h3 className="text-xl font-bold text-slate-900 mb-3">{f.title}</h3>
                  <p className="text-slate-600 font-medium leading-relaxed">{f.desc}</p>
                </motion.div>
              ))}
            </motion.div>
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="py-24 bg-white relative overflow-hidden">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 relative z-10">
             <motion.div 
              initial={{ opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true }}
              className="text-center max-w-3xl mx-auto mb-20"
            >
              <h2 className="text-4xl font-extrabold text-slate-900 mb-6">Simple Setup Process</h2>
              <p className="text-xl text-slate-600 font-medium">Start protecting your loved ones in three simple steps.</p>
            </motion.div>
            
            <div className="grid md:grid-cols-3 gap-12 relative">
              <div className="hidden md:block absolute top-12 left-[15%] right-[15%] h-1 bg-slate-100"></div>
              <div className="hidden md:block absolute top-12 left-[15%] right-[15%] h-1 bg-teal-500 origin-left scale-x-0 animate-[growLine_2s_ease-out_forwards_1s]"></div>
              
              {[
                { icon: <UserCheck/>, title: "Register Account", desc: "Sign up securely as a caregiver in under a minute." },
                { icon: <Smartphone/>, title: "Assign Patient", desc: "Link the patient's device with an encrypted token." },
                { icon: <Activity/>, title: "Start Monitoring", desc: "Set safe zones and view real-time location updates instantly." }
              ].map((step, i) => (
                <motion.div 
                  key={i} initial={{ opacity: 0, y: 50 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ delay: i * 0.2 }}
                  className="relative text-center"
                >
                  <div className="w-24 h-24 mx-auto bg-white border-4 border-slate-100 rounded-full flex items-center justify-center mb-8 relative z-10 shadow-lg">
                    <div className="absolute inset-0 rounded-full border-4 border-teal-500 scale-110 opacity-0 group-hover:opacity-100 transition-opacity"></div>
                    <div className="text-teal-600 w-10 h-10">{step.icon}</div>
                  </div>
                  <h3 className="text-2xl font-bold text-slate-900 mb-4">{step.title}</h3>
                  <p className="text-slate-600 font-medium">{step.desc}</p>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* Testimonials */}
        <section id="testimonials" className="py-24 bg-teal-50 border-y border-teal-100">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <h2 className="text-4xl font-extrabold text-center text-slate-900 mb-16">Trusted by Caregivers</h2>
            <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-8">
              {[
                { name: "Sarah M.", text: "This system gave me my life back. I no longer worry constantly when my father goes for a walk." },
                { name: "David K.", text: "The instant alerts for safe zones are incredibly reliable. Setup was a breeze, and the UI is beautiful." },
                { name: "Elena R.", text: "A truly vital tool. Knowing I can see the exact location instantly takes away so much anxiety." }
              ].map((t, i) => (
                <motion.div key={i} whileHover={{ y: -5 }} className="bg-white p-8 rounded-2xl shadow-sm border border-slate-100">
                  <div className="flex text-teal-400 mb-4">{"★★★★★"}</div>
                  <p className="text-slate-600 font-medium italic mb-6">"{t.text}"</p>
                  <div className="font-bold text-slate-900">{t.name}</div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* FAQ */}
        <section className="py-24 bg-white">
          <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8">
            <h2 className="text-4xl font-extrabold text-center text-slate-900 mb-12">Frequently Asked Questions</h2>
            <div className="space-y-4">
              {faqs.map((faq, i) => (
                <div key={i} className="border border-slate-200 rounded-xl overflow-hidden">
                  <button 
                    onClick={() => setActiveFaq(activeFaq === i ? null : i)}
                    className="w-full flex items-center justify-between p-6 bg-slate-50 hover:bg-slate-100 transition-colors text-left"
                  >
                    <span className="font-bold text-slate-900">{faq.q}</span>
                    <ChevronDown className={`w-5 h-5 text-slate-500 transition-transform ${activeFaq === i ? 'rotate-180' : ''}`} />
                  </button>
                  <AnimatePresence>
                    {activeFaq === i && (
                      <motion.div 
                        initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }}
                        className="bg-white border-t border-slate-100"
                      >
                        <p className="p-6 text-slate-600 font-medium">{faq.a}</p>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* About Us (Fixed Section) */}
        <section id="about" className="py-24 bg-slate-900 text-white relative overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-br from-teal-900/50 to-slate-900 z-0"></div>
          <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center relative z-10">
            <div className="inline-flex items-center justify-center p-4 bg-teal-500/20 rounded-full mb-8">
              <ShieldCheck className="h-12 w-12 text-teal-400" />
            </div>
            <h2 className="text-4xl font-extrabold mb-6">Our Mission</h2>
            <p className="text-xl text-slate-300 leading-relaxed font-medium mb-12">
              We built SmartAssist because we understand the immense stress of caring for loved ones with Alzheimer's. Our goal is to leverage modern technology to provide safety for patients and peace of mind for caregivers, without compromising dignity or privacy.
            </p>
            <Link to="/register">
              <motion.button whileHover={{ scale: 1.05 }} className="bg-teal-500 text-white px-10 py-4 rounded-full font-bold text-lg shadow-lg shadow-teal-500/30 hover:bg-teal-400 transition-colors">
                Join Us Today
              </motion.button>
            </Link>
          </div>
        </section>
      </main>

      <footer className="bg-slate-50 border-t border-slate-200 pt-16 pb-8">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 grid md:grid-cols-4 gap-12 mb-12">
          <div className="col-span-2">
            <div className="flex items-center gap-2 mb-6">
              <ShieldCheck className="h-8 w-8 text-teal-600" />
              <span className="font-extrabold text-2xl tracking-tight text-slate-900">SmartAssist</span>
            </div>
            <p className="text-slate-500 max-w-sm leading-relaxed font-medium">
              Empowering caregivers with state-of-the-art technology to protect Alzheimer's patients from the dangers of wandering.
            </p>
          </div>
          <div>
            <h4 className="text-slate-900 font-bold mb-6 uppercase tracking-wider text-sm">Platform</h4>
            <ul className="space-y-4">
              <li><a href="#about" className="text-slate-500 hover:text-teal-600 font-medium transition-colors">About Us</a></li>
              <li><a href="#features" className="text-slate-500 hover:text-teal-600 font-medium transition-colors">Features</a></li>
              <li><a href="#" className="text-slate-500 hover:text-teal-600 font-medium transition-colors">Contact Support</a></li>
            </ul>
          </div>
          <div>
            <h4 className="text-slate-900 font-bold mb-6 uppercase tracking-wider text-sm">Portal</h4>
            <ul className="space-y-4">
              <li><Link to="/login" className="text-slate-500 hover:text-teal-600 font-medium transition-colors">Caregiver Login</Link></li>
              <li><Link to="/register" className="text-slate-500 hover:text-teal-600 font-medium transition-colors">Register Account</Link></li>
              <li><Link to="/dashboard" className="text-slate-500 hover:text-teal-600 font-medium transition-colors">Live Dashboard</Link></li>
            </ul>
          </div>
        </div>
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-8 border-t border-slate-200 text-center text-slate-500 font-medium text-sm">
          © 2026 Smart Lost-Person Assistance System. All rights reserved.
        </div>
      </footer>
    </div>
  );
}
