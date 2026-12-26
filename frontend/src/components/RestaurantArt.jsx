import React, { useEffect, useRef, useState } from 'react';
import {
  ChefHat,
  Coffee,
  Flame,
  IceCreamCone,
  Leaf,
  Salad,
  Fish,
  Soup,
  Utensils,
} from 'lucide-react';

const CUISINE_STYLES = {
  'South Indian': {
    bg: 'from-emerald-900 via-forest-800 to-teal-700',
    accent: 'text-limeaccent-300',
    Icon: Coffee,
  },
  'North Indian': {
    bg: 'from-amber-900 via-orange-800 to-yellow-700',
    accent: 'text-amber-200',
    Icon: Flame,
  },
  Chinese: {
    bg: 'from-rose-950 via-red-900 to-amber-800',
    accent: 'text-amber-200',
    Icon: Soup,
  },
  'Street Food': {
    bg: 'from-orange-900 via-amber-800 to-lime-800',
    accent: 'text-limeaccent-300',
    Icon: Utensils,
  },
  Healthy: {
    bg: 'from-forest-900 via-emerald-800 to-lime-700',
    accent: 'text-limeaccent-300',
    Icon: Salad,
  },
  Seafood: {
    bg: 'from-cyan-950 via-teal-900 to-emerald-800',
    accent: 'text-cyan-200',
    Icon: Fish,
  },
  Biryani: {
    bg: 'from-stone-900 via-amber-900 to-forest-900',
    accent: 'text-amber-300',
    Icon: ChefHat,
  },
  Desserts: {
    bg: 'from-fuchsia-950 via-rose-900 to-amber-800',
    accent: 'text-pink-200',
    Icon: IceCreamCone,
  },
};

const FALLBACK_RESTAURANT_COVER = '/images/restaurants/placeholder.svg';

/**
 * Displays a restaurant's dedicated cover image (strictly mapped by restaurant_id
 * from /images/restaurants/*, never random dish photos or array-index picks).
 */
export default function RestaurantArt({
  cuisine,
  label,
  imageUrl,
  alt,
  className = 'h-32',
  compact = false,
}) {
  const style = CUISINE_STYLES[cuisine] || {
    bg: 'from-forest-900 via-forest-800 to-emerald-700',
    accent: 'text-limeaccent-300',
    Icon: Leaf,
  };
  const { Icon } = style;

  const resolvedUrl = imageUrl || FALLBACK_RESTAURANT_COVER;
  const imgRef = useRef(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
    if (imgRef.current && imgRef.current.complete && imgRef.current.naturalWidth === 0) {
      setFailed(true);
    }
  }, [resolvedUrl]);

  return (
    <div
      className={`relative overflow-hidden rounded-2xl bg-gradient-to-br ${style.bg} ${className} flex flex-col justify-between p-3.5`}
    >
      {resolvedUrl && !failed ? (
        <>
          <img
            ref={imgRef}
            src={resolvedUrl}
            alt={alt || `${cuisine || 'Restaurant'} cover`}
            loading="lazy"
            decoding="async"
            onError={() => setFailed(true)}
            className="absolute inset-0 h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
          />
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/55 via-transparent to-black/30" />
        </>
      ) : (
        <>
          <div className="pointer-events-none absolute -right-8 -top-8 h-28 w-28 rounded-full bg-white/10 blur-xl" />
          <div className="pointer-events-none absolute -bottom-8 -left-6 h-24 w-24 rounded-full bg-limeaccent-400/20 blur-xl" />
        </>
      )}

      <div className="relative flex items-center justify-between">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-black/45 px-2.5 py-1 text-[11px] font-semibold tracking-wide text-cream-50 backdrop-blur-sm">
          {cuisine || 'Curated'}
        </span>
        <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-black/35 backdrop-blur-sm">
          <Icon className={`h-4 w-4 ${style.accent} drop-shadow`} />
        </span>
      </div>
      {label && !compact && (
        <div className="relative text-xs font-semibold text-cream-50 drop-shadow truncate">
          {label}
        </div>
      )}
    </div>
  );
}
