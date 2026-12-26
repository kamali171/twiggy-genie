import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  CakeSlice,
  Calendar,
  Check,
  Clock,
  Drumstick,
  Flame,
  FolderPlus,
  Heart,
  Inbox,
  LayoutGrid,
  Leaf,
  Moon,
  Repeat2,
  ShoppingBag,
  Star,
  Sun,
  Sunrise,
  Sunset,
  Trash2,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react';
import DishImage from '../components/DishImage';
import { AllergenStatusBadge, CrossContactBadge } from '../components/AllergenBadge';

const MEAL_CATEGORIES = [
  { id: 'morning', label: 'Morning', icon: Sunrise, hint: 'Breakfast & morning meals' },
  { id: 'afternoon', label: 'Afternoon', icon: Sun, hint: 'Lunch & afternoon meals' },
  { id: 'evening', label: 'Evening', icon: Sunset, hint: 'Snacks & evening meals' },
  { id: 'night', label: 'Night', icon: Moon, hint: 'Dinner & night meals' },
  { id: 'sweet', label: 'Sweet', icon: CakeSlice, hint: 'Desserts & sweet treats' },
];

const NAV_CATEGORIES = [
  { id: 'all', label: 'All Saved', icon: LayoutGrid },
  { id: 'veg', label: 'Veg', icon: Leaf },
  { id: 'nonveg', label: 'Non-Veg', icon: Drumstick },
  { id: 'sweet', label: 'Sweet', icon: CakeSlice },
  { id: 'favourites', label: 'Favourites', icon: Heart },
  { id: 'morning', label: 'Morning', icon: Sunrise },
  { id: 'afternoon', label: 'Afternoon', icon: Sun },
  { id: 'evening', label: 'Evening', icon: Sunset },
  { id: 'night', label: 'Night', icon: Moon },
  { id: 'uncategorized', label: 'Uncategorized', icon: Inbox },
];

const MEAL_LABEL_MAP = Object.fromEntries(MEAL_CATEGORIES.map((c) => [c.id, c.label]));

function DietPill({ vegType, jainFriendly }) {
  if (jainFriendly) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-limeaccent-300/95 px-2 py-0.5 text-[11px] font-semibold text-forest-950">
        <span className="h-2 w-2 rounded-full bg-emerald-700" /> Jain
      </span>
    );
  }
  if (vegType === 'veg') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50/95 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
        <span className="h-2 w-2 rounded-full bg-emerald-600" /> Veg
      </span>
    );
  }
  if (vegType === 'egg') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50/95 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
        <span className="h-2 w-2 rounded-full bg-amber-500" /> Egg
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-rose-50/95 px-2 py-0.5 text-[11px] font-semibold text-rose-800">
      <span className="h-2 w-2 rounded-full bg-rose-600" /> Non-Veg
    </span>
  );
}

function formatSavedDate(iso) {
  if (!iso) return 'Recently saved';
  try {
    return new Date(iso).toLocaleDateString('en-IN', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    });
  } catch {
    return 'Recently saved';
  }
}

function isSweetItem(item) {
  const cats = Array.isArray(item.categories) ? item.categories : [];
  const cuisine = (item.restaurant_cuisine || '').trim().toLowerCase();
  return cuisine === 'desserts' || cats.includes('sweet');
}

function matchesCategory(item, categoryId) {
  const cats = Array.isArray(item.categories) ? item.categories : [];
  if (categoryId === 'all') return true;
  if (categoryId === 'veg') return item.veg_type === 'veg';
  if (categoryId === 'nonveg') return item.veg_type === 'nonveg';
  if (categoryId === 'sweet') return isSweetItem(item);
  if (categoryId === 'favourites') return Boolean(item.is_favourite);
  if (categoryId === 'uncategorized') return cats.length === 0 && !isSweetItem(item);
  return cats.includes(categoryId);
}

