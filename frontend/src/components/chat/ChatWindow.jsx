import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { AttachmentsPanel } from './AttachmentsPanel';
import { ChatHeader } from './ChatHeader';
import { MessageList } from './MessageList';
import { ChatComposer } from './ChatComposer';
import { useChat } from '../../hooks/useChat';
import { useFileUpload } from '../../hooks/useFileUpload';
import { useImageSelection } from '../../hooks/useImageSelection';
import { useConversationHistory } from '../../hooks/useConversationHistory';

export const ChatWindow = ({
  conversationId,
  activeTitle,
  onRefreshConversations,
  onSelectActiveConv,
  onToggleSidebar,
  sidebarOpen,
}) => {
  const [inputMessage, setInputMessage] = useState('');
  const [attachmentsPanelOpen, setAttachmentsPanelOpen] = useState(false);

  const messagesEndRef = useRef(null);

  const {
    messages,
    setMessages,
    sending,
    error,
    setError,
    lastFailedMessage,
    pending,
    ensureActiveConversation,
    doSend,
    handleRetry,
  } = useChat({
    conversationId,
    onConversationCreated: onSelectActiveConv,
    onRefreshConversations,
  });

  const {
    ingesting,
    uploadingFileName,
    activeFiles,
    setActiveFiles,
    fileInputRef,
    handleQuickFileSelect,
  } = useFileUpload({ ensureActiveConversation, setError, onRefreshConversations });

  const {
    selectedImages,
    imageInputRef,
    handleImageSelect,
    removeImage,
    clearImages,
  } = useImageSelection();

  const handleResetConversation = useCallback(() => {
    setAttachmentsPanelOpen(false);
  }, []);

  const { loadingHistory } = useConversationHistory({
    conversationId,
    pending,
    setMessages,
    setActiveFiles,
    clearImages,
    setError,
    onResetConversation: handleResetConversation,
  });

  useEffect(() => {
    if (!attachmentsPanelOpen) return;
    const closeOnEscape = (event) => {
      if (event.key === 'Escape' && !event.target.closest('dialog')) setAttachmentsPanelOpen(false);
    };
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, [attachmentsPanelOpen]);

  // Keep the composer in view on narrow screens after an upload.
  const prevIngestingRef = useRef(false);
  useEffect(() => {
    if (prevIngestingRef.current && !ingesting && activeFiles.length > 0 && window.innerWidth > 1100) {
      setAttachmentsPanelOpen(true);
    }
    prevIngestingRef.current = ingesting;
  }, [ingesting, activeFiles.length]);

  // Scroll to bottom after history loads
  useEffect(() => {
    if (!loadingHistory && messages.length > 0) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'auto' });
    }
  }, [loadingHistory, conversationId, messages.length]);

  const handleSend = useCallback(async () => {
    if ((!inputMessage.trim() && selectedImages.length === 0) || sending) return;
    const text = inputMessage.trim();
    const imgs = [...selectedImages];

    setInputMessage('');
    clearImages();
    await doSend(text, imgs);
  }, [inputMessage, selectedImages, sending, clearImages, doSend]);

  const sentImages = useMemo(
    () =>
      messages
        .filter((m) => m.role === 'user' && Array.isArray(m.images) && m.images.length > 0)
        .flatMap((m) => m.images),
    [messages]
  );

  const isEmpty = !loadingHistory && !messages.length && !error && !sending;
  const hasAttachments = activeFiles.length > 0 || sentImages.length > 0 || ingesting;

  return (
    <div className="chat-window-shell">
      <main className={`chat-main${isEmpty ? ' new-conversation' : ''}`}>
        <ChatHeader
          activeTitle={activeTitle}
          sidebarOpen={sidebarOpen}
          onToggleSidebar={onToggleSidebar}
          attachmentsPanelOpen={attachmentsPanelOpen}
          onToggleAttachmentsPanel={() => setAttachmentsPanelOpen((prev) => !prev)}
          hasAttachments={hasAttachments}
        />

        {!isEmpty && (
          <MessageList
            messages={messages}
            loadingHistory={loadingHistory}
            sending={sending}
            error={error}
            lastFailedMessage={lastFailedMessage}
            onRetry={handleRetry}
            messagesEndRef={messagesEndRef}
          />
        )}

        <ChatComposer
          isEmpty={isEmpty}
          inputMessage={inputMessage}
          onInputChange={setInputMessage}
          onSend={handleSend}
          sending={sending || loadingHistory}
          ingesting={ingesting}
          uploadingFileName={uploadingFileName}
          selectedImages={selectedImages}
          onRemoveImage={removeImage}
          fileInputRef={fileInputRef}
          imageInputRef={imageInputRef}
          onFileSelect={handleQuickFileSelect}
          onImageSelect={handleImageSelect}
        />
      </main>

      <AttachmentsPanel
        isOpen={attachmentsPanelOpen}
        onClose={() => setAttachmentsPanelOpen(false)}
        activeFiles={activeFiles}
        sentImages={sentImages}
        ingesting={ingesting}
        uploadingFileName={uploadingFileName}
      />
    </div>
  );
};
