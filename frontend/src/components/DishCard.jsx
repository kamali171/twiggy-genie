import React from 'react';
import {
  AlertTriangle,
  Clock,
  Flame,
  Plus,
  ShieldCheck,
  Sparkles,
  Star,
} from 'lucide-react';

function DietBadge({ vegType, jainFriendly }) {
  if (jainFriendly) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-limeaccent-400/25 px-2 py-0.5 text-[11px] font-semibold text-forest-900">
        <span className="h-2 w-2 rounded-full bg-emerald-600" />
        Jain
      </span>
    );
  }
  if (vegType === 'veg') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
        <span className="h-2 w-2 rounded-full bg-emerald-600" />
        Veg
      </span>
    );
  }
  if (vegType === 'egg') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        <span className="h-2 w-2 rounded-full bg-amber-500" />
        Egg
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-semibold text-rose-800">
      <span className="h-2 w-2 rounded-full bg-rose-600" />
      Non-Veg
    </span>
  );
}

export default function DishCard({ dish, onAddToCart, compact = false, disabled = false }) {
  const unknownAllergen = dish.allergen_status === 'unknown' || !dish.allergens?.length;

  return (
    <div
      className={`group flex flex-col justify-between rounded-2xl border border-forest-900/10 bg-white/90 ${
        compact ? 'p-3.5' : 'p-4'
      } shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift`}
    >
      <div>
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
              <DietBadge vegType={dish.veg_type} jainFriendly={dish.jain_friendly} />
              <span className="inline-flex items-center gap-1 rounded-full bg-cream-200 px-2 py-0.5 text-[11px] font-medium text-forest-800">
                <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                {dish.rating}
              </span>
              {dish.spice_level >= 3 && (
                <span className="inline-flex items-center gap-0.5 rounded-full bg-orange-100 px-2 py-0.5 text-[11px] font-medium text-orange-800">
                  <Flame className="h-3 w-3" />
                  {dish.spice_level}/5
                </span>
              )}
            </div>
            <h4 className="font-semibold text-forest-950 leading-snug">{dish.name}</h4>
            {dish.restaurant_name && (
              <p className="mt-0.5 text-xs text-forest-800/70 truncate">
                {dish.restaurant_name} {dish.restaurant_city ? `• ${dish.restaurant_city}` : ''}
              </p>
            )}
          </div>
          <span className="shrink-0 rounded-xl bg-cream-100 px-2.5 py-1 text-sm font-bold text-forest-900">
            ₹{Math.round(dish.price)}
          </span>
        </div>

        <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[11px] text-forest-800/75">
          {dish.eta_minutes && (
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3 w-3" /> ~{dish.eta_minutes} min
            </span>
          )}
          <span className="text-forest-900/35">•</span>
          <span>ID: {dish.id}</span>
          <span className="text-forest-900/35">•</span>
          {unknownAllergen ? (
            <span className="inline-flex items-center gap-1 text-amber-700 font-medium">
              <AlertTriangle className="h-3 w-3" /> Allergens: Unknown
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 text-forest-800">
              <ShieldCheck className="h-3 w-3 text-emerald-700" />
              {dish.allergens.join(', ')}
            </span>
          )}
        </div>

        {dish.safety_warning && (
          <p className="mt-2 rounded-xl bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900 leading-relaxed">
            {dish.safety_warning}
          </p>
        )}
      </div>

      <div className="mt-3 flex items-center justify-between pt-2 border-t border-forest-900/5">
        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-forest-700">
          <Sparkles className="h-3 w-3 text-limeaccent-500" />
          {dish.safety_status === 'no_listed_conflict' ? 'Matches profile' : `Spice ${dish.spice_level}/5`}
        </span>
        <button
          onClick={() => onAddToCart(dish)}
          disabled={disabled || dish.restaurant_is_open === false}
          className="inline-flex items-center gap-1 rounded-full bg-forest-800 px-3.5 py-1.5 text-xs font-semibold text-cream-50 transition hover:bg-forest-900 active:scale-95 disabled:opacity-45"
        >
          <Plus className="h-3.5 w-3.5" />
          {dish.restaurant_is_open === false ? 'Closed' : 'Add'}
        </button>
      </div>
    </div>
  );
}
