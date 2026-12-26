import { useEffect, useLayoutEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { CheckCircle2, CircleAlert, Info, LogOut, X } from 'lucide-react';

const icons = { success: CheckCircle2, error: CircleAlert, info: Info, logout: LogOut };

export function ToastNotification({ toast, onClose }) {
  const [host, setHost] = useState(null);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [closing, setClosing] = useState(false);
  const Icon = icons[toast.type] || Info;

  // Resolve the host after sign-in has removed its dialog. An open settings dialog
  // makes the rest of the document inert, so its notifications belong inside it.
  useLayoutEffect(() => {
    const dialog = document.querySelector('dialog[open]');
    setHost(dialog || document.body);
    if (!dialog) return;
    const restore = () => setHost(document.body);
    dialog.addEventListener('close', restore);
    return () => dialog.removeEventListener('close', restore);
  }, []);

  useEffect(() => {
    if (closing) {
      const timer = setTimeout(onClose, 160);
      return () => clearTimeout(timer);
    }
    if (hovered || focused) return;
    const timer = setTimeout(() => setClosing(true), toast.duration);
    return () => clearTimeout(timer);
  }, [closing, hovered, focused, onClose, toast.duration]);

  if (!host) return null;
  return createPortal(
    <div
      className={`toast toast-${toast.type}${closing ? ' closing' : ''}`}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
    >
      <span className="toast-icon"><Icon size={19} /></span>
      <span role={toast.type === 'error' ? 'alert' : 'status'}>{toast.message}</span>
      <button type="button" className="icon-btn" onClick={() => setClosing(true)} aria-label="Dismiss notification">
        <X size={16} />
      </button>
    </div>,
    host
  );
}
