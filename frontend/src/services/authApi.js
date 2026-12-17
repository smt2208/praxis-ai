import { request } from './http';

export const authApi = {
  register: (email, password, fullName = '') =>
    request('/api/v1/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, full_name: fullName }),
    }),

  login: (email, password) =>
    request('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  logout: (refreshToken, logoutAllDevices = false) =>
    request('/api/v1/auth/logout', {
      method: 'POST',
      body: JSON.stringify({
        refresh_token: refreshToken,
        logout_all_devices: logoutAllDevices,
      }),
    }),

  getCurrentUser: () =>
    request('/api/v1/auth/me', {
      method: 'GET',
    }),

  verifyEmail: (token) =>
    request('/api/v1/auth/verify-email', {
      method: 'POST',
      body: JSON.stringify({ token }),
    }),

  forgotPassword: (email) =>
    request('/api/v1/auth/forgot-password', {
      method: 'POST',
      body: JSON.stringify({ email }),
    }),

  resetPassword: (token, newPassword) =>
    request('/api/v1/auth/reset-password', {
      method: 'POST',
      body: JSON.stringify({ token, new_password: newPassword }),
    }),

  updateProfile: (profileData) =>
    request('/api/v1/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify(profileData),
    }),

  toggleMemory: (enabled) =>
    request('/api/v1/memory/toggle', {
      method: 'PATCH',
      body: JSON.stringify({ enabled }),
    }),

  clearMemory: () =>
    request('/api/v1/memory', {
      method: 'DELETE',
    }),
};
