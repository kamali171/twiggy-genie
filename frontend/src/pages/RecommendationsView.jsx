import React, { useEffect, useState } from 'react';
import { Info, SlidersHorizontal, Sparkles } from 'lucide-react';
import { dishApi } from '../api/client';
import DishCard from '../components/DishCard';

export default function RecommendationsView({ user, onAddToCart }) {
  const [data, setData] = useState(null);
  const [cuisine, setCuisine] = useState('');
  const [maxPrice, setMaxPrice] = useState('');
  const [minSpice, setMinSpice] = useState('');
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const res = await dishApi.recommendations({
        city: user?.city,
        diet: user?.diet,
        cuisine: cuisine || undefined,
        max_price: maxPrice ? Number(maxPrice) : undefined,
        min_spice: minSpice ? Number(minSpice) : undefined,
        limit: 12,
      });
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.city, user?.diet, cuisine, maxPrice, minSpice]);

  return (
    <div className="space-y-6 pb-10">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-700 mb-1">
            <Sparkles className="h-3.5 w-3.5 text-limeaccent-500" /> Personalized for {user?.name}
          </div>
          <h1 className="font-display text-3xl font-bold text-forest-950">Recommended For You</h1>
          <p className="text-sm text-forest-800/75">
            Filtered by <strong>{user?.city}</strong> • <strong>{user?.diet}</strong>
            {user?.allergens?.length ? ` • avoiding ${user.allergens.join(', ')}` : ''}
          </p>
        </div>
      </div>

      <div className="glass-panel rounded-3xl p-4 flex flex-wrap items-center gap-3">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-800">
          <SlidersHorizontal className="h-3.5 w-3.5" /> Tune:
        </span>
        <select
          value={cuisine}
          onChange={(e) => setCuisine(e.target.value)}
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-1.5 text-xs font-medium outline-none"
        >
          <option value="">All Cuisines</option>
          {['South Indian', 'North Indian', 'Chinese', 'Street Food', 'Healthy', 'Seafood', 'Biryani', 'Desserts'].map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
        <select
          value={maxPrice}
          onChange={(e) => setMaxPrice(e.target.value)}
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
          className="rounded-full border border-forest-900/15 bg-white px-3.5 py-1.5 text-xs font-medium outline-none"
        >
          <option value="">Any Spice</option>
          <option value="3">Spicy (3+/5)</option>
          <option value="4">Extra Spicy (4+/5)</option>
        </select>
      </div>

      <div className="rounded-2xl bg-cream-200/70 px-4 py-2.5 text-xs text-forest-800 flex items-start gap-2">
        <Info className="h-4 w-4 shrink-0 mt-0.5 text-forest-700" />
        <span>{data?.allergen_notice || 'Empty allergen fields are treated as unknown (not guaranteed allergen-free).'}</span>
      </div>

      {loading ? (
        <div className="py-12 text-center text-sm text-forest-800/70">Curating dishes for you…</div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {data?.recommendations?.map((d) => (
            <DishCard key={d.id} dish={d} onAddToCart={onAddToCart} />
          ))}
        </div>
      )}
    </div>
  );
}
