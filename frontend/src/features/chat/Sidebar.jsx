import React, { useState, useEffect, useCallback } from 'react';
import { MessageSquarePlus, MessageSquare, LogOut, Trash2, X, Check, Settings, PanelLeftClose } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { SettingsModal } from '../settings/SettingsModal';
import { ThemeToggle } from '../../components/ThemeToggle';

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

  // Auto-reset confirmation after 3 seconds
  useEffect(() => {
    if (!confirmingDeleteId) return;
    const timer = setTimeout(() => setConfirmingDeleteId(null), 3000);
    return () => clearTimeout(timer);
  }, [confirmingDeleteId]);

  const handleDeleteClick = useCallback((e, convId) => {
    e.stopPropagation();
    if (confirmingDeleteId === convId) {
      setConfirmingDeleteId(null);
      onDeleteConv(convId);
    } else {
      setConfirmingDeleteId(convId);
    }
  }, [confirmingDeleteId, onDeleteConv]);

  const getInitials = (user) => {
    if (user?.full_name) {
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
    if (user?.full_name) return user.full_name;
    if (user?.email) return user.email;
    return 'User';
  };

  return (
    <>
      <div className={`sidebar-overlay ${isOpen ? 'open' : ''}`} onClick={onClose} />
      <aside className={`chat-sidebar ${isOpen ? 'open' : 'collapsed'}`}>
        <div className="sidebar-header">
          <div className="sidebar-brand">
            <img src="/logo.png" alt="Praxis Logo" className="sidebar-brand-logo" />
            <span>Praxis</span>
          </div>
          <div className="sidebar-header-actions">
            <button className="sidebar-collapse-btn" onClick={onToggleSidebar || onClose} title="Hide sidebar">
              <PanelLeftClose size={18} />
            </button>
            <button className="sidebar-close-btn" onClick={onClose} title="Close sidebar">
              <X size={20} />
            </button>
          </div>
        </div>

        <button className="btn btn-primary new-chat-btn" onClick={onNewConv}>
          <MessageSquarePlus size={18} />
          <span>New Conversation</span>
        </button>

        <div className="sidebar-section-label">
          Recent Chats
        </div>

        <div className="conversations-list">
          {conversations.length === 0 ? (
            <div className="sidebar-empty-state">
              No conversations yet. Click "New Conversation" to start.
            </div>
          ) : (
            conversations.map((conv) => {
              const convId = conv.conversation_id || conv.id;
              const isConfirming = confirmingDeleteId === convId;
              return (
                <div
                  key={convId}
                  className={`conversation-item ${convId === activeConvId ? 'active' : ''}`}
                  onClick={() => onSelectConv(convId)}
                >
                  <div className="conversation-item-main">
                    <MessageSquare size={16} className="conversation-item-icon" />
                    <span className="conv-title">{conv.title || 'Untitled'}</span>
                  </div>
                  <button
                    onClick={(e) => handleDeleteClick(e, convId)}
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
          <div className="user-profile user-profile-row">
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
                className="sidebar-icon-btn"
              >
                <Settings size={18} />
              </button>
            </div>
          </div>

          <button
            className="btn btn-secondary sidebar-signout-btn"
            onClick={() => logout(false)}
            title="Sign Out"
          >
            <LogOut size={16} />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      <SettingsModal isOpen={isSettingsOpen} onClose={() => setIsSettingsOpen(false)} />
    </>
  );
};
