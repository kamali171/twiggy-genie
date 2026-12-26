import React from 'react';
import {
  ArrowRight,
  Bot,
  CheckCircle2,
  Compass,
  ShieldCheck,
  Sparkles,
  UtensilsCrossed,
  Zap,
} from 'lucide-react';
import RestaurantArt from '../components/RestaurantArt';
import DishCard from '../components/DishCard';

const SUGGESTED_STARTERS = [
  'Order something spicy under 300 without peanuts',
  'Find restaurants offering South Indian food',
  'Get me a light Jain lunch',
  'Show dishes below ₹200',
];

export default function LandingView({
  stats,
  featuredRestaurants,
  featuredDishes = [],
  onStartChat,
  onExplore,
  onOpenMenu,
  onAddToCart,
  onOpenDish,
  repeatIds,
  repeatBusyId,
  onToggleRepeat,
}) {
  return (
    <div className="space-y-12 pb-12">
      {/* Hero Section */}
      <section className="relative overflow-hidden rounded-[2rem] bg-forest-900 px-6 py-12 text-cream-50 shadow-lift sm:px-10 sm:py-16">
        <div className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 rounded-full bg-limeaccent-400/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 left-12 h-72 w-72 rounded-full bg-emerald-500/20 blur-3xl" />

        <div className="relative grid gap-10 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-7 space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-limeaccent-400/30 bg-white/10 px-3.5 py-1.5 text-xs font-semibold text-limeaccent-300 backdrop-blur-sm">
              <Sparkles className="h-3.5 w-3.5" />
              Powered by MCP &amp; LangGraph • India AI Open 2026
            </div>

            <h1 className="font-display text-4xl font-bold leading-[1.08] tracking-tight sm:text-5xl lg:text-6xl">
              Dine smarter with{' '}
              <span className="text-limeaccent-400">Twiggy Genie</span>
            </h1>

            <p className="max-w-xl text-base text-cream-100/85 sm:text-lg leading-relaxed">
              Your AI food companion across {stats?.stats?.restaurant_count || 120} curated restaurants and{' '}
              {stats?.stats?.dish_count?.toLocaleString() || '3,000'} dishes in 6 Indian cities.
              Chat naturally, enforce allergen &amp; budget safety, and confirm every order before checkout.
            </p>

            <div className="flex flex-wrap gap-3">
              <button onClick={() => onStartChat('')} className="btn-accent px-6 py-3 text-sm">
                <Bot className="h-4 w-4" />
                Chat with AI Genie
                <ArrowRight className="h-4 w-4" />
              </button>
              <button
                onClick={onExplore}
                className="inline-flex items-center gap-2 rounded-full border border-cream-50/25 bg-white/10 px-6 py-3 text-sm font-semibold text-cream-50 backdrop-blur-sm transition hover:bg-white/20"
              >
                <Compass className="h-4 w-4" />
                Explore Restaurants
              </button>
            </div>

            <div className="flex flex-wrap gap-2 pt-2">
              {SUGGESTED_STARTERS.map((prompt) => (
                <button
                  key={prompt}
                  onClick={() => onStartChat(prompt)}
                  className="rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-xs text-cream-100/90 transition hover:bg-limeaccent-400/20 hover:border-limeaccent-300/40"
                >
                  “{prompt}”
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="rounded-3xl border border-white/15 bg-white/10 p-5 backdrop-blur-md space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-limeaccent-300">
                  Live Platform Guardrails
                </span>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-200">
                  <span className="h-1.5 w-1.5 rounded-full bg-limeaccent-400" />
                  MCP Ready
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-2xl bg-forest-950/60 p-3.5">
                  <div className="font-display text-2xl font-bold text-limeaccent-400">
                    {stats?.stats?.restaurant_count || 120}
                  </div>
                  <div className="text-xs text-cream-100/75">Verified Restaurants</div>
                </div>
                <div className="rounded-2xl bg-forest-950/60 p-3.5">
                  <div className="font-display text-2xl font-bold text-cream-50">
                    {stats?.stats?.dish_count?.toLocaleString() || '3,000'}
                  </div>
                  <div className="text-xs text-cream-100/75">Real Menu Dishes</div>
                </div>
                <div className="rounded-2xl bg-forest-950/60 p-3.5">
                  <div className="font-display text-2xl font-bold text-cream-50">8</div>
                  <div className="text-xs text-cream-100/75">Live MCP Tools</div>
                </div>
                <div className="rounded-2xl bg-forest-950/60 p-3.5">
                  <div className="font-display text-2xl font-bold text-limeaccent-300">6</div>
                  <div className="text-xs text-cream-100/75">Major Indian Cities</div>
                </div>
              </div>

              <ul className="space-y-2 text-xs text-cream-100/85">
                {[
                  'Allergen filtering with unknown-status disclosures',
                  'Prompt-injection defense for untrusted catalog data',
                  'Explicit confirmation + ₹2,000 high-value order gate',
                ].map((item) => (
                  <li key={item} className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-limeaccent-400" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </section>

      {/* Value Props */}
      <section className="grid gap-4 md:grid-cols-3">
        {[
          {
            icon: ShieldCheck,
            title: 'Safety-First Ordering',
            desc: 'Tracks veg/Jain rules, known & unknown allergens, closed restaurants, and enforces explicit order confirmation.',
          },
          {
            icon: Zap,
            title: '8 Real MCP Tools',
            desc: 'Every search, cart update, preview, order, tracking check, and cancellation runs through the official Python MCP SDK.',
          },
          {
            icon: UtensilsCrossed,
            title: 'Zero Hallucinated Menus',
            desc: 'Prices, ETAs, dish IDs, and totals come strictly from the verified SQLite catalog seeded from the dataset.',
          },
        ].map(({ icon: Icon, title, desc }) => (
          <div key={title} className="glass-panel rounded-3xl p-6 transition hover:-translate-y-0.5">
            <div className="mb-4 flex h-11 w-11 items-center justify-center rounded-2xl bg-forest-800 text-limeaccent-400">
              <Icon className="h-5 w-5" />
            </div>
            <h3 className="font-display text-lg font-bold text-forest-950">{title}</h3>
            <p className="mt-1.5 text-sm text-forest-800/75 leading-relaxed">{desc}</p>
          </div>
        ))}
      </section>

      {/* Featured Restaurants */}
      {featuredRestaurants?.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-end justify-between">
            <div>
              <h2 className="font-display text-2xl font-bold text-forest-950">Top Rated Near You</h2>
              <p className="text-sm text-forest-800/70">Open kitchens ready for real-time ordering</p>
            </div>
            <button onClick={onExplore} className="btn-ghost text-xs">
              View all <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {featuredRestaurants.slice(0, 4).map((r) => (
              <button
                key={r.id}
                onClick={() => onOpenMenu(r.id)}
                className="glass-panel group rounded-3xl p-3 text-left transition hover:-translate-y-1 hover:shadow-lift"
              >
                <RestaurantArt
                  cuisine={r.cuisine}
                  label={`${r.city} • ${r.open_hours}`}
                  imageUrl={r.image_url}
                  restaurantId={r.id}
                  alt={r.name}
                  className="h-32"
                />
                <div className="p-2 pt-3">
                  <div className="flex items-center justify-between gap-2">
                    <h4 className="font-semibold text-forest-950 truncate">{r.name}</h4>
                    <span className="shrink-0 rounded-full bg-forest-800 px-2 py-0.5 text-[11px] font-bold text-limeaccent-300">
                      ★ {r.rating}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-forest-800/70">
                    {r.city} • ~{r.eta_minutes} min • {'₹'.repeat(r.price_band)}
                  </p>
                </div>
              </button>
            ))}
          </div>
        </section>
      )}
      {/* Featured Dishes */}
      {featuredDishes?.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-end justify-between">
            <div>
              <h2 className="font-display text-2xl font-bold text-forest-950">Popular Dishes</h2>
              <p className="text-sm text-forest-800/70">Handpicked favorites ready to add to your cart</p>
            </div>
            <button onClick={onExplore} className="btn-ghost text-xs">
              Browse menus <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {featuredDishes.slice(0, 6).map((dish) => (
              <DishCard
                key={dish.id}
                dish={dish}
                onAddToCart={onAddToCart}
                onOpenDish={onOpenDish}
                isRepeatSaved={repeatIds?.has(dish.id)}
                repeatBusy={repeatBusyId === dish.id}
                onToggleRepeat={onToggleRepeat}
              />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
