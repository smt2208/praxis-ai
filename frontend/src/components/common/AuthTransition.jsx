import { Brand } from './Brand';

export function AuthTransition({ message }) {
  return (
    <div className="auth-transition-overlay" aria-live="polite">
      <Brand />
      <div className="loading-track" />
      <span>{message}</span>
    </div>
  );
}
