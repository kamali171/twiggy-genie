import axios from 'axios';

const rawApiBase = (import.meta.env.VITE_API_BASE_URL || '/api').trim().replace(/\/+$/, '');
export const API_BASE_URL =
  rawApiBase === '/api' || rawApiBase.endsWith('/api') ? rawApiBase : `${rawApiBase}/api`;

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 20000,
});

export function getStoredToken() {
  try {
    return localStorage.getItem('twiggy_user_token') || sessionStorage.getItem('twiggy_user_token') || null;
  } catch {
    return null;
  }
}

export function setStoredToken(token, remember = true) {
  try {
    localStorage.removeItem('twiggy_user_token');
    sessionStorage.removeItem('twiggy_user_token');
    if (token) {
      if (remember) {
        localStorage.setItem('twiggy_user_token', token);
      } else {
        sessionStorage.setItem('twiggy_user_token', token);
      }
    }
  } catch {
    /* ignore storage errors */
  }
}

export function clearStoredToken() {
  try {
    localStorage.removeItem('twiggy_user_token');
    sessionStorage.removeItem('twiggy_user_token');
    sessionStorage.removeItem('twiggy_active_view');
    // Remove user-specific chat session pointers so next user never inherits previous chat ID
    const toRemove = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const k = localStorage.key(i);
      if (k && k.startsWith('twiggy_active_chat_')) toRemove.push(k);
    }
    toRemove.forEach((k) => localStorage.removeItem(k));
  } catch {
    /* ignore storage errors */
  }
}

api.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers['X-User-Token'] = token;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const url = error?.config?.url || '';
    const isPublicAuth =
      url.includes('/auth/login') ||
      url.includes('/auth/register') ||
      url.includes('/auth/forgot-password') ||
      url.includes('/auth/reset-password');
    if (status === 401 && !isPublicAuth) {
      clearStoredToken();
      window.dispatchEvent(new CustomEvent('twiggy:unauthorized'));
    }
    return Promise.reject(error);
  }
);

export const systemApi = {
  health: () => api.get('/health').then((r) => r.data),
  stats: () => api.get('/dataset/stats').then((r) => r.data),
};

export const authApi = {
  me: () => api.get('/auth/me').then((r) => r.data),
  updateMe: (data) => api.put('/auth/me', data).then((r) => r.data),
  register: (data) => api.post('/auth/register', data).then((r) => r.data),
  login: (data) => api.post('/auth/login', data).then((r) => r.data),
  logout: () => api.post('/auth/logout').then((r) => r.data),
  forgotPassword: (email) => api.post('/auth/forgot-password', { email }).then((r) => r.data),
  resetPassword: (data) => api.post('/auth/reset-password', data).then((r) => r.data),
  demoCredentials: () => api.get('/auth/demo-credentials').then((r) => r.data),
};

