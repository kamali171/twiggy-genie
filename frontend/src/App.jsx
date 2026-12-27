import React, { useEffect, useState } from 'react';
import {
  authApi,
  cartApi,
  clearStoredToken,
  dishApi,
  getStoredToken,
  orderApi,
  repeatApi,
  restaurantApi,
  systemApi,
} from './api/client';
import Navbar from './components/Navbar';
import FoodDetailsModal from './components/FoodDetailsModal';
import AddToCartToast from './components/AddToCartToast';
import AuthPage from './pages/AuthPage';
import LandingView from './pages/LandingView';
import ChatView from './pages/ChatView';
import RestaurantsView from './pages/RestaurantsView';
import MenuView from './pages/MenuView';
import RecommendationsView from './pages/RecommendationsView';
import RepeatFoodsPage from './pages/RepeatFoodsPage';
import GroupFoodSharePage from './pages/GroupFoodSharePage';
import CartView from './pages/CartView';
import OrderConfirmationView from './pages/OrderConfirmationView';
import OrderTrackingView from './pages/OrderTrackingView';
import ProfileView from './pages/ProfileView';

const PUBLIC_AUTH_PATHS = new Set(['/login', '/signup', '/register', '/forgot-password', '/reset-password']);

const VIEW_TO_PATH = {
  home: '/',
  chat: '/chat',
  discover: '/discover',
  groups: '/group-food-share',
  menu: '/menu',
  recommendations: '/recommendations',
  repeat: '/repeat',
  cart: '/cart',
  orders: '/orders',
  profile: '/profile',
};

function pathToView(pathname) {
  const p = (pathname || '').toLowerCase().replace(/\/+$/, '') || '/';
  if (p === '/chat') return 'chat';
  if (p === '/discover' || p === '/restaurants') return 'discover';
  if (p.startsWith('/group-food-share') || p === '/groups') return 'groups';
  if (p === '/menu') return 'menu';
  if (p === '/recommendations') return 'recommendations';
  if (p === '/repeat' || p === '/repeat-foods') return 'repeat';
  if (p === '/cart') return 'cart';
  if (p === '/orders') return 'orders';
  if (p === '/profile') return 'profile';
  return null;
}

