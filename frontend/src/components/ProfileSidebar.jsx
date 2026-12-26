import React, { useRef, useState } from 'react';
import {
  Camera,
  CheckCircle2,
  Loader2,
  LogOut,
  Menu,
  Shield,
  SlidersHorizontal,
  UserCircle2,
  X,
} from 'lucide-react';
import { accountApi } from '../api/client';

function getInitials(name) {
  return (name || 'U')
    .split(' ')
    .filter(Boolean)
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();
}

export default function ProfileSidebar({
  user,
  section,
  setSection,
  onUserUpdated,
  onLogout,
  onToast,
}) {
  const fileRef = useRef(null);
  const [uploading, setUploading] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const navItems = [
    { id: 'preferences', label: 'Preferences', icon: SlidersHorizontal },
    { id: 'account', label: 'My Account', icon: UserCircle2 },
    { id: 'security', label: 'Security', icon: Shield },
  ];

  const handlePhotoChange = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      onToast?.('Please choose a JPEG, PNG, or WebP image.', 'error');
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      onToast?.('Profile photo must be 5 MB or smaller.', 'error');
      return;
    }
    setUploading(true);
    try {
      const res = await accountApi.uploadPhoto(file);
      onUserUpdated?.(res.user);
      onToast?.('Profile photo updated!');
    } catch (err) {
      onToast?.(err.response?.data?.detail || 'Could not upload photo.', 'error');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  const selectSection = (id) => {
    setSection(id);
    setMobileOpen(false);
  };

  const verified = Boolean(user?.email_verified);

  const sidebarBody = (
    <div className="flex h-full flex-col justify-between gap-6">
      <div className="space-y-6">
        {/* Profile Header */}
        <div className="flex flex-col items-center text-center pt-1">
          <div className="relative group">
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={uploading}
              aria-label="Upload profile photo"
              className="relative flex h-24 w-24 items-center justify-center overflow-hidden rounded-full border-4 border-white bg-forest-800 text-limeaccent-300 shadow-card transition hover:border-limeaccent-300"
            >
              {user?.profile_photo_url ? (
                <img
                  src={user.profile_photo_url}
                  alt={user.name || 'Profile'}
                  className="h-full w-full object-cover"
                />
              ) : (
                <span className="font-display text-2xl font-bold tracking-wide">
                  {getInitials(user?.name)}
                </span>
              )}
              <span className="absolute inset-0 flex items-center justify-center bg-forest-950/55 text-white opacity-0 transition group-hover:opacity-100">
                {uploading ? (
                  <Loader2 className="h-5 w-5 animate-spin" />
                ) : (
                  <Camera className="h-5 w-5" />
                )}
              </span>
            </button>
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              disabled={uploading}
              title="Change profile photo"
              className="absolute bottom-0 right-0 flex h-8 w-8 items-center justify-center rounded-full border-2 border-white bg-forest-800 text-limeaccent-300 shadow-sm hover:bg-forest-900 transition"
            >
              <Camera className="h-3.5 w-3.5" />
            </button>
            <input
              ref={fileRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              onChange={handlePhotoChange}
              className="hidden"
            />
          </div>

          <h2 className="mt-3 font-display text-lg font-bold text-forest-950 break-words max-w-full">
            {user?.name || 'Customer'}
          </h2>
          <p className="text-xs text-forest-800/70 break-all max-w-full">
            {user?.email || '—'}
          </p>
          <span
            className={`mt-2 inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
              verified
                ? 'bg-emerald-100 text-emerald-800'
                : 'bg-amber-100 text-amber-800'
            }`}
          >
            <CheckCircle2 className="h-3 w-3" />
            {verified ? 'Verified Account' : 'Verification Pending'}
          </span>
        </div>

        {/* Sidebar Navigation Items */}
        <nav className="space-y-1.5" aria-label="Account navigation">
          {navItems.map(({ id, label, icon: Icon }) => {
            const active = section === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => selectSection(id)}
                className={`flex w-full items-center gap-3 rounded-2xl px-4 py-3 text-sm font-semibold transition ${
                  active
                    ? 'bg-forest-800 text-cream-50 shadow-card'
                    : 'text-forest-900/80 hover:bg-cream-200/80 hover:text-forest-950'
                }`}
              >
                <Icon className={`h-4 w-4 ${active ? 'text-limeaccent-300' : 'text-forest-700'}`} />
                {label}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Log Out pinned at bottom */}
      <div className="border-t border-forest-900/10 pt-4">
        <button
          type="button"
          onClick={onLogout}
          className="flex w-full items-center justify-center gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm font-semibold text-rose-800 hover:bg-rose-100 transition"
        >
          <LogOut className="h-4 w-4" />
          Log Out
        </button>
      </div>
    </div>
  );

  return (
    <>
      {/* Mobile Sidebar Bar */}
      <div className="flex items-center justify-between rounded-2xl bg-white/90 border border-forest-900/10 px-4 py-3 shadow-card lg:hidden">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-full bg-forest-800 text-limeaccent-300">
            {user?.profile_photo_url ? (
              <img src={user.profile_photo_url} alt={user.name} className="h-full w-full object-cover" />
            ) : (
              <span className="text-xs font-bold">{getInitials(user?.name)}</span>
            )}
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-bold text-forest-950">{user?.name}</div>
            <div className="text-[11px] font-semibold uppercase tracking-wide text-forest-700">
              {navItems.find((i) => i.id === section)?.label}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-full border border-forest-900/15 bg-cream-100 px-3 py-1.5 text-xs font-semibold text-forest-900"
        >
          <Menu className="h-4 w-4" /> Menu
        </button>
      </div>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-50 flex bg-forest-950/60 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileOpen(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative flex h-full w-72 max-w-[85vw] flex-col bg-cream-50 p-5 shadow-lift overflow-y-auto"
          >
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close sidebar menu"
              className="absolute right-3 top-3 flex h-8 w-8 items-center justify-center rounded-full bg-cream-200 text-forest-900"
            >
              <X className="h-4 w-4" />
            </button>
            <div className="mt-4 flex-1">{sidebarBody}</div>
          </div>
        </div>
      )}

      {/* Desktop Sticky Sidebar */}
      <aside className="hidden lg:flex lg:w-72 lg:shrink-0 lg:flex-col lg:sticky lg:top-24 lg:h-[calc(100vh-7.5rem)] glass-panel rounded-[2rem] p-6">
        {sidebarBody}
      </aside>
    </>
  );
}
