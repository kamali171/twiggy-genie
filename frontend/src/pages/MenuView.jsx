import React, { useEffect, useState } from 'react';
import { ArrowLeft, Clock, Info, ShieldAlert, Star } from 'lucide-react';
import { restaurantApi } from '../api/client';
import DishCard from '../components/DishCard';
import GoogleMapEmbed from '../components/GoogleMapEmbed';
import RestaurantArt from '../components/RestaurantArt';

export default function MenuView({ restaurantId, user, onBack, onAddToCart }) {
  const [menuData, setMenuData] = useState(null);
  const [diet, setDiet] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);

  const loadMenu = async () => {
    setLoading(true);
    try {
      const data = await restaurantApi.menu(restaurantId, {
        diet: diet || undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        exclude_allergens: user?.allergens?.length ? user.allergens.join(',') : undefined,
        q: query || undefined,
      });
      setMenuData(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadMenu();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restaurantId, diet, maxPrice]);

  if (loading && !menuData) {
    return <div className="py-12 text-center text-sm text-forest-800/70">Loading menu…</div>;
  }

  const r = menuData?.restaurant;

  return (
    <div className="space-y-6 pb-10">
      <button onClick={onBack} className="btn-ghost text-xs">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to restaurants
      </button>

      {r && (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7 glass-panel rounded-[2rem] p-5 grid gap-5 sm:grid-cols-12 items-center">
            <div className="sm:col-span-5">
              <RestaurantArt cuisine={r.cuisine} label={r.open_hours} className="h-44" />
            </div>
            <div className="sm:col-span-7 space-y-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-forest-800 px-3 py-0.5 text-xs font-bold text-limeaccent-300">
                  {r.id}
                </span>
                <span
                  className={`rounded-full px-3 py-0.5 text-xs font-semibold ${
                    r.is_open ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'
                  }`}
                >
                  {r.is_open ? 'Open for Orders' : 'Closed — Not Accepting Orders'}
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-cream-200 px-2.5 py-0.5 text-xs font-semibold">
                  <Star className="h-3 w-3 fill-amber-400 text-amber-400" /> {r.rating}
                </span>
                <span className="inline-flex items-center gap-1 text-xs text-forest-800/80">
                  <Clock className="h-3.5 w-3.5" /> ~{r.eta_minutes} min
                </span>
              </div>
              <h1 className="font-display text-3xl font-bold text-forest-950">{r.name}</h1>
              <p className="text-sm text-forest-800/80">{r.description}</p>
              {r.raw_description_flagged && (
                <div className="inline-flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                  Prompt-injection content detected in original catalog description and safely sanitized.
                </div>
              )}
            </div>
          </div>

          <div className="lg:col-span-5">
            <GoogleMapEmbed
              lat={r.lat}
              lng={r.lng}
              label={`${r.name} Location`}
              subtitle={`${r.city} • ${r.distance_km} km away (${r.lat.toFixed(4)}, ${r.lng.toFixed(4)})`}
              height="h-44"
              zoom={15}
              userLat={user?.lat}
              userLng={user?.lng}
            />
          </div>
        </div>
      )}

      {/* Filter Bar */}
      <div className="glass-panel rounded-3xl p-4 flex flex-wrap gap-3 items-center">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && loadMenu()}
          placeholder="Search dish name…"
          className="flex-1 min-w-[180px] rounded-full border border-forest-900/15 bg-white px-4 py-2 text-sm outline-none"
        />
        <select
          value={diet}
          onChange={(e) => setDiet(e.target.value)}
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-2 text-sm outline-none"
        >
          <option value="">All Diets</option>
          <option value="veg">Vegetarian</option>
          <option value="jain">Jain Friendly</option>
          <option value="egg">Eggetarian</option>
        </select>
        <select
          value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)}
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-2 text-sm outline-none"
        >
          <option value="">Any Price</option>
          <option value="200">Under ₹200</option>
          <option value="300">Under ₹300</option>
          <option value="450">Under ₹450</option>
        </select>
        <button onClick={loadMenu} className="btn-primary text-xs">Apply</button>
      </div>

      <div className="rounded-2xl bg-cream-200/70 px-4 py-2.5 text-xs text-forest-800 flex items-start gap-2">
        <Info className="h-4 w-4 shrink-0 mt-0.5 text-forest-700" />
        <span>{menuData?.allergen_notice}</span>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {menuData?.dishes?.map((d) => (
          <DishCard key={d.id} dish={d} onAddToCart={onAddToCart} disabled={!r?.is_open} />
        ))}
      </div>
      {menuData?.dishes?.length === 0 && (
        <div className="py-10 text-center text-sm text-forest-800/70">
          No dishes match these filters on this menu.
        </div>
      )}
    </div>
  );
}
