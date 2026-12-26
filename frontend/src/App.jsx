import { useState, useEffect, useCallback } from 'react';
import { AuthProvider } from './context/AuthContext';
import { useAuth } from './context/hooks';
import { ThemeProvider } from './context/ThemeContext';
import { ToastProvider } from './context/ToastContext';
import { Navbar } from './components/common/Navbar';
import { HeroSection } from './components/landing/HeroSection';
import { ResearchExamples } from './components/landing/ResearchExamples';
import { FeatureGrid } from './components/landing/FeatureGrid';
import { Footer } from './components/landing/Footer';
import { AuthModal } from './components/auth/AuthModal';
import { VerifyEmailPage } from './components/auth/VerifyEmailPage';
import { ResetPasswordPage } from './components/auth/ResetPasswordPage';
import { Sidebar } from './components/chat/Sidebar';
import { ChatWindow } from './components/chat/ChatWindow';
import { AuthTransition } from './components/common/AuthTransition';
import { ServerOfflineModal } from './components/common/ServerOfflineModal';
import { useConversations } from './hooks/useConversations';
import { api } from './services/api';

import './styles/index.css';
import './styles/landing.css';
import './styles/auth.css';
import './styles/chat.css';

const MainLayout = () => {
  const { isAuthenticated, loading } = useAuth();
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

  if (loading) return <AuthTransition message="Loading your workspace…" />;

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
          onNewConv={() => {
            createNewConversation();
            if (window.innerWidth <= 768) handleCloseSidebar();
          }}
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

  return <LandingPage />;
};

function LandingPage({ offline = false, onRetry }) {
  const [authTab, setAuthTab] = useState(null);
  const close = () => setAuthTab(null);

  return (
    <div className="landing-page" id="top">
      <Navbar onOpenAuth={setAuthTab} />
      <main>
        <HeroSection onOpenAuth={setAuthTab} offline={offline} />
        <FeatureGrid />
        <ResearchExamples />
      </main>
      <Footer />
      {authTab && (offline
        ? <ServerOfflineModal onRetry={onRetry} onClose={close} />
        : <AuthModal onClose={close} initialTab={authTab} />
      )}
    </div>
  );
}

function AppContent() {
  const [healthy, setHealthy] = useState(null);
  const checkServerHealth = useCallback(async () => {
    setHealthy(await api.checkHealth());
  }, []);

  useEffect(() => {
    checkServerHealth();
  }, [checkServerHealth]);

  if (healthy === null) return <AuthTransition message="Connecting to Praxis…" />;
  const currentPath = window.location.pathname;
  if (!healthy) {
    if (currentPath === '/reset-password' || currentPath === '/verify-email') {
      return <ServerOfflineModal onRetry={checkServerHealth} />;
    }
    return <LandingPage offline onRetry={checkServerHealth} />;
  }

  const goHome = () => window.location.assign('/');
  if (currentPath === '/reset-password') return <ResetPasswordPage onGoToLogin={goHome} />;
  if (currentPath === '/verify-email') return <VerifyEmailPage onGoToLogin={goHome} />;

  return (
    <ToastProvider>
      <AuthProvider>
        <MainLayout />
      </AuthProvider>
    </ToastProvider>
  );
}

export default function App() {
  return <ThemeProvider><AppContent /></ThemeProvider>;
}
