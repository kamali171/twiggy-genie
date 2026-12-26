import React, { useEffect, useRef, useState } from 'react';
import { Loader2, Plus, ShoppingCart, X } from 'lucide-react';
import DishImage from './DishImage';

/**
 * Compact 22Yards-style bottom-right Add to Cart notification popup.
 * Displays real backend-synced dish data, quantity, unit price, live totals,
 * and an "ADD ONE MORE" button with automatic 5-second dismissal.
 */
export default function AddToCartToast({
  data, // { item, cart, seq }
  onClose,
  onAddOneMore,
  busy = false,
}) {
  const timerRef = useRef(null);
  const [hovered, setHovered] = useState(false);

  useEffect(() => {
    if (!data?.item) return undefined;
    if (hovered || busy) return undefined;
    timerRef.current = setTimeout(() => {
      onClose?.();
    }, 5000);
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [data?.seq, data?.item?.dish_id, data?.item?.quantity, hovered, busy, onClose]);

  if (!data?.item) return null;

  const { item, cart } = data;
  const qty = Number(item.quantity || 1);
  const unitPrice = Number(item.unit_price || 0);
  const lineTotal = Number(item.line_total ?? unitPrice * qty);
  const restaurantName = item.restaurant_name || cart?.restaurant_name || 'Restaurant';
  const totalAmount = Number(cart?.total_amount ?? lineTotal);
  const cartCount = Number(cart?.item_count ?? qty);

  return (
    <div
      role="status"
      aria-live="polite"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      className="fixed bottom-4 left-4 right-4 sm:left-auto sm:right-5 sm:bottom-5 z-50 sm:w-[372px] overflow-hidden rounded-xl bg-white shadow-[0_18px_48px_rgba(0,0,0,0.26)] ring-1 ring-black/15 animate-cart-toast"
    >
      {/* Black Header */}
      <div className="flex items-center justify-between gap-2 bg-neutral-950 px-4 py-2.5 text-white">
        <div className="flex items-center gap-2 min-w-0">
          <ShoppingCart className="h-4 w-4 shrink-0 text-white" />
          <span className="truncate text-[11px] font-bold uppercase tracking-[0.09em]">
            ITEM ADDED TO YOUR CART
          </span>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close notification"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-white/75 hover:bg-white/15 hover:text-white transition"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>

      {/* White Body */}
      <div className="p-4 space-y-3 bg-white">
        <div className="flex items-start gap-3">
          <DishImage
            src={item.image_url}
            alt={item.dish_name}
            className="h-16 w-16 shrink-0 rounded-lg border border-neutral-200 bg-neutral-100"
          />
          <div className="min-w-0 flex-1">
            <h4 className="truncate text-sm font-bold text-neutral-950 leading-snug">
              {item.dish_name}
            </h4>
            <p className="mt-0.5 truncate text-xs text-neutral-500">
              {restaurantName}
            </p>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex items-center rounded-md bg-neutral-100 px-2 py-0.5 text-[11px] font-bold text-neutral-900">
                  Qty: {qty}
                </span>
                <span className="text-xs text-neutral-500">
                  ₹{unitPrice.toFixed(0)} each
                </span>
              </div>
              <span className="text-sm font-bold text-neutral-950">
                ₹{lineTotal.toFixed(0)}
              </span>
            </div>
          </div>
        </div>

        {/* Footer: live cart summary + ADD ONE MORE */}
        <div className="flex items-center justify-between gap-3 border-t border-neutral-200 pt-3">
          <div className="min-w-0">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-neutral-400">
              Cart ({cartCount} item{cartCount === 1 ? '' : 's'})
            </div>
            <div className="text-xs font-bold text-neutral-900">
              Total ₹{totalAmount.toFixed(2)}
              <span className="ml-1 font-normal text-[10px] text-neutral-500">incl. GST &amp; delivery</span>
            </div>
          </div>

          <button
            type="button"
            disabled={busy || qty >= 50}
            onClick={() => onAddOneMore?.(item.dish_id)}
            className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg bg-neutral-950 px-3.5 py-2 text-[11px] font-bold uppercase tracking-wider text-white shadow-sm transition hover:bg-neutral-800 active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Plus className="h-3.5 w-3.5" />
            )}
            ADD ONE MORE
          </button>
        </div>
      </div>

      {/* Subtle 5s auto-dismiss progress bar (resets on each update, pauses on hover) */}
      {!hovered && !busy && (
        <div className="h-0.5 w-full bg-neutral-100 overflow-hidden">
          <div
            key={`${data.seq}_${qty}`}
            className="h-full bg-neutral-950 animate-cart-progress"
          />
        </div>
      )}
    </div>
  );
}
