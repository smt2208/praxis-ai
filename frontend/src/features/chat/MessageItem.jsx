import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { User, Loader2 } from 'lucide-react';

export const MessageItem = ({ message }) => {
  const isUser = message.role === 'user';
  const hasImages = Array.isArray(message.images) && message.images.length > 0;

  // New answers include sources directly. Reloaded answers keep them in message metadata.
  const sources = message.sources || message.metadata?.sources || [];
  return (
    <div className={`message-bubble ${isUser ? 'user' : 'assistant'}`}>
      <div className="message-avatar">
        {isUser ? <User size={18} /> : <img src="/logo.png" alt="Praxis" style={{ width: 20, height: 20, borderRadius: '4px', objectFit: 'contain' }} />}
      </div>

      <div className="message-content-wrapper">
        {/* Render attached image thumbnails for user messages */}
        {isUser && hasImages && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '6px', justifyContent: 'flex-end' }}>
            {message.images.map((b64, i) => (
              <img
                key={i}
                src={b64}
                alt={`Attached upload ${i + 1}`}
                onError={(e) => { e.currentTarget.style.display = 'none'; }}
                style={{
                  width: '90px',
                  height: '90px',
                  borderRadius: '10px',
                  objectFit: 'cover',
                  border: '1px solid var(--border-color)',
                  boxShadow: '0 2px 8px rgba(0,0,0,0.15)',
                }}
              />
            ))}
          </div>
        )}

        <div className="message-content">
          {isUser ? (
            message.content || (hasImages ? <span style={{ fontStyle: 'italic', opacity: 0.8 }}>[Attached image(s)]</span> : '')
          ) : message.content ? (
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
              img: () => null,
              a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>,
            }}>
              {message.content}
            </ReactMarkdown>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '4px 0', color: 'var(--text-muted)' }}>
              <Loader2 size={16} style={{ animation: 'spin 1s linear infinite', color: 'var(--primary)' }} />
              <span style={{ fontSize: '0.88rem', fontWeight: 500 }}>
                Thinking...
              </span>
            </div>
          )}
        </div>
        {sources.length > 0 && <details className="sources">
          <summary>Sources ({sources.length})</summary>
          <ol>{sources.map((source, index) => <li key={index}>
            {source.url ? <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a>
              : <span>{source.title} · p. {source.page}</span>}
          </li>)}</ol>
        </details>}
      </div>
    </div>
  );
};
