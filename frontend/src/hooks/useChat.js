import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../services/api';

export function useChat({ conversationId, onConversationCreated, onRefreshConversations }) {
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const [lastFailedMessage, setLastFailedMessage] = useState(null);
  const activeId = useRef(conversationId);
  const pending = useRef(null);

  useEffect(() => {
    // Creating the first conversation preserves the optimistic user message.
    if (activeId.current === conversationId) return;
    activeId.current = conversationId;
    pending.current = null;
    setSending(false);
    setLastFailedMessage(null);
    setMessages([]);
  }, [conversationId]);

  const ensureActiveConversation = useCallback(async () => {
    if (activeId.current) return activeId.current;

    const { conversation_id: id } = await api.createConversation('New Conversation');
    if (!activeId.current) {
      activeId.current = id;
      onConversationCreated?.(id);
    }
    return id;
  }, [onConversationCreated]);

  const doSend = async (text, images = [], retry = false) => {
    if (pending.current) return;
    const turn = { text, images };
    pending.current = turn;
    setError(null);
    setLastFailedMessage(null);
    setSending(true);
    if (!retry) {
      setMessages((prev) => [...prev, { role: 'user', content: text, images }]);
    }

    try {
      const id = await ensureActiveConversation();
      if (pending.current !== turn) return;
      const reply = await api.sendMessage(id, text, images);
      // A response may arrive after the user selected a different conversation.
      if (pending.current === turn) {
        setMessages((prev) => [...prev, reply]);
      }
      if (onRefreshConversations) setTimeout(onRefreshConversations, 1000);
    } catch (err) {
      if (pending.current === turn) {
        setError(err.message || 'Could not send message. Please try again.');
        setLastFailedMessage(turn);
      }
    } finally {
      if (pending.current === turn) {
        pending.current = null;
        setSending(false);
      }
    }
  };

  const handleRetry = () => {
    if (lastFailedMessage) {
      return doSend(lastFailedMessage.text, lastFailedMessage.images, true);
    }
  };

  return {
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
  };
}
