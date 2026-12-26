import React, { useEffect, useRef, useState } from 'react';
import {
  Clock,
  Flame,
  Info,
  Loader2,
  MapPin,
  Plus,
  Star,
  Store,
  Utensils,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { dishApi } from '../api/client';
import DishImage from './DishImage';
import { AllergenStatusBadge, CrossContactBadge } from './AllergenBadge';
import RepeatFoodButton from './RepeatFoodButton';

function getDietText(vegType, jainFriendly) {
  if (jainFriendly) return 'Vegetarian (Jain-friendly)';
  if (vegType === 'veg') return 'Vegetarian';
  if (vegType === 'egg') return 'Eggetarian';
  if (vegType === 'nonveg') return 'Non-Vegetarian';
  return null;
}

function getFoodTypeText(vegType) {
  if (vegType === 'veg') return 'Veg';
  if (vegType === 'egg') return 'Contains Egg';
  if (vegType === 'nonveg') return 'Non-Veg';
  return null;
}

function DietLabel({ vegType, jainFriendly }) {
  if (jainFriendly) {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-limeaccent-300/60 px-2.5 py-1 text-xs font-semibold text-forest-950">
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-700" />
        Vegetarian (Jain-friendly)
      </span>
    );
  }
  if (vegType === 'veg') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-900">
        <span className="h-2.5 w-2.5 rounded-full bg-emerald-600" />
        Vegetarian
      </span>
    );
  }
  if (vegType === 'egg') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-2.5 py-1 text-xs font-semibold text-amber-900">
        <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
        Eggetarian
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-semibold text-rose-900">
      <span className="h-2.5 w-2.5 rounded-full bg-rose-600" />
      Non-Vegetarian
    </span>
  );
}

function DetailRow({ label, value, missingText = 'Not provided by restaurant' }) {
  const unavailable =
    value === null ||
    value === undefined ||
    value === '' ||
    (Array.isArray(value) && value.length === 0);
  return (
    <div className="rounded-xl bg-cream-100/90 px-3 py-2 min-w-0">
      <div className="text-[10px] font-semibold uppercase tracking-wide text-forest-800/65">
        {label}
      </div>
      <div
        className={`mt-0.5 text-xs font-semibold break-words ${
          unavailable ? 'text-forest-800/55 italic font-normal' : 'text-forest-950'
        }`}
      >
        {unavailable ? missingText : Array.isArray(value) ? value.join(', ') : value}
      </div>
    </div>
  );
}

function FoodImagePanel({
  imageUrl,
  name,
  rating,
  cuisine,
  zoomed,
  onToggleZoom,
  className = '',
  imgHeightClass = 'h-56 sm:h-full',
}) {
  return (
    <div className={`relative shrink-0 bg-forest-950 ${className}`}>
      <DishImage
        src={imageUrl}
        alt={name}
        className={`${imgHeightClass} w-full rounded-none`}
        imgClassName={zoomed ? 'scale-150 cursor-zoom-out' : 'cursor-zoom-in'}
      >
        <button
          type="button"
          onClick={onToggleZoom}
          aria-label={zoomed ? 'Zoom out image' : 'Zoom in image'}
          className="absolute inset-0 z-0"
        />
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onToggleZoom();
          }}
          className="absolute bottom-3 right-3 z-10 inline-flex items-center gap-1 rounded-full bg-black/60 px-3 py-1.5 text-[11px] font-semibold text-cream-50 backdrop-blur-sm hover:bg-black/80 transition"
        >
          {zoomed ? <ZoomOut className="h-3.5 w-3.5" /> : <ZoomIn className="h-3.5 w-3.5" />}
          {zoomed ? 'Reset' : 'Zoom'}
        </button>
        <div className="absolute left-3 top-3 z-10 flex items-center gap-1.5">
          <span className="inline-flex items-center gap-1 rounded-full bg-forest-950/85 px-2.5 py-1 text-xs font-bold text-limeaccent-300 backdrop-blur-sm">
            <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
            {rating ?? '—'}
          </span>
          {cuisine && (
            <span className="rounded-full bg-cream-50/95 px-2.5 py-1 text-[11px] font-semibold text-forest-900">
              {cuisine}
            </span>
          )}
        </div>
      </DishImage>
    </div>
  );
}

