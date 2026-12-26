import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { BrandMark } from '../common/Brand';

export const MessageItem = ({ message }) => {
  const isUser = message.role === 'user';
  const hasImages = Array.isArray(message.images) && message.images.length > 0;

  return (
    <div className={`message-bubble ${isUser ? 'user' : 'assistant'}`}>
      {!isUser && <BrandMark alt="Praxis" />}

      <div className="message-content-wrapper">
        {/* Render attached image thumbnails for user messages */}
        {isUser && hasImages && (
          <div className="message-images">
            {message.images.map((b64, i) => (
              <img
                key={i}
                src={b64}
                alt={`Attached upload ${i + 1}`}
                onError={(e) => { e.currentTarget.style.display = 'none'; }}
              />
            ))}
          </div>
        )}

        <div className="message-content">
          {isUser ? (
            message.content || (hasImages ? <em>Attached images</em> : '')
          ) : (
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
              {message.content}
            </ReactMarkdown>
          )}
        </div>
      </div>
    </div>
  );
};
