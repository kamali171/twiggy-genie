import React, { useEffect, useState } from 'react';
import {
  Bike,
  CheckCircle2,
  ChefHat,
  Clock,
  FastForward,
  MapPin,
  PackageCheck,
  Receipt,
  RefreshCw,
  ShoppingBag,
  User,
  XCircle,
} from 'lucide-react';
import { API_BASE_URL, orderApi } from '../api/client';
import GoogleMapEmbed from '../components/GoogleMapEmbed';
import DishImage from '../components/DishImage';

const STAGES = [
  { key: 'PLACED', label: 'Ordered', icon: Receipt },
  { key: 'ACCEPTED', label: 'Accepted', icon: ShoppingBag },
  { key: 'PREPARING', label: 'Preparing', icon: ChefHat },
  { key: 'OUT_FOR_DELIVERY', label: 'Out for Delivery', icon: Bike },
  { key: 'DELIVERED', label: 'Delivered', icon: CheckCircle2 },
];

export default function OrderTrackingView({ user }) {
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [openMapId, setOpenMapId] = useState(null);

  const loadOrders = async () => {
    setLoading(true);
    try {
      const list = await orderApi.list();
      setOrders(list);
      if (list.length > 0 && !openMapId) {
        setOpenMapId(list[0].id);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOrders();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleCancel = async (orderId) => {
    setBusyId(orderId);
    try {
      await orderApi.cancel(orderId, 'Cancelled via Order Tracking screen');
      await loadOrders();
    } finally {
      setBusyId(null);
    }
  };

  const handleAdvance = async (orderId) => {
    setBusyId(orderId);
    try {
      await orderApi.advance(orderId);
      await loadOrders();
    } finally {
      setBusyId(null);
    }
  };

  const handleAutoSimulate = async (orderId) => {
    setBusyId(orderId);
    try {
      const token = localStorage.getItem('twiggy_user_token');
      const headers = token ? { 'X-User-Token': token } : {};
      const resp = await fetch(`${API_BASE_URL}/orders/${orderId}/events?auto_advance=true&interval_seconds=1.2`, { headers });
      if (!resp.ok || !resp.body) return;
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split('\n\n');
        buffer = parts.pop() || '';
        for (const chunk of parts) {
          const line = chunk.trim();
          if (!line.startsWith('data:')) continue;
          const ev = JSON.parse(line.slice(5).trim());
          if (ev.type === 'order_status' && ev.order) {
            setOrders((prev) => prev.map((o) => (o.id === ev.order.id ? ev.order : o)));
          }
        }
      }
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-3xl font-bold text-forest-950">Order Tracking</h1>
          <p className="text-sm text-forest-800/75">
            Live status progression &amp; restaurant map for <strong>{user?.name || 'your account'}</strong>.
          </p>
        </div>
        <button onClick={loadOrders} className="btn-ghost text-xs">
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      {loading ? (
        <div className="py-12 text-center text-sm text-forest-800/70">Loading your orders…</div>
      ) : orders.length === 0 ? (
        <div className="glass-panel rounded-[2rem] p-12 text-center space-y-3">
          <PackageCheck className="mx-auto h-10 w-10 text-forest-700/50" />
          <h3 className="font-display text-xl font-bold text-forest-950">No orders yet</h3>
          <p className="text-sm text-forest-800/70">Once you confirm an order, real-time tracking stages appear here.</p>
        </div>
      ) : (
        <div className="space-y-5">
          {orders.map((o) => {
            const cancelled = o.status === 'CANCELLED';
            const delivered = o.status === 'DELIVERED';
            const activeIdx = STAGES.findIndex((s) => s.key === o.status);
            const showMap = openMapId === o.id;

            return (
              <div key={o.id} className="glass-panel rounded-3xl p-5 sm:p-6 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-forest-800">{o.id}</span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                          cancelled
                            ? 'bg-rose-100 text-rose-800'
                            : delivered
                            ? 'bg-emerald-600 text-white'
                            : 'bg-limeaccent-400/40 text-forest-950'
                        }`}
                      >
                        {o.status.replace(/_/g, ' ')}
                      </span>
                    </div>
                    <h3 className="font-display text-xl font-bold text-forest-950">{o.restaurant_name}</h3>
                    <div className="text-xs text-forest-800/75 flex flex-wrap items-center gap-3">
                      <span className="inline-flex items-center gap-1">
                        <User className="h-3.5 w-3.5 text-forest-700" />
                        {o.customer_name || user?.name}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5 text-emerald-700" />
                        {o.delivery_address}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3.5 w-3.5" /> ETA ~{o.eta_minutes} min
                      </span>
                    </div>
                  </div>

                  <div className="text-right space-y-2">
                    <div className="font-display text-2xl font-bold text-forest-950">₹{o.total_amount.toFixed(2)}</div>
                    <div className="flex flex-wrap justify-end gap-2">
                      {!cancelled && !delivered && (
                        <>
                          <button
                            onClick={() => handleAdvance(o.id)}
                            disabled={busyId === o.id}
                            className="inline-flex items-center gap-1 rounded-full bg-forest-800 px-3 py-1.5 text-xs font-semibold text-limeaccent-300 hover:bg-forest-900 transition disabled:opacity-50"
                          >
                            <FastForward className="h-3.5 w-3.5" />
                            {busyId === o.id ? 'Updating…' : 'Next Stage (Sim)'}
                          </button>
                          <button
                            onClick={() => handleAutoSimulate(o.id)}
                            disabled={busyId === o.id}
                            className="inline-flex items-center gap-1 rounded-full border border-forest-800/25 bg-limeaccent-400/25 px-3 py-1.5 text-xs font-semibold text-forest-950 hover:bg-limeaccent-400/45 transition disabled:opacity-50"
                          >
                            Live SSE Sim
                          </button>
                        </>
                      )}
                      {['PLACED', 'ACCEPTED', 'CONFIRMED', 'PREPARING'].includes(o.status) && (
                        <button
                          onClick={() => handleCancel(o.id)}
                          disabled={busyId === o.id}
                          className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 transition"
                        >
                          <XCircle className="h-3.5 w-3.5" /> Cancel
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                {/* 5-Stage Visual Delivery Progress Stepper */}
                {!cancelled && (
                  <div className="rounded-2xl bg-cream-100/90 p-4">
                    <div className="relative flex items-center justify-between">
                      {/* Background track */}
                      <div className="absolute left-5 right-5 top-5 h-1 rounded-full bg-forest-900/10" />
                      {/* Filled track */}
                      <div
                        className="absolute left-5 top-5 h-1 rounded-full bg-forest-800 transition-all duration-500"
                        style={{
                          width: `${Math.max(0, activeIdx) / (STAGES.length - 1) * 90}%`,
                        }}
                      />

                      {STAGES.map((stage, idx) => {
                        const done = idx <= activeIdx;
                        const current = idx === activeIdx;
                        const Icon = stage.icon;
                        return (
                          <div key={stage.key} className="relative z-10 flex flex-col items-center gap-1.5 w-20 text-center">
                            <div
                              className={`flex h-10 w-10 items-center justify-center rounded-full border-2 transition-all duration-300 ${
                                done
                                  ? current
                                    ? 'bg-limeaccent-400 border-forest-900 text-forest-950 scale-110 shadow-card'
                                    : 'bg-forest-800 border-forest-800 text-cream-50'
                                  : 'bg-white border-forest-900/20 text-forest-900/35'
                              }`}
                            >
                              <Icon className="h-4 w-4" />
                            </div>
                            <span
                              className={`text-[10px] sm:text-[11px] font-semibold leading-tight ${
                                done ? 'text-forest-950' : 'text-forest-800/45'
                              }`}
                            >
                              {stage.label}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Items */}
                <div className="rounded-2xl bg-cream-100 p-3.5 text-xs space-y-2.5">
                  {o.items.map((it) => (
                    <div key={it.dish_id} className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <DishImage
                          src={it.image_url}
                          alt={it.dish_name}
                          className="h-11 w-11 shrink-0 rounded-xl border border-forest-900/10"
                        />
                        <span className="truncate font-medium text-forest-950">
                          {it.quantity}× {it.dish_name}
                        </span>
                      </div>
                      <span className="shrink-0 font-semibold">₹{it.line_total.toFixed(2)}</span>
                    </div>
                  ))}
                </div>

                {/* Toggleable Google Map for Restaurant Pickup & Directions */}
                {o.restaurant_lat != null && o.restaurant_lng != null && (
                  <div className="space-y-2">
                    <button
                      onClick={() => setOpenMapId(showMap ? null : o.id)}
                      className="inline-flex items-center gap-1.5 text-xs font-semibold text-forest-800 hover:text-forest-950"
                    >
                      <MapPin className="h-3.5 w-3.5 text-emerald-700" />
                      {showMap ? 'Hide Restaurant Map' : 'Show Restaurant Location on Google Maps'}
                    </button>
                    {showMap && (
                      <GoogleMapEmbed
                        lat={o.restaurant_lat}
                        lng={o.restaurant_lng}
                        label={`${o.restaurant_name} (Pickup)`}
                        subtitle={`${o.restaurant_city || ''} • Delivering to: ${o.delivery_address}`}
                        height="h-52"
                        zoom={14}
                        userLat={user?.lat}
                        userLng={user?.lng}
                      />
                    )}
                  </div>
                )}

                {/* Event Log */}
                <div className="space-y-2 pt-1 border-t border-forest-900/10">
                  <div className="text-[11px] font-semibold text-forest-800 uppercase tracking-wide">
                    Live Tracking Timeline
                  </div>
                  {o.tracking_events.map((ev, i) => (
                    <div key={i} className="flex items-start gap-2.5 text-xs">
                      <CheckCircle2
                        className={`mt-0.5 h-4 w-4 shrink-0 ${
                          ev.status === 'CANCELLED' ? 'text-rose-600' : 'text-emerald-600'
                        }`}
                      />
                      <div>
                        <span className="font-bold text-forest-950">{ev.status.replace(/_/g, ' ')}</span>{' '}
                        <span className="text-forest-800/75">— {ev.note}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
