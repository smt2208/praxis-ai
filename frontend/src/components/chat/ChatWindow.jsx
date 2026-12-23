import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { AttachmentsPanel } from './AttachmentsPanel';
import { ChatHeader } from './ChatHeader';
import { MessageList } from './MessageList';
import { ChatComposer } from './ChatComposer';
import { useChatStream } from '../../hooks/useChatStream';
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
  const messagesContainerRef = useRef(null);

  const isNearBottom = useCallback(() => {
    const el = messagesContainerRef.current;
    if (!el) return true;
    return el.scrollHeight - el.scrollTop - el.clientHeight < 150;
  }, []);

  const scrollToBottom = useCallback(() => {
    if (isNearBottom()) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [isNearBottom]);

  const {
    messages,
    setMessages,
    sending,
    error,
    setError,
    lastFailedMessage,
    isSendingRef,
    setConversationId,
    ensureActiveConversation,
    doSend,
    attachToActiveRun,
    handleStop,
    handleRetry,
  } = useChatStream({
    scrollToBottom,
    onConversationCreated: onSelectActiveConv,
    onRefreshConversations,
  });

  useEffect(() => {
    setConversationId(conversationId);
  }, [conversationId, setConversationId]);

  const {
    ingesting,
    isUploadingRef,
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
    isSendingRef,
    isUploadingRef,
    setMessages,
    setActiveFiles,
    clearImages,
    setError,
    onResetConversation: handleResetConversation,
    attachToActiveRun,
  });

  // Auto-open the attachments panel whenever a doc finishes ingesting
  const prevIngestingRef = useRef(false);
  useEffect(() => {
    if (prevIngestingRef.current && !ingesting && activeFiles.length > 0) {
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
    setTimeout(() => messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
    await doSend(text, imgs);
  }, [inputMessage, selectedImages, sending, clearImages, doSend]);

  const sentImages = useMemo(
    () =>
      messages
        .filter((m) => m.role === 'user' && Array.isArray(m.images) && m.images.length > 0)
        .flatMap((m) => m.images),
    [messages]
  );

  const hasAttachments = activeFiles.length > 0 || sentImages.length > 0 || ingesting;

  return (
    <div className="chat-window-shell">
      <main className="chat-main">
        <ChatHeader
          activeTitle={activeTitle}
          sidebarOpen={sidebarOpen}
          onToggleSidebar={onToggleSidebar}
          attachmentsPanelOpen={attachmentsPanelOpen}
          onToggleAttachmentsPanel={() => setAttachmentsPanelOpen((prev) => !prev)}
          hasAttachments={hasAttachments}
        />

        <MessageList
          messages={messages}
          loadingHistory={loadingHistory}
          sending={sending}
          error={error}
          lastFailedMessage={lastFailedMessage}
          onRetry={handleRetry}
          messagesContainerRef={messagesContainerRef}
          messagesEndRef={messagesEndRef}
        />

        <ChatComposer
          inputMessage={inputMessage}
          onInputChange={setInputMessage}
          onSend={handleSend}
          onStop={handleStop}
          sending={sending}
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
