import { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { ArrowUp, Plus, Loader2, X, ImageIcon, FileUp, BookOpen, PenLine } from 'lucide-react';
import { BrandMark } from '../common/Brand';

const starters = [
  [BookOpen, 'Deep research', 'Write a detailed research report on '],
  [PenLine, 'Help me write', 'Help me write '],
];

export const ChatComposer = ({
  isEmpty,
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
  onImageSelect,
}) => {
  const [attachMenuOpen, setAttachMenuOpen] = useState(false);
  const textareaRef = useRef(null);
  const attachMenuRef = useRef(null);
  const disabled = sending || ingesting;
  const canSend = !disabled && (inputMessage.trim().length > 0 || selectedImages.length > 0);

  useEffect(() => {
    if (!attachMenuOpen) return;
    const closeOutside = (event) => {
      if (!attachMenuRef.current?.contains(event.target)) setAttachMenuOpen(false);
    };
    const closeOnEscape = (event) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation();
      setAttachMenuOpen(false);
      attachMenuRef.current?.querySelector('button')?.focus();
    };
    document.addEventListener('pointerdown', closeOutside);
    document.addEventListener('focusin', closeOutside);
    document.addEventListener('keydown', closeOnEscape, true);
    return () => {
      document.removeEventListener('pointerdown', closeOutside);
      document.removeEventListener('focusin', closeOutside);
      document.removeEventListener('keydown', closeOnEscape, true);
    };
  }, [attachMenuOpen]);

  useLayoutEffect(() => {
    const input = textareaRef.current;
    input.style.height = 'auto';
    input.style.height = `${input.scrollHeight}px`;
  }, [inputMessage, isEmpty]);

  const handleSubmit = (event) => {
    event.preventDefault();
    if (!canSend) return;
    setAttachMenuOpen(false);
    onSend();
  };

  const openPicker = (inputRef) => {
    setAttachMenuOpen(false);
    inputRef.current?.click();
  };

  return (
    <div className="chat-input-area">
      {isEmpty && (
        <div className="welcome">
          <BrandMark />
          <h1>What would you like to explore?</h1>
        </div>
      )}
      <form onSubmit={handleSubmit} className="chat-input-box">
        <input type="file" ref={fileInputRef} onChange={onFileSelect} hidden accept=".pdf,.docx,.pptx,.txt,.md" />
        <input type="file" ref={imageInputRef} onChange={onImageSelect} hidden
          accept="image/jpeg,image/png,image/webp,image/gif" multiple />

        {ingesting && uploadingFileName && (
          <div className="composer-upload-banner" aria-live="polite">
            <Loader2 size={15} className="spin-icon" />
            <span>Processing <strong>{uploadingFileName}</strong>…</span>
          </div>
        )}

        {selectedImages.length > 0 && (
          <div className="composer-image-strip">
            {selectedImages.map((b64, idx) => (
              <div key={idx} className="composer-image-thumb">
                <img src={b64} alt={`Selected attachment ${idx + 1}`} />
                <button type="button" onClick={() => onRemoveImage(idx)} className="composer-image-remove"
                  aria-label={`Remove image ${idx + 1}`}>
                  <X size={13} />
                </button>
              </div>
            ))}
          </div>
        )}

        <textarea
          ref={textareaRef}
          className="chat-textarea"
          aria-label="Message Praxis"
          placeholder={ingesting ? 'Processing your document…' : 'Ask Praxis anything…'}
          value={inputMessage}
          onChange={(event) => onInputChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              handleSubmit(event);
            }
          }}
          rows={1}
          disabled={ingesting}
        />

        <div className="composer-actions">
          <div className="attach-menu-wrapper" ref={attachMenuRef}>
            <button
              type="button"
              className="attach-btn"
              aria-expanded={attachMenuOpen}
              onClick={() => setAttachMenuOpen(open => !open)}
              disabled={disabled}
            >
              {ingesting ? <Loader2 size={17} className="spin-icon" /> : <Plus size={18} />}
              Attach
            </button>
            {attachMenuOpen && (
              <div className="attach-popover">
                <button type="button" onClick={() => openPicker(fileInputRef)}>
                  <FileUp size={17} /> Add a document
                </button>
                <button type="button" onClick={() => openPicker(imageInputRef)}>
                  <ImageIcon size={17} /> Add images
                </button>
              </div>
            )}
          </div>
          <span className="composer-hint">Shift + Enter for a new line</span>
          <button type="submit" className="send-btn" disabled={!canSend} aria-label="Send message" title="Send message">
            {sending ? <Loader2 size={18} className="spin-icon" /> : <ArrowUp size={20} />}
          </button>
        </div>
      </form>

      {isEmpty && (
        <div className="starter-actions">
          {starters.map(([Icon, label, prefix]) => (
            <button key={label} disabled={disabled} onClick={() => {
              const current = starters.find(([, , text]) => inputMessage.startsWith(text));
              const draft = current ? inputMessage.slice(current[2].length) : inputMessage;
              onInputChange(prefix + draft);
              textareaRef.current.focus();
            }}>
              <Icon size={16} /> {label}
            </button>
          ))}
          <button disabled={disabled} onClick={() => openPicker(imageInputRef)}>
            <ImageIcon size={16} /> Analyse an image
          </button>
        </div>
      )}
    </div>
  );
};