/**
 * Single reusable Food Details modal across the entire application.
 * - Strictly bounded to max-h-[90vh] with proper flexbox height constraints so scrolling
 *   works reliably with mouse wheel, touch, and keyboard on both desktop and mobile.
 * - Desktop: fixed image column on the left + independently scrollable details column on the right.
 * - Mobile: full-height bottom-sheet where the entire content (image + details) scrolls smoothly
 *   above a sticky bottom action bar.
 * - Close button remains fixed/accessible even while scrolled.
 * - Background scrolling is locked while open and cleanly restored on close.
 * - Never invents missing ingredients, serving sizes, allergens, or preparation methods.
 */
export default function FoodDetailsModal({
  dish,
  onClose,
  onAddToCart,
  isSaved = false,
  repeatBusy = false,
  onToggleRepeat,
  onOpenRestaurant,
}) {
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const scrollContainerRef = useRef(null);

  const dishId = dish?.dish_id || dish?.id;

  // Fetch authoritative live dish details whenever a new dish opens
  useEffect(() => {
    if (!dishId) return undefined;
    let cancelled = false;
    setDetail(null);
    setZoomed(false);
    setLoading(true);
    dishApi
      .details(dishId)
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch(() => {
        if (!cancelled) setDetail(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [dishId]);

  // Reset scroll position and move keyboard focus into scrollable area on open
  useEffect(() => {
    if (!dishId) return;
    if (scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop = 0;
      scrollContainerRef.current.focus({ preventScroll: true });
    }
  }, [dishId]);

  // Escape key & rock-solid background scroll lock (body + html)
  useEffect(() => {
    if (!dishId) return undefined;
    const prevBodyOverflow = document.body.style.overflow;
    const prevHtmlOverflow = document.documentElement.style.overflow;
    const prevOverscroll = document.body.style.overscrollBehavior;
    document.body.style.overflow = 'hidden';
    document.documentElement.style.overflow = 'hidden';
    document.body.style.overscrollBehavior = 'none';

    const onKeyDown = (e) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevBodyOverflow;
      document.documentElement.style.overflow = prevHtmlOverflow;
      document.body.style.overscrollBehavior = prevOverscroll;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [dishId, onClose]);

  if (!dish) return null;

  const view = detail || dish;
  const rest = detail?.restaurant || null;
  const name = view.name || view.dish_name || dish.dish_name || dish.name;
  const price = Number(view.price ?? dish.price ?? 0);
  const vegType = view.veg_type || dish.veg_type;
  const jainFriendly = Boolean(view.jain_friendly ?? dish.jain_friendly);
  const spiceLevel = view.spice_level ?? dish.spice_level;
  const prepMinutes = view.prep_minutes ?? dish.prep_minutes;
  const etaMinutes = view.eta_minutes ?? dish.eta_minutes;
  const restName = rest?.name || view.restaurant_name || dish.restaurant_name || 'Not provided by restaurant';
  const restCity = rest?.city || view.restaurant_city || dish.restaurant_city;
  const restCuisine = rest?.cuisine || view.restaurant_cuisine || dish.restaurant_cuisine;
  const categoryVal = view.category || restCuisine || null;
  const cuisineCategoryDisplay =
    restCuisine && view.category && view.category.toLowerCase() !== restCuisine.toLowerCase()
      ? `${restCuisine} • ${view.category}`
      : categoryVal;
  const portionInfo = view.portion_info ?? dish.portion_info ?? null;
  const ingredients = Array.isArray(view.ingredients) ? view.ingredients : null;
  const servingSize = view.serving_size ?? null;
  const description = (view.description || '').trim() || null;
  const restRating = rest?.rating ?? view.restaurant_rating ?? dish.restaurant_rating;
  const restOpen = rest?.is_open ?? view.restaurant_is_open ?? dish.restaurant_is_open;
  const restOpenHours = rest?.open_hours;
  const restDistance = rest?.distance_km;
  const allergens = view.allergens || dish.allergens || [];
  const allergenStatus = view.allergen_status || dish.allergen_status || (allergens.length ? 'listed' : 'unknown');
  const safetyStatus = view.safety_status || dish.safety_status || (allergens.length ? 'listed' : 'unknown');
  const safetyLabel = view.safety_label || dish.safety_label;
  const safetyWarning = view.safety_warning || dish.safety_warning;
  const isBlocked = Boolean(view.safety_blocked ?? dish.safety_blocked) || safetyStatus === 'conflict';
  const ccStatus = view.cross_contact_status || rest?.cross_contact_status || 'unverified';
  const ccInfo = view.cross_contact_info || rest?.cross_contact_info || null;
  const dishObjForActions = {
    ...view,
    id: dishId,
    name,
    price,
    restaurant_is_open: restOpen,
    safety_status: safetyStatus,
    safety_blocked: isBlocked,
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center overflow-hidden bg-forest-950/65 backdrop-blur-sm p-0 sm:p-4 overscroll-contain"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`${name} details`}
    >
      {/* Flex-row on desktop with explicit viewport-bounded height guarantees inner overflow-y-auto scrolls */}
      <div
        onClick={(e) => e.stopPropagation()}
        className="relative flex flex-col sm:flex-row w-full sm:max-w-4xl h-[90vh] sm:h-[85vh] max-h-[90vh] rounded-t-[2rem] sm:rounded-[2rem] bg-cream-50 shadow-lift overflow-hidden"
      >
        {/* Persistent Close button (always accessible regardless of scroll position) */}
        <button
          type="button"
          onClick={onClose}
          aria-label="Close food details"
          className="absolute right-3.5 top-3.5 z-30 flex h-9 w-9 items-center justify-center rounded-full bg-cream-50/95 text-forest-950 border border-forest-900/15 shadow-md hover:bg-white focus:outline-none focus:ring-2 focus:ring-forest-700 transition"
        >
          <X className="h-4 w-4" />
        </button>

        {/* Desktop-only pinned Left Column: Food Image stays stable while details scroll */}
        <FoodImagePanel
          imageUrl={view.image_url || dish.image_url}
          name={name}
          rating={view.rating ?? dish.rating}
          cuisine={restCuisine}
          zoomed={zoomed}
          onToggleZoom={() => setZoomed((z) => !z)}
          className="hidden sm:block sm:w-[42%] sm:h-full"
          imgHeightClass="h-full"
        />

        {/* Right Column (Desktop) / Full Body + Footer (Mobile) */}
        <div className="flex flex-col flex-1 min-h-0 h-full overflow-hidden sm:w-[58%]">
          {/* Scrollable Content Region: keyboard-focusable, touch-smooth, overscroll-contained */}
          <div
            ref={scrollContainerRef}
            tabIndex={0}
            style={{ WebkitOverflowScrolling: 'touch' }}
            className="flex-1 min-h-0 overflow-y-auto overscroll-contain focus:outline-none"
          >
            {/* Mobile-only Image Banner inside scroll area so full sheet scrolls cleanly */}
            <FoodImagePanel
              imageUrl={view.image_url || dish.image_url}
              name={name}
              rating={view.rating ?? dish.rating}
              cuisine={restCuisine}
              zoomed={zoomed}
              onToggleZoom={() => setZoomed((z) => !z)}
              className="sm:hidden w-full"
              imgHeightClass="h-56"
            />

            <div className="p-5 sm:p-6 space-y-4">
              {/* Basic Info */}
              <div className="sm:pr-10 space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <DietLabel vegType={vegType} jainFriendly={jainFriendly} />
                  <span className="rounded-full bg-cream-200 px-2.5 py-0.5 text-[11px] font-mono font-semibold text-forest-800">
                    ID: {dishId}
                  </span>
                </div>
                <h2 className="font-display text-2xl sm:text-3xl font-bold text-forest-950 leading-tight break-words">
                  {name}
                </h2>
                <div className="flex flex-wrap items-center gap-2 text-xs text-forest-800/80">
                  <span className="font-semibold text-forest-900">{restName}</span>
                  {restCity && (
                    <>
                      <span>•</span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3 w-3 text-emerald-700" /> {restCity}
                      </span>
                    </>
                  )}
                </div>
                <div className="pt-1 flex items-baseline gap-2">
                  <span className="font-display text-2xl font-bold text-forest-950">
                    ₹{price.toFixed(2)}
                  </span>
                  {detail?.price_changed && (
                    <span className="text-xs font-semibold text-amber-800">
                      (Updated from ₹{detail.saved_price})
                    </span>
                  )}
                </div>
              </div>

              {loading && (
                <div className="inline-flex items-center gap-1.5 text-[11px] text-forest-700">
                  <Loader2 className="h-3 w-3 animate-spin" /> Loading latest catalog details…
                </div>
              )}

              {/* DESCRIPTION */}
              <div className="rounded-2xl border border-forest-900/10 bg-white/95 p-3.5 space-y-1.5">
                <div className="text-[11px] font-bold uppercase tracking-wide text-forest-800/70">
                  Description
                </div>
                <p
                  className={`text-xs leading-relaxed break-words ${
                    description ? 'text-forest-900' : 'text-forest-800/55 italic'
                  }`}
                >
                  {description || 'Not provided by restaurant'}
                </p>
              </div>

              {/* FOOD DETAILS */}
              <div className="space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-forest-900">
                  <Utensils className="h-3.5 w-3.5 text-forest-700" /> Food Details
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <div className="sm:col-span-2">
                    <DetailRow
                      label="Ingredients"
                      value={ingredients}
                      missingText="Not provided by restaurant"
                    />
                  </div>
                  <DetailRow
                    label="Spice Level"
                    value={
                      spiceLevel != null ? (
                        <span className="inline-flex items-center gap-1">
                          <Flame
                            className={`h-3.5 w-3.5 ${
                              spiceLevel >= 3 ? 'text-orange-600' : 'text-forest-700/60'
                            }`}
                          />
                          {spiceLevel} / 5
                        </span>
                      ) : null
                    }
                  />
                  <DetailRow
                    label="Preparation Time"
                    value={
                      prepMinutes != null ? (
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3.5 w-3.5 text-forest-700" />
                          {prepMinutes} min
                        </span>
                      ) : null
                    }
                  />
                  <DetailRow label="Cuisine / Category" value={cuisineCategoryDisplay} />
                  <DetailRow
                    label="Serving Size"
                    value={servingSize}
                    missingText="Not provided by restaurant"
                  />
                  <DetailRow
                    label="Portion / Variant"
                    value={portionInfo}
                    missingText="Not provided by restaurant"
                  />
                  <DetailRow
                    label="Dietary Classification"
                    value={getDietText(vegType, jainFriendly)}
                  />
                  <DetailRow label="Food Type" value={getFoodTypeText(vegType)} />
                </div>
              </div>

              {/* ALLERGEN & SAFETY STATUS */}
              <div className="rounded-2xl border border-forest-900/10 bg-white/95 p-3.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-forest-900">
                    <Info className="h-3.5 w-3.5 text-forest-700" /> Allergen &amp; Safety Status
                  </span>
                  <AllergenStatusBadge
                    status={safetyStatus}
                    label={safetyLabel}
                    allergens={allergens}
                  />
                </div>
                <div className="text-xs text-forest-800/85 break-words">
                  <strong>Recorded Allergens:</strong>{' '}
                  {allergenStatus === 'listed' && allergens.length > 0 ? (
                    allergens.join(', ')
                  ) : (
                    <span className="italic text-amber-800">
                      Not provided by restaurant (incomplete catalog data — please verify before ordering)
                    </span>
                  )}
                </div>
                {safetyWarning && (
                  <p
                    className={`rounded-xl px-3 py-2 text-xs leading-relaxed break-words ${
                      safetyStatus === 'conflict'
                        ? 'bg-rose-50 border border-rose-200 text-rose-900 font-medium'
                        : safetyStatus === 'unknown'
                        ? 'bg-amber-50 border border-amber-200 text-amber-900'
                        : 'bg-cream-100 border border-forest-900/10 text-forest-800'
                    }`}
                  >
                    {safetyWarning}
                  </p>
                )}
                <CrossContactBadge status={ccStatus} info={ccInfo} />
                {ccStatus !== 'reported' && (
                  <p className="text-[11px] text-forest-800/65">
                    <strong>Cross-contact disclaimer:</strong> Kitchen cross-contact status is unverified and has not been reported by the restaurant.
                  </p>
                )}
              </div>

              {/* RESTAURANT DETAILS */}
              <div className="rounded-2xl border border-forest-900/10 bg-white/95 p-3.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-forest-900">
                    <Store className="h-3.5 w-3.5 text-forest-700" /> Restaurant Details
                  </span>
                  {restOpen != null && (
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                        restOpen ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'
                      }`}
                    >
                      {restOpen ? 'Open for Orders' : 'Closed'}
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-forest-950 break-words">{restName}</div>
                    <div className="text-xs text-forest-800/75 break-words">
                      {restCity || 'Location not provided by restaurant'}
                      {restDistance != null ? ` • ${restDistance} km away` : ''}
                      {restOpenHours ? ` • ${restOpenHours}` : ''}
                    </div>
                  </div>
                  <div className="text-right text-xs shrink-0">
                    <div className="inline-flex items-center gap-1 font-bold text-forest-900">
                      <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                      {restRating ?? '—'}
                    </div>
                    {etaMinutes != null && (
                      <div className="text-[11px] text-forest-800/70">ETA ~{etaMinutes} min</div>
                    )}
                  </div>
                </div>
                {onOpenRestaurant && (view.restaurant_id || dish.restaurant_id) && (
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      onOpenRestaurant(view.restaurant_id || dish.restaurant_id);
                    }}
                    className="text-xs font-semibold text-forest-800 underline hover:text-forest-950"
                  >
                    View full restaurant menu →
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Sticky / Fixed bottom action footer — always accessible */}
          <div className="shrink-0 border-t border-forest-900/10 bg-cream-50/98 backdrop-blur-sm px-4 sm:px-5 py-3 flex flex-wrap items-center justify-between gap-2.5">
            <RepeatFoodButton
              dish={dishObjForActions}
              saved={isSaved}
              busy={repeatBusy}
              onToggle={onToggleRepeat}
              variant="button"
            />
            <button
              type="button"
              onClick={() => onAddToCart(dishObjForActions)}
              disabled={isBlocked || restOpen === false}
              className={`flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 rounded-full px-6 py-2.5 text-sm font-bold shadow-card transition active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed ${
                isBlocked
                  ? 'bg-rose-100 text-rose-800 border border-rose-300'
                  : 'bg-forest-800 text-cream-50 hover:bg-forest-900'
              }`}
            >
              {isBlocked ? (
                safetyStatus === 'conflict' ? 'Blocked (Allergen Conflict)' : 'Verify Allergens First'
              ) : restOpen === false ? (
                'Restaurant Closed'
              ) : (
                <>
                  <Plus className="h-4 w-4" />
                  Add to Cart • ₹{Math.round(price)}
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