export const accountApi = {
  getAllergens: () => api.get('/account/allergens').then((r) => r.data),
  getPreferences: () => api.get('/account/preferences').then((r) => r.data),
  savePreferences: (data) => api.post('/account/preferences/save', data).then((r) => r.data),
  getProfile: () => api.get('/account/profile').then((r) => r.data),
  updateProfile: (data) => api.put('/account/profile', data).then((r) => r.data),
  verifyContact: (channel, code) => api.post('/account/profile/verify', { channel, code }).then((r) => r.data),
  uploadPhoto: (file) => {
    const form = new FormData();
    form.append('photo', file);
    return api
      .post('/account/profile/photo', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      .then((r) => r.data);
  },
  changePassword: (current_password, new_password) =>
    api.post('/account/security/change-password', { current_password, new_password }).then((r) => r.data),
  listAddresses: () => api.get('/account/addresses').then((r) => r.data),
  createAddress: (data) => api.post('/account/addresses', data).then((r) => r.data),
  updateAddress: (id, data) => api.put(`/account/addresses/${id}`, data).then((r) => r.data),
  deleteAddress: (id) => api.delete(`/account/addresses/${id}`).then((r) => r.data),
  setDefaultAddress: (id) => api.put(`/account/addresses/${id}/default`).then((r) => r.data),
  spendingSummary: (params) => api.get('/account/spending/summary', { params }).then((r) => r.data),
  spendingSeries: (period, params = {}) => {
    const path =
      period === 'day'
        ? '/account/spending/daily'
        : period === 'week'
        ? '/account/spending/weekly'
        : period === 'month'
        ? '/account/spending/monthly'
        : period === 'year'
        ? '/account/spending/yearly'
        : '/account/spending/custom';
    return api.get(path, { params }).then((r) => r.data);
  },
  topRestaurants: (params) => api.get('/account/spending/restaurants', { params }).then((r) => r.data),
  topDishes: (params) => api.get('/account/spending/top-dishes', { params }).then((r) => r.data),
  exportSpending: (params) =>
    api.get('/account/spending/export', { params, responseType: 'blob' }).then((r) => r),
};

export const restaurantApi = {
  search: (params) => api.get('/restaurants', { params }).then((r) => r.data),
  details: (id) => api.get(`/restaurants/${id}`).then((r) => r.data),
  menu: (id, params) => api.get(`/restaurants/${id}/menu`, { params }).then((r) => r.data),
};

export const dishApi = {
  search: (params) => api.get('/dishes', { params }).then((r) => r.data),
  details: (id) => api.get(`/dishes/${id}`).then((r) => r.data),
  recommendations: (params) => api.get('/recommendations', { params }).then((r) => r.data),
};

export const repeatApi = {
  list: () => api.get('/repeat-foods').then((r) => r.data),
  categorySummary: () => api.get('/repeat-foods/categories/summary').then((r) => r.data),
  save: (dishId) => api.post('/repeat-foods', { dish_id: dishId }).then((r) => r.data),
  remove: (dishId) => api.delete(`/repeat-foods/${dishId}`).then((r) => r.data),
  toggleFavourite: (dishId, is_favourite = null) =>
    api
      .put(`/repeat-foods/${dishId}/favourite`, is_favourite === null ? {} : { is_favourite })
      .then((r) => r.data),
  setCategories: (dishId, categories) =>
    api.put(`/repeat-foods/${dishId}/categories`, { categories }).then((r) => r.data),
  addCategory: (dishId, category) =>
    api.post(`/repeat-foods/${dishId}/categories/${category}`).then((r) => r.data),
  removeCategory: (dishId, category) =>
    api.delete(`/repeat-foods/${dishId}/categories/${category}`).then((r) => r.data),
  addToCart: (dishId, quantity = 1, replaceCart = false) =>
    api
      .post(`/repeat-foods/${dishId}/add-to-cart`, { quantity, replace_cart: replaceCart })
      .then((r) => r.data),
};

export const cartApi = {
  get: () => api.get('/cart').then((r) => r.data),
  mutate: (payload) => api.post('/cart', payload).then((r) => r.data),
  clear: () => api.delete('/cart').then((r) => r.data),
};

export const orderApi = {
  preview: (payload = {}) => api.post('/orders/preview', payload).then((r) => r.data),
  place: (payload) => api.post('/orders', payload).then((r) => r.data),
  list: () => api.get('/orders').then((r) => r.data),
  track: (orderId) => api.get(`/orders/${orderId}/track`).then((r) => r.data),
  cancel: (orderId, reason = 'Cancelled by user') =>
    api.post(`/orders/${orderId}/cancel`, { reason }).then((r) => r.data),
  advance: (orderId) => api.post(`/orders/${orderId}/advance`).then((r) => r.data),
};

export const groupApi = {
  list: (params = {}) => api.get('/groups', { params }).then((r) => r.data),
  create: (payload) => api.post('/groups', payload).then((r) => r.data),
  get: (groupId) => api.get(`/groups/${groupId}`).then((r) => r.data),
  update: (groupId, payload) => api.patch(`/groups/${groupId}`, payload).then((r) => r.data),
  previewInvite: (code) => api.get(`/groups/invite/${encodeURIComponent(code)}`).then((r) => r.data),
  join: (inviteCode) => api.post('/groups/join', { invite_code: inviteCode }).then((r) => r.data),
  manageInvite: (groupId, active = true) => api.post(`/groups/${groupId}/invite`, { active }).then((r) => r.data),
  menu: (groupId, params = {}) => api.get(`/groups/${groupId}/menu`, { params }).then((r) => r.data),
  addItem: (groupId, payload) => api.post(`/groups/${groupId}/contributions`, payload).then((r) => r.data),
  updateItem: (groupId, itemId, payload) => api.patch(`/groups/${groupId}/items/${itemId}`, payload).then((r) => r.data),
  deleteItem: (groupId, itemId) => api.delete(`/groups/${groupId}/items/${itemId}`).then((r) => r.data),
  updateContribution: (groupId, contribId, payload) =>
    api.patch(`/groups/${groupId}/contributions/${contribId}`, payload).then((r) => r.data),
  removeMember: (groupId, memberUserId) => api.delete(`/groups/${groupId}/members/${memberUserId}`).then((r) => r.data),
  leave: (groupId) => api.post(`/groups/${groupId}/leave`).then((r) => r.data),
  lock: (groupId, locked = true) => api.post(`/groups/${groupId}/lock`, { locked }).then((r) => r.data),
  cancel: (groupId, reason = 'Cancelled by host') => api.post(`/groups/${groupId}/cancel`, { reason }).then((r) => r.data),
  checkout: (groupId, payload = {}) => api.post(`/groups/${groupId}/checkout`, payload).then((r) => r.data),
  aiRecommend: (groupId, prompt) =>
    api.post(`/groups/${groupId}/ai-recommend`, { prompt }, { timeout: 30000 }).then((r) => r.data),
  activity: (groupId, limit = 30) => api.get(`/groups/${groupId}/activity`, { params: { limit } }).then((r) => r.data),
  notifications: (groupId, markRead = false) =>
    api.get(`/groups/${groupId}/notifications`, { params: { mark_read: markRead } }).then((r) => r.data),
};

export const agentApi = {
  chat: (payload) => api.post('/agent/chat', payload).then((r) => r.data),
  clearHistory: (sessionId) => api.delete(`/agent/history/${sessionId}`).then((r) => r.data),
  voiceCapabilities: () => api.get('/agent/voice/capabilities').then((r) => r.data),
  transcribe: (audioBlob, languageHint) => {
    const form = new FormData();
    const ext = audioBlob.type?.includes('mp4') ? 'm4a' : audioBlob.type?.includes('ogg') ? 'ogg' : 'webm';
    form.append('audio', audioBlob, `recording.${ext}`);
    if (languageHint && languageHint !== 'auto' && !languageHint.endsWith('-Latn')) {
      form.append('language_hint', languageHint);
    }
    return api
      .post('/agent/transcribe', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 35000,
      })
      .then((r) => r.data);
  },
  weather: (city) => api.get('/agent/weather', { params: city ? { city } : {} }).then((r) => r.data),
  saveFeedback: (payload) => api.post('/agent/feedback', payload).then((r) => r.data),
  getFeedback: (sessionId) => api.get(`/agent/feedback/${sessionId}`).then((r) => r.data),
  listConversations: (tzOffsetMinutes = 330, limit = 1, excludeId = null) =>
    api
      .get('/agent/conversations', {
        params: {
          tz_offset_minutes: tzOffsetMinutes,
          limit,
          ...(excludeId ? { exclude_id: excludeId } : {}),
        },
      })
      .then((r) => r.data),
  latestConversation: (excludeId = null) =>
    api
      .get('/agent/conversations/latest', {
        params: excludeId ? { exclude_id: excludeId } : {},
      })
      .then((r) => r.data),
  createConversation: () => api.post('/agent/conversations').then((r) => r.data),
  getConversation: (id) => api.get(`/agent/conversations/${id}`).then((r) => r.data),
  deleteConversation: (id) => api.delete(`/agent/conversations/${id}`).then((r) => r.data),
};

export default api;
