import React, { useState } from 'react';
import { CheckCircle2, KeyRound, LogIn, ShieldCheck, UserPlus } from 'lucide-react';
import { accountApi, authApi, setStoredToken } from '../api/client';

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];

export default function AccountSecurityPanel({ user, onAuthChanged, onToast }) {
  const [pwForm, setPwForm] = useState({ current_password: '', new_password: '', confirm_password: '' });
  const [pwBusy, setPwBusy] = useState(false);
  const [pwErr, setPwErr] = useState('');
  const [pwOk, setPwOk] = useState('');

  const [authMode, setAuthMode] = useState('login'); // login | register
  const [loginForm, setLoginForm] = useState({ email: '', password: '' });
  const [regForm, setRegForm] = useState({
    name: '',
    email: '',
    password: '',
    city: 'Bengaluru',
    address: 'Indiranagar, Bengaluru',
    diet: 'veg',
  });
  const [authBusy, setAuthBusy] = useState(false);
  const [authErr, setAuthErr] = useState('');

  const handleChangePassword = async (e) => {
    e.preventDefault();
    setPwErr('');
    setPwOk('');
    if (pwForm.new_password.length < 6) {
      setPwErr('New password must be at least 6 characters.');
      return;
    }
    if (pwForm.new_password !== pwForm.confirm_password) {
      setPwErr('New password and confirmation do not match.');
      return;
    }
    setPwBusy(true);
    try {
      await accountApi.changePassword(pwForm.current_password, pwForm.new_password);
      setPwForm({ current_password: '', new_password: '', confirm_password: '' });
      setPwOk('Password updated successfully.');
      onToast?.('Password updated successfully!');
    } catch (err) {
      setPwErr(err.response?.data?.detail || 'Could not update password.');
    } finally {
      setPwBusy(false);
    }
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setAuthErr('');
    setAuthBusy(true);
    try {
      const res = await authApi.login(loginForm);
      setStoredToken(res.token, true);
      await onAuthChanged?.(res.user, `Welcome back, ${res.user.name}!`);
    } catch (err) {
      setAuthErr(err.response?.data?.detail || err.message);
    } finally {
      setAuthBusy(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setAuthErr('');
    setAuthBusy(true);
    try {
      const res = await authApi.register(regForm);
      setStoredToken(res.token, true);
      await onAuthChanged?.(res.user, `Account created! Welcome, ${res.user.name}!`);
    } catch (err) {
      setAuthErr(err.response?.data?.detail || err.message);
    } finally {
      setAuthBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-3xl font-bold text-forest-950">Security</h1>
        <p className="text-sm text-forest-800/75">
          Manage your password, account verification status, and active sign-in session.
        </p>
      </div>

      {/* Verification Status Summary */}
      <div className="glass-panel rounded-[2rem] p-6 space-y-3">
        <div className="flex items-center gap-2 text-sm font-bold text-forest-950">
          <ShieldCheck className="h-5 w-5 text-emerald-700" /> Verification Status
        </div>
        <div className="grid gap-3 sm:grid-cols-2 text-xs">
          <div className="rounded-2xl border border-forest-900/10 bg-white p-4 flex items-center justify-between">
            <div>
              <div className="font-semibold text-forest-900">Email Address</div>
              <div className="text-forest-800/70 break-all">{user?.email}</div>
            </div>
            <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${user?.email_verified ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>
              <CheckCircle2 className="h-3 w-3" /> {user?.email_verified ? 'Verified' : 'Unverified'}
            </span>
          </div>
          <div className="rounded-2xl border border-forest-900/10 bg-white p-4 flex items-center justify-between">
            <div>
              <div className="font-semibold text-forest-900">Mobile Number</div>
              <div className="text-forest-800/70">{user?.phone || 'Not added yet'}</div>
            </div>
            <span className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${user?.phone_verified ? 'bg-emerald-100 text-emerald-800' : 'bg-cream-200 text-forest-800'}`}>
              {user?.phone_verified ? 'Verified' : 'Not verified'}
            </span>
          </div>
        </div>
        <p className="text-[11px] text-forest-800/65">
          To update your email or mobile number with verification, go to <strong>My Account → Account Information</strong>.
        </p>
      </div>

      {/* Change Password */}
      <form onSubmit={handleChangePassword} className="glass-panel rounded-[2rem] p-6 space-y-4">
        <div className="flex items-center gap-2 text-sm font-bold text-forest-950">
          <KeyRound className="h-5 w-5 text-forest-800" /> Change Password
        </div>
        {pwErr && <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">{pwErr}</div>}
        {pwOk && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{pwOk}</div>}
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="text-xs font-semibold text-forest-900">Current Password</label>
            <input
              type="password"
              required
              value={pwForm.current_password}
              onChange={(e) => setPwForm({ ...pwForm, current_password: e.target.value })}
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
            />
          </div>
          <div>
            <label className="text-xs font-semibold text-forest-900">New Password</label>
            <input
              type="password"
              required
              minLength={6}
              value={pwForm.new_password}
              onChange={(e) => setPwForm({ ...pwForm, new_password: e.target.value })}
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
            />
          </div>
          <div>
            <label className="text-xs font-semibold text-forest-900">Confirm New Password</label>
            <input
              type="password"
              required
              minLength={6}
              value={pwForm.confirm_password}
              onChange={(e) => setPwForm({ ...pwForm, confirm_password: e.target.value })}
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
            />
          </div>
        </div>
        <button type="submit" disabled={pwBusy} className="btn-primary !text-xs">
          {pwBusy ? 'Updating…' : 'Update Password'}
        </button>
      </form>

      {/* Switch Account / Create Account */}
      <div className="glass-panel rounded-[2rem] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-forest-950">Switch or Create Account</h3>
          <div className="inline-flex rounded-full bg-cream-200/80 p-1">
            <button
              type="button"
              onClick={() => { setAuthMode('login'); setAuthErr(''); }}
              className={`rounded-full px-3 py-1 text-xs font-semibold ${authMode === 'login' ? 'bg-forest-800 text-cream-50' : 'text-forest-900'}`}
            >
              <LogIn className="inline h-3 w-3 mr-1" /> Sign In
            </button>
            <button
              type="button"
              onClick={() => { setAuthMode('register'); setAuthErr(''); }}
              className={`rounded-full px-3 py-1 text-xs font-semibold ${authMode === 'register' ? 'bg-forest-800 text-cream-50' : 'text-forest-900'}`}
            >
              <UserPlus className="inline h-3 w-3 mr-1" /> Register
            </button>
          </div>
        </div>
        {authErr && <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">{authErr}</div>}

        {authMode === 'login' ? (
          <form onSubmit={handleLogin} className="grid gap-3 sm:grid-cols-3 items-end">
            <div>
              <label className="text-xs font-semibold text-forest-900">Email</label>
              <input
                type="email"
                required
                value={loginForm.email}
                onChange={(e) => setLoginForm({ ...loginForm, email: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-forest-900">Password</label>
              <input
                type="password"
                required
                value={loginForm.password}
                onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              />
            </div>
            <button type="submit" disabled={authBusy} className="btn-primary !text-xs">
              {authBusy ? 'Signing in…' : 'Sign In'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleRegister} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <input
                required
                placeholder="Full Name"
                value={regForm.name}
                onChange={(e) => setRegForm({ ...regForm, name: e.target.value })}
                className="rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              />
              <input
                type="email"
                required
                placeholder="Email"
                value={regForm.email}
                onChange={(e) => setRegForm({ ...regForm, email: e.target.value })}
                className="rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              />
              <input
                type="password"
                required
                minLength={6}
                placeholder="Password (min 6 chars)"
                value={regForm.password}
                onChange={(e) => setRegForm({ ...regForm, password: e.target.value })}
                className="rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              />
              <select
                value={regForm.city}
                onChange={(e) => setRegForm({ ...regForm, city: e.target.value })}
                className="rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
              >
                {CITIES.map((c) => <option key={c}>{c}</option>)}
              </select>
            </div>
            <button type="submit" disabled={authBusy} className="btn-accent !text-xs">
              {authBusy ? 'Creating…' : 'Create Account'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
