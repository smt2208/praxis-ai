import { useState, useRef, useCallback, useMemo } from 'react';
import { ToastNotification } from '../components/common/ToastNotification';
import { ToastContext } from './hooks';

export const ToastProvider = ({ children }) => {
  const [toast, setToast] = useState(null);
  const nextId = useRef(0);
  const clearToast = useCallback(() => setToast(null), []);
  const showToast = useCallback((message, type = 'success', durationMs) => {
    const duration = durationMs ?? (type === 'error' ? 6500 : 3800);
    setToast({ id: ++nextId.current, message, type, duration });
  }, []);
  const value = useMemo(() => ({ showToast, clearToast }), [showToast, clearToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toast && <ToastNotification key={toast.id} toast={toast} onClose={clearToast} />}
    </ToastContext.Provider>
  );
};
