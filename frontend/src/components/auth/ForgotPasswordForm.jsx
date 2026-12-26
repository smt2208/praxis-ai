import { useState } from 'react';
import { Mail, ArrowLeft, CheckCircle, Loader2 } from 'lucide-react';
import { api } from '../../services/api';

/**
 * ForgotPasswordForm
 *
 * Shown inside the AuthModal when the user clicks "Forgot password?".
 * Submits email, shows success message, lets user go back to login.
 */
export const ForgotPasswordForm = ({ onBack }) => {
  const [email, setEmail] = useState('');
  const [emailError, setEmailError] = useState('');
  const [loading, setLoading] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [serverError, setServerError] = useState('');

  const validateEmail = (val) => {
    if (!val) return 'Email is required';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val)) return 'Please enter a valid email address';
    return '';
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const err = validateEmail(email);
    if (err) { setEmailError(err); return; }

    setLoading(true);
    setServerError('');

    try {
      await api.forgotPassword(email);
      setSubmitted(true);
    } catch (err) {
      setServerError(err.message || 'Something went wrong. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  if (submitted) {
    return (
      <div className="auth-status" aria-live="polite">
        <CheckCircle className="success-icon" size={36} />
        <h3>Check your inbox</h3>
        <p>If <strong>{email}</strong> is registered, you’ll receive a password reset link within a few minutes.</p>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={onBack}
        >
          <ArrowLeft size={16} />
          <span>Back to sign in</span>
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <p className="form-hint">
        Enter your account email and we'll send you a link to reset your password.
      </p>

      {serverError && (
        <div className="auth-alert" role="alert">
          <span>{serverError}</span>
        </div>
      )}

      <div className="input-group">
        <label className="input-label" htmlFor="forgot-email">Email address</label>
        <input
          id="forgot-email"
          type="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (emailError) setEmailError('');
            setServerError('');
          }}
          className={`input-field ${emailError ? 'error' : ''}`}
          disabled={loading}
        />
        {emailError && <span className="error-text">{emailError}</span>}
      </div>

      <button
        type="submit"
        className="btn btn-primary"
        disabled={loading}
      >
        {loading ? (
          <><Loader2 size={16} className="spin-icon" /><span>Sending...</span></>
        ) : (
          <><Mail size={16} /><span>Send Reset Link</span></>
        )}
      </button>

      <button
        type="button"
        onClick={onBack}
        className="text-link back-link"
      >
        <ArrowLeft size={13} /> Back to sign in
      </button>
    </form>
  );
};
