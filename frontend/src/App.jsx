import React, { useEffect, useState } from 'react';
import { authApi, cartApi, orderApi, restaurantApi, systemApi } from './api/client';
import Navbar from './components/Navbar';
import LandingView from './pages/LandingView';
import ChatView from './pages/ChatView';
import RestaurantsView from './pages/RestaurantsView';
import MenuView from './pages/MenuView';
import RecommendationsView from './pages/RecommendationsView';
import CartView from './pages/CartView';
import OrderConfirmationView from './pages/OrderConfirmationView';
import OrderTrackingView from './pages/OrderTrackingView';
import ProfileView from './pages/ProfileView';

export default function App() {
  const [view, setView] = useState('home');
  const [stats, setStats] = useState(null);
  const [user, setUser] = useState(null);
  const [cart, setCart] = useState(null);
  const [featured, setFeatured] = useState([]);
  const [selectedRestId, setSelectedRestId] = useState('R001');
  const [orderPreview, setOrderPreview] = useState(null);
  const [initialChatPrompt, setInitialChatPrompt] = useState('');
  const [toast, setToast] = useState(null);
  const [submitting, setSubmitting] = useState(false);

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

  useEffect(() => {
    (async () => {
      try {
        const [st, u, c, rests] = await Promise.all([
          systemApi.stats(),
          authApi.me(),
          cartApi.get(),
          restaurantApi.search({ only_open: true, limit: 4 }),
        ]);
        setStats(st);
        setUser(u);
        setCart(c);
        setFeatured(rests);
      } catch (err) {
        showToast('Could not connect to FastAPI backend on port 8080.', 'error');
      }
    })();
  }, []);

  const handleAddToCart = async (dish) => {
    try {
      const updated = await cartApi.mutate({ action: 'add', dish_id: dish.id, quantity: 1 });
      setCart(updated);
      showToast(`Added ${dish.name} to cart`);
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    }
  };

  const handleMutateCart = async (payload) => {
    try {
      const updated = await cartApi.mutate(payload);
      setCart(updated);
    } catch (err) {
      showToast(err.response?.data?.detail || err.message, 'error');
    }
  };

  const handleClearCart = async () => {
    const updated = await cartApi.clear();
    setCart(updated);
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

  const handleAuthChanged = async (newUser, message) => {
    setUser(newUser);
    try {
      const [c, rests] = await Promise.all([
        cartApi.get(),
        restaurantApi.search({ city: newUser?.city, only_open: true, limit: 4 }),
      ]);
      setCart(c);
      setFeatured(rests);
    } catch {
      /* ignore */
    }
    showToast(message || `Signed in as ${newUser?.name}`);
    setView('home');
  };

  const handleSavePreferencesRedirect = async (message) => {
    await refreshCart();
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

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar view={view} setView={setView} cartCount={cart?.item_count || 0} user={user} />

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 pt-6 sm:px-6">
        {view === 'home' && (
          <LandingView
            stats={stats}
            featuredRestaurants={featured}
            onStartChat={startChat}
            onExplore={() => setView('discover')}
            onOpenMenu={openMenu}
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
          />
        )}
        {view === 'discover' && (
          <RestaurantsView defaultCity={user?.city} user={user} onOpenMenu={openMenu} />
        )}
        {view === 'menu' && (
          <MenuView
            restaurantId={selectedRestId}
            user={user}
            onBack={() => setView('discover')}
            onAddToCart={handleAddToCart}
          />
        )}
        {view === 'recommendations' && (
          <RecommendationsView user={user} onAddToCart={handleAddToCart} />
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
            onUserUpdated={setUser}
            onAuthChanged={handleAuthChanged}
            onSaveRedirectHome={handleSavePreferencesRedirect}
          />
        )}
      </main>

      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 rounded-full px-5 py-2.5 text-xs font-semibold shadow-lift transition ${
            toast.tone === 'error' ? 'bg-rose-700 text-white' : 'bg-forest-900 text-limeaccent-300'
          }`}
        >
          {toast.message}
        </div>
      )}
    </div>
  );
}
