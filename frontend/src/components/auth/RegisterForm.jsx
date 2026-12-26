import { useState } from 'react';
import { useAuth } from '../../context/hooks';
import { UserPlus, Mail } from 'lucide-react';

export const RegisterForm = ({ onSuccess }) => {
  const { register } = useAuth();
  const [formData, setFormData] = useState({
    fullName: '',
    email: '',
    password: '',
    confirmPassword: '',
  });
  const [errors, setErrors] = useState({});
  const [loading, setLoading] = useState(false);
  const [serverError, setServerError] = useState('');
  const [needsVerification, setNeedsVerification] = useState(false);
  const [registeredEmail, setRegisteredEmail] = useState('');

  const validate = () => {
    const errs = {};
    if (!formData.email) {
      errs.email = 'Email is required';
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email)) {
      errs.email = 'Please enter a valid email address';
    }

    if (!formData.password) {
      errs.password = 'Password is required';
    } else if (formData.password.length < 8) {
      errs.password = 'Password must be at least 8 characters long';
    }

    if (formData.confirmPassword !== formData.password) {
      errs.confirmPassword = 'Passwords do not match';
    }

    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const handleChange = (e) => {
    const { name, value } = e.target;
    setFormData((prev) => ({ ...prev, [name]: value }));
    if (errors[name]) {
      setErrors((prev) => ({ ...prev, [name]: '' }));
    }
    setServerError('');
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!validate()) return;

    setLoading(true);
    setServerError('');

    const res = await register(formData.email, formData.password, formData.fullName.trim());
    setLoading(false);

    if (res.success) {
      if (res.needs_verification) {
        // Show "check your inbox" state instead of logging in
        setRegisteredEmail(formData.email);
        setNeedsVerification(true);
      } else {
        if (onSuccess) onSuccess();
      }
    } else {
      setServerError(res.error);
    }
  };

  // ── Check your inbox state ──
  if (needsVerification) {
    return (
      <div className="auth-status" aria-live="polite">
        <span className="state-icon"><Mail size={26} /></span>
        <h3>Check your inbox</h3>
        <p>We sent a verification link to <strong>{registeredEmail}</strong>. Open the link within 24 hours to activate your account.</p>
      </div>
    );
  }

  // ── Registration form ──
  return (
    <form onSubmit={handleSubmit} noValidate>
      {serverError && (
        <div className="auth-alert" role="alert">
          <span>{serverError}</span>
        </div>
      )}

      {/* Name field */}
      <div className="input-group">
        <label className="input-label" htmlFor="reg-name">What should I call you?</label>
        <input
          id="reg-name"
          type="text"
          name="fullName"
          placeholder="e.g. Alex or Alex Johnson"
          value={formData.fullName}
          onChange={handleChange}
          className="input-field"
          disabled={loading}
          autoComplete="name"
        />
      </div>

      <div className="input-group">
        <label className="input-label" htmlFor="reg-email">Email address</label>
        <input
          id="reg-email"
          type="email"
          name="email"
          placeholder="you@example.com"
          value={formData.email}
          onChange={handleChange}
          className={`input-field ${errors.email ? 'error' : ''}`}
          disabled={loading}
        />
        {errors.email && <span className="error-text">{errors.email}</span>}
      </div>

      <div className="input-group">
        <label className="input-label" htmlFor="reg-password">Password (at least 8 characters)</label>
        <input
          id="reg-password"
          type="password"
          autoComplete="new-password"
          name="password"
          placeholder="••••••••"
          value={formData.password}
          onChange={handleChange}
          className={`input-field ${errors.password ? 'error' : ''}`}
          disabled={loading}
        />
        {errors.password && <span className="error-text">{errors.password}</span>}
      </div>

      <div className="input-group">
        <label className="input-label" htmlFor="reg-confirm">Confirm password</label>
        <input
          id="reg-confirm"
          type="password"
          autoComplete="new-password"
          name="confirmPassword"
          placeholder="••••••••"
          value={formData.confirmPassword}
          onChange={handleChange}
          className={`input-field ${errors.confirmPassword ? 'error' : ''}`}
          disabled={loading}
        />
        {errors.confirmPassword && <span className="error-text">{errors.confirmPassword}</span>}
      </div>

      <button
        type="submit"
        className="btn btn-primary"
        disabled={loading}
      >
        {loading ? (
          <span>Creating account...</span>
        ) : (
          <>
            <UserPlus size={18} />
            <span>Create account</span>
          </>
        )}
      </button>
    </form>
  );
};
