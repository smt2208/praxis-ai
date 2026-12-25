import { createContext, useContext, useState, useEffect } from 'react';
import { api, refresh } from '../api/client';
import { useToast } from './ToastContext';

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const { showToast, runTransition } = useToast();

  useEffect(() => {
    let active = true;
    const clear = () => {
      localStorage.removeItem('praxis_v2_active');
      setUser(null);
    };
    // Ignore late responses after unmount, including React's development remount.
    async function restore() {
      try {
        if (await refresh() && active) {
          const profile = await api.me();
          if (active) setUser(profile);
        }
      } catch {
        if (active) clear();
      } finally {
        if (active) setLoading(false);
      }
    }
    restore();
    window.addEventListener('auth:logout', clear);
    return () => {
      active = false;
      window.removeEventListener('auth:logout', clear);
    };
  }, []);

  async function login(email, password) {
    try {
      const account = await api.login(email, password);
      await runTransition('Welcome back', 450);
      setUser(account);
      return { success: true };
    } catch (err) {
      return { success: false, error: err.message };
    }
  }

  async function register(email, password, name = '') {
    try {
      return { success: true, ...await api.register(email, password, name) };
    } catch (err) {
      return { success: false, error: err.message };
    }
  }

  async function logout(all = false) {
    try {
      await api.logout(all);
      window.dispatchEvent(new Event('auth:logout'));
    } catch (err) {
      showToast(err.message, 'error');
    }
  }

  async function change(operation, patch, message) {
    try {
      await operation();
      setUser(current => current && { ...current, ...patch });
      showToast(message);
      return { success: true };
    } catch (err) {
      showToast(err.message, 'error');
      return { success: false, error: err.message };
    }
  }

  const value = {
    user, loading, isAuthenticated: !!user, login, register, logout,
    updateProfile: profile => change(() => api.updateProfile(profile), profile, 'Profile saved.'),
    toggleMemory: enabled => change(() => api.toggleMemory(enabled), { memory_enabled: enabled }, 'Memory preference saved.'),
    clearMemory: () => change(api.clearMemory, {}, 'Memory cleared.'),
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
