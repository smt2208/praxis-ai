import { useState, useEffect } from 'react';
import { api } from '../services/api';

/**
 * Loads conversation messages and ingested document metadata whenever `conversationId` changes.
 * Preserves optimistic UI state if a message is currently being sent.
 */
export function useConversationHistory({
  conversationId,
  isSendingRef,
  setMessages,
  setActiveFiles,
  clearImages,
  setError,
  onResetConversation,
}) {
  const [loadingHistory, setLoadingHistory] = useState(false);

  useEffect(() => {
    setError(null);

    if (isSendingRef.current) return;

    if (!conversationId) {
      setMessages([]);
      setActiveFiles([]);
      clearImages();
      setLoadingHistory(false);
      if (onResetConversation) onResetConversation();
      return;
    }

    let cancelled = false;
    const fetchData = async () => {
      setLoadingHistory(true);
      try {
        const [history, docs] = await Promise.all([
          api.getMessages(conversationId),
          api.getDocuments(conversationId).catch(() => []),
        ]);
        if (cancelled) return;
        setMessages(Array.isArray(history) ? history : history?.messages || []);
        if (Array.isArray(docs)) {
          setActiveFiles(docs.map((f) => ({ name: f })));
        }
      } catch {
        if (!cancelled) setError('Failed to load message history.');
      } finally {
        if (!cancelled) setLoadingHistory(false);
      }
    };

    fetchData();

    return () => {
      cancelled = true;
    };
  }, [
    conversationId,
    isSendingRef,
    setMessages,
    setActiveFiles,
    clearImages,
    setError,
    onResetConversation,
  ]);

  return { loadingHistory };
}
