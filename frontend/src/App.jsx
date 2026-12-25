import React, { useState, useEffect, useCallback } from 'react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { ToastProvider } from './context/ToastContext';
import { Navbar } from './components/Navbar';
import { HeroSection } from './features/landing/HeroSection';
import { ArchitectureShowcase } from './features/landing/ArchitectureShowcase';
import { FeatureGrid } from './features/landing/FeatureGrid';
import { Footer } from './features/landing/Footer';
import { AuthModal } from './features/auth/AuthModal';
import { VerifyEmailPage } from './features/auth/VerifyEmailPage';
import { ResetPasswordPage } from './features/auth/ResetPasswordPage';
import { Sidebar } from './features/chat/Sidebar';
import { ChatWindow } from './features/chat/ChatWindow';
import { ServerOfflineModal } from './components/ServerOfflineModal';
import { useConversations } from './features/chat/useConversations';
import { api } from './api/client';

import './styles/index.css';
import './styles/landing.css';
import './styles/auth.css';
import './styles/chat.css';

const MainLayout = () => {
  const { isAuthenticated, loading } = useAuth();
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authModalTab, setAuthModalTab] = useState('login');

  const {
    conversations,
    activeConvId,
    activeTitle,
    selectConversation,
    loadConversations,
    createNewConversation,
    deleteConversation,
  } = useConversations({ isAuthenticated, loading });

  const [sidebarOpen, setSidebarOpen] = useState(() => {
    if (typeof window === 'undefined') return true;
    if (window.innerWidth <= 768) return false;
    try {
      const saved = localStorage.getItem('praxis_sidebar_open');
      if (saved !== null) return saved === 'true';
    } catch {}
    return true;
  });

  const handleToggleSidebar = useCallback(() => {
    setSidebarOpen((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('praxis_sidebar_open', String(next));
      } catch {}
      return next;
    });
  }, []);

  const handleCloseSidebar = useCallback(() => {
    setSidebarOpen(false);
    try {
      localStorage.setItem('praxis_sidebar_open', 'false');
    } catch {}
  }, []);

  const handleOpenAuth = (tab = 'login') => {
    setAuthModalTab(tab);
    setAuthModalOpen(true);
  };

  if (loading) {
    return (
      <div className="app-loading">
        <img src="/logo.png" alt="Praxis" style={{ width: 44, height: 44, borderRadius: 12 }} />
        <div className="app-loading-ring" />
        <p className="app-loading-text">Loading Praxis...</p>
      </div>
    );
  }

  if (isAuthenticated) {
    const handleSelectConv = (id) => {
      selectConversation(id);
      if (window.innerWidth <= 768) {
        handleCloseSidebar();
      }
    };

    return (
      <div className="chat-workspace">
        <Sidebar
          conversations={conversations}
          activeConvId={activeConvId}
          onSelectConv={handleSelectConv}
          onNewConv={createNewConversation}
          onDeleteConv={deleteConversation}
          isOpen={sidebarOpen}
          onToggleSidebar={handleToggleSidebar}
          onClose={handleCloseSidebar}
        />
        <ChatWindow
          conversationId={activeConvId}
          activeTitle={activeTitle}
          onRefreshConversations={loadConversations}
          onSelectActiveConv={selectConversation}
          onToggleSidebar={handleToggleSidebar}
          sidebarOpen={sidebarOpen}
        />
      </div>
    );
  }

  return (
    <div className="landing-page">
      <Navbar
        onOpenAuth={handleOpenAuth}
        onGoToChat={() => handleOpenAuth('register')}
      />

      <main>
        <HeroSection
          onOpenAuth={handleOpenAuth}
          onGoToChat={() => handleOpenAuth('register')}
        />
        <ArchitectureShowcase />
        <FeatureGrid />
      </main>

      <Footer />

      <AuthModal
        isOpen={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        initialTab={authModalTab}
      />
    </div>
  );
};

export default function App() {
  const [serverOffline, setServerOffline] = useState(false);
  const [serverChecked, setServerChecked] = useState(false);

  const checkServerHealth = useCallback(async () => {
    const healthy = await api.checkHealth();
    setServerOffline(!healthy);
    setServerChecked(true);
  }, []);

  useEffect(() => {
    checkServerHealth();
  }, [checkServerHealth]);

  // Check backend readiness before mounting the providers that restore a session.
  if (!serverChecked) return null;

  if (serverOffline) {
    return (
      <ThemeProvider>
        <ServerOfflineModal onRetry={checkServerHealth} />
      </ThemeProvider>
    );
  }

  // Email links must work even when the browser has no active session.
  const currentPath = window.location.pathname;

  if (currentPath === '/reset-password') {
    return (
      <ThemeProvider>
        <ResetPasswordPage
          onGoToLogin={() => {
            window.history.pushState({}, '', '/');
            window.location.reload();
          }}
        />
      </ThemeProvider>
    );
  }

  if (currentPath === '/verify-email') {
    return (
      <ThemeProvider>
        <VerifyEmailPage
          onGoToLogin={() => {
            window.history.pushState({}, '', '/');
            window.location.reload();
          }}
        />
      </ThemeProvider>
    );
  }

  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <MainLayout />
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}
