import React from 'react';
import { Check, Loader2, Repeat2 } from 'lucide-react';

/**
 * Reusable Repeat Food action button.
 * - `variant="overlay"`: compact circular button for the top-right corner of food card images.
 *   Always visible on mobile & when already saved; appears smoothly on hover on desktop.
 * - `variant="button"`: labeled pill button for FoodDetailsModal or RepeatFoodsPage.
 * Always stops event propagation so clicking never opens the parent dish modal.
 */
export default function RepeatFoodButton({
  dish,
  saved = false,
  busy = false,
  onToggle,
  variant = 'overlay',
  className = '',
}) {
  const handleClick = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (busy || !onToggle || !dish) return;
    onToggle(dish, saved);
  };

  const title = saved ? 'Saved in Repeat Foods (click to remove)' : 'Save to Repeat Foods';

  if (variant === 'button') {
    return (
      <button
        type="button"
        onClick={handleClick}
        disabled={busy}
        title={title}
        aria-label={title}
        aria-pressed={saved}
        className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2.5 text-xs font-semibold transition active:scale-95 disabled:opacity-60 ${
          saved
            ? 'bg-limeaccent-400/35 border border-forest-800/30 text-forest-950 hover:bg-limeaccent-400/55'
            : 'bg-cream-200 border border-forest-900/15 text-forest-900 hover:bg-cream-100'
        } ${className}`}
      >
        {busy ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
        ) : saved ? (
          <Check className="h-3.5 w-3.5 text-emerald-700" />
        ) : (
          <Repeat2 className="h-3.5 w-3.5" />
        )}
        <span>{saved ? 'Saved in Repeat' : 'Repeat Food'}</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={busy}
      title={title}
      aria-label={title}
      aria-pressed={saved}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-full shadow-md backdrop-blur-sm transition-all duration-200 hover:scale-110 active:scale-95 disabled:opacity-60 ${
        saved
          ? 'bg-limeaccent-400 text-forest-950 opacity-100'
          : 'bg-cream-50/95 text-forest-900 border border-forest-900/15 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 sm:focus:opacity-100'
      } ${className}`}
    >
      {busy ? (
        <Loader2 className="h-3.5 w-3.5 animate-spin" />
      ) : saved ? (
        <Check className="h-3.5 w-3.5 stroke-[2.5]" />
      ) : (
        <Repeat2 className="h-4 w-4" />
      )}
    </button>
  );
}
