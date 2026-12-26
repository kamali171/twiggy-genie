import React, { useCallback, useEffect, useState } from 'react';
import {
  Briefcase,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Edit3,
  Home,
  Loader2,
  MapPin,
  Plus,
  Save,
  ShieldCheck,
  Star,
  Trash2,
  X,
} from 'lucide-react';
import { accountApi, authApi } from '../api/client';
import ProfileSidebar from '../components/ProfileSidebar';
import MapLocationPicker from '../components/MapLocationPicker';
import FoodSpendingSection from '../components/FoodSpendingSection';
import AccountSecurityPanel from './AccountSecurityPanel';

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const SPICE_DESC = [
  '0 — No spice',
  '1 — Mild',
  '2 — Gently spiced',
  '3 — Medium',
  '4 — Spicy',
  '5 — Extra spicy',
];

function AddressLabelIcon({ label }) {
  if (label === 'Office') return <Briefcase className="h-3.5 w-3.5" />;
  if (label === 'Home') return <Home className="h-3.5 w-3.5" />;
  return <MapPin className="h-3.5 w-3.5" />;
}

export default function ProfileView({
  user,
  initialSection = 'preferences',
  onUserUpdated,
  onAuthChanged,
  onLogout,
  onGoToOrders,
  onToast,
}) {
  const [section, setSection] = useState(initialSection || 'preferences'); // preferences | account | security

  useEffect(() => {
    if (initialSection && ['preferences', 'account', 'security'].includes(initialSection)) {
      setSection(initialSection);
    }
  }, [initialSection]);

  // ---------- Preferences State ----------
  const [prefForm, setPrefForm] = useState({
    name: user?.name || '',
    city: user?.city || '',
    address: user?.address || '',
    lat: user?.lat ?? null,
    lng: user?.lng ?? null,
    diet: user?.diet || 'veg',
    diet_is_strict: Boolean(user?.diet_is_strict),
    allergens: user?.allergens || [],
    default_budget: user?.default_budget || 500,
    preferred_spice: user?.preferred_spice ?? 3,
  });
  const [allergenOptions, setAllergenOptions] = useState([]);
  const [showAllAllergens, setShowAllAllergens] = useState(false);
  const [prefBusy, setPrefBusy] = useState(false);
  const [prefMsg, setPrefMsg] = useState('');
  const [prefErr, setPrefErr] = useState('');
  const [prefMapOpen, setPrefMapOpen] = useState(false);

  // ---------- Account Info State ----------
  const [editingInfo, setEditingInfo] = useState(false);
  const [infoForm, setInfoForm] = useState({
    name: user?.name || '',
    email: user?.email || '',
    phone: user?.phone || '',
  });
  const [infoBusy, setInfoBusy] = useState(false);
  const [infoErr, setInfoErr] = useState('');
  const [pendingVerifs, setPendingVerifs] = useState([]);
  const [otpInputs, setOtpInputs] = useState({});

  // ---------- Delivery Addresses State ----------
  const [addresses, setAddresses] = useState([]);
  const [addrLoading, setAddrLoading] = useState(false);
  const [addrModalOpen, setAddrModalOpen] = useState(false);
  const [editingAddrId, setEditingAddrId] = useState(null);
  const [addrForm, setAddrForm] = useState({
    label: 'Home',
    recipient_name: user?.name || '',
    mobile_number: user?.phone || '',
    complete_address: '',
    city: user?.city || 'Bengaluru',
    state: '',
    postal_code: '',
    lat: user?.lat ?? 12.9716,
    lng: user?.lng ?? 77.5946,
    is_default: false,
  });
  const [addrMapOpen, setAddrMapOpen] = useState(false);
  const [addrBusy, setAddrBusy] = useState(false);
  const [deleteConfirmId, setDeleteConfirmId] = useState(null);

  // Sync user into forms whenever auth user updates
  useEffect(() => {
    if (!user) return;
    setPrefForm({
      name: user.name || '',
      city: user.city || '',
      address: user.address || '',
      lat: user.lat ?? null,
      lng: user.lng ?? null,
      diet: user.diet || 'veg',
      diet_is_strict: Boolean(user.diet_is_strict),
      allergens: user.allergens || [],
      default_budget: user.default_budget || 500,
      preferred_spice: user.preferred_spice ?? 3,
    });
    setInfoForm({
      name: user.name || '',
      email: user.email || '',
      phone: user.phone || '',
    });
  }, [user]);

  // Load real allergen registry from database
  useEffect(() => {
    accountApi
      .getAllergens()
      .then((res) => setAllergenOptions(res.allergens || []))
      .catch(() => setAllergenOptions([]));
  }, []);

  const loadAddresses = useCallback(async () => {
    setAddrLoading(true);
    try {
      const list = await accountApi.listAddresses();
      setAddresses(list);
    } catch {
      /* ignore transient */
    } finally {
      setAddrLoading(false);
    }
  }, []);

  useEffect(() => {
    if (section === 'account') {
      loadAddresses();
    }
  }, [section, loadAddresses]);

  // ---------- Allergen Selection Logic ----------
  const handleSelectNoAllergens = () => {
    setPrefForm((prev) => ({ ...prev, allergens: [] }));
  };

  const handleToggleAllergen = (key) => {
    setPrefForm((prev) => {
      const exists = prev.allergens.includes(key);
      return {
        ...prev,
        allergens: exists ? prev.allergens.filter((a) => a !== key) : [...prev.allergens, key],
      };
    });
  };

  const visibleAllergens = showAllAllergens ? allergenOptions : allergenOptions.slice(0, 5);
  const noAllergensSelected = prefForm.allergens.length === 0;

  // ---------- Save Preferences ----------
  const handleSavePreferences = async (e) => {
    e.preventDefault();
    setPrefErr('');
    setPrefMsg('');
    if (!prefForm.name.trim()) {
      setPrefErr('Customer name is required.');
      return;
    }
    const budget = Number(prefForm.default_budget);
    if (Number.isNaN(budget) || budget <= 0) {
      setPrefErr('Please enter a valid budget in INR.');
      return;
    }
    setPrefBusy(true);
    try {
      const payload = {
        ...prefForm,
        default_budget: budget,
        preferred_spice: Number(prefForm.preferred_spice),
      };
      if (import.meta.env.DEV) {
        console.debug('[LocationTrace] Saving preferences payload', { city: payload.city, address: payload.address, lat: payload.lat, lng: payload.lng });
      }
      const res = await accountApi.savePreferences(payload);
      if (import.meta.env.DEV) {
        console.debug('[LocationTrace] Saved DB user record returned', { city: res.user?.city, address: res.user?.address, lat: res.user?.lat, lng: res.user?.lng });
      }
      onUserUpdated?.(res.user);
      setPrefMsg('Preferences saved! Genie AI and recommendations will use these immediately.');
      onToast?.('Preferences saved!');
    } catch (err) {
      setPrefErr(err.response?.data?.detail || err.message);
    } finally {
      setPrefBusy(false);
    }
  };

  // ---------- Account Info Update + Verification ----------
  const handleSaveAccountInfo = async (e) => {
    e.preventDefault();
    setInfoErr('');
    setInfoBusy(true);
    try {
      const res = await accountApi.updateProfile(infoForm);
      onUserUpdated?.(res.user);
      if (res.verification_required && res.verifications?.length) {
        setPendingVerifs(res.verifications);
        onToast?.('Verification required to complete email/mobile update.');
      } else {
        setPendingVerifs([]);
        setEditingInfo(false);
        onToast?.('Account information updated!');
      }
    } catch (err) {
      setInfoErr(err.response?.data?.detail || err.message);
    } finally {
      setInfoBusy(false);
    }
  };

  const handleVerifyOtp = async (channel) => {
    const code = (otpInputs[channel] || '').trim();
    if (!code) return;
    setInfoErr('');
    try {
      const res = await accountApi.verifyContact(channel, code);
      onUserUpdated?.(res.user);
      setPendingVerifs((prev) => prev.filter((v) => v.channel !== channel));
      setOtpInputs((prev) => ({ ...prev, [channel]: '' }));
      onToast?.(`${channel === 'email' ? 'Email' : 'Mobile number'} verified and updated!`);
      if (pendingVerifs.length <= 1) setEditingInfo(false);
    } catch (err) {
      setInfoErr(err.response?.data?.detail || 'Invalid verification code.');
    }
  };

  // ---------- Address CRUD ----------
  const openAddAddress = () => {
    setEditingAddrId(null);
    setAddrForm({
      label: 'Home',
      recipient_name: user?.name || '',
      mobile_number: user?.phone || '',
      complete_address: '',
      city: user?.city || 'Bengaluru',
      state: '',
      postal_code: '',
      lat: user?.lat ?? 12.9716,
      lng: user?.lng ?? 77.5946,
      is_default: addresses.length === 0,
    });
    setAddrModalOpen(true);
  };

  const openEditAddress = (addr) => {
    setEditingAddrId(addr.id);
    setAddrForm({
      label: addr.label,
      recipient_name: addr.recipient_name,
      mobile_number: addr.mobile_number || '',
      complete_address: addr.complete_address,
      city: addr.city,
      state: addr.state || '',
      postal_code: addr.postal_code || '',
      lat: addr.lat ?? user?.lat ?? 12.9716,
      lng: addr.lng ?? user?.lng ?? 77.5946,
      is_default: Boolean(addr.is_default),
    });
    setAddrModalOpen(true);
  };

  const handleSaveAddress = async (e) => {
    e.preventDefault();
    setAddrBusy(true);
    try {
      if (editingAddrId) {
        await accountApi.updateAddress(editingAddrId, addrForm);
        onToast?.('Address updated!');
      } else {
        await accountApi.createAddress(addrForm);
        onToast?.('Delivery address added!');
      }
      setAddrModalOpen(false);
      await loadAddresses();
      const refreshed = await authApi.me();
      onUserUpdated?.(refreshed);
    } catch (err) {
      onToast?.(err.response?.data?.detail || 'Could not save address.', 'error');
    } finally {
      setAddrBusy(false);
    }
  };

  const handleSetDefault = async (addrId) => {
    try {
      await accountApi.setDefaultAddress(addrId);
      await loadAddresses();
      const refreshed = await authApi.me();
      onUserUpdated?.(refreshed);
      onToast?.('Default delivery address updated!');
    } catch (err) {
      onToast?.(err.response?.data?.detail || 'Could not update default address.', 'error');
    }
  };

  const handleDeleteAddress = async (addrId) => {
    try {
      await accountApi.deleteAddress(addrId);
      setDeleteConfirmId(null);
      await loadAddresses();
      const refreshed = await authApi.me();
      onUserUpdated?.(refreshed);
      onToast?.('Delivery address deleted.');
    } catch (err) {
      onToast?.(err.response?.data?.detail || 'Could not delete address.', 'error');
    }
  };

  // ---------- Log Out ----------
  const handleLogout = async () => {
    await onLogout?.();
  };

  return (
    <div className="mx-auto max-w-7xl pb-16">
      <div className="flex flex-col lg:flex-row gap-6 items-start">
        {/* Shared Sticky Sidebar — no duplicate top tab bar */}
        <ProfileSidebar
          user={user}
          section={section}
          setSection={setSection}
          onUserUpdated={onUserUpdated}
          onLogout={handleLogout}
          onToast={onToast}
        />

        {/* Main Content Area */}
        <div className="w-full min-w-0 flex-1 space-y-6">
          {/* ============ PREFERENCES PAGE ============ */}
          {section === 'preferences' && (
            <form onSubmit={handleSavePreferences} className="space-y-6">
              <div>
                <h1 className="font-display text-3xl font-bold text-forest-950">Preferences</h1>
                <p className="text-sm text-forest-800/75">
                  Customize how Twiggy Genie understands your tastes, budget, location, and allergy safety.
                </p>
              </div>

              {prefErr && (
                <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800">
                  {prefErr}
                </div>
              )}
              {prefMsg && (
                <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800 flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0" /> {prefMsg}
                </div>
              )}

              {/* Section A: Personal Information */}
              <section className="glass-panel rounded-[2rem] p-6 space-y-4">
                <h2 className="font-display text-xl font-bold text-forest-950">Personal Information</h2>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="text-xs font-semibold text-forest-900">Customer Name</label>
                    <input
                      required
                      value={prefForm.name}
                      onChange={(e) => setPrefForm({ ...prefForm, name: e.target.value })}
                      className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none focus:border-forest-700"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-semibold text-forest-900">City</label>
                    <select
                      value={prefForm.city}
                      onChange={(e) => setPrefForm({ ...prefForm, city: e.target.value })}
                      className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none focus:border-forest-700"
                    >
                      {prefForm.city && !CITIES.includes(prefForm.city) && (
                        <option value={prefForm.city}>{prefForm.city}</option>
                      )}
                      {CITIES.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </div>
                </div>

                <div>
                  <label className="text-xs font-semibold text-forest-900">Delivery Address</label>
                  <div className="mt-1 flex gap-2">
                    <input
                      value={prefForm.address}
                      onChange={(e) => setPrefForm({ ...prefForm, address: e.target.value })}
                      placeholder="Enter delivery address or pick on map"
                      className="flex-1 min-w-0 rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none focus:border-forest-700"
                    />
                    <button
                      type="button"
                      onClick={() => setPrefMapOpen(true)}
                      title="Pick location on interactive map"
                      aria-label="Pick location on interactive map"
                      className="shrink-0 inline-flex items-center gap-1.5 rounded-2xl bg-forest-800 px-4 py-2.5 text-xs font-semibold text-limeaccent-300 shadow-card hover:bg-forest-900 transition"
                    >
                      <MapPin className="h-4 w-4" />
                      <span className="hidden sm:inline">Pick on Map</span>
                    </button>
                  </div>
                  <p className="mt-1 text-[11px] text-forest-800/65 font-mono">
                    Saved coords:{' '}
                    {prefForm.lat != null && prefForm.lng != null
                      ? `${Number(prefForm.lat).toFixed(6)}, ${Number(prefForm.lng).toFixed(6)}`
                      : 'Not set yet'}
                  </p>
                </div>
              </section>

              {/* Section B: Food Preferences */}
              <section className="glass-panel rounded-[2rem] p-6 space-y-5">
                <h2 className="font-display text-xl font-bold text-forest-950">Food Preferences</h2>
                <div className="grid gap-5 sm:grid-cols-3">
                  <div>
                    <label className="text-xs font-semibold text-forest-900">Dietary Preference</label>
                    <select
                      value={prefForm.diet}
                      onChange={(e) => setPrefForm({ ...prefForm, diet: e.target.value })}
                      className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2.5 text-sm outline-none focus:border-forest-700"
                    >
                      <option value="veg">Vegetarian</option>
                      <option value="jain">Jain</option>
                      <option value="egg">Eggetarian</option>
                      <option value="nonveg">Non-Vegetarian</option>
                    </select>
                    <p className="mt-1 text-[11px] text-forest-800/65">
                      Guides AI food ranking. Note: Vegan is not explicitly tagged in the catalog.
                    </p>
                    <label className="mt-2 inline-flex items-center gap-2 text-[11px] font-medium text-forest-900 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={prefForm.diet_is_strict}
                        onChange={(e) => setPrefForm({ ...prefForm, diet_is_strict: e.target.checked })}
                        className="accent-forest-800 rounded"
                      />
                      Enforce as strict restriction
                    </label>
                  </div>

                  <div>
                    <label className="text-xs font-semibold text-forest-900">Default Budget (INR)</label>
                    <div className="relative mt-1">
                      <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-sm font-bold text-forest-700">₹</span>
                      <input
                        type="number"
                        min="50"
                        max="100000"
                        step="10"
                        value={prefForm.default_budget}
                        onChange={(e) => setPrefForm({ ...prefForm, default_budget: e.target.value })}
                        className="w-full rounded-2xl border border-forest-900/15 bg-white pl-8 pr-4 py-2.5 text-sm outline-none focus:border-forest-700"
                      />
                    </div>
                    <p className="mt-1 text-[11px] text-forest-800/65">
                      Formatted: ₹{Number(prefForm.default_budget || 0).toLocaleString('en-IN')} per order target.
                    </p>
                  </div>

                  <div>
                    <label className="text-xs font-semibold text-forest-900">
                      Preferred Spice Level ({prefForm.preferred_spice}/5)
                    </label>
                    <input
                      type="range"
                      min="1"
                      max="5"
                      value={prefForm.preferred_spice}
                      onChange={(e) => setPrefForm({ ...prefForm, preferred_spice: Number(e.target.value) })}
                      className="mt-3 w-full accent-forest-800"
                    />
                    <p className="mt-1 text-[11px] font-medium text-forest-800/75">
                      {SPICE_DESC[Number(prefForm.preferred_spice)] || ''}
                    </p>
                  </div>
                </div>
              </section>

              {/* Section C: Allergens to Avoid (dynamic from DB) */}
              <section className="glass-panel rounded-[2rem] p-6 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="h-5 w-5 text-emerald-700" />
                      <h2 className="font-display text-xl font-bold text-forest-950">Allergens to Avoid</h2>
                    </div>
                    <p className="mt-1 text-xs text-forest-800/75">
                      Loaded dynamically from the restaurant catalog. Peanut and Tree Nut are tracked separately.
                      When restrictions are active, dishes with unknown allergen data are excluded from automatic recommendations and blocked from ordering.
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  {/* First option: No Allergens */}
                  <button
                    type="button"
                    onClick={handleSelectNoAllergens}
                    className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold border transition ${
                      noAllergensSelected
                        ? 'bg-forest-800 text-limeaccent-300 border-forest-800 shadow-sm'
                        : 'bg-white text-forest-900 border-forest-900/15 hover:border-forest-800'
                    }`}
                  >
                    {noAllergensSelected && <Check className="h-3.5 w-3.5" />}
                    No Allergens
                  </button>

                  {visibleAllergens.map((a) => {
                    const active = prefForm.allergens.includes(a.key);
                    return (
                      <button
                        type="button"
                        key={a.key}
                        onClick={() => handleToggleAllergen(a.key)}
                        className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold border transition ${
                          active
                            ? 'bg-rose-600 text-white border-rose-600 shadow-sm'
                            : 'bg-white text-forest-900 border-forest-900/15 hover:border-rose-400'
                        }`}
                      >
                        {active && <Check className="h-3.5 w-3.5" />}
                        {a.label}
                        <span className={`text-[10px] ${active ? 'text-rose-100' : 'text-forest-800/50'}`}>
                          ({a.dish_count})
                        </span>
                      </button>
                    );
                  })}
                </div>

                {allergenOptions.length > 5 && (
                  <button
                    type="button"
                    onClick={() => setShowAllAllergens((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-forest-800 hover:text-forest-950"
                  >
                    {showAllAllergens ? (
                      <>
                        <ChevronUp className="h-4 w-4" /> Show Less
                      </>
                    ) : (
                      <>
                        <ChevronDown className="h-4 w-4" /> Show All Allergens ({allergenOptions.length})
                      </>
                    )}
                  </button>
                )}
              </section>

              {/* Section D: Save Preferences */}
              <div className="flex flex-wrap items-center gap-3">
                <button type="submit" disabled={prefBusy} className="btn-primary !px-7 !py-3">
                  {prefBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                  {prefBusy ? 'Saving Preferences…' : 'Save Preferences'}
                </button>
              </div>
            </form>
          )}

          {/* ============ MY ACCOUNT PAGE ============ */}
          {section === 'account' && (
            <div className="space-y-6">
              <div>
                <h1 className="font-display text-3xl font-bold text-forest-950">My Account</h1>
                <p className="text-sm text-forest-800/75">
                  Manage your account profile, saved delivery addresses, and actual food spending.
                </p>
              </div>

              {/* Section A: Account Information */}
              <section className="glass-panel rounded-[2rem] p-6 space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-display text-xl font-bold text-forest-950">Account Information</h2>
                  {!editingInfo && (
                    <button
                      type="button"
                      onClick={() => {
                        setEditingInfo(true);
                        setInfoErr('');
                      }}
                      className="btn-ghost !py-1.5 !px-3.5 !text-xs"
                    >
                      <Edit3 className="h-3.5 w-3.5" /> Edit
                    </button>
                  )}
                </div>

                {infoErr && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                    {infoErr}
                  </div>
                )}

                {!editingInfo ? (
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 text-xs">
                    <div className="rounded-2xl bg-cream-100/80 p-3.5">
                      <div className="text-[10px] font-semibold uppercase text-forest-800/65">Full Name</div>
                      <div className="mt-1 text-sm font-bold text-forest-950">{user?.name}</div>
                    </div>
                    <div className="rounded-2xl bg-cream-100/80 p-3.5">
                      <div className="text-[10px] font-semibold uppercase text-forest-800/65">Email Address</div>
                      <div className="mt-1 text-sm font-bold text-forest-950 break-all">{user?.email}</div>
                    </div>
                    <div className="rounded-2xl bg-cream-100/80 p-3.5">
                      <div className="text-[10px] font-semibold uppercase text-forest-800/65">Mobile Number</div>
                      <div className="mt-1 text-sm font-bold text-forest-950">
                        {user?.phone || <span className="italic font-normal text-forest-800/55">Not added</span>}
                      </div>
                    </div>
                    <div className="rounded-2xl bg-cream-100/80 p-3.5">
                      <div className="text-[10px] font-semibold uppercase text-forest-800/65">Verification Status</div>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${user?.email_verified ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>
                          Email: {user?.email_verified ? 'Verified' : 'Pending'}
                        </span>
                        <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${user?.phone_verified ? 'bg-emerald-100 text-emerald-800' : 'bg-cream-200 text-forest-800'}`}>
                          Mobile: {user?.phone_verified ? 'Verified' : 'Unverified'}
                        </span>
                      </div>
                    </div>
                    <div className="rounded-2xl bg-cream-100/80 p-3.5">
                      <div className="text-[10px] font-semibold uppercase text-forest-800/65">Member Since</div>
                      <div className="mt-1 text-sm font-bold text-forest-950">
                        {user?.member_since
                          ? new Date(user.member_since).toLocaleDateString('en-IN', {
                              day: '2-digit',
                              month: 'long',
                              year: 'numeric',
                            })
                          : '—'}
                      </div>
                    </div>
                  </div>
                ) : (
                  <form onSubmit={handleSaveAccountInfo} className="space-y-4">
                    <div className="grid gap-3 sm:grid-cols-3">
                      <div>
                        <label className="text-xs font-semibold text-forest-900">Full Name</label>
                        <input
                          required
                          value={infoForm.name}
                          onChange={(e) => setInfoForm({ ...infoForm, name: e.target.value })}
                          className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-semibold text-forest-900">Email Address</label>
                        <input
                          type="email"
                          required
                          value={infoForm.email}
                          onChange={(e) => setInfoForm({ ...infoForm, email: e.target.value })}
                          className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
                        />
                      </div>
                      <div>
                        <label className="text-xs font-semibold text-forest-900">Mobile Number</label>
                        <input
                          value={infoForm.phone}
                          onChange={(e) => setInfoForm({ ...infoForm, phone: e.target.value })}
                          placeholder="+91 98765 43210"
                          className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 text-xs outline-none"
                        />
                      </div>
                    </div>

                    {pendingVerifs.map((v) => (
                      <div key={v.channel} className="rounded-2xl border border-amber-200 bg-amber-50 p-3.5 space-y-2 text-xs">
                        <div className="font-semibold text-amber-950">
                          Verify {v.channel} change to <strong>{v.target}</strong>
                        </div>
                        {v.local_verification_code && (
                          <div className="text-[11px] text-amber-900">
                            Local dev verification code: <code className="font-bold">{v.local_verification_code}</code>
                          </div>
                        )}
                        <div className="flex gap-2">
                          <input
                            placeholder="6-digit code"
                            value={otpInputs[v.channel] || ''}
                            onChange={(e) => setOtpInputs((prev) => ({ ...prev, [v.channel]: e.target.value }))}
                            className="w-40 rounded-full border border-amber-300 bg-white px-3 py-1.5 text-xs outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => handleVerifyOtp(v.channel)}
                            className="btn-primary !py-1.5 !px-4 !text-xs"
                          >
                            Verify &amp; Apply
                          </button>
                        </div>
                      </div>
                    ))}

                    <div className="flex gap-2">
                      <button type="submit" disabled={infoBusy} className="btn-primary !text-xs">
                        {infoBusy ? 'Saving…' : 'Save Changes'}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingInfo(false);
                          setPendingVerifs([]);
                          setInfoErr('');
                        }}
                        className="btn-ghost !text-xs"
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
              </section>

              {/* Section B: Delivery Addresses */}
              <section className="glass-panel rounded-[2rem] p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="font-display text-xl font-bold text-forest-950">Delivery Addresses</h2>
                    <p className="text-xs text-forest-800/70">Save Home, Office, or Other addresses with pinned coordinates.</p>
                  </div>
                  <button type="button" onClick={openAddAddress} className="btn-primary !py-2 !px-4 !text-xs">
                    <Plus className="h-3.5 w-3.5" /> Add Address
                  </button>
                </div>

                {addrLoading ? (
                  <div className="py-6 text-center text-xs text-forest-800/65">Loading addresses…</div>
                ) : addresses.length === 0 ? (
                  <div className="rounded-2xl border border-dashed border-forest-900/20 bg-white/70 p-6 text-center text-xs text-forest-800/70">
                    No saved delivery addresses yet. Add your first address to speed up ordering.
                  </div>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2">
                    {addresses.map((addr) => (
                      <div
                        key={addr.id}
                        className={`rounded-2xl border p-4 space-y-2 transition ${
                          addr.is_default
                            ? 'border-forest-800 bg-white shadow-card'
                            : 'border-forest-900/10 bg-white/85'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <span className="inline-flex items-center gap-1 rounded-full bg-cream-200 px-2.5 py-0.5 text-[11px] font-bold text-forest-950">
                              <AddressLabelIcon label={addr.label} /> {addr.label}
                            </span>
                            {addr.is_default && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-limeaccent-300/70 px-2 py-0.5 text-[10px] font-bold text-forest-950">
                                <Star className="h-3 w-3 fill-forest-950" /> Default
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => openEditAddress(addr)}
                              aria-label="Edit address"
                              className="rounded-full p-1.5 text-forest-800 hover:bg-cream-200"
                            >
                              <Edit3 className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeleteConfirmId(addr.id)}
                              aria-label="Delete address"
                              className="rounded-full p-1.5 text-rose-700 hover:bg-rose-100"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>

                        <div className="text-xs space-y-0.5">
                          <div className="font-bold text-forest-950">
                            {addr.recipient_name}
                            {addr.mobile_number ? ` • ${addr.mobile_number}` : ''}
                          </div>
                          <div className="text-forest-800/80 break-words">{addr.complete_address}</div>
                          <div className="text-forest-800/70">
                            {addr.city}
                            {addr.state ? `, ${addr.state}` : ''}
                            {addr.postal_code ? ` — ${addr.postal_code}` : ''}
                          </div>
                        </div>

                        {!addr.is_default && (
                          <button
                            type="button"
                            onClick={() => handleSetDefault(addr.id)}
                            className="text-[11px] font-semibold text-forest-800 underline hover:text-forest-950"
                          >
                            Set as Default
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* Section C: My Food Spending Analytics */}
              <FoodSpendingSection onViewAllOrders={onGoToOrders} onToast={onToast} />
            </div>
          )}

          {/* ============ SECURITY PAGE ============ */}
          {section === 'security' && (
            <AccountSecurityPanel
              user={user}
              onAuthChanged={onAuthChanged}
              onToast={onToast}
            />
          )}
        </div>
      </div>

      {/* Preferences Map Location Picker */}
      <MapLocationPicker
        open={prefMapOpen}
        initialLat={prefForm.lat}
        initialLng={prefForm.lng}
        initialAddress={prefForm.address}
        initialCity={prefForm.city}
        savedDbLocation={{ city: user?.city, address: user?.address, lat: user?.lat, lng: user?.lng }}
        onClose={() => setPrefMapOpen(false)}
        onConfirm={(loc) => {
          // Keep exact city + coordinates from the SAME map selection (never mix sources!)
          setPrefForm((prev) => ({
            ...prev,
            address: loc.address,
            city: loc.city || prev.city,
            lat: loc.lat,
            lng: loc.lng,
          }));
          setPrefMapOpen(false);
          onToast?.('Location selected! Click Save Preferences to persist it.');
        }}
      />

      {/* Add / Edit Delivery Address Modal */}
      {addrModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-forest-950/60 backdrop-blur-sm p-0 sm:p-4"
          onClick={() => setAddrModalOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full sm:max-w-lg max-h-[90vh] overflow-y-auto rounded-t-[2rem] sm:rounded-[2rem] bg-cream-50 p-6 shadow-lift space-y-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-display text-xl font-bold text-forest-950">
                {editingAddrId ? 'Edit Delivery Address' : 'Add Delivery Address'}
              </h3>
              <button
                type="button"
                onClick={() => setAddrModalOpen(false)}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-cream-200 text-forest-900"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSaveAddress} className="space-y-3 text-xs">
              <div className="flex gap-2">
                {['Home', 'Office', 'Other'].map((lbl) => (
                  <button
                    type="button"
                    key={lbl}
                    onClick={() => setAddrForm({ ...addrForm, label: lbl })}
                    className={`inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 font-semibold border ${
                      addrForm.label === lbl
                        ? 'bg-forest-800 text-cream-50 border-forest-800'
                        : 'bg-white text-forest-900 border-forest-900/15'
                    }`}
                  >
                    <AddressLabelIcon label={lbl} /> {lbl}
                  </button>
                ))}
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="font-semibold text-forest-900">Recipient Name</label>
                  <input
                    required
                    value={addrForm.recipient_name}
                    onChange={(e) => setAddrForm({ ...addrForm, recipient_name: e.target.value })}
                    className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 outline-none"
                  />
                </div>
                <div>
                  <label className="font-semibold text-forest-900">Mobile Number</label>
                  <input
                    value={addrForm.mobile_number}
                    onChange={(e) => setAddrForm({ ...addrForm, mobile_number: e.target.value })}
                    placeholder="+91 98765 43210"
                    className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 outline-none"
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between">
                  <label className="font-semibold text-forest-900">Complete Address</label>
                  <button
                    type="button"
                    onClick={() => setAddrMapOpen(true)}
                    className="inline-flex items-center gap-1 text-[11px] font-semibold text-forest-800 underline"
                  >
                    <MapPin className="h-3 w-3" /> Pick on Map
                  </button>
                </div>
                <textarea
                  required
                  rows={2}
                  value={addrForm.complete_address}
                  onChange={(e) => setAddrForm({ ...addrForm, complete_address: e.target.value })}
                  className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3.5 py-2 outline-none"
                />
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="font-semibold text-forest-900">City</label>
                  <input
                    required
                    value={addrForm.city}
                    onChange={(e) => setAddrForm({ ...addrForm, city: e.target.value })}
                    className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3 py-2 outline-none"
                  />
                </div>
                <div>
                  <label className="font-semibold text-forest-900">State</label>
                  <input
                    value={addrForm.state}
                    onChange={(e) => setAddrForm({ ...addrForm, state: e.target.value })}
                    className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3 py-2 outline-none"
                  />
                </div>
                <div>
                  <label className="font-semibold text-forest-900">Postal Code</label>
                  <input
                    value={addrForm.postal_code}
                    onChange={(e) => setAddrForm({ ...addrForm, postal_code: e.target.value })}
                    className="mt-1 w-full rounded-2xl border border-forest-900/15 bg-white px-3 py-2 outline-none"
                  />
                </div>
              </div>

              <label className="inline-flex items-center gap-2 font-semibold text-forest-900 cursor-pointer">
                <input
                  type="checkbox"
                  checked={addrForm.is_default}
                  onChange={(e) => setAddrForm({ ...addrForm, is_default: e.target.checked })}
                  className="accent-forest-800"
                />
                Set as default delivery address
              </label>

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setAddrModalOpen(false)} className="btn-ghost !text-xs">
                  Cancel
                </button>
                <button type="submit" disabled={addrBusy} className="btn-primary !text-xs">
                  {addrBusy ? 'Saving…' : 'Save Address'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Address Form Map Picker */}
      <MapLocationPicker
        open={addrMapOpen}
        initialLat={addrForm.lat}
        initialLng={addrForm.lng}
        initialAddress={addrForm.complete_address}
        initialCity={addrForm.city}
        onClose={() => setAddrMapOpen(false)}
        onConfirm={(loc) => {
          setAddrForm((prev) => ({
            ...prev,
            complete_address: loc.address,
            city: loc.city || prev.city,
            state: loc.state || prev.state,
            postal_code: loc.postal_code || prev.postal_code,
            lat: loc.lat,
            lng: loc.lng,
          }));
          setAddrMapOpen(false);
        }}
      />

      {/* Delete Confirmation Modal */}
      {deleteConfirmId && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4"
          onClick={() => setDeleteConfirmId(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-sm rounded-3xl bg-white p-6 shadow-lift space-y-4 text-center"
          >
            <h3 className="font-display text-lg font-bold text-forest-950">Delete Address?</h3>
            <p className="text-xs text-forest-800/75">
              Are you sure you want to remove this saved delivery address? This action cannot be undone.
            </p>
            <div className="flex justify-center gap-2">
              <button type="button" onClick={() => setDeleteConfirmId(null)} className="btn-ghost !text-xs">
                Cancel
              </button>
              <button
                type="button"
                onClick={() => handleDeleteAddress(deleteConfirmId)}
                className="rounded-full bg-rose-600 px-5 py-2 text-xs font-semibold text-white hover:bg-rose-700 transition"
              >
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
