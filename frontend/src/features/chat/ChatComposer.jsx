import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Send, Plus, Loader2, X, ImageIcon, FileUp } from 'lucide-react';

export const ChatComposer = ({
  inputMessage,
  onInputChange,
  onSend,
  sending,
  ingesting,
  uploadingFileName,
  selectedImages,
  onRemoveImage,
  fileInputRef,
  imageInputRef,
  onFileSelect,
  onUrlSelect,
  onImageSelect,
}) => {
  const [attachMenuOpen, setAttachMenuOpen] = useState(false);
  const textareaRef = useRef(null);
  const attachMenuRef = useRef(null);

  useEffect(() => {
    const handleClickOutside = (e) => {
      if (attachMenuRef.current && !attachMenuRef.current.contains(e.target)) {
        setAttachMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const adjustTextareaHeight = useCallback(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 200) + 'px';
  }, []);

  const resetTextareaHeight = useCallback(() => {
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
  }, []);

  const handleSubmit = (e) => {
    e.preventDefault();
    if ((!inputMessage.trim() && selectedImages.length === 0) || sending) return;
    resetTextareaHeight();
    onSend(e);
  };

  const handleImageInputChange = (e) => {
    setAttachMenuOpen(false);
    onImageSelect(e);
  };

  return (
    <div className="chat-input-area">
      {ingesting && uploadingFileName && (
        <div className="composer-upload-banner">
          <Loader2 size={14} className="spin-icon" />
          <span>
            Uploading <strong>{uploadingFileName}</strong>...
          </span>
        </div>
      )}

      {selectedImages.length > 0 && (
        <div className="composer-image-strip">
          {selectedImages.map((b64, idx) => (
            <div key={idx} className="composer-image-thumb">
              <img src={b64} alt={`Image ${idx + 1}`} />
              <button
                type="button"
                onClick={() => onRemoveImage(idx)}
                className="composer-image-remove"
                title="Remove image"
                aria-label={`Remove image ${idx + 1}`}
              >
                <X size={11} />
              </button>
            </div>
          ))}
        </div>
      )}

      <form onSubmit={handleSubmit} className="chat-input-box">
        <input
          type="file"
          ref={fileInputRef}
          onChange={onFileSelect}
          className="visually-hidden-input"
          accept=".pdf,.docx,.pptx,.txt,.md"
        />
        <input
          type="file"
          ref={imageInputRef}
          onChange={handleImageInputChange}
          className="visually-hidden-input"
          accept="image/jpeg,image/png,image/webp,image/gif"
          multiple
        />

        <div ref={attachMenuRef} className="attach-menu-wrapper">
          <button
            type="button"
            className={`attach-btn${attachMenuOpen ? ' active' : ''}`}
            onClick={() => setAttachMenuOpen((prev) => !prev)}
            title="Attach document or upload images"
            disabled={ingesting || sending}
          >
            {ingesting ? <Loader2 size={18} className="spin-icon" /> : <Plus size={20} />}
          </button>

          {attachMenuOpen && (
            <div className="attach-popover">
              <button
                type="button"
                className="attach-popover-item"
                onClick={() => {
                  setAttachMenuOpen(false);
                  fileInputRef.current?.click();
                }}
              >
                <FileUp size={16} className="attach-icon-doc" />
                <span>Attach Document</span>
              </button>

              <button type="button" className="attach-popover-item"
                onClick={() => { setAttachMenuOpen(false); onUrlSelect(); }}>
                <FileUp size={16} />Import from URL
              </button>
              <button
                type="button"
                className="attach-popover-item"
                onClick={() => {
                  setAttachMenuOpen(false);
                  imageInputRef.current?.click();
                }}
              >
                <ImageIcon size={16} className="attach-icon-img" />
                <span>Upload Image</span>
              </button>
            </div>
          )}
        </div>

        <textarea
          ref={textareaRef}
          className="chat-textarea"
          aria-label="Message Praxis"
          maxLength={32000}
          placeholder={
            ingesting
              ? 'Waiting for document to finish uploading...'
              : 'Ask me anything or analyze images...'
          }
          value={inputMessage}
          onChange={(e) => {
            onInputChange(e.target.value);
            adjustTextareaHeight();
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              handleSubmit(e);
            }
          }}
          rows={1}
          disabled={ingesting}
        />

        <button
          type="submit"
          className="send-btn"
          disabled={(!inputMessage.trim() && selectedImages.length === 0) || ingesting || sending}
          title={sending ? 'Sending...' : 'Send Message'}
        >
          {sending ? <Loader2 size={18} className="spin-icon" /> : <Send size={18} />}
        </button>
      </form>
    </div>
  );
};
