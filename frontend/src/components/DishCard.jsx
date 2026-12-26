import React from 'react';
import { Flame, Plus, Sparkles, Star, Clock } from 'lucide-react';
import DishImage from './DishImage';
import { AllergenStatusBadge, CrossContactBadge } from './AllergenBadge';
import RepeatFoodButton from './RepeatFoodButton';

function DietBadge({ vegType, jainFriendly }) {
  if (jainFriendly) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-limeaccent-300/95 px-2 py-0.5 text-[11px] font-semibold text-forest-950 shadow-sm backdrop-blur-sm">
        <span className="h-2 w-2 rounded-full bg-emerald-700" />
        Jain
      </span>
    );
  }
  if (vegType === 'veg') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50/95 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 shadow-sm backdrop-blur-sm">
        <span className="h-2 w-2 rounded-full bg-emerald-600" />
        Veg
      </span>
    );
  }
  if (vegType === 'egg') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50/95 px-2 py-0.5 text-[11px] font-semibold text-amber-800 shadow-sm backdrop-blur-sm">
        <span className="h-2 w-2 rounded-full bg-amber-500" />
        Egg
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-50/95 px-2 py-0.5 text-[11px] font-semibold text-rose-800 shadow-sm backdrop-blur-sm">
      <span className="h-2 w-2 rounded-full bg-rose-600" />
      Non-Veg
    </span>
  );
}

