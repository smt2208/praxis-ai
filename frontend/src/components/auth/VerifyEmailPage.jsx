import { useEffect, useRef, useState } from 'react';
import { CheckCircle, XCircle, Loader2 } from 'lucide-react';
import { api } from '../../services/api';

/**
 * VerifyEmailPage
 *
 * Shown when the user clicks the verification link in their email.
 * Reads the ?token= query param and POSTs it to /api/v1/auth/verify-email.
 * Displays a success or error state accordingly.
 */
export const VerifyEmailPage = ({ onGoToLogin }) => {
  const [status, setStatus] = useState('loading'); // 'loading' | 'success' | 'error'
  const [message, setMessage] = useState('');
  const verificationStarted = useRef(false);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get('token');

    if (!token) {
      setStatus('error');
      setMessage('No verification token found in the link. Please use the link from your email.');
      return;
    }

    // Strict Mode replays effects in development. The first POST consumes the token.
    if (verificationStarted.current) return;
    verificationStarted.current = true;
    api.verifyEmail(token)
      .then(() => {
        setStatus('success');
        setMessage('Your email has been verified! You can now log in.');
      })
      .catch((err) => {
        setStatus('error');
        setMessage(err.message || 'Verification failed. The link may be invalid or already used.');
      });
  }, []);

  return (
    <main className="auth-page">
      <div className="auth-card auth-status" aria-live="polite">
        {status === 'loading' && <Loader2 size={36} className="spin-icon" />}
        {status === 'success' && <CheckCircle size={36} className="success-icon" />}
        {status === 'error' && <XCircle size={36} className="error-icon" />}
        <h1>
          {status === 'loading' ? 'Verifying your email…'
            : status === 'success' ? 'Email verified' : 'Verification failed'}
        </h1>
        {message && <p>{message}</p>}
        {status !== 'loading' && (
          <button onClick={onGoToLogin} className="btn btn-primary">Return to Praxis</button>
        )}
      </div>
    </main>
  );
};
