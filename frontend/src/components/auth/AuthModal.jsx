import { useState } from 'react';
import { Modal } from '../common/Modal';
import { LoginForm } from './LoginForm';
import { RegisterForm } from './RegisterForm';
import { ForgotPasswordForm } from './ForgotPasswordForm';
import { BrandMark } from '../common/Brand';

export const AuthModal = ({ onClose, initialTab = 'login' }) => {
  const [activeTab, setActiveTab] = useState(initialTab);
  const title = activeTab === 'forgot' ? 'Reset your password' : 'Welcome to Praxis';

  return (
    <Modal label={title} onClose={onClose}>
      <div className="auth-header">
        <BrandMark />
        <h2>{title}</h2>
      </div>
      {activeTab !== 'forgot' && (
        <div className="auth-tabs">
          <button aria-pressed={activeTab === 'login'} onClick={() => setActiveTab('login')}>Sign in</button>
          <button aria-pressed={activeTab === 'register'} onClick={() => setActiveTab('register')}>Sign up</button>
        </div>
      )}
      {activeTab === 'login' && (
        <LoginForm onSuccess={onClose} onSwitchToRegister={() => setActiveTab('register')}
          onForgotPassword={() => setActiveTab('forgot')} />
      )}
      {activeTab === 'register' && <RegisterForm onSuccess={onClose} />}
      {activeTab === 'forgot' && <ForgotPasswordForm onBack={() => setActiveTab('login')} />}
    </Modal>
  );
};
