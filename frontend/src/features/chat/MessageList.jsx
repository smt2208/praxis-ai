import React from 'react';
import { Cpu, Sparkles, Loader2, RotateCcw } from 'lucide-react';
import { MessageItem } from './MessageItem';

export const MessageList = ({
  messages,
  loadingHistory,
  sending,
  error,
  lastFailedMessage,
  onRetry,
  messagesContainerRef,
  messagesEndRef,
}) => {
  return (
    <div className="messages-container" ref={messagesContainerRef}>
      {loadingHistory ? (
        <div className="messages-loading-state">
          <Loader2 size={28} className="spin-icon messages-loading-spinner" />
          <span className="messages-loading-text">Loading conversation...</span>
        </div>
      ) : messages.length === 0 ? (
        <div className="messages-empty-state">
          <Sparkles size={36} className="messages-empty-icon" />
          <h4 className="messages-empty-title">Praxis Ready</h4>
          <p className="messages-empty-subtitle">
            Ask a question, upload a document, or share images for visual analysis.
          </p>
        </div>
      ) : (
        messages.map((msg, idx) => <MessageItem key={msg.id || idx} message={msg} />)
      )}

      {sending &&
        (messages.length === 0 || messages[messages.length - 1]?.role !== 'assistant') && (
          <div className="message-bubble assistant">
            <div className="message-avatar">
              <Cpu size={18} className="animate-pulse" />
            </div>
            <div className="message-content thinking-indicator">
              <span className="animate-pulse">Thinking...</span>
            </div>
          </div>
        )}

      {error && (
        <div className="auth-alert chat-error-banner">
          <span>{error}</span>
          {lastFailedMessage && !sending && (
            <button onClick={onRetry} className="chat-retry-btn">
              <RotateCcw size={14} /> Retry
            </button>
          )}
        </div>
      )}

      <div ref={messagesEndRef} />
    </div>
  );
};
