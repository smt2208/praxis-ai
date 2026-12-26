import { useState, useEffect, useCallback, useMemo } from 'react';
import { api } from '../services/api';
import { AuthContext, useToast } from './hooks';

export const AuthProvider = ({ children }) => {
  const { showToast } = useToast();
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState('');

  const logoutLocally = useCallback(() => {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('praxis_active_conv_id');
    setUser(null);
  }, []);

  // Check auth state on mount
  useEffect(() => {
    const initAuth = async () => {
      const token = localStorage.getItem('access_token');
      if (token) {
        try {
          const userData = await api.getCurrentUser();
          if (userData.is_verified === false) {
            logoutLocally();
          } else {
            setUser(userData);
          }
        } catch (err) {
          console.error('Failed to restore session:', err);
          logoutLocally();
        }
      }
      setLoading(false);
    };

    initAuth();

    // Event listener for forced logout from API service
    const handleLogoutEvent = () => logoutLocally();
    window.addEventListener('auth:logout', handleLogoutEvent);

    return () => window.removeEventListener('auth:logout', handleLogoutEvent);
  }, [logoutLocally]);

  const login = useCallback(
    async (email, password) => {
      setAuthError('');
      try {
        const data = await api.login(email, password);
        localStorage.setItem('access_token', data.access_token);
        localStorage.setItem('refresh_token', data.refresh_token);

        const userData = await api.getCurrentUser();
        const displayName = userData.full_name || userData.email?.split('@')[0] || 'there';

        setUser(userData);
        showToast(`Welcome back, ${displayName}.`);
        return { success: true };
      } catch (err) {
        const msg = err.message || 'Login failed';
        setAuthError(msg);
        return { success: false, error: msg };
      }
    },
    [showToast]
  );

  const register = useCallback(
    async (email, password, fullName = '') => {
      setAuthError('');
      try {
        const data = await api.register(email, password, fullName);

        if (data.needs_verification) {
          logoutLocally();
          return { success: true, needs_verification: true };
        }

        localStorage.setItem('access_token', data.access_token);
        localStorage.setItem('refresh_token', data.refresh_token);
        const userData = await api.getCurrentUser();
        const displayName = userData.full_name || userData.email?.split('@')[0] || 'there';

        setUser(userData);
        showToast(`Welcome to Praxis, ${displayName}.`);
        return { success: true };
      } catch (err) {
        const msg = err.message || 'Registration failed';
        setAuthError(msg);
        return { success: false, error: msg };
      }
    },
    [logoutLocally, showToast]
  );

  const logout = useCallback(
    async (logoutAll = false) => {
      const refreshToken = localStorage.getItem('refresh_token');
      if (refreshToken) {
        try {
          await api.logout(refreshToken, logoutAll);
        } catch (e) {
          console.warn('Logout endpoint warning:', e);
        }
      }

      logoutLocally();
      showToast('You’ve signed out.', 'logout');
    },
    [logoutLocally, showToast]
  );

  const updateProfile = useCallback(
    async (profileData) => {
      try {
        await api.updateProfile(profileData);
        setUser((prev) => (prev ? { ...prev, ...profileData } : prev));
        showToast('Profile saved.');
        return { success: true };
      } catch (err) {
        const msg = err.message || 'Failed to update profile';
        showToast(msg, 'error');
        return { success: false, error: msg };
      }
    },
    [showToast]
  );

  const toggleMemory = useCallback(
    async (enabled) => {
      try {
        await api.toggleMemory(enabled);
        setUser((prev) => (prev ? { ...prev, memory_enabled: enabled } : prev));
        showToast(enabled ? 'Memory enabled.' : 'Memory disabled.');
        return { success: true };
      } catch (err) {
        const msg = err.message || 'Failed to update memory setting';
        showToast(msg, 'error');
        return { success: false, error: msg };
      }
    },
    [showToast]
  );

  const clearMemory = useCallback(async () => {
    try {
      await api.clearMemory();
      showToast('All long-term memories cleared.');
      return { success: true };
    } catch (err) {
      const msg = err.message || 'Failed to clear memory';
      showToast(msg, 'error');
      return { success: false, error: msg };
    }
  }, [showToast]);

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: !!user,
      loading,
      authError,
      setAuthError,
      login,
      register,
      logout,
      updateProfile,
      toggleMemory,
      clearMemory,
    }),
    [user, loading, authError, login, register, logout, updateProfile, toggleMemory, clearMemory]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};