export default function App() {
  const [view, setView] = useState(() => {
    try {
      const fromPath = pathToView(window.location.pathname);
      if (fromPath) return fromPath;
      const saved = sessionStorage.getItem('twiggy_active_view');
      const allowed = new Set(['home', 'chat', 'discover', 'groups', 'menu', 'recommendations', 'repeat', 'cart', 'orders', 'profile']);
      return saved && allowed.has(saved) ? saved : 'home';
    } catch {
      return 'home';
    }
  });
  const [stats, setStats] = useState(null);
  const [user, setUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [authBanner, setAuthBanner] = useState('');
  const [cart, setCart] = useState(null);
  const [featured, setFeatured] = useState([]);
  const [featuredDishes, setFeaturedDishes] = useState([]);
  const [repeatFoods, setRepeatFoods] = useState([]);
  const [repeatLoading, setRepeatLoading] = useState(false);
  const [repeatBusyId, setRepeatBusyId] = useState(null);
  const [selectedDish, setSelectedDish] = useState(null);
  const [selectedRestId, setSelectedRestId] = useState('R001');
  const [profileSection, setProfileSection] = useState('preferences');
  const [orderPreview, setOrderPreview] = useState(null);
  const [initialChatPrompt, setInitialChatPrompt] = useState('');
  const [toast, setToast] = useState(null);
  const [cartToast, setCartToast] = useState(null); // { item, cart, seq }
  const [cartPending, setCartPending] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const cartSeqRef = React.useRef(0);
  const cartQueueRef = React.useRef(Promise.resolve());

  const showToast = (message, tone = 'success') => {
    setToast({ message, tone });
    setTimeout(() => setToast(null), 3200);
  };

  const refreshCart = async () => {
    try {
      const c = await cartApi.get();
      setCart(c);
    } catch {
      /* ignore transient */
    }
  };

  const repeatIds = React.useMemo(
    () => new Set(repeatFoods.map((rf) => rf.dish_id)),
    [repeatFoods]
  );

  const refreshRepeatFoods = async () => {
    setRepeatLoading(true);
    try {
      const list = await repeatApi.list();
      setRepeatFoods(list);
    } catch {
      /* ignore transient */
    } finally {
      setRepeatLoading(false);
    }
  };

  const clearAllUserState = () => {
    setUser(null);
    setCart(null);
    setRepeatFoods([]);
    setOrderPreview(null);
    setSelectedDish(null);
    setCartToast(null);
    setFeatured([]);
    setFeaturedDishes([]);
    setInitialChatPrompt('');
    setProfileSection('preferences');
  };

  const loadAuthenticatedData = async (authenticatedUser) => {
    setUser(authenticatedUser);
    const [st, c, rests, dishes, rf] = await Promise.all([
      systemApi.stats().catch(() => null),
      cartApi.get().catch(() => null),
      restaurantApi.search({ only_open: true, limit: 4 }).catch(() => []),
      dishApi.search({ only_open: true, limit: 6 }).catch(() => []),
      repeatApi.list().catch(() => []),
    ]);
    if (st) setStats(st);
    if (c) setCart(c);
    setFeatured(Array.isArray(rests) ? rests : []);
    setFeaturedDishes(Array.isArray(dishes) ? dishes : []);
    setRepeatFoods(Array.isArray(rf) ? rf : []);
  };

  // Sync active protected route URL ONLY after authentication is verified (prevents redirect loops & leaking views before login)
  useEffect(() => {
    if (authChecking || !user) return;
    try {
      if (view && view !== 'confirm') {
        sessionStorage.setItem('twiggy_active_view', view);
        const targetPath = VIEW_TO_PATH[view] || '/';
        const currentPath = (window.location.pathname || '/').toLowerCase().replace(/\/+$/, '') || '/';
        if (currentPath !== targetPath && !PUBLIC_AUTH_PATHS.has(currentPath)) {
          window.history.replaceState({}, '', targetPath);
        }
      }
    } catch {
      /* ignore */
    }
  }, [view, user, authChecking]);

  // Keep browser Back/Forward aligned with authenticated views
  useEffect(() => {
    if (authChecking || !user) return;
    const onPopState = () => {
      const next = pathToView(window.location.pathname);
      setView(next || 'home');
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, [user, authChecking]);

  // Strict startup auth check — NEVER auto-login or fall back to any demo user!
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const token = getStoredToken();
      if (!token) {
        if (!cancelled) {
          clearAllUserState();
          setAuthChecking(false);
          try {
            const p = (window.location.pathname || '').toLowerCase().replace(/\/+$/, '') || '/';
            if (!PUBLIC_AUTH_PATHS.has(p)) {
              window.history.replaceState({}, '', '/login');
            }
          } catch {
            /* ignore */
          }
        }
        return;
      }
      try {
        const me = await authApi.me();
        if (cancelled) return;
        await loadAuthenticatedData(me);
        try {
          const p = (window.location.pathname || '').toLowerCase().replace(/\/+$/, '') || '/';
          if (PUBLIC_AUTH_PATHS.has(p)) {
            setView('home');
            window.history.replaceState({}, '', '/');
          }
        } catch {
          /* ignore */
        }
      } catch {
        clearStoredToken();
        if (!cancelled) {
          clearAllUserState();
          setAuthBanner('Your session expired. Please log in again.');
          try {
            const p = (window.location.pathname || '').toLowerCase().replace(/\/+$/, '') || '/';
            if (!PUBLIC_AUTH_PATHS.has(p)) {
              window.history.replaceState({}, '', '/login');
            }
          } catch {
            /* ignore */
          }
        }
      } finally {
        if (!cancelled) setAuthChecking(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Redirect immediately on any 401 Unauthorized from protected backend APIs
  useEffect(() => {
    const onUnauthorized = () => {
      clearStoredToken();
      clearAllUserState();
      setAuthBanner('Your session has expired. Please log in again.');
      try {
        const p = (window.location.pathname || '').toLowerCase().replace(/\/+$/, '') || '/';
        if (!PUBLIC_AUTH_PATHS.has(p)) {
          window.history.replaceState({}, '', '/login');
        }
      } catch {
        /* ignore */
      }
    };
    window.addEventListener('twiggy:unauthorized', onUnauthorized);
    return () => window.removeEventListener('twiggy:unauthorized', onUnauthorized);
  }, []);

  const handleLogout = async () => {
    try {
      await authApi.logout();
    } catch {
      /* even if token already expired on backend, still clear local session */
    }
    clearStoredToken();
    clearAllUserState();
    setAuthBanner('You have been logged out successfully.');
    try {
      window.history.replaceState({}, '', '/login');
    } catch {
      /* ignore */
    }
  };

  const handleToggleRepeat = async (dish, currentlySaved) => {
    const dishId = dish.dish_id || dish.id;
    if (!dishId) return;
    setRepeatBusyId(dishId);
    try {
      if (currentlySaved) {
        await repeatApi.remove(dishId);
        setRepeatFoods((prev) => prev.filter((item) => item.dish_id !== dishId));
        showToast(`Removed ${dish.name || dishId} from Repeat Foods`);
      } else {
        const res = await repeatApi.save(dishId);
        setRepeatFoods((prev) => {
          const rest = prev.filter((item) => item.dish_id !== res.item.dish_id);
          return [res.item, ...rest];
        });
        showToast(
          res.already_saved
            ? `${res.item.name} is already in your Repeat Foods`
            : `Saved ${res.item.name} to Repeat Foods`
        );
      }
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    } finally {
      setRepeatBusyId(null);
    }
  };

  const handleRemoveRepeat = async (dishId) => {
    setRepeatBusyId(dishId);
    try {
      await repeatApi.remove(dishId);
      setRepeatFoods((prev) => prev.filter((item) => item.dish_id !== dishId));
      showToast('Removed from Repeat Foods');
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    } finally {
      setRepeatBusyId(null);
    }
  };

  const handleToggleRepeatFavourite = async (item) => {
    setRepeatBusyId(item.dish_id);
    try {
      const updated = await repeatApi.toggleFavourite(item.dish_id);
      setRepeatFoods((prev) =>
        prev.map((row) => (row.dish_id === updated.dish_id ? updated : row))
      );
      showToast(
        updated.is_favourite
          ? `Added ${updated.name} to Favourites`
          : `Removed ${updated.name} from Favourites`
      );
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    } finally {
      setRepeatBusyId(null);
    }
  };

  const handleUpdateRepeatCategories = async (dishId, categories) => {
    setRepeatBusyId(dishId);
    try {
      const updated = await repeatApi.setCategories(dishId, categories);
      setRepeatFoods((prev) =>
        prev.map((row) => (row.dish_id === updated.dish_id ? updated : row))
      );
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    } finally {
      setRepeatBusyId(null);
    }
  };

  const openCartToast = (updatedCart, dishId) => {
    const matched =
      (updatedCart?.items || []).find((i) => i.dish_id === dishId) ||
      (updatedCart?.items || [])[updatedCart.items.length - 1];
    if (!matched) return;
    cartSeqRef.current += 1;
    setCartToast({ item: matched, cart: updatedCart, seq: cartSeqRef.current });
  };

  const handleRepeatOrder = async (item) => {
    setRepeatBusyId(item.dish_id);
    try {
      const res = await repeatApi.addToCart(item.dish_id, 1);
      setCart(res.cart);
      openCartToast(res.cart, item.dish_id);
      if (res.price_changed) {
        showToast(
          `Price updated ₹${Math.round(res.saved_price)} → ₹${Math.round(res.current_price)}`
        );
      }
      setView('cart');
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    } finally {
      setRepeatBusyId(null);
    }
  };

  const enqueueCartAdd = (dishId) => {
    // Serialize rapid repeated clicks so quantities always increment strictly (1 -> 2 -> 3 -> 4)
    setCartPending((n) => n + 1);
    const task = cartQueueRef.current.then(async () => {
      try {
        const updated = await cartApi.mutate({ action: 'add', dish_id: dishId, quantity: 1 });
        setCart(updated);
        openCartToast(updated, dishId);
        return updated;
      } catch (err) {
        showToast(err.response?.data?.detail || err.message, 'error');
        return null;
      } finally {
        setCartPending((n) => Math.max(0, n - 1));
      }
    });
    cartQueueRef.current = task.then(() => undefined, () => undefined);
    return task;
  };

  const handleAddToCart = (dish) => {
    const dishId = dish?.dish_id || dish?.id;
    if (!dishId) return;
    return enqueueCartAdd(dishId);
  };

  const handleAddOneMore = (dishId) => {
    if (!dishId) return;
    return enqueueCartAdd(dishId);
  };

  const handleMutateCart = async (payload) => {
    try {
      const updated = await cartApi.mutate(payload);
      setCart(updated);
      setCartToast((prev) => {
        if (!prev?.item) return prev;
        const stillThere = (updated?.items || []).find((i) => i.dish_id === prev.item.dish_id);
        return stillThere ? { ...prev, item: stillThere, cart: updated } : null;
      });
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    }
  };

  const handleClearCart = async () => {
    const updated = await cartApi.clear();
    setCart(updated);
    setCartToast(null);
    showToast('Cart cleared');
  };

  const handlePreviewOrder = async () => {
    try {
      const prev = await orderApi.preview();
      setOrderPreview(prev);
      setView('confirm');
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    }
  };

  const handleConfirmOrder = async (payload) => {
    setSubmitting(true);
    try {
      const order = await orderApi.place(payload);
      await refreshCart();
      setOrderPreview(null);
      showToast(`Order ${order.id} placed!`);
      setView('orders');
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleAuthChanged = (newUser, message) => {
    // Clear previous customer state and navigate immediately after login succeeds;
    // secondary dashboard widgets hydrate in parallel without blocking "Signing in...".
    clearAllUserState();
    setAuthBanner('');
    setUser(newUser);
    setView('home');
    try {
      window.history.replaceState({}, '', '/');
    } catch {
      /* ignore */
    }
    showToast(message || `Signed in as ${newUser?.name}`);
    loadAuthenticatedData(newUser).catch(() => {});
  };

  const handleSavePreferencesRedirect = async (message) => {
    await Promise.all([refreshCart(), refreshRepeatFoods()]);
    try {
      const rests = await restaurantApi.search({ city: user?.city, only_open: true, limit: 4 });
      setFeatured(rests);
    } catch {
      /* ignore */
    }
    showToast(message || 'Preferences saved!');
    setView('home');
  };

  const openMenu = (restId) => {
    setSelectedRestId(restId);
    setView('menu');
  };

  const startChat = (prompt) => {
    setInitialChatPrompt(prompt || '');
    setView('chat');
  };

  // Gate all protected pages strictly behind verified authentication
  if (authChecking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-cream-50">
        <div className="flex flex-col items-center gap-3 text-forest-900">
          <div className="h-10 w-10 rounded-full border-4 border-forest-900/15 border-t-forest-800 animate-spin" />
          <p className="text-xs font-semibold tracking-wide uppercase text-forest-800/75">
            Checking session…
          </p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <AuthPage
        bannerMessage={authBanner}
        onClearBanner={() => setAuthBanner('')}
        onAuthenticated={handleAuthChanged}
      />
    );
  }

  return (
    <div
      className={
        view === 'chat'
          ? 'min-h-[100dvh] lg:h-[100dvh] lg:overflow-hidden flex flex-col'
          : 'min-h-screen flex flex-col'
      }
    >
      <Navbar
        view={view}
        setView={setView}
        cartCount={cart?.item_count || 0}
        repeatCount={repeatFoods.length}
        user={user}
      />

      <main
        className={
          view === 'chat'
            ? 'mx-auto w-full max-w-7xl flex-1 px-3 py-3 sm:px-5 lg:h-[calc(100dvh-66px)] lg:min-h-0 lg:overflow-hidden'
            : 'mx-auto w-full max-w-7xl flex-1 px-4 pt-6 sm:px-6'
        }
      >
        {view === 'home' && (
          <LandingView
            stats={stats}
            featuredRestaurants={featured}
            featuredDishes={featuredDishes}
            onStartChat={startChat}
            onExplore={() => setView('discover')}
            onOpenMenu={openMenu}
            onAddToCart={handleAddToCart}
            onOpenDish={setSelectedDish}
            repeatIds={repeatIds}
            repeatBusyId={repeatBusyId}
            onToggleRepeat={handleToggleRepeat}
          />
        )}
        {view === 'chat' && (
          <ChatView
            initialPrompt={initialChatPrompt}
            onClearInitialPrompt={() => setInitialChatPrompt('')}
            user={user}
            cart={cart}
            onAddToCart={handleAddToCart}
            onRefreshCart={refreshCart}
            onOpenMenu={openMenu}
            onGoToOrders={() => setView('orders')}
            onNavigate={(targetView, targetSection) => {
              const allowed = new Set(['home', 'chat', 'discover', 'recommendations', 'repeat', 'cart', 'orders', 'profile']);
              if (targetSection) setProfileSection(targetSection);
              if (targetView && allowed.has(targetView)) setView(targetView);
            }}
            onOpenDish={setSelectedDish}
            repeatIds={repeatIds}
            repeatBusyId={repeatBusyId}
            onToggleRepeat={handleToggleRepeat}
          />
        )}
        {view === 'discover' && (
          <RestaurantsView
            defaultCity={user?.city}
            user={user}
            onOpenMenu={openMenu}
            onAddToCart={handleAddToCart}
            onOpenDish={setSelectedDish}
            repeatIds={repeatIds}
            repeatBusyId={repeatBusyId}
            onToggleRepeat={handleToggleRepeat}
          />
        )}
        {view === 'groups' && (
          <GroupFoodSharePage
            user={user}
            onToast={showToast}
            onOpenOrders={() => setView('orders')}
          />
        )}
        {view === 'menu' && (
          <MenuView
            restaurantId={selectedRestId}
            user={user}
            onBack={() => setView('discover')}
            onAddToCart={handleAddToCart}
            onOpenDish={setSelectedDish}
            repeatIds={repeatIds}
            repeatBusyId={repeatBusyId}
            onToggleRepeat={handleToggleRepeat}
          />
        )}
        {view === 'recommendations' && (
          <RecommendationsView
            user={user}
            onAddToCart={handleAddToCart}
            onOpenDish={setSelectedDish}
            repeatIds={repeatIds}
            repeatBusyId={repeatBusyId}
            onToggleRepeat={handleToggleRepeat}
          />
        )}
        {view === 'repeat' && (
          <RepeatFoodsPage
            items={repeatFoods}
            loading={repeatLoading}
            busyId={repeatBusyId}
            onOpenDish={setSelectedDish}
            onRepeatOrder={handleRepeatOrder}
            onRemove={handleRemoveRepeat}
            onToggleFavourite={handleToggleRepeatFavourite}
            onUpdateCategories={handleUpdateRepeatCategories}
            onExplore={() => setView('discover')}
          />
        )}
        {view === 'cart' && (
          <CartView
            cart={cart}
            user={user}
            onMutateCart={handleMutateCart}
            onClearCart={handleClearCart}
            onPreviewOrder={handlePreviewOrder}
            onExplore={() => setView('discover')}
          />
        )}
        {view === 'confirm' && (
          <OrderConfirmationView
            preview={orderPreview}
            onConfirm={handleConfirmOrder}
            onBack={() => setView('cart')}
            submitting={submitting}
          />
        )}
        {view === 'orders' && <OrderTrackingView user={user} />}
        {view === 'profile' && (
          <ProfileView
            user={user}
            initialSection={profileSection}
            onUserUpdated={setUser}
            onAuthChanged={handleAuthChanged}
            onLogout={handleLogout}
            onGoToOrders={() => setView('orders')}
            onToast={showToast}
          />
        )}
      </main>

      {/* Single reusable Food Details Popup mounted globally */}
      <FoodDetailsModal
        dish={selectedDish}
        onClose={() => setSelectedDish(null)}
        onAddToCart={handleAddToCart}
        isSaved={Boolean(selectedDish && repeatIds.has(selectedDish.dish_id || selectedDish.id))}
        repeatBusy={Boolean(selectedDish && repeatBusyId === (selectedDish.dish_id || selectedDish.id))}
        onToggleRepeat={handleToggleRepeat}
        onOpenRestaurant={openMenu}
      />

      {/* 22Yards-style bottom-right Add to Cart notification popup */}
      <AddToCartToast
        data={cartToast}
        busy={cartPending > 0}
        onAddOneMore={handleAddOneMore}
        onClose={() => setCartToast(null)}
      />

      {toast && (
        <div
          className={`fixed left-5 z-50 rounded-full px-5 py-2.5 text-xs font-semibold shadow-lift transition ${
            cartToast ? 'bottom-5' : 'bottom-5 right-5 left-auto'
          } ${
            toast.tone === 'error' ? 'bg-rose-700 text-white' : 'bg-forest-900 text-limeaccent-300'
          }`}
        >
          {toast.message}
        </div>
      )}
    </div>
  );
}
