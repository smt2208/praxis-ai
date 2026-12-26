import { useState, useEffect, useCallback } from 'react';
import { MessageSquarePlus, MessageSquare, LogOut, Trash2, X, Check, Settings, PanelLeftClose } from 'lucide-react';
import { useAuth } from '../../context/hooks';
import { SettingsModal } from './SettingsModal';
import { ThemeToggle } from '../common/ThemeToggle';
import { Brand } from '../common/Brand';

export const Sidebar = ({
  conversations,
  activeConvId,
  onSelectConv,
  onNewConv,
  onDeleteConv,
  isOpen,
  onToggleSidebar,
  onClose,
}) => {
  const { user, logout } = useAuth();
  const [confirmingDeleteId, setConfirmingDeleteId] = useState(null);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);

  useEffect(() => {
    if (!isOpen || isSettingsOpen) return;
    const closeOnEscape = (event) => {
      if (event.key === 'Escape' && window.innerWidth <= 768) onClose();
    };
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, [isOpen, isSettingsOpen, onClose]);

  // Auto-reset confirmation after 3 seconds
  useEffect(() => {
    if (!confirmingDeleteId) return;
    const timer = setTimeout(() => setConfirmingDeleteId(null), 3000);
    return () => clearTimeout(timer);
  }, [confirmingDeleteId]);

  const handleDeleteClick = useCallback((convId) => {
    if (confirmingDeleteId === convId) {
      setConfirmingDeleteId(null);
      onDeleteConv(convId);
    } else {
      setConfirmingDeleteId(convId);
    }
  }, [confirmingDeleteId, onDeleteConv]);

  const getInitials = (user) => {
    if (user?.full_name?.trim()) {
      return user.full_name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((w) => w[0].toUpperCase())
        .join('');
    }
    if (user?.email) return user.email.charAt(0).toUpperCase();
    return 'U';
  };

  const getDisplayName = (user) => {
    if (user?.full_name?.trim()) return user.full_name;
    if (user?.email) return user.email;
    return 'User';
  };

  return (
    <>
      <button type="button" className={`sidebar-overlay ${isOpen ? 'open' : ''}`}
        tabIndex={-1} aria-label="Dismiss sidebar" onClick={onClose} />
      <aside id="chat-sidebar" aria-label="Chat history" inert={!isOpen} className={`chat-sidebar ${isOpen ? 'open' : 'collapsed'}`}>
        <div className="sidebar-header">
          <Brand />
          <div>
            <button className="icon-btn sidebar-collapse-btn" onClick={onToggleSidebar || onClose} title="Hide sidebar" aria-label="Hide sidebar">
              <PanelLeftClose size={18} />
            </button>
            <button className="icon-btn sidebar-close-btn" onClick={onClose} title="Close sidebar" aria-label="Close sidebar">
              <X size={20} />
            </button>
          </div>
        </div>

        <button className="btn btn-primary new-chat-btn" onClick={onNewConv}>
          <MessageSquarePlus size={18} />
          <span>New chat</span>
        </button>

        <div className="sidebar-section-label">
          Recent chats
        </div>

        <div className="conversations-list">
          {conversations.length === 0 ? (
            <div className="sidebar-empty-state">
              Your conversations will appear here.
            </div>
          ) : (
            conversations.map((conv) => {
              const convId = conv.conversation_id || conv.id;
              const isConfirming = confirmingDeleteId === convId;
              return (
                <div
                  key={convId}
                  className={`conversation-item ${convId === activeConvId ? 'active' : ''}`}
                >
                  <button
                    className="conversation-item-main"
                    onClick={() => onSelectConv(convId)}
                    aria-current={convId === activeConvId ? 'page' : undefined}
                    title={conv.title || 'Untitled'}
                  >
                    <MessageSquare size={16} />
                    <span className="conv-title">{conv.title || 'Untitled'}</span>
                  </button>
                  <button
                    onClick={() => handleDeleteClick(convId)}
                    aria-label={`${isConfirming ? 'Confirm deletion of' : 'Delete'} ${conv.title || 'conversation'}`}
                    title={isConfirming ? 'Click again to confirm delete' : 'Delete conversation'}
                    className={`conv-delete-btn${isConfirming ? ' confirming' : ''}`}
                  >
                    {isConfirming ? (
                      <>
                        <Check size={12} />
                        <span>Delete?</span>
                      </>
                    ) : (
                      <Trash2 size={14} />
                    )}
                  </button>
                </div>
              );
            })
          )}
        </div>

        <div className="sidebar-footer">
          <div className="user-profile">
            <div className="user-profile-info">
              <div className="user-avatar">{getInitials(user)}</div>
              <div className="user-profile-meta">
                <span className="user-email user-display-name">
                  {getDisplayName(user)}
                </span>
                {user?.full_name && (
                  <span className="user-email-sub">
                    {user.email}
                  </span>
                )}
              </div>
            </div>

            <div className="sidebar-footer-actions">
              <ThemeToggle />

              <button
                onClick={() => setIsSettingsOpen(true)}
                title="Settings"
                aria-label="Settings"
                className="icon-btn"
              >
                <Settings size={18} />
              </button>
            </div>
          </div>

          <button
            className="btn btn-quiet sidebar-signout-btn"
            onClick={() => logout(false)}
            title="Sign Out"
          >
            <LogOut size={16} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <SettingsModal isOpen={isSettingsOpen} onClose={() => setIsSettingsOpen(false)} />
    </>
  );
};
