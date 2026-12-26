import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  Info,
  Loader2,
  MapPin,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react';
import { dishApi } from '../api/client';
import DishCard from '../components/DishCard';

const CUISINES = [
  'South Indian',
  'North Indian',
  'Chinese',
  'Street Food',
  'Healthy',
  'Seafood',
  'Biryani',
  'Desserts',
];

export default function RecommendationsView({
  user,
  onAddToCart,
  onOpenDish,
  repeatIds,
  repeatBusyId,
  onToggleRepeat,
}) {
  const [data, setData] = useState(null);
  const [selectedCity, setSelectedCity] = useState('');
  const [cuisine, setCuisine] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [minSpice, setMinSpice] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await dishApi.recommendations({
        city: selectedCity || undefined,
        diet: user?.diet,
        cuisine: cuisine || undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        min_spice: minSpice ? Number(minSpice) : undefined,
        limit: 12,
      });
      setData(res);
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not load recommendations. Please try again.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [selectedCity, user?.diet, cuisine, maxPrice, minSpice]);

  useEffect(() => {
    load();
  }, [load, user?.city, user?.allergens?.join(',')]); // eslint-disable-line react-hooks/exhaustive-deps

  const resetFilters = () => {
    setSelectedCity('');
    setCuisine('');
    setMaxPrice('');
    setMinSpice('');
  };

  const activeFilters = [
    data?.applied_filters?.city ? `City: ${data.applied_filters.city}` : null,
    cuisine ? `Cuisine: ${cuisine}` : null,
    maxPrice ? `Below ₹${maxPrice}` : null,
    minSpice ? `Spice ${minSpice}+/5` : null,
    user?.allergens?.length ? `Avoiding ${user.allergens.join(', ')}` : null,
  ].filter(Boolean);

  const cityScopeLabel =
    selectedCity === 'all'
      ? 'All Served Cities'
      : data?.applied_filters?.city || 'All Served Cities';
  const availableCities = data?.available_cities || [
    'Bengaluru',
    'Chennai',
    'Delhi',
    'Hyderabad',
    'Mumbai',
    'Pune',
  ];
  const recs = data?.recommendations || [];

  return (
    <div className="space-y-6 pb-10">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-700 mb-1">
            <Sparkles className="h-3.5 w-3.5 text-limeaccent-500" /> Personalized for {user?.name}
          </div>
          <h1 className="font-display text-3xl font-bold text-forest-950">Recommended For You</h1>
          <p className="text-sm text-forest-800/75">
            Filtered by <strong>{cityScopeLabel}</strong> • <strong>{user?.diet}</strong>
            {user?.allergens?.length ? ` • avoiding ${user.allergens.join(', ')}` : ''}
          </p>
        </div>
        {!loading && !error && (
          <span className="rounded-full bg-forest-800/10 px-3 py-1 text-xs font-semibold text-forest-900 self-start sm:self-auto">
            {recs.length} recommendation{recs.length === 1 ? '' : 's'}
          </span>
        )}
      </div>

      {/* Filters */}
      <div className="glass-panel rounded-3xl p-4 flex flex-wrap items-center gap-3">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-800">
          <SlidersHorizontal className="h-3.5 w-3.5" /> Tune:
        </span>
        <select
          value={selectedCity}
          onChange={(e) => setSelectedCity(e.target.value)}
          aria-label="Filter by city"
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-1.5 text-xs font-medium outline-none"
        >
          <option value="">Default City</option>
          <option value="all">All Served Cities</option>
          {availableCities.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <select
          value={cuisine}
          onChange={(e) => setCuisine(e.target.value)}
          aria-label="Filter by cuisine"
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-1.5 text-xs font-medium outline-none"
        >
          <option value="">All Cuisines</option>
          {CUISINES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <select
          value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)}
          aria-label="Filter by budget"
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-1.5 text-xs font-medium outline-none"
        >
          <option value="">Any Budget</option>
          <option value="200">Below ₹200</option>
          <option value="300">Below ₹300</option>
          <option value="450">Below ₹450</option>
        </select>
        <select
          value={minSpice}
          onChange={(e) => setMinSpice(e.target.value)}
          aria-label="Filter by spice level"
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-1.5 text-xs font-medium outline-none"
        >
          <option value="">Any Spice</option>
          <option value="3">Spicy (3+/5)</option>
          <option value="4">Extra Spicy (4+/5)</option>
        </select>
        {(selectedCity || cuisine || maxPrice || minSpice) && (
          <button
            type="button"
            onClick={resetFilters}
            className="inline-flex items-center gap-1 rounded-full border border-forest-900/15 bg-cream-100 px-3 py-1.5 text-xs font-semibold text-forest-900 hover:bg-cream-200 transition"
          >
            <RotateCcw className="h-3 w-3" /> Reset Filters
          </button>
        )}
      </div>

      {/* Honest city scope notice when user's saved city has no catalog restaurants */}
      {data?.city_note && (
        <div className="rounded-2xl border border-amber-200 bg-amber-50/90 px-4 py-2.5 text-xs text-amber-900 flex items-start gap-2">
          <MapPin className="h-4 w-4 shrink-0 mt-0.5 text-amber-700" />
          <span>{data.city_note}</span>
        </div>
      )}

      {data?.allergen_notice && (
        <div className="rounded-2xl bg-cream-200/70 px-4 py-2.5 text-xs text-forest-800 flex items-start gap-2">
          <Info className="h-4 w-4 shrink-0 mt-0.5 text-forest-700" />
          <span>{data.allergen_notice}</span>
        </div>
      )}

      {/* Content states: Loading / Error / Empty / Real Cards */}
      {loading ? (
        <div className="glass-panel rounded-3xl py-16 text-center flex flex-col items-center gap-3">
          <Loader2 className="h-7 w-7 animate-spin text-forest-800" />
          <p className="text-sm font-medium text-forest-800/80">Curating dishes for you…</p>
        </div>
      ) : error ? (
        <div className="rounded-3xl border border-rose-200 bg-rose-50 px-6 py-10 text-center space-y-3">
          <AlertCircle className="h-8 w-8 text-rose-700 mx-auto" />
          <h3 className="font-display text-lg font-bold text-rose-950">Could not load recommendations</h3>
          <p className="text-xs text-rose-900/80 max-w-md mx-auto">{error}</p>
          <button
            type="button"
            onClick={load}
            className="btn-primary !text-xs"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        </div>
      ) : recs.length === 0 ? (
        <div className="glass-panel rounded-3xl px-6 py-12 text-center space-y-3">
          <Sparkles className="h-8 w-8 text-forest-700/50 mx-auto" />
          <h3 className="font-display text-xl font-bold text-forest-950">
            No recommendations found for your current preferences.
          </h3>
          <p className="text-xs text-forest-800/75 max-w-lg mx-auto">
            {activeFilters.length
              ? `These active filters may be restricting results: ${activeFilters.join(' • ')}.`
              : 'No matching open dishes were found in the catalog right now.'}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            <button
              type="button"
              onClick={resetFilters}
              className="btn-primary !text-xs"
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset Filters
            </button>
            <button
              type="button"
              onClick={load}
              className="btn-ghost !text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Retry
            </button>
          </div>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {recs.map((d) => (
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
      )}
    </div>
  );
}
