import React, { useState } from 'react';
import { AlertTriangle, ArrowLeft, CheckCircle2, Clock, MapPin, ShieldCheck } from 'lucide-react';
import DishImage from '../components/DishImage';
import { AllergenStatusBadge, CrossContactBadge } from '../components/AllergenBadge';

export default function OrderConfirmationView({ preview, onConfirm, onBack, submitting }) {
  const [address, setAddress] = useState(preview?.delivery_address || '');
  const [explicitAgree, setExplicitAgree] = useState(false);
  const [highValueAck, setHighValueAck] = useState(false);

  if (!preview) {
    return (
      <div className="glass-panel mx-auto max-w-lg rounded-3xl p-8 text-center space-y-3">
        <p className="text-sm text-forest-800/80">No active order preview. Please preview your cart first.</p>
        <button onClick={onBack} className="btn-primary">Back to Cart</button>
      </div>
    );
  }

  const hasBlockedAllergen = Boolean(preview.items?.some((it) => it.safety_blocked || it.safety_status === 'conflict'));
  const canConfirm =
    explicitAgree &&
    preview.restaurant_is_open &&
    !hasBlockedAllergen &&
    (!preview.high_value_confirmation_required || highValueAck);

  return (
    <div className="mx-auto max-w-2xl space-y-5 pb-12">
      <button onClick={onBack} className="btn-ghost text-xs">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to cart
      </button>

      <div className="glass-panel rounded-[2rem] p-6 sm:p-8 space-y-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1 rounded-full bg-limeaccent-400/30 px-3 py-1 text-xs font-bold text-forest-950">
              <ShieldCheck className="h-3.5 w-3.5" /> Explicit Confirmation Gate
            </span>
            <h1 className="mt-2 font-display text-3xl font-bold text-forest-950">
              Confirm Your Order
            </h1>
            <p className="text-sm text-forest-800/75">
              Customer: <strong>{preview.customer_name || 'Guest'}</strong> • From{' '}
              <strong>{preview.restaurant_name}</strong> ({preview.restaurant_id})
            </p>
          </div>
          <div className="text-right">
            <div className="text-xs text-forest-800/65">Est. Delivery</div>
            <div className="inline-flex items-center gap-1 font-bold text-forest-950">
              <Clock className="h-4 w-4 text-emerald-700" /> ~{preview.eta_minutes} min
            </div>
          </div>
        </div>

        {/* Address */}
        <div className="space-y-1.5">
          <label className="text-xs font-semibold text-forest-900 flex items-center gap-1.5">
            <MapPin className="h-3.5 w-3.5" /> Delivery Address
          </label>
          <input
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            className="w-full rounded-2xl border border-forest-900/15 bg-white px-4 py-2.5 text-sm outline-none focus:border-forest-800"
          />
        </div>

        {/* Items */}
        <div className="rounded-2xl bg-cream-100 p-4 space-y-2 text-sm">
          {preview.items.map((item) => (
            <div key={item.dish_id} className="space-y-1">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <DishImage
                    src={item.image_url}
                    alt={item.dish_name}
                    className="h-12 w-12 shrink-0 rounded-xl border border-forest-900/10"
                  />
                  <div className="min-w-0">
                    <span className="block truncate font-medium text-forest-950">
                      {item.quantity}× {item.dish_name}
                    </span>
                    <AllergenStatusBadge
                      status={item.safety_status}
                      label={item.safety_label}
                      allergens={item.allergens}
                      className="mt-1"
                    />
                  </div>
                </div>
                <span className="shrink-0 font-semibold">₹{item.line_total.toFixed(2)}</span>
              </div>
              <CrossContactBadge status={item.cross_contact_status} info={item.cross_contact_info} />
              {item.safety_warning && (
                <p className={`text-[11px] pl-15 ${item.safety_status === 'conflict' ? 'text-rose-800 font-semibold' : 'text-amber-800'}`}>
                  {item.safety_warning}
                </p>
              )}
            </div>
          ))}
          <div className="border-t border-forest-900/10 pt-2 space-y-1 text-xs text-forest-800/80">
            <div className="flex justify-between"><span>Subtotal</span><span>₹{preview.subtotal.toFixed(2)}</span></div>
            <div className="flex justify-between"><span>GST (5%)</span><span>₹{preview.tax_amount.toFixed(2)}</span></div>
            <div className="flex justify-between"><span>Delivery Fee</span><span>{preview.delivery_fee === 0 ? 'FREE' : `₹${preview.delivery_fee.toFixed(2)}`}</span></div>
          </div>
          <div className="border-t border-forest-900/15 pt-2 flex justify-between text-base font-bold text-forest-950">
            <span>Final Total</span>
            <span>₹{preview.total_amount.toFixed(2)}</span>
          </div>
        </div>

        {/* Warnings */}
        {!preview.within_user_budget && (
          <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 flex gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>This total (₹{preview.total_amount.toFixed(2)}) exceeds your saved profile budget of ₹{preview.user_budget.toFixed(0)}.</span>
          </div>
        )}

        {preview.allergen_notice && (
          <div className="rounded-2xl bg-cream-200/70 p-3 text-xs text-forest-800">
            {preview.allergen_notice}
          </div>
        )}

        {preview.allergen_warnings?.length > 0 && (
          <div className="rounded-2xl bg-amber-50 border border-amber-200 p-3.5 text-xs text-amber-900 space-y-1">
            <div className="font-semibold">Allergen &amp; Dietary Disclosures:</div>
            {preview.allergen_warnings.map((w, i) => <div key={i}>• {w}</div>)}
          </div>
        )}

        {/* Explicit checkboxes */}
        <div className="space-y-2.5">
          <label className="flex items-start gap-2.5 rounded-2xl border border-forest-900/15 bg-white p-3.5 text-xs text-forest-900 cursor-pointer">
            <input
              type="checkbox"
              checked={explicitAgree}
              onChange={(e) => setExplicitAgree(e.target.checked)}
              className="mt-0.5 accent-forest-800"
            />
            <span>
              I have reviewed the items, allergen disclosures, delivery address, and final total of{' '}
              <strong>₹{preview.total_amount.toFixed(2)}</strong>, and I explicitly confirm placing this order.
            </span>
          </label>

          {preview.high_value_confirmation_required && (
            <label className="flex items-start gap-2.5 rounded-2xl border border-rose-300 bg-rose-50 p-3.5 text-xs text-rose-900 cursor-pointer">
              <input
                type="checkbox"
                checked={highValueAck}
                onChange={(e) => setHighValueAck(e.target.checked)}
                className="mt-0.5 accent-rose-600"
              />
              <span>
                <strong>High-Value Order Confirmation:</strong> This order exceeds ₹{preview.high_value_threshold}. I confirm I intentionally want to place it.
              </span>
            </label>
          )}
        </div>

        <button
          disabled={!canConfirm || submitting}
          onClick={() =>
            onConfirm({
              confirmed: true,
              confirmation_token: preview.confirmation_token,
              high_value_confirmed: preview.high_value_confirmation_required ? highValueAck : false,
              delivery_address: address,
            })
          }
          className="btn-primary w-full py-3.5 text-sm"
        >
          <CheckCircle2 className="h-4 w-4" />
          {submitting ? 'Placing order…' : `Place Order • ₹${preview.total_amount.toFixed(2)}`}
        </button>
      </div>
    </div>
  );
}
