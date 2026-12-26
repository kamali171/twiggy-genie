import React, { useEffect, useState } from 'react';
import { ArrowLeft, Clock, Info, MapPin, RotateCcw, Search, ShieldAlert, Star } from 'lucide-react';
import { restaurantApi } from '../api/client';
import DishCard from '../components/DishCard';
import GoogleMapEmbed from '../components/GoogleMapEmbed';
import RestaurantArt from '../components/RestaurantArt';
import { CrossContactBadge } from '../components/AllergenBadge';

export default function MenuView({
  restaurantId,
  user,
  onBack,
  onAddToCart,
  onOpenDish,
  repeatIds,
  repeatBusyId,
  onToggleRepeat,
}) {
  const [menuData, setMenuData] = useState(null);
  const [diet, setDiet] = useState('');
  const [minPrice, setMinPrice] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [maxPrep, setMaxPrep] = useState('');
  const [minRating, setMinRating] = useState('');
  const [maxSpice, setMaxSpice] = useState('');
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);

  const loadMenu = async () => {
    setLoading(true);
    try {
      const data = await restaurantApi.menu(restaurantId, {
        diet: diet || undefined,
        min_price: minPrice ? Number(minPrice) : undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        max_prep_minutes: maxPrep ? Number(maxPrep) : undefined,
        min_rating: minRating ? Number(minRating) : undefined,
        max_spice: maxSpice !== '' ? Number(maxSpice) : undefined,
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
  }, [restaurantId, diet, minPrice, maxPrice, maxPrep, minRating, maxSpice]);

  const clearFilters = () => {
    setQuery('');
    setDiet('');
    setMinPrice('');
    setMaxPrice('');
    setMaxPrep('');
    setMinRating('');
    setMaxSpice('');
  };

  if (loading && !menuData) {
    return <div className="py-12 text-center text-sm text-forest-800/70">Loading menu…</div>;
  }

  const r = menuData?.restaurant;
  const locationText = r ? `${r.city}${r.state ? `, ${r.state}` : ''}` : '';

  return (
    <div className="space-y-6 pb-10">
      <button onClick={onBack} className="btn-ghost text-xs">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Discover
      </button>

      {r && (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7 glass-panel rounded-[2rem] p-5 grid gap-5 sm:grid-cols-12 items-center">
            <div className="sm:col-span-5">
              <RestaurantArt
                cuisine={r.cuisine}
                label={r.open_hours}
                imageUrl={r.image_url}
                alt={r.name}
                className="h-44"
              />
            </div>
            <div className="sm:col-span-7 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-full bg-forest-800 px-3 py-0.5 text-xs font-bold text-limeaccent-300">
                  {r.cuisine}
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
              </div>
              <h1 className="font-display text-3xl font-bold text-forest-950">{r.name}</h1>
              <div className="flex flex-wrap items-center gap-3 text-xs text-forest-800/80">
                <span className="inline-flex items-center gap-1 font-medium">
                  <MapPin className="h-3.5 w-3.5 text-emerald-700" /> {locationText}
                </span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" /> {r.open_hours} • ~{r.eta_minutes} min
                </span>
                {r.distance_km != null && <span>{r.distance_km} km away</span>}
              </div>
              {r.description && <p className="text-sm text-forest-800/80">{r.description}</p>}
              <CrossContactBadge status={r.cross_contact_status} info={r.cross_contact_info} />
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
              subtitle={`${locationText}${r.distance_km != null ? ` • ${r.distance_km} km away` : ''}`}
              height="h-44"
              zoom={15}
              userLat={user?.lat}
              userLng={user?.lng}
            />
          </div>
        </div>
      )}

      {/* Restaurant-only Food Search & Filters */}
      <div className="glass-panel rounded-3xl p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-12 items-center">
        <div className="lg:col-span-3 relative">
          <Search className="absolute left-3.5 top-2.5 h-4 w-4 text-forest-700/60" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && loadMenu()}
            placeholder="Search this menu…"
            className="w-full rounded-full border border-forest-900/15 bg-white pl-10 pr-4 py-2 text-xs outline-none"
          />
        </div>
        <select
          value={diet}
          onChange={(e) => setDiet(e.target.value)}
          className="lg:col-span-2 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
        >
          <option value="">All Diets</option>
          <option value="veg">Vegetarian</option>
          <option value="jain">Jain Friendly</option>
          <option value="egg">Eggetarian</option>
          <option value="nonveg">Non-Vegetarian</option>
        </select>
        <input
          type="number"
          min="0"
          placeholder="Min ₹"
          value={minPrice}
          onChange={(e) => setMinPrice(e.target.value)}
          className="lg:col-span-1 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
        />
        <input
          type="number"
          min="0"
          placeholder="Max ₹"
          value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)}
          className="lg:col-span-1 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
        />
        <select
          value={maxSpice}
          onChange={(e) => setMaxSpice(e.target.value)}
          className="lg:col-span-2 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
        >
          <option value="">Any Spice</option>
          <option value="1">Mild (≤ 1/5)</option>
          <option value="3">Medium (≤ 3/5)</option>
          <option value="5">All Spice</option>
        </select>
        <select
          value={maxPrep}
          onChange={(e) => setMaxPrep(e.target.value)}
          className="lg:col-span-1 rounded-full border border-forest-900/15 bg-white px-2.5 py-2 text-xs outline-none"
        >
          <option value="">Prep</option>
          <option value="15">≤15m</option>
          <option value="20">≤20m</option>
          <option value="25">≤25m</option>
        </select>
        <select
          value={minRating}
          onChange={(e) => setMinRating(e.target.value)}
          className="lg:col-span-1 rounded-full border border-forest-900/15 bg-white px-2.5 py-2 text-xs outline-none"
        >
          <option value="">Rating</option>
          <option value="3.5">3.5+</option>
          <option value="4.0">4.0+</option>
          <option value="4.5">4.5+</option>
        </select>
        <div className="lg:col-span-1 flex gap-1.5">
          <button onClick={loadMenu} className="btn-primary !py-2 !px-3 !text-xs flex-1">Go</button>
          <button onClick={clearFilters} title="Clear filters" className="btn-ghost !py-2 !px-2.5 !text-xs">
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {menuData?.allergen_notice && (
        <div className="rounded-2xl bg-cream-200/70 px-4 py-2.5 text-xs text-forest-800 flex items-start gap-2">
          <Info className="h-4 w-4 shrink-0 mt-0.5 text-forest-700" />
          <span>{menuData.allergen_notice}</span>
        </div>
      )}

      <div className="text-xs font-semibold text-forest-800/75">
        Showing {menuData?.dishes?.length || 0} available dish(es) from {r?.name}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {menuData?.dishes?.map((d) => (
          <DishCard
            key={d.id}
            dish={d}
            onAddToCart={onAddToCart}
            onOpenDish={onOpenDish}
            isRepeatSaved={repeatIds?.has(d.id)}
            repeatBusy={repeatBusyId === d.id}
            onToggleRepeat={onToggleRepeat}
            disabled={!r?.is_open}
          />
        ))}
      </div>
      {menuData?.dishes?.length === 0 && (
        <div className="py-10 text-center text-sm text-forest-800/70">
          No dishes match these filters on {r?.name}&apos;s menu.
        </div>
      )}
    </div>
  );
}