export default function DishCard({
  dish,
  onAddToCart,
  onOpenDish,
  isRepeatSaved = false,
  repeatBusy = false,
  onToggleRepeat,
  compact = false,
  disabled = false,
}) {
  const unknownAllergen =
    dish.safety_status === 'unknown' || dish.allergen_status === 'unknown' || !dish.allergens?.length;
  const effectiveStatus = dish.safety_status || (unknownAllergen ? 'unknown' : 'listed');
  const isBlocked = Boolean(dish.safety_blocked) || effectiveStatus === 'conflict';
  const prepTime = dish.prep_minutes ?? dish.eta_minutes;

  const handleCardOpen = () => {
    onOpenDish?.(dish);
  };

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={handleCardOpen}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          handleCardOpen();
        }
      }}
      className="group flex flex-col justify-between overflow-hidden rounded-2xl border border-forest-900/10 bg-white/95 shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift cursor-pointer focus:outline-none focus:ring-2 focus:ring-limeaccent-400"
    >
      <div>
        <DishImage
          src={dish.image_url}
          alt={dish.name}
          className={`${compact ? 'h-28' : 'h-40 sm:h-44'} w-full rounded-none`}
          imgClassName="group-hover:scale-105"
        >
          {/* Top overlay: diet badge on left, rating + Repeat icon on right */}
          <div className="pointer-events-none absolute inset-x-0 top-0 flex items-start justify-between p-2.5 bg-gradient-to-b from-black/40 via-black/10 to-transparent">
            <DietBadge vegType={dish.veg_type} jainFriendly={dish.jain_friendly} />
            <div className="pointer-events-auto flex items-center gap-1.5">
              <span className="inline-flex items-center gap-1 rounded-full bg-forest-950/85 px-2 py-0.5 text-[11px] font-semibold text-cream-50 shadow-sm backdrop-blur-sm">
                <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                {dish.rating}
              </span>
              {onToggleRepeat && (
                <RepeatFoodButton
                  dish={dish}
                  saved={isRepeatSaved}
                  busy={repeatBusy}
                  onToggle={onToggleRepeat}
                  variant="overlay"
                />
              )}
            </div>
          </div>

          {dish.restaurant_cuisine && (
            <span className="pointer-events-none absolute bottom-2 left-2.5 rounded-full bg-cream-50/90 px-2.5 py-0.5 text-[10px] font-semibold text-forest-900 shadow-sm backdrop-blur-sm">
              {dish.restaurant_cuisine}
            </span>
          )}
          {dish.spice_level >= 3 && (
            <span className="pointer-events-none absolute bottom-2 right-2.5 inline-flex items-center gap-0.5 rounded-full bg-orange-500/95 px-2 py-0.5 text-[10px] font-semibold text-white shadow-sm">
              <Flame className="h-3 w-3" />
              {dish.spice_level}/5
            </span>
          )}
        </DishImage>

        <div className={compact ? 'p-3' : 'p-4 pb-2'}>
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h4 className="font-semibold text-forest-950 leading-snug line-clamp-2">{dish.name}</h4>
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

          <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-forest-800/75">
            {prepTime != null && (
              <span className="inline-flex items-center gap-1" title="Preparation / Delivery time">
                <Clock className="h-3 w-3 text-forest-700" />
                {dish.prep_minutes != null ? `${dish.prep_minutes} min prep` : `~${dish.eta_minutes} min`}
              </span>
            )}
            <span className="text-forest-900/35">•</span>
            <span className="inline-flex items-center gap-0.5">
              <Flame className={`h-3 w-3 ${dish.spice_level >= 3 ? 'text-orange-600' : 'text-forest-700/60'}`} />
              Spice {dish.spice_level}/5
            </span>
            <span className="text-forest-900/35">•</span>
            <span>ID: {dish.id}</span>
          </div>

          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px]">
            <AllergenStatusBadge
              status={effectiveStatus}
              label={dish.safety_label}
              allergens={dish.allergens}
            />
            {effectiveStatus === 'no_listed_conflict' && dish.allergens?.length > 0 && (
              <span className="text-[10px] text-forest-800/70">Recorded: {dish.allergens.join(', ')}</span>
            )}
          </div>

          <CrossContactBadge
            status={dish.cross_contact_status}
            info={dish.cross_contact_info}
            className="mt-1.5"
          />

          {dish.recommendation_reason && (
            <p className="mt-1.5 rounded-xl bg-limeaccent-400/20 border border-forest-800/10 px-2.5 py-1 text-[10px] font-medium text-forest-900">
              <strong className="font-semibold">Why Genie picked this:</strong> {dish.recommendation_reason}
            </p>
          )}

          {dish.suggested_group_qty > 1 && (
            <p className="mt-1 text-[10px] font-semibold text-forest-800">
              Group suggestion: {dish.suggested_group_qty}× (~₹{Math.round(dish.estimated_group_total || 0)} total w/ GST)
            </p>
          )}

          {dish.safety_warning && (
            <p
              className={`mt-2 rounded-xl px-2.5 py-1.5 text-[11px] leading-relaxed ${
                effectiveStatus === 'conflict'
                  ? 'bg-rose-50 border border-rose-200 text-rose-900 font-medium'
                  : effectiveStatus === 'unknown'
                  ? 'bg-amber-50 border border-amber-200 text-amber-900'
                  : 'bg-cream-100 border border-forest-900/10 text-forest-800'
              }`}
            >
              {dish.safety_warning}
            </p>
          )}
        </div>
      </div>

      <div className={`${compact ? 'px-3 pb-3 pt-2' : 'px-4 pb-4 pt-2.5'} flex items-center justify-between border-t border-forest-900/5`}>
        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-forest-700">
          <Sparkles className="h-3 w-3 text-limeaccent-500" />
          {effectiveStatus === 'conflict'
            ? 'Blocked by allergen'
            : effectiveStatus === 'unknown'
            ? 'Verify allergens'
            : effectiveStatus === 'no_listed_conflict'
            ? 'Cross-contact unverified'
            : dish.eta_minutes
            ? `ETA ~${dish.eta_minutes}m`
            : `ID ${dish.id}`}
        </span>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onAddToCart?.(dish);
          }}
          disabled={disabled || isBlocked || dish.restaurant_is_open === false}
          className={`inline-flex items-center gap-1 rounded-full px-3.5 py-1.5 text-xs font-semibold transition active:scale-95 disabled:opacity-45 disabled:cursor-not-allowed ${
            isBlocked
              ? 'bg-rose-100 text-rose-800 border border-rose-300'
              : 'bg-forest-800 text-cream-50 hover:bg-forest-900'
          }`}
        >
          {isBlocked ? (
            effectiveStatus === 'conflict' ? 'Blocked' : 'Verify First'
          ) : (
            <>
              <Plus className="h-3.5 w-3.5" />
              {dish.restaurant_is_open === false ? 'Closed' : 'Add to Cart'}
            </>
          )}
        </button>
      </div>
    </div>
  );
}
