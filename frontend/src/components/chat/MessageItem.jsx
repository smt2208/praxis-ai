import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { User, Loader2 } from 'lucide-react';
import { ActivityStepCard } from './ActivityStepCard';

export const MessageItem = ({ message }) => {
  const isUser = message.role === 'user';
  const hasImages = Array.isArray(message.images) && message.images.length > 0;
  const blocks = Array.isArray(message.blocks) ? message.blocks : [];
  const hasBlocks = blocks.length > 0;

  return (
    <div className={`message-bubble ${isUser ? 'user' : 'assistant'}`}>
      <div className="message-avatar">
        {isUser ? (
          <User size={18} />
        ) : (
          <img
            src="/logo.png"
            alt="Praxis"
            style={{ width: 20, height: 20, borderRadius: '4px', objectFit: 'contain' }}
          />
        )}
      </div>

      <div className="message-content-wrapper">
        {isUser && hasImages && (
          <div className="user-message-images">
            {message.images.map((b64, i) => (
              <img
                key={i}
                src={b64}
                alt={`Attached upload ${i + 1}`}
                onError={(e) => {
                  e.currentTarget.style.display = 'none';
                }}
                className="user-message-image-thumb"
              />
            ))}
          </div>
        )}

        {isUser ? (
          <div className="message-content">
            {message.content ||
              (hasImages ? (
                <span className="attached-image-placeholder">[Attached image(s)]</span>
              ) : (
                ''
              ))}
          </div>
        ) : hasBlocks ? (
          <div className="assistant-blocks-stack">
            {blocks.map((block, idx) =>
              block.type === 'text' ? (
                <div key={idx} className="message-content">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{block.content}</ReactMarkdown>
                </div>
              ) : (
                <ActivityStepCard key={block.call_id || `${block.type}-${idx}`} block={block} />
              )
            )}
          </div>
        ) : message.content ? (
          <div className="message-content">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
          </div>
        ) : (
          <div className="message-content">
            <div className="message-loading-inline">
              <Loader2 size={16} className="spin-icon activity-icon-primary" />
              <span>{message.status_message || 'Thinking...'}</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
