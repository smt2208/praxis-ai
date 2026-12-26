import { useLayoutEffect, useRef } from 'react';
import { X } from 'lucide-react';

export function Modal({ children, label, onClose, className = '' }) {
  const dialogRef = useRef(null);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    dialog.showModal();
    return () => {
      dialog.close();
      document.body.style.overflow = overflow;
    };
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className="modal-overlay"
      aria-label={label}
      onCancel={event => {
        event.preventDefault();
        onClose?.();
      }}
    >
      <div className={`modal ${className}`}>
        {onClose && (
          <button className="icon-btn modal-close-btn" type="button" onClick={onClose} aria-label="Close dialog">
            <X size={19} />
          </button>
        )}
        {children}
      </div>
      {onClose && (
        <button type="button" className="modal-backdrop" aria-label="Dismiss dialog" tabIndex={-1} onClick={onClose} />
      )}
    </dialog>
  );
}
