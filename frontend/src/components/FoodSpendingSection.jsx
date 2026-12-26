import React, { useCallback, useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Download,
  FileSpreadsheet,
  FileText,
  Loader2,
  ReceiptIndianRupee,
  RotateCcw,
  ShoppingBag,
  Store,
  TrendingDown,
  TrendingUp,
  Truck,
  Utensils,
} from 'lucide-react';
import { accountApi } from '../api/client';

const PERIODS = [
  { id: 'day', label: 'Day' },
  { id: 'week', label: 'Week' },
  { id: 'month', label: 'Month' },
  { id: 'year', label: 'Year' },
  { id: 'custom', label: 'Custom' },
];

const BREAKDOWN_COLORS = ['#143B2A', '#3B7A57', '#A3E635', '#F59E0B', '#E11D48'];

function fmtINR(val) {
  const num = Number(val || 0);
  return `₹${num.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function ComparePill({ pct, available }) {
  if (!available || pct === null || pct === undefined) {
    return <div className="mt-1 text-[10px] text-forest-800/55">No prior period data</div>;
  }
  const up = pct >= 0;
  return (
    <div
      className={`mt-1 inline-flex items-center gap-1 text-[10px] font-bold ${
        up ? 'text-emerald-700' : 'text-rose-700'
      }`}
    >
      {up ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
      {up ? '+' : ''}
      {pct}% vs prev
    </div>
  );
}

export default function FoodSpendingSection({ onViewAllOrders, onToast }) {
  const tzOffset = -new Date().getTimezoneOffset(); // minutes east of UTC (IST = +330)
  const todayStr = new Date().toISOString().slice(0, 10);
  const monthStartStr = `${todayStr.slice(0, 8)}01`;

  const [period, setPeriod] = useState('month');
  const [customStart, setCustomStart] = useState(monthStartStr);
  const [customEnd, setCustomEnd] = useState(todayStr);
  const [appliedCustom, setAppliedCustom] = useState({ start: monthStartStr, end: todayStr });
  const [loading, setLoading] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState('');

  const [summaryRes, setSummaryRes] = useState(null);
  const [seriesRes, setSeriesRes] = useState(null);
  const [restaurants, setRestaurants] = useState([]);
  const [topDishes, setTopDishes] = useState([]);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError('');
    const params = {
      period,
      tz_offset_minutes: tzOffset,
      ...(period === 'custom'
        ? { start_date: appliedCustom.start, end_date: appliedCustom.end }
        : {}),
    };
    try {
      const [sum, ser, rests, dishes] = await Promise.all([
        accountApi.spendingSummary(params),
        accountApi.spendingSeries(period, params),
        accountApi.topRestaurants({ ...params, limit: 8 }),
        accountApi.topDishes({ ...params, limit: 8 }),
      ]);
      setSummaryRes(sum);
      setSeriesRes(ser);
      setRestaurants(rests);
      setTopDishes(dishes);
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not load spending analytics.');
    } finally {
      setLoading(false);
    }
  }, [period, appliedCustom, tzOffset]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleApplyCustom = () => {
    if (!customStart || !customEnd) {
      setError('Please select both start and end dates.');
      return;
    }
    if (customEnd < customStart) {
      setError('End date must be on or after start date.');
      return;
    }
    setAppliedCustom({ start: customStart, end: customEnd });
  };

  const handleExport = async (format) => {
    setExporting(true);
    setExportOpen(false);
    try {
      const params = {
        format,
        period,
        tz_offset_minutes: tzOffset,
        ...(period === 'custom'
          ? { start_date: appliedCustom.start, end_date: appliedCustom.end }
          : {}),
      };
      const resp = await accountApi.exportSpending(params);
      const blob = new Blob([resp.data], {
        type:
          format === 'pdf'
            ? 'application/pdf'
            : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      });
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const disp = resp.headers?.['content-disposition'] || '';
      const match = disp.match(/filename="?([^"]+)"?/);
      a.download = match ? match[1] : `twiggy_spending_${period}.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      onToast?.(`Downloaded ${format.toUpperCase()} spending report!`);
    } catch (err) {
      onToast?.(err.response?.data?.detail || 'Report export failed.', 'error');
    } finally {
      setExporting(false);
    }
  };

  const s = summaryRes?.summary || {};
  const cmp = summaryRes?.comparisons || {};
  const prevAvail = Boolean(summaryRes?.previous_period_available);
  const series = seriesRes?.series || [];
  const hasSeriesData = series.some((b) => Number(b.amount) > 0);
  const breakdownPie = (summaryRes?.breakdown || []).filter((b) => Number(b.amount) > 0);
  const recentOrders = summaryRes?.recent_orders || [];

  return (
    <section className="glass-panel rounded-[2rem] p-5 sm:p-7 space-y-6">
      {/* Header + Download Report */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="font-display text-2xl font-bold text-forest-950">My Food Spending</h2>
          <p className="text-sm text-forest-800/75">
            Track how much you spend on food and your order activity.
          </p>
          {summaryRes && (
            <p className="mt-1 text-[11px] font-medium text-forest-700">
              Showing {summaryRes.start_date} to {summaryRes.end_date}
            </p>
          )}
        </div>

        <div className="relative">
          <button
            type="button"
            disabled={exporting}
            onClick={() => setExportOpen((v) => !v)}
            className="btn-primary !text-xs"
          >
            {exporting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
            Download Report
          </button>
          {exportOpen && (
            <div className="absolute right-0 mt-2 z-20 w-44 rounded-2xl border border-forest-900/10 bg-white p-1.5 shadow-lift">
              <button
                type="button"
                onClick={() => handleExport('xlsx')}
                className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-forest-900 hover:bg-cream-100"
              >
                <FileSpreadsheet className="h-4 w-4 text-emerald-700" /> Excel (.xlsx)
              </button>
              <button
                type="button"
                onClick={() => handleExport('pdf')}
                className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold text-forest-900 hover:bg-cream-100"
              >
                <FileText className="h-4 w-4 text-rose-700" /> PDF (.pdf)
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Period Filters */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex flex-wrap gap-1 rounded-full bg-cream-200/80 p-1">
          {PERIODS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setPeriod(p.id)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${
                period === p.id
                  ? 'bg-forest-800 text-cream-50 shadow-sm'
                  : 'text-forest-900/80 hover:text-forest-950'
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>

        {period === 'custom' && (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="date"
              value={customStart}
              onChange={(e) => setCustomStart(e.target.value)}
              className="rounded-full border border-forest-900/15 bg-white px-3 py-1.5 text-xs outline-none"
            />
            <span className="text-xs text-forest-800/70">to</span>
            <input
              type="date"
              value={customEnd}
              onChange={(e) => setCustomEnd(e.target.value)}
              className="rounded-full border border-forest-900/15 bg-white px-3 py-1.5 text-xs outline-none"
            />
            <button type="button" onClick={handleApplyCustom} className="btn-accent !py-1.5 !px-4 !text-xs">
              Apply
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          {error}
        </div>
      )}

      {loading && !summaryRes ? (
        <div className="flex items-center justify-center py-12 text-xs text-forest-800/70 gap-2">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading spending analytics…
        </div>
      ) : (
        <>
          {/* KPI Summary Cards */}
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
            {[
              { label: 'Total Spent (Net)', val: fmtINR(s.net_spent), icon: ReceiptIndianRupee, pct: cmp.net_spent_pct },
              { label: 'Total Orders', val: `${s.order_count ?? 0}`, icon: ShoppingBag, pct: cmp.order_count_pct },
              { label: 'Avg Order Value', val: fmtINR(s.avg_order_value), icon: Utensils, pct: cmp.avg_order_value_pct },
              { label: 'Delivery Charges', val: fmtINR(s.delivery_fee), icon: Truck, pct: cmp.delivery_fee_pct },
              { label: 'Taxes (GST)', val: fmtINR(s.tax_amount), icon: ReceiptIndianRupee, pct: cmp.tax_amount_pct },
              { label: 'Refunds', val: fmtINR(s.refund_amount), icon: RotateCcw, pct: null, hideCompare: true },
            ].map(({ label, val, icon: Icon, pct, hideCompare }) => (
              <div key={label} className="rounded-2xl border border-forest-900/10 bg-white/95 p-4 shadow-sm">
                <div className="flex items-center justify-between text-forest-700">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-forest-800/70">{label}</span>
                  <Icon className="h-4 w-4 text-forest-700/80" />
                </div>
                <div className="mt-1.5 font-display text-xl font-bold text-forest-950 break-words">{val}</div>
                {hideCompare ? (
                  <div className="mt-1 text-[10px] text-forest-800/60">
                    {s.cancelled_count || 0} cancelled excluded
                  </div>
                ) : (
                  <ComparePill pct={pct} available={prevAvail} />
                )}
              </div>
            ))}
          </div>

          {/* Charts Row */}
          <div className="grid gap-4 lg:grid-cols-12">
            {/* Period Spending Chart */}
            <div className="lg:col-span-7 rounded-2xl border border-forest-900/10 bg-white p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-forest-900 mb-3">
                Spending Trend ({PERIODS.find((p) => p.id === period)?.label})
              </h3>
              {hasSeriesData ? (
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={series}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E5E1D8" />
                      <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#143B2A' }} />
                      <YAxis tick={{ fontSize: 10, fill: '#143B2A' }} tickFormatter={(v) => `₹${v}`} />
                      <Tooltip
                        formatter={(val) => [fmtINR(val), 'Net Spent']}
                        contentStyle={{ borderRadius: 12, borderColor: '#CBD5CE', fontSize: 12 }}
                      />
                      <Bar dataKey="amount" fill="#143B2A" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="flex h-52 flex-col items-center justify-center rounded-xl bg-cream-100/70 text-center px-4">
                  <ShoppingBag className="h-7 w-7 text-forest-700/40 mb-2" />
                  <p className="text-xs font-semibold text-forest-900">No completed orders in this period</p>
                  <p className="text-[11px] text-forest-800/65 mt-0.5">
                    Cancelled orders and unconfirmed carts are excluded from spending totals.
                  </p>
                </div>
              )}
            </div>

            {/* Spending Breakdown Chart */}
            <div className="lg:col-span-5 rounded-2xl border border-forest-900/10 bg-white p-4 flex flex-col justify-between">
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wide text-forest-900 mb-2">
                  Spending Breakdown
                </h3>
                {breakdownPie.length > 0 ? (
                  <div className="h-44 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={breakdownPie}
                          dataKey="amount"
                          nameKey="label"
                          cx="50%"
                          cy="50%"
                          innerRadius={42}
                          outerRadius={68}
                          paddingAngle={2}
                        >
                          {breakdownPie.map((entry, idx) => (
                            <Cell key={entry.label} fill={BREAKDOWN_COLORS[idx % BREAKDOWN_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip formatter={(val) => fmtINR(val)} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <div className="flex h-36 items-center justify-center rounded-xl bg-cream-100/70 text-xs text-forest-800/60">
                    No charge breakdown available yet.
                  </div>
                )}
              </div>
              <div className="mt-2 space-y-1 text-xs border-t border-forest-900/10 pt-2">
                <div className="flex justify-between"><span>Food Subtotal</span><span className="font-semibold">{fmtINR(s.subtotal)}</span></div>
                <div className="flex justify-between"><span>Delivery Charges</span><span className="font-semibold">{fmtINR(s.delivery_fee)}</span></div>
                <div className="flex justify-between"><span>GST / Taxes</span><span className="font-semibold">{fmtINR(s.tax_amount)}</span></div>
                <div className="flex justify-between"><span>Discounts</span><span className="font-semibold text-emerald-700">-{fmtINR(s.discount_amount)}</span></div>
                <div className="flex justify-between"><span>Gross Order Value</span><span className="font-semibold">{fmtINR(s.gross_total)}</span></div>
                <div className="flex justify-between"><span>Refunds</span><span className="font-semibold text-rose-700">-{fmtINR(s.refund_amount)}</span></div>
                <div className="flex justify-between border-t border-forest-900/10 pt-1 font-bold text-forest-950">
                  <span>Final Amount Paid</span><span>{fmtINR(s.net_spent)}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Top Restaurants & Most Ordered Foods */}
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border border-forest-900/10 bg-white p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-forest-900">
                <Store className="h-4 w-4 text-forest-700" /> Top Restaurants
              </div>
              {restaurants.length === 0 ? (
                <p className="text-xs text-forest-800/60 italic py-4">No restaurant orders in this period.</p>
              ) : (
                <div className="space-y-2.5">
                  {restaurants.map((r) => (
                    <div key={r.restaurant_id} className="space-y-1">
                      <div className="flex items-center justify-between text-xs gap-2">
                        <span className="font-semibold text-forest-950 truncate">{r.restaurant_name}</span>
                        <span className="shrink-0 font-bold text-forest-900">
                          {fmtINR(r.total_spent)} ({r.percentage}%)
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="h-2 flex-1 overflow-hidden rounded-full bg-cream-200">
                          <div
                            className="h-full rounded-full bg-forest-800"
                            style={{ width: `${Math.min(100, r.percentage)}%` }}
                          />
                        </div>
                        <span className="text-[10px] text-forest-800/70 shrink-0">
                          {r.order_count} order{r.order_count === 1 ? '' : 's'}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-2xl border border-forest-900/10 bg-white p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-forest-900">
                <Utensils className="h-4 w-4 text-forest-700" /> Most Ordered Foods
              </div>
              {topDishes.length === 0 ? (
                <p className="text-xs text-forest-800/60 italic py-4">No dish order history in this period.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-forest-900/10 text-[10px] uppercase text-forest-800/65">
                        <th className="py-1.5 pr-2">Dish</th>
                        <th className="py-1.5 px-2">Times</th>
                        <th className="py-1.5 px-2">Qty</th>
                        <th className="py-1.5 pl-2 text-right">Spent</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-forest-900/5">
                      {topDishes.map((d) => (
                        <tr key={`${d.dish_id}-${d.restaurant_id}`}>
                          <td className="py-2 pr-2">
                            <div className="font-semibold text-forest-950">{d.dish_name}</div>
                            <div className="text-[10px] text-forest-800/65">{d.restaurant_name}</div>
                          </td>
                          <td className="py-2 px-2">{d.times_ordered}</td>
                          <td className="py-2 px-2">{d.total_quantity}</td>
                          <td className="py-2 pl-2 text-right font-semibold">{fmtINR(d.total_spent)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          {/* Recent Orders */}
          <div className="rounded-2xl border border-forest-900/10 bg-white p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wide text-forest-900">Recent Orders</h3>
              {onViewAllOrders && (
                <button
                  type="button"
                  onClick={onViewAllOrders}
                  className="text-xs font-semibold text-forest-800 underline hover:text-forest-950"
                >
                  View All →
                </button>
              )}
            </div>
            {recentOrders.length === 0 ? (
              <p className="text-xs text-forest-800/60 italic py-3">No orders found for the selected period.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-forest-900/10 text-[10px] uppercase text-forest-800/65">
                      <th className="py-1.5 pr-2">Order ID</th>
                      <th className="py-1.5 px-2">Restaurant</th>
                      <th className="py-1.5 px-2">Date</th>
                      <th className="py-1.5 px-2 text-right">Amount</th>
                      <th className="py-1.5 pl-2">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-forest-900/5">
                    {recentOrders.map((o) => (
                      <tr key={o.id}>
                        <td className="py-2 pr-2 font-mono font-semibold text-forest-900">{o.id}</td>
                        <td className="py-2 px-2">{o.restaurant_name}</td>
                        <td className="py-2 px-2 whitespace-nowrap">
                          {new Date(o.created_at).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })}
                        </td>
                        <td className="py-2 px-2 text-right font-semibold">{fmtINR(o.total_amount)}</td>
                        <td className="py-2 pl-2">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                              o.status === 'CANCELLED'
                                ? 'bg-rose-100 text-rose-800'
                                : o.status === 'DELIVERED'
                                ? 'bg-emerald-100 text-emerald-800'
                                : 'bg-cream-200 text-forest-900'
                            }`}
                          >
                            {o.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {summaryRes?.data_note && (
            <p className="text-[11px] text-forest-800/60">{summaryRes.data_note}</p>
          )}
        </>
      )}
    </section>
  );
}
