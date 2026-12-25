import React, { createContext, useContext, useState, useRef, useCallback, useEffect, useMemo } from 'react';
import { ToastNotification } from '../components/ToastNotification';
import { AuthTransition } from '../components/AuthTransition';

const ToastContext = createContext(null);

export const ToastProvider = ({ children }) => {
  const [toast, setToast] = useState(null);
  const [transition, setTransition] = useState(null);
  const toastTimerRef = useRef(null);
  const transitionTimerRef = useRef(null);
  const transitionResolveRef = useRef(null);

  const clearToast = useCallback(() => {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    setToast(null);
  }, []);

  const showToast = useCallback((message, type = 'success', durationMs = 3500) => {
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
    }
    setToast({ message, type });
    toastTimerRef.current = setTimeout(() => {
      toastTimerRef.current = null;
      setToast(null);
    }, durationMs);
  }, []);

  // Login awaits this promise. Resolve any previous transition before replacing its timer.
  const runTransition = useCallback((message, durationMs = 1100) => {
    if (transitionTimerRef.current) {
      clearTimeout(transitionTimerRef.current);
      transitionTimerRef.current = null;
    }
    if (transitionResolveRef.current) {
      transitionResolveRef.current();
      transitionResolveRef.current = null;
    }

    return new Promise((resolve) => {
      transitionResolveRef.current = resolve;
      setTransition({ message });
      transitionTimerRef.current = setTimeout(() => {
        transitionTimerRef.current = null;
        transitionResolveRef.current = null;
        setTransition(null);
        resolve();
      }, durationMs);
    });
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) {
        clearTimeout(toastTimerRef.current);
      }
      if (transitionTimerRef.current) {
        clearTimeout(transitionTimerRef.current);
      }
      if (transitionResolveRef.current) {
        transitionResolveRef.current();
      }
    };
  }, []);

  const value = useMemo(
    () => ({ showToast, clearToast, runTransition }),
    [showToast, clearToast, runTransition]
  );

  return (
    <ToastContext.Provider value={value}>
      <ToastNotification toast={toast} onClose={clearToast} />
      {transition && <AuthTransition message={transition.message} />}
      {children}
    </ToastContext.Provider>
  );
};

export const useToast = () => {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
};
