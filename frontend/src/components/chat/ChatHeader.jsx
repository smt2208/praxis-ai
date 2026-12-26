import { PanelLeft, Paperclip } from 'lucide-react';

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
          className="icon-btn sidebar-toggle-btn"
          aria-expanded={sidebarOpen}
          aria-controls="chat-sidebar"
          onClick={onToggleSidebar}
          aria-label={sidebarOpen ? 'Hide sidebar' : 'Show sidebar'}
          title={sidebarOpen ? 'Hide sidebar' : 'Show sidebar'}
        >
          <PanelLeft size={19} />
        </button>
        <span className="chat-header-title">{activeTitle || 'New Conversation'}</span>
      </div>

      <button
        aria-controls="attachments-panel"
        aria-expanded={attachmentsPanelOpen}
        className={`btn attach-panel-toggle-btn${attachmentsPanelOpen ? ' active' : ''}`}
        onClick={onToggleAttachmentsPanel}
        title={attachmentsPanelOpen ? 'Hide attachments' : 'Show attachments'}
        aria-label="Toggle attachments panel"
      >
        <Paperclip size={17} />
        <span className="attachments-label">Attachments</span>
        {hasAttachments && <span className="attach-badge" aria-hidden="true" />}
      </button>
    </div>
  );
};
