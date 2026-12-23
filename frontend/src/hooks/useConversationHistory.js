import { useState, useEffect } from 'react';
import { api } from '../services/api';
import { normalizeLoadedMessage } from '../utils/streamBlocks';

/**
 * Loads conversation messages and ingested document metadata whenever `conversationId` changes.
 * Preserves optimistic UI state during active sends or file uploads, and automatically
 * re-attaches to an in-progress stream if the user reloads mid-generation.
 */
export function useConversationHistory({
  conversationId,
  isSendingRef,
  isUploadingRef,
  setMessages,
  setActiveFiles,
  clearImages,
  setError,
  onResetConversation,
  attachToActiveRun,
}) {
  const [loadingHistory, setLoadingHistory] = useState(false);

  useEffect(() => {
    setError(null);

    if (isSendingRef.current || isUploadingRef?.current) return;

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
        const [history, docs, activeRun] = await Promise.all([
          api.getMessages(conversationId),
          api.getDocuments(conversationId).catch(() => []),
          api.getActiveRun(conversationId).catch(() => ({ active: false })),
        ]);
        if (cancelled) return;

        const rawList = Array.isArray(history) ? history : history?.messages || [];
        setMessages(rawList.map(normalizeLoadedMessage));

        if (Array.isArray(docs)) {
          setActiveFiles(docs.map((f) => ({ name: f })));
        }

        if (activeRun?.active && activeRun?.run_id && attachToActiveRun) {
          attachToActiveRun(activeRun.run_id, 0);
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
    isUploadingRef,
    setMessages,
    setActiveFiles,
    clearImages,
    setError,
    onResetConversation,
    attachToActiveRun,
  ]);

  return { loadingHistory };
}
