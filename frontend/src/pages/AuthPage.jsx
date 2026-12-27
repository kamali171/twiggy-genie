import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  Phone,
  ShieldCheck,
  Sparkles,
  User,
  UtensilsCrossed,
} from 'lucide-react';
import { authApi, setStoredToken } from '../api/client';

function getInitialMode() {
  const p = (window.location.pathname || '').toLowerCase();
  if (p.includes('signup') || p.includes('register')) return 'signup';
  if (p.includes('forgot')) return 'forgot';
  if (p.includes('reset')) return 'reset';
  return 'login';
}

export default function AuthPage({ onAuthenticated, bannerMessage, onClearBanner }) {
  const [mode, setMode] = useState(getInitialMode); // login | signup | forgot | reset
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [showConfirmPw, setShowConfirmPw] = useState(false);
  const [feastImgErr, setFeastImgErr] = useState(false);

  // Login form
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [rememberMe, setRememberMe] = useState(true);

  // Sign up form
  const [regName, setRegName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPhone, setRegPhone] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [regConfirm, setRegConfirm] = useState('');
  const [acceptTerms, setAcceptTerms] = useState(false);

  // Forgot / Reset password
  const [resetEmail, setResetEmail] = useState('');
  const [resetCode, setResetCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmNewPassword, setConfirmNewPassword] = useState('');
  const [devCode, setDevCode] = useState('');

  // Fetch public demo account availability from backend (works in both dev & production)
  const [demoState, setDemoState] = useState({ loading: true, enabled: false, email: '', password: '', label: 'Shared Demo Account', notice: '', message: '' });
  const [copiedField, setCopiedField] = useState(null);

  useEffect(() => {
    let cancelled = false;
    authApi
      .demoCredentials()
      .then((res) => {
        if (cancelled) return;
        if (res?.enabled && res.email && res.password) {
          setDemoState({
            loading: false,
            enabled: true,
            email: res.email,
            password: res.password,
            label: res.label || 'Shared Demo Account',
            notice: res.notice || 'Explore freely with sample data. Admin access and sensitive account changes are disabled.',
            message: '',
          });
        } else {
          setDemoState({
            loading: false,
            enabled: false,
            email: '',
            password: '',
            label: 'Shared Demo Account',
            notice: '',
            message: res?.message || 'Demo account is temporarily unavailable. Please create an account to explore Twiggy Genie.',
          });
        }
      })
      .catch(() => {
        if (cancelled) return;
        setDemoState({
          loading: false,
          enabled: false,
          email: '',
          password: '',
          label: 'Shared Demo Account',
          notice: '',
          message: 'Unable to check demo account status right now. Please try again or create an account.',
        });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const copyDemoValue = async (field, value) => {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = value;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    setCopiedField(field);
    setTimeout(() => setCopiedField((cur) => (cur === field ? null : cur)), 1800);
  };

  useEffect(() => {
    const pathMap = {
      login: '/login',
      signup: '/signup',
      forgot: '/forgot-password',
      reset: '/reset-password',
    };
    try {
      const target = pathMap[mode] || '/login';
      const cur = (window.location.pathname || '').toLowerCase().replace(/\/+$/, '') || '/';
      if (cur !== target) {
        window.history.replaceState({}, '', target);
      }
    } catch {
      /* ignore */
    }
  }, [mode]);

  const switchMode = (next) => {
    setMode(next);
    setError('');
    setInfo('');
    if (next !== 'login') onClearBanner?.();
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setError('');
    setInfo('');
    onClearBanner?.();
    if (!loginEmail.trim() || !loginPassword) {
      setError('Please enter your email address and password.');
      return;
    }
    setBusy(true);
    try {
      const res = await authApi.login({
        email: loginEmail.trim(),
        password: loginPassword,
      });
      setStoredToken(res.token, rememberMe);
      await onAuthenticated?.(res.user, `Welcome back, ${res.user.name}!`);
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid email or password.');
    } finally {
      setBusy(false);
    }
  };

  const handleSignup = async (e) => {
    e.preventDefault();
    setError('');
    setInfo('');
    onClearBanner?.();
    if (!regName.trim()) {
      setError('Full name is required.');
      return;
    }
    if (!regEmail.includes('@') || !regEmail.includes('.')) {
      setError('Please enter a valid email address.');
      return;
    }
    if (regPassword.length < 6) {
      setError('Password must be at least 6 characters long.');
      return;
    }
    if (regPassword !== regConfirm) {
      setError('Password and confirm password do not match.');
      return;
    }
    if (!acceptTerms) {
      setError('Please accept the Terms and Conditions to create your account.');
      return;
    }
    setBusy(true);
    try {
      const res = await authApi.register({
        name: regName.trim(),
        email: regEmail.trim(),
        phone: regPhone.trim() || null,
        password: regPassword,
      });
      setStoredToken(res.token, true);
      await onAuthenticated?.(res.user, `Account created! Welcome, ${res.user.name}!`);
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not create your account. Please try again.');
    } finally {
      setBusy(false);
    }
  };

  const handleForgotPassword = async (e) => {
    e.preventDefault();
    setError('');
    setInfo('');
    setDevCode('');
    if (!resetEmail.includes('@')) {
      setError('Please enter a valid email address.');
      return;
    }
    setBusy(true);
    try {
      const res = await authApi.forgotPassword(resetEmail.trim());
      setInfo(res.message || 'Reset code generated.');
      if (res.dev_reset_code) {
        setDevCode(res.dev_reset_code);
        setResetCode(res.dev_reset_code);
      }
      setMode('reset');
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not start password reset.');
    } finally {
      setBusy(false);
    }
  };

  const handleResetPassword = async (e) => {
    e.preventDefault();
    setError('');
    setInfo('');
    if (!resetEmail.trim() || !resetCode.trim()) {
      setError('Email and reset code are required.');
      return;
    }
    if (newPassword.length < 6) {
      setError('New password must be at least 6 characters long.');
      return;
    }
    if (newPassword !== confirmNewPassword) {
      setError('New password and confirmation do not match.');
      return;
    }
    setBusy(true);
    try {
      const res = await authApi.resetPassword({
        email: resetEmail.trim(),
        code: resetCode.trim(),
        new_password: newPassword,
      });
      setLoginEmail(resetEmail.trim());
      setLoginPassword('');
      setNewPassword('');
      setConfirmNewPassword('');
      setResetCode('');
      setDevCode('');
      setMode('login');
      setInfo(res.message || 'Password reset successfully. Please log in.');
    } catch (err) {
      setError(err.response?.data?.detail || 'Invalid or expired reset code.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-[100dvh] w-full flex flex-col items-center justify-center p-3 sm:p-4 lg:p-5 bg-cream-50 overflow-x-hidden overflow-y-auto">
      <div className="my-auto grid w-full max-w-[980px] overflow-hidden rounded-[1.75rem] bg-white shadow-[0_22px_64px_rgba(20,59,42,0.16)] border border-forest-900/10 lg:grid-cols-2 lg:items-stretch lg:max-h-[calc(100dvh-2.5rem)]">
        {/* Left Card – Dark Green Branding & Indian Food Feast Photograph */}
        <div className="relative flex flex-col justify-between bg-forest-950 text-cream-50 overflow-hidden">
          <div className="pointer-events-none absolute -right-20 -top-20 h-56 w-56 rounded-full bg-limeaccent-400/15 blur-3xl" />

          {/* Branding, Heading & Feature Highlights (kept cleanly above the image) */}
          <div className="relative z-10 p-5 pb-3 sm:p-6 sm:pb-4 lg:p-7 lg:pb-4 space-y-3.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-limeaccent-400 text-forest-950 shadow-card">
                <Sparkles className="h-5 w-5" />
              </div>
              <div>
                <div className="font-display text-xl font-bold leading-none text-white">
                  Twiggy Genie
                </div>
                <div className="mt-0.5 text-[11px] font-medium text-limeaccent-300/90">
                  Your AI Food Companion
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <h1 className="font-display text-2xl sm:text-[26px] lg:text-[28px] font-bold leading-[1.15] text-white">
                Smart ordering, built around{' '}
                <span className="text-limeaccent-400">your taste.</span>
              </h1>
              <p className="text-xs leading-relaxed text-cream-100/80">
                Discover dishes across 120 restaurants, chat with our multilingual AI Genie,
                track live orders, enforce allergen safety, and analyze your monthly food spending.
              </p>
            </div>

            <div className="space-y-2 text-[11px] text-cream-100/95">
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-limeaccent-400/20 text-limeaccent-300">
                  <ShieldCheck className="h-3 w-3" />
                </span>
                <span>Strict per-customer privacy &amp; allergen safety guardrails.</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md bg-limeaccent-400/20 text-limeaccent-300">
                  <UtensilsCrossed className="h-3 w-3" />
                </span>
                <span>Personal Repeat Foods, Favourites &amp; Food Spending Analytics.</span>
              </div>
            </div>
          </div>

          {/* Bottom Indian Food Photograph with Curved Lime-Green Decorative Accent */}
          <div className="relative z-10 px-5 pb-5 sm:px-6 sm:pb-5 lg:px-7 lg:pb-6">
            <div className="relative overflow-hidden rounded-2xl border border-limeaccent-400/30 bg-forest-900 shadow-[0_12px_28px_rgba(0,0,0,0.36)] h-36 sm:h-44 lg:h-[188px]">
              {/* Curved lime-green accent wave along the top edge of the image */}
              <svg
                viewBox="0 0 400 28"
                preserveAspectRatio="none"
                aria-hidden="true"
                className="pointer-events-none absolute inset-x-0 top-0 z-20 h-5 w-full"
              >
                <path
                  d="M0,0 L400,0 L400,8 Q200,28 0,10 Z"
                  fill="rgba(163,230,53,0.42)"
                />
                <path
                  d="M0,0 L400,0 L400,4 Q200,22 0,6 Z"
                  fill="#0A2318"
                />
              </svg>

              {!feastImgErr ? (
                <img
                  src="/images/login-indian-feast.jpg"
                  alt="Indian food feast featuring biryani, masala dosa, paneer butter masala, samosas, pakoras, and gulab jamun"
                  onError={() => setFeastImgErr(true)}
                  className="h-full w-full object-cover object-center transition-transform duration-500 hover:scale-[1.03]"
                />
              ) : (
                <img
                  src="/images/dishes/hyderabadi-chicken-biryani.jpg"
                  alt="Signature Indian dishes"
                  className="h-full w-full object-cover object-center"
                />
              )}

              {/* Subtle forest-green gradient overlay blending smoothly into the card */}
              <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-forest-950/65 via-transparent to-forest-950/25" />
              <div className="pointer-events-none absolute inset-x-0 bottom-0 h-0.5 bg-gradient-to-r from-transparent via-limeaccent-400/70 to-transparent" />
            </div>
          </div>
        </div>

        {/* Right Card – White Login / Sign Up Form */}
        <div className="bg-white p-5 sm:p-7 lg:p-8 flex flex-col justify-center overflow-y-auto">

          {/* Logout / Status Banners */}
          {bannerMessage && (
            <div className="mb-5 flex items-center gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-semibold text-emerald-900">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-700" />
              <span>{bannerMessage}</span>
            </div>
          )}
          {info && (
            <div className="mb-5 flex items-start gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
              <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-emerald-700" />
              <span>{info}</span>
            </div>
          )}
          {error && (
            <div className="mb-5 flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-semibold text-rose-900">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-700" />
              <span>{error}</span>
            </div>
          )}

          {/* ---------- LOGIN ---------- */}
          {mode === 'login' && (
            <form onSubmit={handleLogin} className="space-y-3">
              <div>
                <h2 className="font-display text-2xl font-bold text-forest-950">
                  Welcome back
                </h2>
                <p className="mt-0.5 text-xs text-forest-800/70">
                  Sign in to access your Twiggy Genie account, cart, orders, and AI assistant.
                </p>
              </div>

              <div className="space-y-2.5">
                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">
                    Email address
                  </label>
                  <div className="relative">
                    <Mail className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="email"
                      required
                      autoComplete="email"
                      value={loginEmail}
                      onChange={(e) => setLoginEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-4 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50 transition"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type={showPw ? 'text' : 'password'}
                      required
                      autoComplete="current-password"
                      value={loginPassword}
                      onChange={(e) => setLoginPassword(e.target.value)}
                      placeholder="Enter your password"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-11 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50 transition"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPw((v) => !v)}
                      aria-label={showPw ? 'Hide password' : 'Show password'}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-forest-700/70 hover:text-forest-950"
                    >
                      {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between text-xs pt-1">
                <label className="inline-flex items-center gap-2 text-forest-900 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-4 w-4 rounded accent-forest-800"
                  />
                  Remember me
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setResetEmail(loginEmail);
                    switchMode('forgot');
                  }}
                  className="font-semibold text-forest-800 hover:underline"
                >
                  Forgot password?
                </button>
              </div>

              <button
                type="submit"
                disabled={busy}
                className="btn-primary w-full !py-2.5 !text-sm"
              >
                {busy ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" /> Signing in…
                  </>
                ) : (
                  'Login'
                )}
              </button>

              <p className="text-center text-xs text-forest-800/75 pt-0.5">
                Don&apos;t have an account?{' '}
                <button
                  type="button"
                  onClick={() => switchMode('signup')}
                  className="font-bold text-forest-900 underline hover:text-forest-700"
                >
                  Create Account
                </button>
              </p>

              {/* Always-visible Demo Login Card (fetches live availability from backend in dev & production) */}
              <div className="mt-2.5 rounded-2xl border border-limeaccent-400/60 bg-limeaccent-400/10 p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-forest-950">Demo Login</span>
                  <span className="rounded-full bg-forest-800 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-limeaccent-300">
                    {demoState.label || 'Shared Demo Account'}
                  </span>
                </div>
                {demoState.loading ? (
                  <div className="flex items-center gap-2 py-2 text-xs text-forest-800/80">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Checking demo account availability…
                  </div>
                ) : demoState.enabled ? (
                  <>
                    <div className="space-y-1.5 text-xs">
                      <div className="flex items-center justify-between gap-2 rounded-xl bg-white/80 px-3 py-1.5 border border-forest-900/10">
                        <div className="min-w-0 truncate">
                          <span className="font-semibold text-forest-800">Email ID: </span>
                          <span className="font-mono text-forest-950">{demoState.email}</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => copyDemoValue('email', demoState.email)}
                          title="Copy Email ID"
                          aria-label="Copy Email ID"
                          className="shrink-0 inline-flex h-6 w-6 items-center justify-center rounded-lg text-forest-800 hover:bg-forest-900/10 transition"
                        >
                          {copiedField === 'email' ? (
                            <Check className="h-3.5 w-3.5 text-emerald-700" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                      <div className="flex items-center justify-between gap-2 rounded-xl bg-white/80 px-3 py-1.5 border border-forest-900/10">
                        <div className="min-w-0 truncate">
                          <span className="font-semibold text-forest-800">Password: </span>
                          <span className="font-mono text-forest-950">{demoState.password}</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => copyDemoValue('password', demoState.password)}
                          title="Copy Password"
                          aria-label="Copy Password"
                          className="shrink-0 inline-flex h-6 w-6 items-center justify-center rounded-lg text-forest-800 hover:bg-forest-900/10 transition"
                        >
                          {copiedField === 'password' ? (
                            <Check className="h-3.5 w-3.5 text-emerald-700" />
                          ) : (
                            <Copy className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                    </div>
                    {demoState.notice && (
                      <p className="text-[10px] leading-snug text-forest-800/80 pt-0.5">
                        {demoState.notice}
                      </p>
                    )}
                  </>
                ) : (
                  <div className="rounded-xl border border-amber-300/80 bg-amber-50/90 px-3 py-2 text-[11px] text-amber-900">
                    {demoState.message}
                  </div>
                )}
              </div>
            </form>
          )}

          {/* ---------- SIGN UP ---------- */}
          {mode === 'signup' && (
            <form onSubmit={handleSignup} className="space-y-4">
              <div>
                <h2 className="font-display text-2xl sm:text-3xl font-bold text-forest-950">
                  Create your account
                </h2>
                <p className="mt-1 text-xs sm:text-sm text-forest-800/70">
                  Join Twiggy Genie for personalized food discovery, orders, and analytics.
                </p>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-forest-900 mb-1">Full name</label>
                  <div className="relative">
                    <User className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      required
                      value={regName}
                      onChange={(e) => setRegName(e.target.value)}
                      placeholder="Your full name"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-4 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">Email address</label>
                  <div className="relative">
                    <Mail className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="email"
                      required
                      autoComplete="email"
                      value={regEmail}
                      onChange={(e) => setRegEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-4 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">
                    Mobile number <span className="font-normal text-forest-700/60">(optional)</span>
                  </label>
                  <div className="relative">
                    <Phone className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="tel"
                      value={regPhone}
                      onChange={(e) => setRegPhone(e.target.value)}
                      placeholder="+91 98765 43210"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-4 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">Password</label>
                  <div className="relative">
                    <Lock className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type={showPw ? 'text' : 'password'}
                      required
                      minLength={6}
                      autoComplete="new-password"
                      value={regPassword}
                      onChange={(e) => setRegPassword(e.target.value)}
                      placeholder="Min 6 characters"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-10 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPw((v) => !v)}
                      aria-label={showPw ? 'Hide password' : 'Show password'}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-forest-700/70 hover:text-forest-950"
                    >
                      {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-forest-900 mb-1">Confirm password</label>
                  <div className="relative">
                    <Lock className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type={showConfirmPw ? 'text' : 'password'}
                      required
                      minLength={6}
                      autoComplete="new-password"
                      value={regConfirm}
                      onChange={(e) => setRegConfirm(e.target.value)}
                      placeholder="Repeat password"
                      className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-10 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirmPw((v) => !v)}
                      aria-label={showConfirmPw ? 'Hide confirm password' : 'Show confirm password'}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-forest-700/70 hover:text-forest-950"
                    >
                      {showConfirmPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>
              </div>

              <label className="flex items-start gap-2.5 text-xs text-forest-900 cursor-pointer select-none pt-1">
                <input
                  type="checkbox"
                  checked={acceptTerms}
                  onChange={(e) => setAcceptTerms(e.target.checked)}
                  className="mt-0.5 h-4 w-4 rounded accent-forest-800"
                />
                <span>
                  I agree to the Twiggy Genie <strong>Terms &amp; Conditions</strong> and understand
                  that allergen metadata must be verified with the restaurant for severe allergies.
                </span>
              </label>

              <button
                type="submit"
                disabled={busy}
                className="btn-accent w-full !py-3 !text-sm"
              >
                {busy ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" /> Creating account…
                  </>
                ) : (
                  'Create Account'
                )}
              </button>

              <p className="text-center text-xs text-forest-800/75 pt-1">
                Already have an account?{' '}
                <button
                  type="button"
                  onClick={() => switchMode('login')}
                  className="font-bold text-forest-900 underline hover:text-forest-700"
                >
                  Login
                </button>
              </p>
            </form>
          )}

          {/* ---------- FORGOT PASSWORD ---------- */}
          {mode === 'forgot' && (
            <form onSubmit={handleForgotPassword} className="space-y-4">
              <button
                type="button"
                onClick={() => switchMode('login')}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-800 hover:underline"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Back to Login
              </button>
              <div>
                <h2 className="font-display text-2xl sm:text-3xl font-bold text-forest-950">
                  Forgot password
                </h2>
                <p className="mt-1 text-xs sm:text-sm text-forest-800/70">
                  Enter your account email to generate an expiring 6-digit reset code.
                </p>
              </div>
              <div>
                <label className="block text-xs font-semibold text-forest-900 mb-1">Email address</label>
                <div className="relative">
                  <Mail className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="email"
                    required
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-4 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:bg-white focus:ring-2 focus:ring-limeaccent-400/50"
                  />
                </div>
              </div>
              <button type="submit" disabled={busy} className="btn-primary w-full !py-3 !text-sm">
                {busy ? <><Loader2 className="h-4 w-4 animate-spin" /> Sending code…</> : 'Send Reset Code'}
              </button>
            </form>
          )}

          {/* ---------- RESET PASSWORD ---------- */}
          {mode === 'reset' && (
            <form onSubmit={handleResetPassword} className="space-y-4">
              <button
                type="button"
                onClick={() => switchMode('login')}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-800 hover:underline"
              >
                <ArrowLeft className="h-3.5 w-3.5" /> Back to Login
              </button>
              <div>
                <h2 className="font-display text-2xl sm:text-3xl font-bold text-forest-950">
                  Reset password
                </h2>
                <p className="mt-1 text-xs sm:text-sm text-forest-800/70">
                  Enter the 6-digit code and choose a new password (min 6 characters).
                </p>
              </div>
              {devCode && (
                <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
                  Local dev mode reset code (no SMTP configured):{' '}
                  <strong className="font-mono tracking-widest">{devCode}</strong>
                </div>
              )}
              <div className="space-y-3">
                <input
                  type="email"
                  required
                  value={resetEmail}
                  onChange={(e) => setResetEmail(e.target.value)}
                  placeholder="Account email"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 px-4 py-2.5 text-sm outline-none focus:border-forest-800 focus:bg-white"
                />
                <div className="relative">
                  <KeyRound className="h-4 w-4 text-forest-700/60 absolute left-3.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    required
                    value={resetCode}
                    onChange={(e) => setResetCode(e.target.value)}
                    placeholder="6-digit reset code"
                    className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 pl-10 pr-4 py-2.5 text-sm font-mono tracking-widest outline-none focus:border-forest-800 focus:bg-white"
                  />
                </div>
                <input
                  type={showPw ? 'text' : 'password'}
                  required
                  minLength={6}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="New password (min 6 chars)"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 px-4 py-2.5 text-sm outline-none focus:border-forest-800 focus:bg-white"
                />
                <input
                  type={showConfirmPw ? 'text' : 'password'}
                  required
                  minLength={6}
                  value={confirmNewPassword}
                  onChange={(e) => setConfirmNewPassword(e.target.value)}
                  placeholder="Confirm new password"
                  className="w-full rounded-2xl border border-forest-900/15 bg-cream-50/70 px-4 py-2.5 text-sm outline-none focus:border-forest-800 focus:bg-white"
                />
              </div>
              <button type="submit" disabled={busy} className="btn-primary w-full !py-3 !text-sm">
                {busy ? <><Loader2 className="h-4 w-4 animate-spin" /> Resetting…</> : 'Reset Password'}
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
