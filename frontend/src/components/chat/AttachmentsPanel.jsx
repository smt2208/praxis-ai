import React from 'react';
import { FileText, Image as ImageIcon, Loader2, ChevronRight, Paperclip } from 'lucide-react';

/**
 * AttachmentsPanel
 *
 * Right-side drawer that shows all attachments for the current conversation:
 *  - Ingested documents (persistent across conversation)
 *  - Images that have already been sent in past messages (read-only, historical)
 */
export const AttachmentsPanel = ({
  isOpen,
  onClose,
  activeFiles = [],
  sentImages = [],
  ingesting = false,
  uploadingFileName = '',
}) => {
  const hasContent = activeFiles.length > 0 || sentImages.length > 0 || ingesting;

  return (
    <>
      {/* Backdrop for mobile */}
      {isOpen && (
        <button type="button" className="attachments-backdrop" tabIndex={-1}
          aria-label="Dismiss attachments" onClick={onClose} />
      )}

      <aside id="attachments-panel" inert={!isOpen} className={`attachments-panel${isOpen ? ' open' : ''}`} aria-label="Attachments">

        {/* ── Header ── */}
        <div className="attachments-panel-header">
          <h2><Paperclip size={17} /> Attachments</h2>
          <button
            className="icon-btn"
            onClick={onClose}
            title="Close panel"
            aria-label="Close attachments panel"
          >
            <ChevronRight size={17} />
          </button>
        </div>

        {/* ── Body ── */}
        <div className="attachments-panel-body">

          {/* Upload in progress */}
          {ingesting && uploadingFileName && (
            <div className="attachments-section">
              <p className="attachments-section-label">Uploading</p>
              <div className="attachment-uploading-pill">
                <Loader2 size={16} className="spin-icon" />
                <span className="attachment-filename">{uploadingFileName}</span>
              </div>
            </div>
          )}

          {/* Ingested documents */}
          {activeFiles.length > 0 && (
            <div className="attachments-section">
              <p className="attachments-section-label">
                Documents
                <span className="attachments-count">{activeFiles.length}</span>
              </p>
              <div>
                {activeFiles.map((f, i) => (
                  <div key={i} className="attachment-doc-item">
                    <FileText size={16} />
                    <span className="attachment-filename" title={f.name}>{f.name}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Images already sent in the conversation (read-only, historical) */}
          {sentImages.length > 0 && (
            <div className="attachments-section">
              <p className="attachments-section-label">
                Images sent
                <span className="attachments-count">{sentImages.length}</span>
              </p>
              <div className="attachments-image-grid">
                {sentImages.map((b64, idx) => (
                  <div key={idx} className="attachment-image-thumb">
                    <img
                      src={b64}
                      alt={`Sent attachment ${idx + 1}`}
                      onError={(e) => { e.currentTarget.parentElement.style.display = 'none'; }}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Empty state */}
          {!hasContent && (
            <div className="attachments-empty">
              <ImageIcon size={28} />
              <p>No attachments yet</p>
              <p>
                Upload a document or image using the <strong>Attach</strong> button in the chat.
              </p>
            </div>
          )}
        </div>
      </aside>
    </>
  );
};
