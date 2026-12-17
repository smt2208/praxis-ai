import React from 'react';
import { MessageSquare, PanelLeft, Paperclip } from 'lucide-react';

export const ChatHeader = ({
  activeTitle,
  sidebarOpen,
  onToggleSidebar,
  attachmentsPanelOpen,
  onToggleAttachmentsPanel,
  hasAttachments,
}) => {
  return (
    <div className="chat-header">
      <div className="chat-header-title-group">
        <button
          className="sidebar-toggle-btn"
          onClick={onToggleSidebar}
          title={sidebarOpen ? 'Hide sidebar' : 'Show sidebar'}
        >
          <PanelLeft size={19} />
        </button>
        <MessageSquare size={18} className="chat-header-icon" />
        <span className="chat-header-title">{activeTitle || 'New Conversation'}</span>
      </div>

      <button
        className={`attach-panel-toggle-btn${attachmentsPanelOpen ? ' active' : ''}`}
        onClick={onToggleAttachmentsPanel}
        title={attachmentsPanelOpen ? 'Hide attachments' : 'Show attachments'}
        aria-label="Toggle attachments panel"
      >
        <Paperclip size={18} />
        {hasAttachments && <span className="attach-badge" aria-hidden="true" />}
      </button>
    </div>
  );
};
