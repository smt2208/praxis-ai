import { Loader2, RotateCcw } from 'lucide-react';
import { MessageItem } from './MessageItem';
import { BrandMark } from '../common/Brand';

export const MessageList = ({
  messages,
  loadingHistory,
  sending,
  error,
  lastFailedMessage,
  onRetry,
  messagesEndRef,
}) => {
  return (
    <div className="messages-container" aria-label="Conversation" role="log">
      {loadingHistory ? (
        <div className="messages-loading-state">
          <Loader2 size={28} className="spin-icon" />
          <span>Loading conversation…</span>
        </div>
      ) : (
        messages.map((msg, idx) => <MessageItem key={msg.id || idx} message={msg} />)
      )}

      {sending &&
        (messages.length === 0 || messages[messages.length - 1]?.role !== 'assistant') && (
          <div className="message-bubble assistant">
            <BrandMark />
            <span className="thinking-indicator" aria-live="polite">
              Thinking <span aria-hidden="true"><i /><i /><i /></span>
            </span>
          </div>
        )}

      {error && (
        <div className="auth-alert chat-error-banner" role="alert">
          <span>{error}</span>
          {lastFailedMessage && !sending && (
            <button onClick={onRetry} className="chat-retry-btn">
              <RotateCcw size={14} /> Retry
            </button>
          )}
        </div>
      )}

      <div className="messages-end" ref={messagesEndRef} />
    </div>
  );
};
