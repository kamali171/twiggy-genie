import axios from 'axios';

const api = axios.create({
  baseURL: '/api',
  timeout: 20000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('twiggy_user_token');
  if (token) {
    config.headers['X-User-Token'] = token;
  }
  return config;
});

export const systemApi = {
  health: () => api.get('/health').then((r) => r.data),
  stats: () => api.get('/dataset/stats').then((r) => r.data),
};

export const authApi = {
  me: () => api.get('/auth/me').then((r) => r.data),
  updateMe: (data) => api.put('/auth/me', data).then((r) => r.data),
  register: (data) => api.post('/auth/register', data).then((r) => r.data),
  login: (data) => api.post('/auth/login', data).then((r) => r.data),
};

export const restaurantApi = {
  search: (params) => api.get('/restaurants', { params }).then((r) => r.data),
  details: (id) => api.get(`/restaurants/${id}`).then((r) => r.data),
  menu: (id, params) => api.get(`/restaurants/${id}/menu`, { params }).then((r) => r.data),
};

export const dishApi = {
  search: (params) => api.get('/dishes', { params }).then((r) => r.data),
  recommendations: (params) => api.get('/recommendations', { params }).then((r) => r.data),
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

export const agentApi = {
  chat: (payload) => api.post('/agent/chat', payload).then((r) => r.data),
  clearHistory: (sessionId) => api.delete(`/agent/history/${sessionId}`).then((r) => r.data),
};

export default api;
