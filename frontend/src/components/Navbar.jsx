import React from 'react';
import {
  Bot,
  Compass,
  Home,
  PackageCheck,
  Repeat2,
  ShoppingBag,
  Sparkles,
  UsersRound,
} from 'lucide-react';

export default function Navbar({ view, setView, cartCount, repeatCount = 0, user }) {
  const navItems = [
    { id: 'home', label: 'Home', icon: Home },
    { id: 'chat', label: 'AI Genie', icon: Bot },
    { id: 'discover', label: 'Discover', icon: Compass },
    { id: 'groups', label: 'Group Food Share', icon: UsersRound },
    { id: 'recommendations', label: 'For You', icon: Sparkles },
    { id: 'orders', label: 'Track Orders', icon: PackageCheck },
  ];

  return (
    <header className="sticky top-0 z-40 border-b border-forest-900/10 bg-cream-50/85 backdrop-blur-lg">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
        <button
          onClick={() => setView('home')}
          className="flex items-center gap-2.5 text-left group"
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-forest-800 text-limeaccent-400 shadow-card transition group-hover:scale-105">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <div className="font-display text-lg font-bold leading-none text-forest-950">
              Twiggy Genie
            </div>
            <div className="mt-0.5 text-[11px] font-medium text-forest-700/80">
              Your AI Food Companion
            </div>
          </div>
        </button>

        <nav className="hidden items-center gap-1 rounded-full bg-cream-200/70 p-1 lg:flex">
          {navItems.map(({ id, label, icon: Icon }) => {
            const active = view === id || (id === 'discover' && view === 'menu');
            return (
              <button
                key={id}
                onClick={() => setView(id)}
                className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold transition ${
                  active
                    ? 'bg-forest-800 text-cream-50 shadow-sm'
                    : 'text-forest-900/80 hover:bg-white/70 hover:text-forest-950'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2">
          {/* Repeat Foods immediately before Cart */}
          <button
            onClick={() => setView('repeat')}
            className={`relative inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-xs font-semibold transition ${
              view === 'repeat'
                ? 'bg-forest-800 text-limeaccent-300 shadow-sm'
                : 'border border-forest-900/15 bg-white/80 text-forest-900 hover:bg-white'
            }`}
            title="Repeat Foods"
          >
            <Repeat2 className="h-4 w-4" />
            <span className="hidden sm:inline">Repeat Foods</span>
            {repeatCount > 0 && (
              <span
                className={`flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 text-[10px] font-bold ${
                  view === 'repeat'
                    ? 'bg-limeaccent-400 text-forest-950'
                    : 'bg-forest-800/10 text-forest-900'
                }`}
              >
                {repeatCount}
              </span>
            )}
          </button>

          <button
            onClick={() => setView('cart')}
            className={`relative inline-flex items-center gap-2 rounded-full px-3.5 py-2 text-xs font-semibold transition ${
              view === 'cart' || view === 'confirm'
                ? 'bg-limeaccent-400 text-forest-950'
                : 'border border-forest-900/15 bg-white/80 text-forest-900 hover:bg-white'
            }`}
          >
            <ShoppingBag className="h-4 w-4" />
            <span className="hidden sm:inline">Cart</span>
            {cartCount > 0 && (
              <span className="flex h-5 min-w-[20px] items-center justify-center rounded-full bg-forest-800 px-1.5 text-[10px] font-bold text-limeaccent-300">
                {cartCount}
              </span>
            )}
          </button>

          <button
            onClick={() => setView('profile')}
            className={`inline-flex items-center gap-2 rounded-full pl-1.5 pr-3 py-1.5 text-xs font-semibold transition ${
              view === 'profile'
                ? 'bg-forest-800 text-cream-50'
                : 'border border-forest-900/15 bg-white/80 text-forest-900 hover:bg-white'
            }`}
          >
            {user?.profile_photo_url ? (
              <img
                src={user.profile_photo_url}
                alt={user.name || 'Profile'}
                className="h-6 w-6 rounded-full object-cover border border-forest-900/15"
              />
            ) : (
              <span
                className={`flex h-6 w-6 items-center justify-center rounded-full text-[10px] font-bold ${
                  view === 'profile' ? 'bg-limeaccent-400 text-forest-950' : 'bg-forest-800 text-limeaccent-300'
                }`}
              >
                {(user?.name || 'U')
                  .split(' ')
                  .map((p) => p[0])
                  .join('')
                  .slice(0, 2)
                  .toUpperCase()}
              </span>
            )}
            <span className="hidden sm:inline max-w-[90px] truncate">
              {user?.name?.split(' ')[0] || 'Profile'}
            </span>
            {user?.is_demo && (
              <span className="rounded-full bg-limeaccent-400 px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide text-forest-950">
                Demo
              </span>
            )}
          </button>
        </div>
      </div>

      {/* Mobile / tablet navigation strip */}
      <div className="flex gap-1.5 overflow-x-auto px-4 pb-2.5 lg:hidden">
        {navItems.map(({ id, label, icon: Icon }) => {
          const active = view === id;
          return (
            <button
              key={id}
              onClick={() => setView(id)}
              className={`shrink-0 inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-semibold ${
                active ? 'bg-forest-800 text-cream-50' : 'bg-white/75 text-forest-900'
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          );
        })}
        <button
          onClick={() => setView('repeat')}
          className={`shrink-0 inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs font-semibold ${
            view === 'repeat' ? 'bg-forest-800 text-limeaccent-300' : 'bg-white/75 text-forest-900'
          }`}
        >
          <Repeat2 className="h-3.5 w-3.5" />
          Repeat Foods
        </button>
      </div>
    </header>
  );
}
