import React, { useEffect, useState } from 'react';
import {
  Clock,
  LayoutGrid,
  MapPin,
  RotateCcw,
  Search,
  ShieldAlert,
  Star,
  Store,
  Utensils,
} from 'lucide-react';
import { accountApi, dishApi, restaurantApi } from '../api/client';
import DishCard from '../components/DishCard';
import GoogleMapEmbed from '../components/GoogleMapEmbed';
import RestaurantArt from '../components/RestaurantArt';
import { CrossContactBadge } from '../components/AllergenBadge';

const CITIES = ['All Cities', 'Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const CUISINES = ['All Cuisines', 'South Indian', 'North Indian', 'Chinese', 'Street Food', 'Healthy', 'Seafood', 'Biryani', 'Desserts'];
const PRICE_MIN_LIMIT = 90;
const PRICE_MAX_LIMIT = 710;
const PRICE_STEP = 10;
const REST_PAGE_SIZE = 18;
const DISH_PAGE_SIZE = 24;

function normalizeInitialCity(val) {
  if (!val) return 'All Cities';
  const match = CITIES.find((c) => c.toLowerCase() === String(val).trim().toLowerCase());
  return match || 'All Cities';
}

export default function RestaurantsView({
  defaultCity,
  user,
  onOpenMenu,
  onAddToCart,
  onOpenDish,
  repeatIds,
  repeatBusyId,
  onToggleRepeat,
}) {
  // Primary Discover Mode: Restaurants (default) | Food & Dishes
  const [mode, setMode] = useState('restaurants');

  // Shared lookup lists (actual DB data)
  const [allRestaurantsMeta, setAllRestaurantsMeta] = useState([]);
  const [allergenOptions, setAllergenOptions] = useState([]);

  // ---------- RESTAURANT DISCOVERY STATE ----------
  const [rQuery, setRQuery] = useState('');
  const [rCity, setRCity] = useState(() => normalizeInitialCity(defaultCity));
  const [rCuisine, setRCuisine] = useState('All Cuisines');
  const [rMinRating, setRMinRating] = useState('');
  const [rMaxDist, setRMaxDist] = useState('');
  const [rOnlyOpen, setROnlyOpen] = useState(false);
  const [rSortBy, setRSortBy] = useState('rating');
  const [rViewMode, setRViewMode] = useState('grid'); // grid | map
  const [restaurants, setRestaurants] = useState([]);
  const [rOffset, setROffset] = useState(0);
  const [rHasMore, setRHasMore] = useState(false);
  const [selectedRest, setSelectedRest] = useState(null);
  const [rLoading, setRLoading] = useState(true);
  const [rError, setRError] = useState('');

  // ---------- FOOD / DISH DISCOVERY STATE ----------
  const [dQuery, setDQuery] = useState('');
  const [dRestId, setDRestId] = useState('');
  const [dCity, setDCity] = useState(() => normalizeInitialCity(defaultCity));
  const [dDiet, setDDiet] = useState('');
  const [dCuisine, setDCuisine] = useState('All Cuisines');
  const [dPriceMode, setDPriceMode] = useState('between'); // between | below | above | exact
  const [dMinPrice, setDMinPrice] = useState(PRICE_MIN_LIMIT);
  const [dMaxPrice, setDMaxPrice] = useState(PRICE_MAX_LIMIT);
  const [dExactPrice, setDExactPrice] = useState('');
  const [dAppliedPrice, setDAppliedPrice] = useState({ min: PRICE_MIN_LIMIT, max: PRICE_MAX_LIMIT });
  const [dMaxSpice, setDMaxSpice] = useState('');
  const [dMaxPrep, setDMaxPrep] = useState('');
  const [dMinRating, setDMinRating] = useState('');
  const [dExcludeAllergens, setDExcludeAllergens] = useState(user?.allergens || []);
  const [dishes, setDishes] = useState([]);
  const [dOffset, setDOffset] = useState(0);
  const [dHasMore, setDHasMore] = useState(false);
  const [dLoading, setDLoading] = useState(false);
  const [dError, setDError] = useState('');

  const hasUserCoords = user?.lat != null && user?.lng != null;

  useEffect(() => {
    setRCity((prev) => (CITIES.includes(prev) ? prev : normalizeInitialCity(defaultCity)));
    setDCity((prev) => (CITIES.includes(prev) ? prev : normalizeInitialCity(defaultCity)));
  }, [defaultCity]);

  useEffect(() => {
    setDExcludeAllergens(user?.allergens || []);
  }, [user?.allergens]);

  useEffect(() => {
    accountApi.getAllergens().then((res) => setAllergenOptions(res.allergens || [])).catch(() => {});
  }, []);

  // Lazy-load full restaurant dropdown only when switching to Food & Dishes (avoids duplicate mount fetch)
  useEffect(() => {
    if (mode === 'dishes' && allRestaurantsMeta.length === 0) {
      restaurantApi.search({ limit: 120 }).then(setAllRestaurantsMeta).catch(() => {});
    }
  }, [mode, allRestaurantsMeta.length]);

  // Debounce price slider
  useEffect(() => {
    const t = setTimeout(() => {
      setDAppliedPrice({ min: dMinPrice, max: dMaxPrice });
    }, 220);
    return () => clearTimeout(t);
  }, [dMinPrice, dMaxPrice]);

  // ---------- FETCH RESTAURANTS ----------
  const fetchRestaurants = async (append = false, nextOffset = 0) => {
    setRLoading(true);
    setRError('');
    try {
      const data = await restaurantApi.search({
        q: rQuery || undefined,
        city: rCity === 'All Cities' ? undefined : rCity,
        cuisine: rCuisine === 'All Cuisines' ? undefined : rCuisine,
        min_rating: rMinRating ? Number(rMinRating) : undefined,
        max_distance_km: rMaxDist ? Number(rMaxDist) : undefined,
        only_open: rOnlyOpen,
        sort_by: rSortBy,
        limit: REST_PAGE_SIZE,
        offset: nextOffset,
      });
      setRestaurants((prev) => (append ? [...prev, ...data] : data));
      setROffset(nextOffset + data.length);
      setRHasMore(data.length === REST_PAGE_SIZE);
      if (!append) setSelectedRest(data[0] || null);
    } catch (err) {
      if (!append) setRestaurants([]);
      setRError(err.response?.data?.detail || 'Could not load restaurants.');
    } finally {
      setRLoading(false);
    }
  };

  useEffect(() => {
    if (mode === 'restaurants') {
      fetchRestaurants(false, 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, rCity, rCuisine, rMinRating, rMaxDist, rOnlyOpen, rSortBy, user?.allergens?.join(','), user?.lat, user?.lng]);

  // ---------- FETCH DISHES ----------
  const fetchDishes = async (append = false, nextOffset = 0) => {
    setDLoading(true);
    setDError('');
    const params = {
      q: dQuery || undefined,
      restaurant_id: dRestId || undefined,
      city: dCity === 'All Cities' ? undefined : dCity,
      cuisine: dCuisine === 'All Cuisines' ? undefined : dCuisine,
      diet: dDiet || undefined,
      exclude_allergens: dExcludeAllergens.join(','),
      max_spice: dMaxSpice !== '' ? Number(dMaxSpice) : undefined,
      max_prep_minutes: dMaxPrep ? Number(dMaxPrep) : undefined,
      min_rating: dMinRating ? Number(dMinRating) : undefined,
      only_open: false,
      limit: DISH_PAGE_SIZE,
      offset: nextOffset,
    };
    if (dPriceMode === 'between') {
      if (dAppliedPrice.min > PRICE_MIN_LIMIT) params.min_price = dAppliedPrice.min;
      if (dAppliedPrice.max < PRICE_MAX_LIMIT) params.max_price = dAppliedPrice.max;
    } else if (dPriceMode === 'below' && dMaxPrice < PRICE_MAX_LIMIT) {
      params.max_price = dAppliedPrice.max;
    } else if (dPriceMode === 'above' && dMinPrice > PRICE_MIN_LIMIT) {
      params.min_price = dAppliedPrice.min;
    } else if (dPriceMode === 'exact' && dExactPrice) {
      params.exact_price = Number(dExactPrice);
    }

    try {
      const data = await dishApi.search(params);
      setDishes((prev) => (append ? [...prev, ...data] : data));
      setDOffset(nextOffset + data.length);
      setDHasMore(data.length === DISH_PAGE_SIZE);
    } catch (err) {
      if (!append) setDishes([]);
      setDError(err.response?.data?.detail || 'Could not load dishes.');
    } finally {
      setDLoading(false);
    }
  };

  useEffect(() => {
    if (mode === 'dishes') {
      fetchDishes(false, 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    mode,
    dRestId,
    dCity,
    dCuisine,
    dDiet,
    dPriceMode,
    dAppliedPrice.min,
    dAppliedPrice.max,
    dExactPrice,
    dMaxSpice,
    dMaxPrep,
    dMinRating,
    dExcludeAllergens.join(','),
  ]);

  const clearRestaurantFilters = () => {
    setRQuery('');
    setRCity('All Cities');
    setRCuisine('All Cuisines');
    setRMinRating('');
    setRMaxDist('');
    setROnlyOpen(false);
    setRSortBy('rating');
  };

  const clearDishFilters = () => {
    setDQuery('');
    setDRestId('');
    setDCity('All Cities');
    setDDiet('');
    setDCuisine('All Cuisines');
    setDPriceMode('between');
    setDMinPrice(PRICE_MIN_LIMIT);
    setDMaxPrice(PRICE_MAX_LIMIT);
    setDExactPrice('');
    setDAppliedPrice({ min: PRICE_MIN_LIMIT, max: PRICE_MAX_LIMIT });
    setDMaxSpice('');
    setDMaxPrep('');
    setDMinRating('');
    setDExcludeAllergens([]);
  };

  const toggleDishAllergen = (key) => {
    setDExcludeAllergens((prev) =>
      prev.includes(key) ? prev.filter((x) => x !== key) : [...prev, key]
    );
  };

  const leftPct = ((dMinPrice - PRICE_MIN_LIMIT) / (PRICE_MAX_LIMIT - PRICE_MIN_LIMIT)) * 100;
  const rightPct = ((dMaxPrice - PRICE_MIN_LIMIT) / (PRICE_MAX_LIMIT - PRICE_MIN_LIMIT)) * 100;

  return (
    <div className="space-y-6 pb-12">
      {/* Header + Separate Discovery Switcher */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-display text-3xl font-bold text-forest-950">Discover</h1>
          <p className="text-sm text-forest-800/75">
            Explore 120 partner restaurants or browse 3,000 dishes independently from the live catalog.
          </p>
        </div>

        {/* Two clear separate sections */}
        <div className="inline-flex rounded-full bg-cream-200/85 p-1 shadow-inner">
          <button
            type="button"
            onClick={() => setMode('restaurants')}
            className={`inline-flex items-center gap-2 rounded-full px-5 py-2 text-xs font-bold transition ${
              mode === 'restaurants'
                ? 'bg-forest-800 text-limeaccent-300 shadow-card'
                : 'text-forest-900/80 hover:text-forest-950'
            }`}
          >
            <Store className="h-4 w-4" /> Restaurants
          </button>
          <button
            type="button"
            onClick={() => setMode('dishes')}
            className={`inline-flex items-center gap-2 rounded-full px-5 py-2 text-xs font-bold transition ${
              mode === 'dishes'
                ? 'bg-forest-800 text-limeaccent-300 shadow-card'
                : 'text-forest-900/80 hover:text-forest-950'
            }`}
          >
            <Utensils className="h-4 w-4" /> Food &amp; Dishes
          </button>
        </div>
      </div>

      {!hasUserCoords && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          Customer location coordinates are not set. Select a city below or confirm your location in <strong>Profile → Preferences</strong> for accurate distance calculation.
        </div>
      )}

      {/* ==================== SECTION 1: RESTAURANTS ==================== */}
      {mode === 'restaurants' && (
        <div className="space-y-5">
          {/* Restaurant Filters ONLY */}
          <div className="glass-panel rounded-3xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wide text-forest-900">Restaurant Filters</span>
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-full bg-cream-200/80 p-0.5">
                  <button
                    type="button"
                    onClick={() => setRViewMode('grid')}
                    className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-semibold ${
                      rViewMode === 'grid' ? 'bg-forest-800 text-cream-50' : 'text-forest-900'
                    }`}
                  >
                    <LayoutGrid className="h-3 w-3" /> Grid
                  </button>
                  <button
                    type="button"
                    onClick={() => setRViewMode('map')}
                    className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-[11px] font-semibold ${
                      rViewMode === 'map' ? 'bg-forest-800 text-cream-50' : 'text-forest-900'
                    }`}
                  >
                    <MapPin className="h-3 w-3" /> Map
                  </button>
                </div>
                <button
                  type="button"
                  onClick={clearRestaurantFilters}
                  className="inline-flex items-center gap-1 rounded-full border border-forest-900/15 bg-white px-3 py-1 text-[11px] font-semibold text-forest-900 hover:bg-cream-100"
                >
                  <RotateCcw className="h-3 w-3" /> Clear Filters
                </button>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-12 items-center">
              <div className="lg:col-span-3 relative">
                <Search className="absolute left-3.5 top-2.5 h-4 w-4 text-forest-700/60" />
                <input
                  value={rQuery}
                  onChange={(e) => setRQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && fetchRestaurants(false, 0)}
                  placeholder="Search restaurant name…"
                  className="w-full rounded-full border border-forest-900/15 bg-white pl-10 pr-4 py-2 text-xs outline-none focus:border-forest-800"
                />
              </div>
              <select
                value={rCity}
                onChange={(e) => setRCity(e.target.value)}
                className="lg:col-span-2 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                {CITIES.map((c) => <option key={c}>{c}</option>)}
              </select>
              <select
                value={rCuisine}
                onChange={(e) => setRCuisine(e.target.value)}
                className="lg:col-span-2 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                {CUISINES.map((c) => <option key={c}>{c}</option>)}
              </select>
              <select
                value={rMinRating}
                onChange={(e) => setRMinRating(e.target.value)}
                className="lg:col-span-1 rounded-full border border-forest-900/15 bg-white px-2.5 py-2 text-xs outline-none"
              >
                <option value="">Rating</option>
                <option value="3.5">3.5+</option>
                <option value="4.0">4.0+</option>
                <option value="4.5">4.5+</option>
              </select>
              <select
                value={rMaxDist}
                onChange={(e) => setRMaxDist(e.target.value)}
                className="lg:col-span-2 rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                <option value="">Any Distance</option>
                <option value="5">Within 5 km</option>
                <option value="10">Within 10 km</option>
                <option value="20">Within 20 km</option>
              </select>
              <select
                value={rSortBy}
                onChange={(e) => setRSortBy(e.target.value)}
                className="lg:col-span-1 rounded-full border border-forest-900/15 bg-white px-2.5 py-2 text-xs outline-none"
              >
                <option value="rating">Top</option>
                <option value="distance">Near</option>
                <option value="eta">Fast</option>
              </select>
              <label className="lg:col-span-1 flex items-center gap-1.5 text-[11px] font-semibold text-forest-900 cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={rOnlyOpen}
                  onChange={(e) => setROnlyOpen(e.target.checked)}
                  className="rounded accent-forest-800"
                />
                Open
              </label>
            </div>
          </div>

          {rError && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
              <span>{rError}</span>
              <button
                type="button"
                onClick={() => fetchRestaurants(false, 0)}
                className="inline-flex items-center gap-1 rounded-full border border-rose-300 bg-white px-3 py-1 font-semibold text-rose-800 hover:bg-rose-100"
              >
                <RotateCcw className="h-3 w-3" /> Retry
              </button>
            </div>
          )}

          {rLoading && restaurants.length === 0 ? (
            <div className="py-12 text-center text-sm text-forest-800/70">Loading restaurants…</div>
          ) : restaurants.length === 0 ? (
            <div className="glass-panel rounded-3xl p-10 text-center space-y-3">
              <h3 className="font-display text-xl font-bold text-forest-950">No restaurants match your filters</h3>
              <button type="button" onClick={clearRestaurantFilters} className="btn-primary !text-xs">
                <RotateCcw className="h-3.5 w-3.5" /> Clear Filters
              </button>
            </div>
          ) : rViewMode === 'map' ? (
            <div className="grid gap-5 lg:grid-cols-12">
              <div className="lg:col-span-4 space-y-2 max-h-[540px] overflow-y-auto pr-1">
                {restaurants.map((r) => {
                  const active = selectedRest?.id === r.id;
                  return (
                    <button
                      key={r.id}
                      onClick={() => setSelectedRest(r)}
                      className={`w-full rounded-2xl border p-3.5 text-left transition ${
                        active
                          ? 'border-forest-800 bg-forest-800 text-cream-50 shadow-card'
                          : 'border-forest-900/10 bg-white/90 text-forest-950 hover:border-forest-800/40'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-sm truncate">{r.name}</span>
                        <span className={`text-[11px] font-bold ${active ? 'text-limeaccent-300' : 'text-emerald-700'}`}>
                          ★ {r.rating}
                        </span>
                      </div>
                      <div className={`mt-1 text-xs ${active ? 'text-cream-100/80' : 'text-forest-800/70'}`}>
                        {r.city}{r.state ? `, ${r.state}` : ''} • {r.cuisine}
                      </div>
                    </button>
                  );
                })}
              </div>
              <div className="lg:col-span-8 space-y-4">
                {selectedRest && (
                  <>
                    <GoogleMapEmbed
                      lat={selectedRest.lat}
                      lng={selectedRest.lng}
                      label={`${selectedRest.name}`}
                      subtitle={`${selectedRest.city}${selectedRest.state ? `, ${selectedRest.state}` : ''} • ${selectedRest.cuisine}`}
                      height="h-[420px]"
                      zoom={15}
                      userLat={user?.lat}
                      userLng={user?.lng}
                    />
                    <div className="glass-panel rounded-3xl p-4 flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <h3 className="font-display text-lg font-bold text-forest-950">{selectedRest.name}</h3>
                        <p className="text-xs text-forest-800/75">
                          {selectedRest.open_hours} • ~{selectedRest.eta_minutes} min • {selectedRest.distance_km} km away
                        </p>
                      </div>
                      <button onClick={() => onOpenMenu(selectedRest.id)} className="btn-primary text-xs">
                        View Menu
                      </button>
                    </div>
                  </>
                )}
              </div>
            </div>
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {restaurants.map((r) => {
                  const locText = `${r.city}${r.state ? `, ${r.state}` : ''}`;
                  return (
                    <button
                      key={r.id}
                      onClick={() => onOpenMenu(r.id)}
                      className="glass-panel group rounded-3xl p-3.5 text-left transition hover:-translate-y-1 hover:shadow-lift flex flex-col"
                    >
                      <RestaurantArt
                        cuisine={r.cuisine}
                        label={r.open_hours}
                        imageUrl={r.image_url}
                        alt={r.name}
                        className="h-44"
                      />
                      <div className="flex-1 p-2 pt-3 space-y-1.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <h3 className="font-bold text-forest-950 leading-snug">
                              <span className="text-[11px] font-semibold text-forest-700/80 block">Restaurant:</span>
                              {r.name}
                            </h3>
                            <p className="mt-0.5 text-xs text-forest-800/80 flex items-center gap-1">
                              <MapPin className="h-3 w-3 text-emerald-700 shrink-0" />
                              <span className="truncate">{locText}</span>
                            </p>
                          </div>
                          <span className="shrink-0 inline-flex items-center gap-1 rounded-full bg-forest-800 px-2.5 py-1 text-[11px] font-bold text-limeaccent-300">
                            <Star className="h-3 w-3 fill-limeaccent-300" /> {r.rating}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11px]">
                          <span className="rounded-full bg-cream-200 px-2.5 py-0.5 font-semibold text-forest-900">
                            {r.cuisine}
                          </span>
                          <span
                            className={`rounded-full px-2.5 py-0.5 font-semibold ${
                              r.is_open ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'
                            }`}
                          >
                            {r.is_open ? 'Open' : 'Closed'}
                          </span>
                          <span className="inline-flex items-center gap-1 text-forest-800/75">
                            <Clock className="h-3 w-3" /> ~{r.eta_minutes} min
                          </span>
                          {hasUserCoords && r.distance_km != null ? (
                            <span className="text-emerald-800/80 font-medium">{r.distance_km} km</span>
                          ) : (
                            <span className="text-forest-800/55 italic">Distance unavailable</span>
                          )}
                        </div>

                        <div className="text-[10px] text-forest-800/70">
                          Hours: <strong>{r.open_hours}</strong>
                          {r.dish_count != null ? ` • ${r.dish_count} dishes` : ''}
                        </div>

                        {(r.allergen_conflict_count > 0 || r.allergen_unknown_count > 0 || r.allergen_no_conflict_count > 0) && (
                          <div className="flex flex-wrap gap-1 pt-0.5 text-[10px] font-bold">
                            {r.allergen_conflict_count > 0 && (
                              <span className="rounded-full bg-rose-100 border border-rose-200 px-2 py-0.5 text-rose-900">
                                {r.allergen_conflict_count} Conflict
                              </span>
                            )}
                            {r.allergen_unknown_count > 0 && (
                              <span className="rounded-full bg-amber-100 border border-amber-200 px-2 py-0.5 text-amber-900">
                                {r.allergen_unknown_count} Unknown
                              </span>
                            )}
                            {r.allergen_no_conflict_count > 0 && (
                              <span className="rounded-full bg-emerald-100 border border-emerald-200 px-2 py-0.5 text-emerald-900">
                                {r.allergen_no_conflict_count} No Listed Conflict
                              </span>
                            )}
                          </div>
                        )}
                        <div className="flex items-center gap-1.5 pt-0.5">
                          <CrossContactBadge status={r.cross_contact_status} info={r.cross_contact_info} />
                          {r.raw_description_flagged && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                              <ShieldAlert className="h-3 w-3" /> Sanitized
                            </span>
                          )}
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>

              {rHasMore && (
                <div className="flex justify-center pt-2">
                  <button
                    type="button"
                    disabled={rLoading}
                    onClick={() => fetchRestaurants(true, rOffset)}
                    className="btn-ghost !text-xs"
                  >
                    {rLoading ? 'Loading…' : 'Load More Restaurants'}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}

      {/* ==================== SECTION 2: FOOD & DISHES ==================== */}
      {mode === 'dishes' && (
        <div className="space-y-5">
          {/* Dedicated Food Filters ONLY */}
          <div className="glass-panel rounded-3xl p-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wide text-forest-900">Food &amp; Dish Filters</span>
              <button
                type="button"
                onClick={clearDishFilters}
                className="inline-flex items-center gap-1 rounded-full border border-forest-900/15 bg-white px-3 py-1 text-[11px] font-semibold text-forest-900 hover:bg-cream-100"
              >
                <RotateCcw className="h-3 w-3" /> Clear Filters
              </button>
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="relative">
                <Search className="absolute left-3.5 top-2.5 h-4 w-4 text-forest-700/60" />
                <input
                  value={dQuery}
                  onChange={(e) => setDQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && fetchDishes(false, 0)}
                  placeholder="Search dish name…"
                  className="w-full rounded-full border border-forest-900/15 bg-white pl-10 pr-4 py-2 text-xs outline-none focus:border-forest-800"
                />
              </div>
              <select
                value={dRestId}
                onChange={(e) => setDRestId(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                <option value="">All Restaurants</option>
                {allRestaurantsMeta.map((r) => (
                  <option key={r.id} value={r.id}>{r.name} ({r.city})</option>
                ))}
              </select>
              <select
                value={dCity}
                onChange={(e) => setDCity(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                {CITIES.map((c) => <option key={c}>{c}</option>)}
              </select>
              <select
                value={dCuisine}
                onChange={(e) => setDCuisine(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                {CUISINES.map((c) => <option key={c}>{c}</option>)}
              </select>

              <select
                value={dDiet}
                onChange={(e) => setDDiet(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                <option value="">All Diets (Veg / Non-Veg)</option>
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain Friendly</option>
                <option value="egg">Eggetarian</option>
                <option value="nonveg">Non-Vegetarian</option>
              </select>
              <select
                value={dMaxSpice}
                onChange={(e) => setDMaxSpice(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                <option value="">Any Spice Level</option>
                <option value="1">Mild (≤ 1/5)</option>
                <option value="3">Medium (≤ 3/5)</option>
                <option value="5">Spicy (up to 5/5)</option>
              </select>
              <select
                value={dMaxPrep}
                onChange={(e) => setDMaxPrep(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                <option value="">Any Prep Time</option>
                <option value="15">≤ 15 min</option>
                <option value="20">≤ 20 min</option>
                <option value="25">≤ 25 min</option>
              </select>
              <select
                value={dMinRating}
                onChange={(e) => setDMinRating(e.target.value)}
                className="rounded-full border border-forest-900/15 bg-white px-3 py-2 text-xs outline-none"
              >
                <option value="">Any Rating</option>
                <option value="3.5">3.5+ stars</option>
                <option value="4.0">4.0+ stars</option>
                <option value="4.5">4.5+ stars</option>
              </select>
            </div>

            {/* Price Filter: Between (dual-handle slider) / Below / Above / Exact */}
            <div className="border-t border-forest-900/10 pt-3 space-y-2.5">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-bold text-forest-950">Price Mode:</span>
                {['between', 'below', 'above', 'exact'].map((pm) => (
                  <button
                    key={pm}
                    type="button"
                    onClick={() => setDPriceMode(pm)}
                    className={`rounded-full px-3 py-1 text-[11px] font-semibold capitalize border transition ${
                      dPriceMode === pm
                        ? 'bg-forest-800 text-limeaccent-300 border-forest-800'
                        : 'bg-white text-forest-900 border-forest-900/15'
                    }`}
                  >
                    {pm}
                  </button>
                ))}
              </div>

              {dPriceMode === 'between' && (
                <div className="flex flex-col sm:flex-row sm:items-center gap-3">
                  <span className="rounded-full bg-forest-800 px-2.5 py-0.5 text-[11px] font-bold text-limeaccent-300 shrink-0">
                    ₹{dMinPrice} – ₹{dMaxPrice}
                  </span>
                  <div className="relative flex-1 h-7 flex items-center min-w-[200px]">
                    <div className="absolute inset-x-0 h-2 rounded-full bg-cream-200" />
                    <div
                      className="absolute h-2 rounded-full bg-gradient-to-r from-forest-800 to-emerald-600"
                      style={{ left: `${leftPct}%`, right: `${100 - rightPct}%` }}
                    />
                    <input
                      type="range"
                      min={PRICE_MIN_LIMIT}
                      max={PRICE_MAX_LIMIT}
                      step={PRICE_STEP}
                      value={dMinPrice}
                      onChange={(e) => setDMinPrice(Math.min(Number(e.target.value), dMaxPrice - PRICE_STEP))}
                      className="price-range-thumb absolute inset-0 w-full h-full z-20"
                    />
                    <input
                      type="range"
                      min={PRICE_MIN_LIMIT}
                      max={PRICE_MAX_LIMIT}
                      step={PRICE_STEP}
                      value={dMaxPrice}
                      onChange={(e) => setDMaxPrice(Math.max(Number(e.target.value), dMinPrice + PRICE_STEP))}
                      className="price-range-thumb absolute inset-0 w-full h-full z-30"
                    />
                  </div>
                </div>
              )}
              {dPriceMode === 'below' && (
                <div className="flex items-center gap-3 max-w-md text-xs">
                  <span className="font-semibold shrink-0">Below ₹{dMaxPrice}</span>
                  <input
                    type="range"
                    min={PRICE_MIN_LIMIT}
                    max={PRICE_MAX_LIMIT}
                    step={PRICE_STEP}
                    value={dMaxPrice}
                    onChange={(e) => setDMaxPrice(Number(e.target.value))}
                    className="flex-1 accent-forest-800"
                  />
                </div>
              )}
              {dPriceMode === 'above' && (
                <div className="flex items-center gap-3 max-w-md text-xs">
                  <span className="font-semibold shrink-0">Above ₹{dMinPrice}</span>
                  <input
                    type="range"
                    min={PRICE_MIN_LIMIT}
                    max={PRICE_MAX_LIMIT}
                    step={PRICE_STEP}
                    value={dMinPrice}
                    onChange={(e) => setDMinPrice(Number(e.target.value))}
                    className="flex-1 accent-forest-800"
                  />
                </div>
              )}
              {dPriceMode === 'exact' && (
                <div className="flex items-center gap-2 max-w-xs text-xs">
                  <span className="font-semibold">Exact Price (₹):</span>
                  <input
                    type="number"
                    min={PRICE_MIN_LIMIT}
                    max={PRICE_MAX_LIMIT}
                    value={dExactPrice}
                    onChange={(e) => setDExactPrice(e.target.value)}
                    placeholder="e.g. 250"
                    className="w-28 rounded-full border border-forest-900/15 bg-white px-3 py-1.5 text-xs outline-none"
                  />
                </div>
              )}
            </div>

            {/* Allergens to Avoid (dynamic from DB) */}
            {allergenOptions.length > 0 && (
              <div className="border-t border-forest-900/10 pt-3 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-bold text-forest-900 mr-1">Exclude Allergens:</span>
                {allergenOptions.map((a) => {
                  const active = dExcludeAllergens.includes(a.key);
                  return (
                    <button
                      key={a.key}
                      type="button"
                      onClick={() => toggleDishAllergen(a.key)}
                      className={`rounded-full px-3 py-1 text-[11px] font-semibold border transition ${
                        active
                          ? 'bg-rose-600 text-white border-rose-600'
                          : 'bg-white text-forest-900 border-forest-900/15 hover:border-rose-400'
                      }`}
                    >
                      {a.label}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {dError && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
              {dError}
            </div>
          )}

          {dLoading && dishes.length === 0 ? (
            <div className="py-12 text-center text-sm text-forest-800/70">Loading dishes…</div>
          ) : dishes.length === 0 ? (
            <div className="glass-panel rounded-3xl p-10 text-center space-y-3">
              <h3 className="font-display text-xl font-bold text-forest-950">No dishes match these filters</h3>
              <button type="button" onClick={clearDishFilters} className="btn-primary !text-xs">
                <RotateCcw className="h-3.5 w-3.5" /> Clear Filters
              </button>
            </div>
          ) : (
            <>
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {dishes.map((d) => (
                  <DishCard
                    key={d.id}
                    dish={d}
                    onAddToCart={onAddToCart}
                    onOpenDish={onOpenDish}
                    isRepeatSaved={repeatIds?.has(d.id)}
                    repeatBusy={repeatBusyId === d.id}
                    onToggleRepeat={onToggleRepeat}
                  />
                ))}
              </div>

              {dHasMore && (
                <div className="flex justify-center pt-2">
                  <button
                    type="button"
                    disabled={dLoading}
                    onClick={() => fetchDishes(true, dOffset)}
                    className="btn-ghost !text-xs"
                  >
                    {dLoading ? 'Loading…' : 'Load More Dishes'}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
