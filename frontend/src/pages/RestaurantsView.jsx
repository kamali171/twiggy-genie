import React, { useEffect, useState } from 'react';
import { Clock, LayoutGrid, MapPin, Search, ShieldAlert, Star } from 'lucide-react';
import { restaurantApi } from '../api/client';
import GoogleMapEmbed from '../components/GoogleMapEmbed';
import RestaurantArt from '../components/RestaurantArt';

const CITIES = ['All Cities', 'Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune'];
const CUISINES = ['All Cuisines', 'South Indian', 'North Indian', 'Chinese', 'Street Food', 'Healthy', 'Seafood', 'Biryani', 'Desserts'];

export default function RestaurantsView({ defaultCity, user, onOpenMenu }) {
  const [query, setQuery] = useState('');
  const [city, setCity] = useState(defaultCity || 'All Cities');
  const [cuisine, setCuisine] = useState('All Cuisines');
  const [onlyOpen, setOnlyOpen] = useState(false);
  const [viewMode, setViewMode] = useState('grid'); // grid | map
  const [restaurants, setRestaurants] = useState([]);
  const [selectedRest, setSelectedRest] = useState(null);
  const [loading, setLoading] = useState(true);

  const fetchList = async () => {
    setLoading(true);
    try {
      const data = await restaurantApi.search({
        q: query || undefined,
        city: city === 'All Cities' ? undefined : city,
        cuisine: cuisine === 'All Cuisines' ? undefined : cuisine,
        only_open: onlyOpen,
        limit: 120,
      });
      setRestaurants(data);
      setSelectedRest(data[0] || null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchList();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city, cuisine, onlyOpen]);

  return (
    <div className="space-y-6 pb-10">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-display text-3xl font-bold text-forest-950">Discover Restaurants</h1>
          <p className="text-sm text-forest-800/75">
            Explore all 120 restaurants from the verified catalog — browse cards or view exact Google Maps pins.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-full bg-cream-200/80 p-1">
            <button
              onClick={() => setViewMode('grid')}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                viewMode === 'grid' ? 'bg-forest-800 text-cream-50' : 'text-forest-900'
              }`}
            >
              <LayoutGrid className="h-3.5 w-3.5" /> Grid
            </button>
            <button
              onClick={() => setViewMode('map')}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                viewMode === 'map' ? 'bg-forest-800 text-cream-50' : 'text-forest-900'
              }`}
            >
              <MapPin className="h-3.5 w-3.5" /> Map
            </button>
          </div>
          <span className="rounded-full bg-forest-800/10 px-3 py-1.5 text-xs font-semibold text-forest-800">
            {restaurants.length} found
          </span>
        </div>
      </div>

      {/* Filters */}
      <div className="glass-panel rounded-3xl p-4 grid gap-3 md:grid-cols-12 items-center">
        <div className="md:col-span-5 relative">
          <Search className="absolute left-3.5 top-3 h-4 w-4 text-forest-700/60" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && fetchList()}
            placeholder="Search name, cuisine, or ID (e.g. R001)…"
            className="w-full rounded-full border border-forest-900/15 bg-white pl-10 pr-4 py-2 text-sm outline-none focus:border-forest-800"
          />
        </div>
        <select
          value={city}
          onChange={(e) => setCity(e.target.value)}
          className="md:col-span-2 rounded-full border border-forest-900/15 bg-white px-3.5 py-2 text-sm outline-none"
        >
          {CITIES.map((c) => <option key={c}>{c}</option>)}
        </select>
        <select
          value={cuisine}
          onChange={(e) => setCuisine(e.target.value)}
          className="md:col-span-3 rounded-full border border-forest-900/15 bg-white px-3.5 py-2 text-sm outline-none"
        >
          {CUISINES.map((c) => <option key={c}>{c}</option>)}
        </select>
        <label className="md:col-span-2 flex items-center gap-2 text-xs font-semibold text-forest-900 cursor-pointer">
          <input
            type="checkbox"
            checked={onlyOpen}
            onChange={(e) => setOnlyOpen(e.target.checked)}
            className="rounded accent-forest-800"
          />
          Open now only
        </label>
      </div>

      {loading ? (
        <div className="py-12 text-center text-sm text-forest-800/70">Loading restaurants…</div>
      ) : viewMode === 'map' ? (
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
                    {r.cuisine} • {r.city} • {r.is_open ? `~${r.eta_minutes} min` : 'Closed'}
                  </div>
                </button>
              );
            })}
          </div>
          <div className="lg:col-span-8 space-y-4">
            {selectedRest ? (
              <>
                <GoogleMapEmbed
                  lat={selectedRest.lat}
                  lng={selectedRest.lng}
                  label={`${selectedRest.name} (${selectedRest.id})`}
                  subtitle={`${selectedRest.cuisine} • ${selectedRest.city} • ${selectedRest.lat.toFixed(4)}, ${selectedRest.lng.toFixed(4)}`}
                  height="h-[420px]"
                  zoom={15}
                  userLat={user?.lat}
                  userLng={user?.lng}
                />
                <div className="glass-panel rounded-3xl p-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="font-display text-lg font-bold text-forest-950">{selectedRest.name}</h3>
                    <p className="text-xs text-forest-800/75">
                      {selectedRest.open_hours} • ~{selectedRest.eta_minutes} min ({selectedRest.distance_km} km away)
                    </p>
                  </div>
                  <button onClick={() => onOpenMenu(selectedRest.id)} className="btn-primary text-xs">
                    View Menu
                  </button>
                </div>
              </>
            ) : (
              <div className="glass-panel rounded-3xl p-10 text-center text-sm text-forest-800/70">
                No restaurants found for these filters.
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {restaurants.map((r) => (
            <button
              key={r.id}
              onClick={() => onOpenMenu(r.id)}
              className="glass-panel rounded-3xl p-3.5 text-left transition hover:-translate-y-1 hover:shadow-lift flex flex-col"
            >
              <RestaurantArt cuisine={r.cuisine} label={`${r.id} • ${r.open_hours}`} className="h-32" />
              <div className="flex-1 p-2 pt-3 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-forest-950">{r.name}</h3>
                    <p className="text-xs text-forest-800/70">{r.city} • {'₹'.repeat(r.price_band)}</p>
                  </div>
                  <span className="inline-flex items-center gap-1 rounded-full bg-forest-800 px-2.5 py-0.5 text-[11px] font-bold text-limeaccent-300">
                    <Star className="h-3 w-3 fill-limeaccent-300" /> {r.rating}
                  </span>
                </div>
                <p className="text-xs text-forest-800/75 line-clamp-2">{r.description}</p>
                <div className="flex flex-wrap items-center gap-2 pt-1 text-[11px]">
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
                  <span className="inline-flex items-center gap-1 text-emerald-800/80">
                    <MapPin className="h-3 w-3" /> {r.distance_km} km
                  </span>
                  {r.raw_description_flagged && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-900">
                      <ShieldAlert className="h-3 w-3" /> Sanitized
                    </span>
                  )}
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