export default function RepeatFoodsPage({
  items = [],
  loading = false,
  busyId = null,
  onOpenDish,
  onRepeatOrder,
  onRemove,
  onToggleFavourite,
  onUpdateCategories,
  onExplore,
}) {
  const [activeCategory, setActiveCategory] = useState('all');
  const [managingItemId, setManagingItemId] = useState(null);

  const counts = useMemo(() => {
    const c = {
      all: 0,
      veg: 0,
      nonveg: 0,
      sweet: 0,
      favourites: 0,
      morning: 0,
      afternoon: 0,
      evening: 0,
      night: 0,
      uncategorized: 0,
    };
    const seen = new Set();
    for (const item of items) {
      if (seen.has(item.dish_id)) continue;
      seen.add(item.dish_id);
      c.all += 1;
      if (item.veg_type === 'veg') c.veg += 1;
      if (item.veg_type === 'nonveg') c.nonveg += 1;
      const sweet = isSweetItem(item);
      if (sweet) c.sweet += 1;
      if (item.is_favourite) c.favourites += 1;
      const cats = Array.isArray(item.categories)
        ? [...new Set(item.categories.filter((k) => MEAL_LABEL_MAP[k] && k !== 'sweet'))]
        : [];
      if (cats.length === 0 && !sweet) {
        c.uncategorized += 1;
      } else {
        for (const k of cats) {
          c[k] += 1;
        }
      }
    }
    return c;
  }, [items]);

  const filteredItems = useMemo(
    () => items.filter((item) => matchesCategory(item, activeCategory)),
    [items, activeCategory]
  );

  const managingItem = useMemo(
    () => items.find((i) => i.dish_id === managingItemId) || null,
    [items, managingItemId]
  );

  const handleToggleMealCat = (item, catId) => {
    const current = Array.isArray(item.categories) ? item.categories : [];
    const next = current.includes(catId)
      ? current.filter((c) => c !== catId)
      : [...current, catId];
    onUpdateCategories?.(item.dish_id, next);
  };

  if (loading) {
    return <div className="py-16 text-center text-sm text-forest-800/70">Loading your Repeat Foods…</div>;
  }

  return (
    <div className="space-y-6 pb-12">
      {/* Page Heading */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-700 mb-1">
            <Repeat2 className="h-3.5 w-3.5 text-limeaccent-500" /> Quick Re-Add Favorites
          </div>
          <h1 className="font-display text-3xl font-bold text-forest-950">Repeat Foods</h1>
          <p className="text-sm text-forest-800/75">
            Organize your saved dishes by dietary type, favourites, and meal timing — with live price, availability, and allergen checks.
          </p>
        </div>
        <span className="rounded-full bg-forest-800/10 px-3 py-1.5 text-xs font-semibold text-forest-800">
          {counts.all} saved
        </span>
      </div>

      {/* Smart Category Navigation */}
      {items.length > 0 && (
        <div className="space-y-2">
          {/* Desktop clean grid */}
          <div className="hidden md:grid md:grid-cols-3 lg:grid-cols-5 gap-2.5">
            {NAV_CATEGORIES.map(({ id, label, icon: Icon }) => {
              const active = activeCategory === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveCategory(id)}
                  className={`flex items-center justify-between gap-2 rounded-2xl border px-3.5 py-2.5 text-left transition ${
                    active
                      ? 'bg-forest-800 text-cream-50 border-forest-800 shadow-card'
                      : 'bg-white/90 text-forest-900 border-forest-900/10 hover:border-forest-700 hover:bg-white'
                  }`}
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <Icon
                      className={`h-4 w-4 shrink-0 ${
                        active
                          ? 'text-limeaccent-300'
                          : id === 'favourites'
                          ? 'text-rose-500'
                          : id === 'sweet'
                          ? 'text-pink-600'
                          : id === 'veg'
                          ? 'text-emerald-600'
                          : id === 'nonveg'
                          ? 'text-rose-600'
                          : 'text-forest-700'
                      }`}
                    />
                    <span className="text-xs font-semibold truncate">{label}</span>
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      active ? 'bg-limeaccent-400 text-forest-950' : 'bg-cream-200 text-forest-900'
                    }`}
                  >
                    {counts[id] ?? 0}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Mobile horizontally scrollable tabs */}
          <div className="flex md:hidden gap-2 overflow-x-auto pb-1">
            {NAV_CATEGORIES.map(({ id, label, icon: Icon }) => {
              const active = activeCategory === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveCategory(id)}
                  className={`shrink-0 inline-flex items-center gap-1.5 rounded-full border px-3.5 py-2 text-xs font-semibold transition ${
                    active
                      ? 'bg-forest-800 text-cream-50 border-forest-800 shadow-sm'
                      : 'bg-white/90 text-forest-900 border-forest-900/10'
                  }`}
                >
                  <Icon className={`h-3.5 w-3.5 ${active ? 'text-limeaccent-300' : 'text-forest-700'}`} />
                  {label}
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                      active ? 'bg-limeaccent-400 text-forest-950' : 'bg-cream-200 text-forest-900'
                    }`}
                  >
                    {counts[id] ?? 0}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {items.length === 0 ? (
        <div className="glass-panel mx-auto max-w-xl rounded-[2rem] p-12 text-center space-y-4">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-3xl bg-cream-200 text-forest-800">
            <Repeat2 className="h-8 w-8" />
          </div>
          <h2 className="font-display text-2xl font-bold text-forest-950">No saved Repeat Foods yet</h2>
          <p className="text-sm text-forest-800/75">
            Tap the repeat icon on any food card across Home, Discover, Menu, For You, or AI Genie to save your favorites here.
          </p>
          <button onClick={onExplore} className="btn-primary">
            Explore Restaurants
          </button>
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="glass-panel mx-auto max-w-xl rounded-[2rem] p-10 text-center space-y-3">
          <h2 className="font-display text-xl font-bold text-forest-950">
            No dishes in {NAV_CATEGORIES.find((c) => c.id === activeCategory)?.label}
          </h2>
          <p className="text-xs text-forest-800/75">
            Assign saved dishes using the heart or category button on any food card, or switch categories above.
          </p>
          <button
            type="button"
            onClick={() => setActiveCategory('all')}
            className="btn-ghost !text-xs"
          >
            View All Saved ({counts.all})
          </button>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {filteredItems.map((item) => {
            const isBlocked = Boolean(item.safety_blocked) || item.safety_status === 'conflict';
            const canRepeat = item.available && !isBlocked;
            const busy = busyId === item.dish_id;
            const mealCats = Array.isArray(item.categories) ? item.categories : [];

            return (
              <div
                key={item.id}
                role="button"
                tabIndex={0}
                onClick={() => onOpenDish?.({ ...item, id: item.dish_id })}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onOpenDish?.({ ...item, id: item.dish_id });
                  }
                }}
                className="group flex flex-col justify-between overflow-hidden rounded-2xl border border-forest-900/10 bg-white/95 shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift cursor-pointer"
              >
                <div>
                  <DishImage
                    src={item.image_url}
                    alt={item.name}
                    className="h-44 w-full rounded-none"
                    imgClassName="group-hover:scale-105"
                  >
                    <div className="absolute inset-x-0 top-0 flex items-start justify-between p-2.5 bg-gradient-to-b from-black/40 via-black/10 to-transparent">
                      <DietPill vegType={item.veg_type} jainFriendly={item.jain_friendly} />

                      {/* Favourite + Manage Categories + Rating */}
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onToggleFavourite?.(item);
                          }}
                          disabled={busy}
                          title={item.is_favourite ? 'Remove from Favourites' : 'Add to Favourites'}
                          aria-label={item.is_favourite ? 'Remove from Favourites' : 'Add to Favourites'}
                          className={`flex h-7 w-7 items-center justify-center rounded-full shadow-sm transition ${
                            item.is_favourite
                              ? 'bg-rose-600 text-white'
                              : 'bg-cream-50/95 text-forest-900 hover:bg-rose-50 hover:text-rose-600'
                          }`}
                        >
                          <Heart className={`h-3.5 w-3.5 ${item.is_favourite ? 'fill-white' : ''}`} />
                        </button>

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setManagingItemId(item.dish_id);
                          }}
                          disabled={busy}
                          title="Manage categories"
                          aria-label="Manage categories"
                          className="flex h-7 w-7 items-center justify-center rounded-full bg-cream-50/95 text-forest-900 shadow-sm hover:bg-limeaccent-300 transition"
                        >
                          <FolderPlus className="h-3.5 w-3.5" />
                        </button>

                        <span className="inline-flex items-center gap-1 rounded-full bg-forest-950/85 px-2 py-0.5 text-[11px] font-semibold text-cream-50">
                          <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                          {item.rating}
                        </span>
                      </div>
                    </div>

                    {item.restaurant_cuisine && (
                      <span className="pointer-events-none absolute bottom-2 left-2.5 rounded-full bg-cream-50/90 px-2.5 py-0.5 text-[10px] font-semibold text-forest-900">
                        {item.restaurant_cuisine}
                      </span>
                    )}
                    {!item.available && (
                      <span className="pointer-events-none absolute bottom-2 right-2.5 rounded-full bg-rose-600/95 px-2.5 py-0.5 text-[10px] font-bold text-white">
                        Unavailable
                      </span>
                    )}
                  </DishImage>

                  <div className="p-4 pb-2 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="font-semibold text-forest-950 leading-snug line-clamp-2">{item.name}</h3>
                        <p className="mt-0.5 text-xs text-forest-800/70 truncate">
                          {item.restaurant_name}
                          {item.restaurant_city ? ` • ${item.restaurant_city}` : ''}
                        </p>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="rounded-xl bg-cream-100 px-2.5 py-1 text-sm font-bold text-forest-900">
                          ₹{Math.round(item.price)}
                        </div>
                      </div>
                    </div>

                    {/* Assigned Meal-Time / Sweet Category Badges */}
                    <div className="flex flex-wrap items-center gap-1">
                      {isSweetItem(item) && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-pink-100 px-2 py-0.5 text-[10px] font-semibold text-pink-900">
                          <CakeSlice className="h-2.5 w-2.5 text-pink-700" /> Sweet
                        </span>
                      )}
                      {mealCats.filter((c) => c !== 'sweet').length > 0 ? (
                        mealCats
                          .filter((c) => c !== 'sweet')
                          .map((catId) => (
                            <span
                              key={catId}
                              className="inline-flex items-center gap-1 rounded-full bg-forest-800/10 px-2 py-0.5 text-[10px] font-semibold text-forest-900"
                            >
                              {MEAL_LABEL_MAP[catId] || catId}
                            </span>
                          ))
                      ) : !isSweetItem(item) ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-cream-200/80 px-2 py-0.5 text-[10px] font-medium text-forest-800/70">
                          Uncategorized
                        </span>
                      ) : null}
                      {item.is_favourite && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-semibold text-rose-800">
                          <Heart className="h-2.5 w-2.5 fill-rose-600 text-rose-600" /> Favourite
                        </span>
                      )}
                    </div>

                    {/* Price change notice */}
                    {item.price_changed && (
                      <div
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                          item.price_diff > 0
                            ? 'bg-amber-100 text-amber-900'
                            : 'bg-emerald-100 text-emerald-900'
                        }`}
                      >
                        {item.price_diff > 0 ? (
                          <TrendingUp className="h-3 w-3" />
                        ) : (
                          <TrendingDown className="h-3 w-3" />
                        )}
                        Price changed: ₹{Math.round(item.saved_price)} → ₹{Math.round(item.price)}
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-forest-800/75">
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3 w-3" /> {item.prep_minutes} min prep
                      </span>
                      <span>•</span>
                      <span className="inline-flex items-center gap-0.5">
                        <Flame className={`h-3 w-3 ${item.spice_level >= 3 ? 'text-orange-600' : 'text-forest-700/60'}`} />
                        {item.spice_level}/5
                      </span>
                      <span>•</span>
                      <span className="inline-flex items-center gap-1">
                        <Calendar className="h-3 w-3" /> {formatSavedDate(item.created_at)}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <AllergenStatusBadge
                        status={item.safety_status}
                        label={item.safety_label}
                        allergens={item.allergens}
                      />
                    </div>
                    <CrossContactBadge status={item.cross_contact_status} info={item.cross_contact_info} />

                    {item.unavailable_reason && (
                      <p className="flex items-start gap-1.5 rounded-xl bg-rose-50 border border-rose-200 px-2.5 py-1.5 text-[11px] text-rose-900">
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <span>{item.unavailable_reason}</span>
                      </p>
                    )}

                    {item.safety_warning && item.safety_status === 'conflict' && (
                      <p className="rounded-xl bg-rose-50 border border-rose-200 px-2.5 py-1.5 text-[11px] font-medium text-rose-900">
                        {item.safety_warning}
                      </p>
                    )}
                    {item.safety_warning && item.safety_status === 'unknown' && (
                      <p className="rounded-xl bg-amber-50 border border-amber-200 px-2.5 py-1.5 text-[11px] text-amber-900">
                        {item.safety_warning}
                      </p>
                    )}
                  </div>
                </div>

                <div className="px-4 pb-4 pt-2.5 flex items-center justify-between gap-2 border-t border-forest-900/5">
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onRemove?.(item.dish_id);
                    }}
                    disabled={busy}
                    title="Remove from Repeat Foods"
                    className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 transition disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Remove
                  </button>

                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onRepeatOrder?.(item);
                    }}
                    disabled={busy || !canRepeat}
                    className={`inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-xs font-semibold transition active:scale-95 disabled:opacity-45 disabled:cursor-not-allowed ${
                      canRepeat
                        ? 'bg-forest-800 text-cream-50 hover:bg-forest-900'
                        : 'bg-cream-200 text-forest-800/70'
                    }`}
                  >
                    <ShoppingBag className="h-3.5 w-3.5" />
                    {busy ? 'Adding…' : !item.available ? 'Unavailable' : isBlocked ? 'Blocked' : 'Repeat Order'}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Category Management Modal */}
      {managingItem && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-forest-950/60 backdrop-blur-sm p-4"
          onClick={() => setManagingItemId(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-sm rounded-3xl bg-cream-50 p-6 shadow-lift space-y-4"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-display text-lg font-bold text-forest-950">Organize Dish</h3>
                <p className="text-xs text-forest-800/75 line-clamp-1">{managingItem.name}</p>
              </div>
              <button
                type="button"
                onClick={() => setManagingItemId(null)}
                aria-label="Close category manager"
                className="flex h-8 w-8 items-center justify-center rounded-full bg-cream-200 text-forest-900"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Favourite toggle */}
            <button
              type="button"
              onClick={() => onToggleFavourite?.(managingItem)}
              className={`flex w-full items-center justify-between rounded-2xl border px-4 py-3 text-xs font-semibold transition ${
                managingItem.is_favourite
                  ? 'bg-rose-50 border-rose-300 text-rose-900'
                  : 'bg-white border-forest-900/10 text-forest-900 hover:border-rose-300'
              }`}
            >
              <span className="inline-flex items-center gap-2">
                <Heart className={`h-4 w-4 ${managingItem.is_favourite ? 'fill-rose-600 text-rose-600' : 'text-rose-500'}`} />
                Favourites
              </span>
              {managingItem.is_favourite && <Check className="h-4 w-4 text-rose-700" />}
            </button>

            <div className="space-y-1.5">
              <div className="text-[11px] font-bold uppercase tracking-wide text-forest-800/70">
                Meal-Time Categories (select one or more)
              </div>
              {MEAL_CATEGORIES.map(({ id, label, icon: Icon, hint }) => {
                const selected = (managingItem.categories || []).includes(id);
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => handleToggleMealCat(managingItem, id)}
                    className={`flex w-full items-center justify-between rounded-2xl border px-4 py-2.5 text-left transition ${
                      selected
                        ? 'bg-forest-800 text-cream-50 border-forest-800'
                        : 'bg-white text-forest-900 border-forest-900/10 hover:border-forest-700'
                    }`}
                  >
                    <span className="inline-flex items-center gap-2.5">
                      <Icon className={`h-4 w-4 ${selected ? 'text-limeaccent-300' : 'text-forest-700'}`} />
                      <span>
                        <span className="block text-xs font-semibold">{label}</span>
                        <span className={`block text-[10px] ${selected ? 'text-cream-100/80' : 'text-forest-800/60'}`}>
                          {hint}
                        </span>
                      </span>
                    </span>
                    {selected && <Check className="h-4 w-4 text-limeaccent-300" />}
                  </button>
                );
              })}
            </div>

            <div className="text-[11px] text-forest-800/65">
              Dietary classification (<strong>{managingItem.veg_type === 'veg' ? 'Veg' : managingItem.veg_type === 'nonveg' ? 'Non-Veg' : 'Egg'}</strong>) comes automatically from verified dish metadata.
            </div>

            <button
              type="button"
              onClick={() => setManagingItemId(null)}
              className="btn-primary w-full !text-xs"
            >
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
