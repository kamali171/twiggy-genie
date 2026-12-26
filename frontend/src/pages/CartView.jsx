import React from 'react';
import {
  AlertTriangle,
  ArrowRight,
  MapPin,
  Minus,
  Plus,
  ShoppingBag,
  Trash2,
  User,
} from 'lucide-react';
import DishImage from '../components/DishImage';
import { AllergenStatusBadge, CrossContactBadge } from '../components/AllergenBadge';

export default function CartView({ cart, user, onMutateCart, onClearCart, onPreviewOrder, onExplore }) {
  const customerName = cart?.customer_name || user?.name || 'Guest Customer';
  const customerCity = cart?.customer_city || user?.city || '';
  const deliveryAddress = cart?.delivery_address || user?.address || '';
  const hasBlockedAllergen = Boolean(cart?.items?.some((it) => it.safety_blocked || it.safety_status === 'conflict'));

  if (!cart?.items?.length) {
    return (
      <div className="glass-panel mx-auto max-w-xl rounded-[2rem] p-12 text-center space-y-4">
        <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-3xl bg-cream-200 text-forest-800">
          <ShoppingBag className="h-8 w-8" />
        </div>
        <h2 className="font-display text-2xl font-bold text-forest-950">{customerName}&apos;s cart is empty</h2>
        <p className="text-sm text-forest-800/75">
          Browse our 120 restaurants or chat with Twiggy Genie to discover dishes tailored to your diet and budget.
        </p>
        <button onClick={onExplore} className="btn-primary">
          Explore Restaurants
        </button>
      </div>
    );
  }

  return (
    <div className="grid gap-6 lg:grid-cols-12 pb-10">
      <div className="lg:col-span-8 space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="font-display text-3xl font-bold text-forest-950">Shopping Cart</h1>
            <p className="text-sm text-forest-800/75">
              Ordering from <strong>{cart.restaurant_name}</strong> ({cart.restaurant_id})
            </p>
          </div>
          <button onClick={onClearCart} className="btn-ghost text-xs text-rose-700 hover:text-rose-800">
            <Trash2 className="h-3.5 w-3.5" /> Clear cart
          </button>
        </div>

        {/* Customer Info Banner */}
        <div className="glass-panel rounded-2xl px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-forest-800 text-limeaccent-400">
              <User className="h-4 w-4" />
            </div>
            <div>
              <div className="font-bold text-forest-950">Customer: {customerName}</div>
              <div className="text-forest-800/70">{cart.customer_email || user?.email}</div>
            </div>
          </div>
          <div className="inline-flex items-center gap-1.5 text-forest-800/80">
            <MapPin className="h-3.5 w-3.5 text-emerald-700" />
            <span>{deliveryAddress || customerCity}</span>
          </div>
        </div>

        {cart.warnings?.length > 0 && (
          <div className="rounded-2xl bg-amber-50 border border-amber-200 p-4 space-y-1 text-xs text-amber-900">
            <div className="font-semibold flex items-center gap-1.5">
              <AlertTriangle className="h-4 w-4" /> Safety Notices
            </div>
            {cart.warnings.map((w, i) => <p key={i}>• {w}</p>)}
          </div>
        )}

        <div className="space-y-3">
          {cart.items.map((item) => (
            <div
              key={item.id}
              className="glass-panel rounded-3xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
            >
              <div className="flex items-center gap-3.5 min-w-0">
                <DishImage
                  src={item.image_url}
                  alt={item.dish_name}
                  className="h-16 w-16 shrink-0 rounded-2xl border border-forest-900/10"
                />
                <div className="min-w-0">
                  <h3 className="font-semibold text-forest-950 truncate">{item.dish_name}</h3>
                  <p className="text-xs text-forest-800/70">
                    ₹{item.unit_price.toFixed(2)} each{item.restaurant_name ? ` • ${item.restaurant_name}` : ''}{item.restaurant_cuisine ? ` • ${item.restaurant_cuisine}` : ''} • {item.veg_type} • ID: {item.dish_id}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    <AllergenStatusBadge
                      status={item.safety_status}
                      label={item.safety_label}
                      allergens={item.allergens}
                    />
                  </div>
                  <CrossContactBadge
                    status={item.cross_contact_status}
                    info={item.cross_contact_info}
                    className="mt-1.5"
                  />
                  {item.safety_warning && (
                    <p
                      className={`mt-1 text-[11px] ${
                        item.safety_status === 'conflict'
                          ? 'text-rose-800 font-semibold'
                          : item.safety_status === 'unknown'
                          ? 'text-amber-800'
                          : 'text-forest-800/80'
                      }`}
                    >
                      {item.safety_warning}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-4">
                <div className="inline-flex items-center gap-2 rounded-full bg-cream-200 p-1">
                  <button
                    onClick={() =>
                      item.quantity <= 1
                        ? onMutateCart({ action: 'remove', dish_id: item.dish_id })
                        : onMutateCart({ action: 'update', dish_id: item.dish_id, quantity: item.quantity - 1 })
                    }
                    className="flex h-7 w-7 items-center justify-center rounded-full bg-white text-forest-900 hover:bg-forest-800 hover:text-cream-50 transition"
                  >
                    <Minus className="h-3.5 w-3.5" />
                  </button>
                  <span className="w-6 text-center text-sm font-bold">{item.quantity}</span>
                  <button
                    onClick={() => onMutateCart({ action: 'update', dish_id: item.dish_id, quantity: item.quantity + 1 })}
                    className="flex h-7 w-7 items-center justify-center rounded-full bg-white text-forest-900 hover:bg-forest-800 hover:text-cream-50 transition"
                  >
                    <Plus className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="w-20 text-right font-bold text-forest-950">
                  ₹{item.line_total.toFixed(2)}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="lg:col-span-4">
        <div className="glass-panel rounded-3xl p-6 space-y-4 sticky top-24">
          <h3 className="font-display text-xl font-bold text-forest-950">Bill Summary</h3>
          <div className="rounded-xl bg-cream-100 px-3 py-2 text-xs text-forest-800">
            <span className="font-semibold">Customer:</span> {customerName}
          </div>
          <div className="space-y-2 text-sm text-forest-800/85">
            <div className="flex justify-between">
              <span>Subtotal ({cart.item_count} items)</span>
              <span>₹{cart.subtotal.toFixed(2)}</span>
            </div>
            <div className="flex justify-between">
              <span>GST (5%)</span>
              <span>₹{cart.tax_amount.toFixed(2)}</span>
            </div>
            <div className="flex justify-between">
              <span>Delivery Fee</span>
              <span>{cart.delivery_fee === 0 ? 'FREE' : `₹${cart.delivery_fee.toFixed(2)}`}</span>
            </div>
            <div className="border-t border-forest-900/10 pt-3 flex justify-between text-base font-bold text-forest-950">
              <span>Total</span>
              <span>₹{cart.total_amount.toFixed(2)}</span>
            </div>
          </div>

          <button
            onClick={onPreviewOrder}
            disabled={cart.restaurant_is_open === false || hasBlockedAllergen}
            className="btn-accent w-full py-3 disabled:opacity-45 disabled:cursor-not-allowed"
          >
            {hasBlockedAllergen ? 'Resolve Allergen Block First' : <>Preview &amp; Confirm Order <ArrowRight className="h-4 w-4" /></>}
          </button>
          <p className="text-[11px] text-center text-forest-800/65">
            Free delivery on orders above ₹500. Explicit confirmation required before charging.
          </p>
        </div>
      </div>
    </div>
  );
}
