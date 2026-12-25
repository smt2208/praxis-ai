import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client';
import { AttachmentsPanel } from './AttachmentsPanel';
import { ChatHeader } from './ChatHeader';
import { MessageList } from './MessageList';
import { ChatComposer } from './ChatComposer';
import { useImageSelection } from './useImageSelection';

export function ChatWindow({ conversationId, activeTitle, onRefreshConversations,
  onSelectActiveConv, onToggleSidebar, sidebarOpen }) {
  const [input, setInput] = useState('');
  const [messages, setMessages] = useState([]);
  const [files, setFiles] = useState([]);
  const [panel, setPanel] = useState(false);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [upload, setUpload] = useState('');
  const [error, setError] = useState('');
  const [failed, setFailed] = useState(null);
  const fileInputRef = useRef(null);
  const end = useRef(null);
  const active = useRef(null);
  const { selectedImages, imageInputRef, handleImageSelect, removeImage, clearImages } = useImageSelection();

  useEffect(() => {
    // Keep the first optimistic message when a new chat receives its server ID.
    if (active.current === conversationId) return;
    active.current = conversationId;
    setInput('');
    setMessages([]);
    setFiles([]);
    clearImages();
    setPanel(false);
    setError('');
    setFailed(null);
    setSending(false);
    setUpload('');
    setLoading(!!conversationId);
    if (!conversationId) return;
    // Switching chats can leave an earlier history request in flight. Ignore its response.
    let cancelled = false;
    Promise.all([api.getMessages(conversationId), api.getDocuments(conversationId)])
      .then(([history, docs]) => {
        if (cancelled) return;
        setMessages(history);
        setFiles(docs.map(name => ({ name })));
      })
      .catch(err => { if (!cancelled) setError(err.message); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [conversationId, clearImages]);

  useEffect(() => { end.current?.scrollIntoView(); }, [messages, loading]);

  // Create the thread on the first send or upload so opening a blank chat costs no request.
  async function ensureConversation() {
    if (active.current) return active.current;
    const { conversation_id: id } = await api.createConversation();
    if (active.current) return null;
    active.current = id;
    onSelectActiveConv(id);
    return id;
  }

  async function ingest(source) {
    if (!source || sending || loading || upload) return;
    setError('');
    setUpload(source.name || source);
    let id = active.current;
    try {
      id = await ensureConversation();
      if (!id) return;
      const result = typeof source === 'string' ? await api.ingestUrl(source, id) : await api.ingestFile(source, id);
      if (id === active.current) {
        setFiles(prev => [...prev, { name: result.filename }]);
        setPanel(true);
      }
      onRefreshConversations();
    } catch (err) {
      if (id === active.current) setError(err.message);
    } finally {
      if (id === active.current) setUpload('');
    }
  }

  async function send(retry) {
    if (sending || loading || upload) return;
    // Reuse the request ID on retry so the API can return an already saved answer.
    const turn = retry || { request_id: crypto.randomUUID(), message: input.trim(), images: selectedImages };
    if (!turn.message && !turn.images.length) return;
    if (!retry) {
      setMessages(prev => [...prev, { role: 'user', content: turn.message, images: turn.images }]);
      setInput('');
      clearImages();
    }
    setSending(true);
    setFailed(null);
    setError('');
    let id = active.current;
    try {
      id = await ensureConversation();
      if (!id) return;
      const data = await api.sendMessage({ ...turn, conversation_id: id });
      if (id === active.current) {
        setMessages(prev => [...prev, { role: 'assistant', content: data.answer, sources: data.sources }]);
      }
      onRefreshConversations();
      // The API generates the title in the background after returning the first answer.
      setTimeout(onRefreshConversations, 1800);
    } catch (err) {
      if (id === active.current) {
        setError(err.message);
        setFailed(turn);
      }
    } finally {
      if (id === active.current) setSending(false);
    }
  }

  const sentImages = messages.flatMap(m => m.images || []);
  return <div className="chat-window-shell">
    <main className="chat-main">
      <ChatHeader activeTitle={activeTitle} sidebarOpen={sidebarOpen} onToggleSidebar={onToggleSidebar}
        attachmentsPanelOpen={panel} onToggleAttachmentsPanel={() => setPanel(!panel)}
        hasAttachments={!!(files.length || sentImages.length || upload)} />
      <MessageList messages={messages} loadingHistory={loading} sending={sending} error={error}
        lastFailedMessage={failed} onRetry={() => send(failed)} messagesEndRef={end} />
      <ChatComposer inputMessage={input} onInputChange={setInput} onSend={() => send()}
        sending={sending || loading || !!upload} ingesting={!!upload} uploadingFileName={upload}
        selectedImages={selectedImages} onRemoveImage={removeImage} fileInputRef={fileInputRef}
        imageInputRef={imageInputRef} onImageSelect={handleImageSelect}
        onFileSelect={event => { ingest(event.target.files[0]); event.target.value = ''; }}
        onUrlSelect={() => ingest(window.prompt('Enter a public document URL')?.trim())} />
    </main>
    <AttachmentsPanel isOpen={panel} onClose={() => setPanel(false)} activeFiles={files}
      sentImages={sentImages} ingesting={!!upload} uploadingFileName={upload} />
  </div>;
}
