import React, { useEffect, useState } from 'react';
import { LogIn, LogOut, Save, ShieldCheck, User, UserPlus } from 'lucide-react';
import { authApi } from '../api/client';

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const ALLERGENS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish'];

export default function ProfileView({ user, onUserUpdated, onAuthChanged, onSaveRedirectHome }) {
  const [tab, setTab] = useState('preferences'); // preferences | login | register
  const [form, setForm] = useState({
    name: user?.name || '',
    city: user?.city || 'Bengaluru',
    address: user?.address || '',
    diet: user?.diet || 'veg',
    allergens: user?.allergens || [],
    default_budget: user?.default_budget || 500,
    preferred_spice: user?.preferred_spice ?? 3,
  });
  const [loginForm, setLoginForm] = useState({ email: '', password: '' });
  const [regForm, setRegForm] = useState({
    name: '',
    email: '',
    password: '',
    city: 'Bengaluru',
    address: 'Indiranagar, Bengaluru',
    diet: 'veg',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (user) {
      setForm({
        name: user.name,
        city: user.city,
        address: user.address,
        diet: user.diet,
        allergens: user.allergens || [],
        default_budget: user.default_budget,
        preferred_spice: user.preferred_spice,
      });
    }
  }, [user]);

  const toggleAllergen = (a) => {
    setForm((prev) => ({
      ...prev,
      allergens: prev.allergens.includes(a)
        ? prev.allergens.filter((x) => x !== a)
        : [...prev.allergens, a],
    }));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      const updated = await authApi.updateMe({
        ...form,
        default_budget: Number(form.default_budget),
        preferred_spice: Number(form.preferred_spice),
      });
      onUserUpdated(updated);
      onSaveRedirectHome?.('Preferences saved! Welcome home.');
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      const res = await authApi.login(loginForm);
      localStorage.setItem('twiggy_user_token', res.token);
      await onAuthChanged(res.user, `Welcome back, ${res.user.name}!`);
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setError('');
    setBusy(true);
    try {
      const res = await authApi.register(regForm);
      localStorage.setItem('twiggy_user_token', res.token);
      await onAuthChanged(res.user, `Account created! Welcome, ${res.user.name}!`);
    } catch (err) {
      setError(err.response?.data?.detail || err.message);
    } finally {
      setBusy(false);
    }
  };

  const handleUseDemo = async () => {
    localStorage.removeItem('twiggy_user_token');
    const demo = await authApi.me();
    await onAuthChanged(demo, `Switched to demo profile (${demo.name})`);
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6 pb-12">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-forest-800 text-limeaccent-400">
            <User className="h-6 w-6" />
          </div>
          <div>
            <h1 className="font-display text-3xl font-bold text-forest-950">Profile &amp; Account</h1>
            <p className="text-sm text-forest-800/75">
              Signed in as <strong>{user?.name}</strong> ({user?.email})
            </p>
          </div>
        </div>
        {localStorage.getItem('twiggy_user_token') && (
          <button onClick={handleUseDemo} className="btn-ghost text-xs">
            <LogOut className="h-3.5 w-3.5" /> Switch to Demo
          </button>
        )}
      </div>

      {/* Mode Tabs */}
      <div className="inline-flex rounded-full bg-cream-200/80 p-1">
        {[
          { id: 'preferences', label: 'Preferences', icon: Save },
          { id: 'login', label: 'Login', icon: LogIn },
          { id: 'register', label: 'Create Account', icon: UserPlus },
        ].map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => {
              setTab(id);
              setError('');
            }}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold transition ${
              tab === id ? 'bg-forest-800 text-cream-50 shadow-sm' : 'text-forest-900/80 hover:text-forest-950'
            }`}
          >
            <Icon className="h-3.5 w-3.5" /> {label}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
          {error}
        </div>
      )}

      {tab === 'preferences' && (
        <form onSubmit={handleSave} className="glass-panel rounded-[2rem] p-6 sm:p-8 space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="text-xs font-semibold text-forest-900">Customer Name</label>
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
                required
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-forest-900">City</label>
              <select
                value={form.city}
                onChange={(e) => setForm({ ...form, city: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
              >
                {CITIES.map((c) => <option key={c}>{c}</option>)}
              </select>
            </div>
          </div>

          <div>
            <label className="text-xs font-semibold text-forest-900">Delivery Address</label>
            <input
              value={form.address}
              onChange={(e) => setForm({ ...form, address: e.target.value })}
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="text-xs font-semibold text-forest-900">Diet</label>
              <select
                value={form.diet}
                onChange={(e) => setForm({ ...form, diet: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2.5 text-sm outline-none"
              >
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="egg">Eggetarian</option>
                <option value="nonveg">Non-Vegetarian</option>
              </select>
            </div>
            <div>
              <label className="text-xs font-semibold text-forest-900">Default Budget (₹)</label>
              <input
                type="number"
                min="100"
                value={form.default_budget}
                onChange={(e) => setForm({ ...form, default_budget: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2.5 text-sm outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-forest-900">Spice Level ({form.preferred_spice}/5)</label>
              <input
                type="range"
                min="0"
                max="5"
                value={form.preferred_spice}
                onChange={(e) => setForm({ ...form, preferred_spice: e.target.value })}
                className="mt-3 w-full accent-forest-800"
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-forest-900">
              <ShieldCheck className="h-4 w-4 text-emerald-700" /> Allergens to Avoid
            </div>
            <div className="flex flex-wrap gap-2">
              {ALLERGENS.map((a) => {
                const active = form.allergens.includes(a);
                return (
                  <button
                    type="button"
                    key={a}
                    onClick={() => toggleAllergen(a)}
                    className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition border ${
                      active
                        ? 'bg-rose-600 text-white border-rose-600'
                        : 'bg-white text-forest-900 border-forest-900/15 hover:border-forest-800'
                    }`}
                  >
                    {a.replace('_', ' ')}
                  </button>
                );
              })}
            </div>
          </div>

          <button type="submit" disabled={busy} className="btn-primary w-full sm:w-auto">
            <Save className="h-4 w-4" /> {busy ? 'Saving…' : 'Save Preferences & Go Home'}
          </button>
        </form>
      )}

      {tab === 'login' && (
        <form onSubmit={handleLogin} className="glass-panel rounded-[2rem] p-6 sm:p-8 space-y-4">
          <h2 className="font-display text-xl font-bold text-forest-950">Sign in to your account</h2>
          <div>
            <label className="text-xs font-semibold text-forest-900">Email</label>
            <input
              type="email"
              required
              value={loginForm.email}
              onChange={(e) => setLoginForm({ ...loginForm, email: e.target.value })}
              placeholder="you@example.com"
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
            />
          </div>
          <div>
            <label className="text-xs font-semibold text-forest-900">Password</label>
            <input
              type="password"
              required
              value={loginForm.password}
              onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
            />
          </div>
          <p className="text-[11px] text-forest-800/70">
            Demo account: <code>demo@twiggygenie.ai</code> / <code>TwiggyDemo!2026</code>
          </p>
          <button type="submit" disabled={busy} className="btn-primary">
            <LogIn className="h-4 w-4" /> {busy ? 'Signing in…' : 'Login & Go Home'}
          </button>
        </form>
      )}

      {tab === 'register' && (
        <form onSubmit={handleRegister} className="glass-panel rounded-[2rem] p-6 sm:p-8 space-y-4">
          <h2 className="font-display text-xl font-bold text-forest-950">Create a new customer account</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="text-xs font-semibold text-forest-900">Full Name</label>
              <input
                required
                value={regForm.name}
                onChange={(e) => setRegForm({ ...regForm, name: e.target.value })}
                placeholder="e.g. Kamali S"
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-forest-900">Email</label>
              <input
                type="email"
                required
                value={regForm.email}
                onChange={(e) => setRegForm({ ...regForm, email: e.target.value })}
                placeholder="you@example.com"
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
              />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="text-xs font-semibold text-forest-900">Password (min 6 chars)</label>
              <input
                type="password"
                minLength={6}
                required
                value={regForm.password}
                onChange={(e) => setRegForm({ ...regForm, password: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-forest-900">City</label>
              <select
                value={regForm.city}
                onChange={(e) => setRegForm({ ...regForm, city: e.target.value })}
                className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
              >
                {CITIES.map((c) => <option key={c}>{c}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label className="text-xs font-semibold text-forest-900">Address</label>
            <input
              value={regForm.address}
              onChange={(e) => setRegForm({ ...regForm, address: e.target.value })}
              className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none"
            />
          </div>
          <button type="submit" disabled={busy} className="btn-accent">
            <UserPlus className="h-4 w-4" /> {busy ? 'Creating…' : 'Create Account & Go Home'}
          </button>
        </form>
      )}
    </div>
  );
}
