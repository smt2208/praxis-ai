import { useState, useRef, useCallback } from 'react';
import { api } from '../services/api';

/**
 * useChat
 *
 * Manages chat message state, sending via POST /api/v1/chat, and retry logic.
 */
export function useChat({ scrollToBottom, onConversationCreated, onRefreshConversations }) {
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const [lastFailedMessage, setLastFailedMessage] = useState(null);

  const isSendingRef = useRef(false);
  const localConvIdRef = useRef(null); // synchronous — avoids React state lag

  const setConversationId = useCallback((id) => {
    localConvIdRef.current = id || null;
  }, []);

  const ensureActiveConversation = useCallback(async () => {
    if (localConvIdRef.current) return localConvIdRef.current;

    const newConv = await api.createConversation('New Conversation');
    const newId = newConv.conversation_id;
    localConvIdRef.current = newId;
    if (onConversationCreated) onConversationCreated(newId);
    return newId;
  }, [onConversationCreated]);

  const doSend = async (text, images = []) => {
    setError(null);
    setLastFailedMessage(null);
    setMessages((prev) => [...prev, { role: 'user', content: text, images }]);
    setSending(true);
    isSendingRef.current = true;

    try {
      const activeId = await ensureActiveConversation();
      const data = await api.sendMessage(activeId, text, images);

      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: data?.answer || '',
          route_taken: data?.route || '',
        },
      ]);
      scrollToBottom?.();

      if (onRefreshConversations) setTimeout(onRefreshConversations, 1000);
    } catch (err) {
      setError(err.message || 'Something went wrong. Please try again.');
      setLastFailedMessage({ text, images });
    } finally {
      setSending(false);
      isSendingRef.current = false;
    }
  };

  const handleRetry = async () => {
    if (!lastFailedMessage || sending) return;
    const { text, images } =
      typeof lastFailedMessage === 'object'
        ? lastFailedMessage
        : { text: lastFailedMessage, images: [] };
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last?.role === 'user' && last.content === text) return prev.slice(0, -1);
      return prev;
    });
    await doSend(text, images);
  };

  return {
    messages,
    setMessages,
    sending,
    error,
    setError,
    lastFailedMessage,
    isSendingRef,
    ensureActiveConversation,
    setConversationId,
    doSend,
    handleRetry,
  };
}
