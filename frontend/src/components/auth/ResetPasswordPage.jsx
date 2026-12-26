import { useState, useEffect } from 'react';
import { CheckCircle, AlertCircle, Loader2, Eye, EyeOff } from 'lucide-react';
import { api } from '../../services/api';
import { BrandMark } from '../common/Brand';

/**
 * ResetPasswordPage
 *
 * Full-page component shown at /reset-password?token=...
 * Validates the token, lets the user set a new password, then redirects.
 */
export const ResetPasswordPage = ({ onGoToLogin }) => {
  const [token, setToken] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState(false);
  const [serverError, setServerError] = useState('');

  // Extract token from URL on mount
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const t = params.get('token') || '';
    setToken(t);
    if (!t) {
      setServerError('No reset token found. Please use the link from your email.');
    }
  }, []);

  const validate = () => {
    const errs = {};
    if (!password) {
      errs.password = 'Password is required';
    } else if (password.length < 8) {
      errs.password = 'Password must be at least 8 characters';
    }
    if (!confirmPassword) {
      errs.confirmPassword = 'Please confirm your password';
    } else if (password !== confirmPassword) {
      errs.confirmPassword = 'Passwords do not match';
    }
    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!validate()) return;

    setLoading(true);
    setServerError('');

    try {
      await api.resetPassword(token, password);
      setSuccess(true);
    } catch (err) {
      setServerError(err.message || 'Something went wrong. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-card">
        <div className="auth-header">
          <BrandMark />
          <h1>{success ? 'Password updated' : 'Create a new password'}</h1>
        </div>
        {success ? (
          <div className="auth-status" aria-live="polite">
            <CheckCircle size={36} className="success-icon" />
            <p>You can now sign in with your new password.</p>
            <button onClick={onGoToLogin} className="btn btn-primary">
              Return to Praxis
            </button>
          </div>
        ) : (
          <form onSubmit={handleSubmit} noValidate>
            {serverError && (
              <div className="auth-alert" role="alert">
                <AlertCircle size={16} aria-hidden="true" />
                <span>{serverError}</span>
              </div>
            )}

            <div className="input-group">
              <label className="input-label" htmlFor="new-password">New Password</label>
              <div className="password-field">
                <input
                  id="new-password"
                  type={showPassword ? 'text' : 'password'}
                  placeholder="Minimum 8 characters"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    if (errors.password) setErrors(p => ({ ...p, password: '' }));
                  }}
                  className={`input-field ${errors.password ? 'error' : ''}`}
                  disabled={loading || !token}
                  autoComplete="new-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(p => !p)}
                  className="icon-btn"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              {errors.password && <span className="error-text">{errors.password}</span>}
            </div>

            <div className="input-group">
              <label className="input-label" htmlFor="confirm-password">Confirm password</label>
              <input
                id="confirm-password"
                type={showPassword ? 'text' : 'password'}
                placeholder="Repeat password"
                value={confirmPassword}
                onChange={(e) => {
                  setConfirmPassword(e.target.value);
                  if (errors.confirmPassword) setErrors(p => ({ ...p, confirmPassword: '' }));
                }}
                className={`input-field ${errors.confirmPassword ? 'error' : ''}`}
                disabled={loading || !token}
              />
              {errors.confirmPassword && <span className="error-text">{errors.confirmPassword}</span>}
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={loading || !token}
            >
              {loading ? <><Loader2 size={16} className="spin-icon" /> Resetting…</> : 'Reset password'}
            </button>
          </form>
        )}
      </div>
    </main>
  );
};
