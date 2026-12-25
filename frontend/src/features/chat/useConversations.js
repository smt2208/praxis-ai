import { useState, useEffect, useCallback, useMemo } from 'react';
import { useToast } from '../../context/ToastContext';
import { api } from '../../api/client';

const ACTIVE_CONV_KEY = 'praxis_v2_active';

export function useConversations({ isAuthenticated, loading }) {
  const { showToast } = useToast();
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(() => {
    try {
      return localStorage.getItem(ACTIVE_CONV_KEY) || null;
    } catch {
      return null;
    }
  });

  const selectConversation = useCallback((id) => {
    setActiveConvId(id || null);
    try {
      if (id) {
        localStorage.setItem(ACTIVE_CONV_KEY, id);
      } else {
        localStorage.removeItem(ACTIVE_CONV_KEY);
      }
    } catch {
      // Ignore storage access errors
    }
  }, []);

  const loadConversations = useCallback(async () => {
    try {
      const res = await api.getConversations();
      const list = res.conversations || [];
      setConversations(list);

      let savedConvId = null;
      try {
        savedConvId = localStorage.getItem(ACTIVE_CONV_KEY);
      } catch {
        // Ignore storage access errors
      }

      // Restore the saved selection only if it still belongs to the signed-in user's list.
      if (savedConvId) {
        const match = list.find(
          (c) => String(c.conversation_id || c.id) === String(savedConvId)
        );
        if (match) {
          setActiveConvId(String(match.conversation_id || match.id));
        } else if (list.length > 0) {
          try {
            localStorage.removeItem(ACTIVE_CONV_KEY);
          } catch {
            // Ignore storage access errors
          }
          setActiveConvId(null);
        }
      }
    } catch (err) {
      console.error('Failed to load conversations:', err);
    }
  }, []);

  useEffect(() => {
    if (loading) return;

    if (isAuthenticated) {
      loadConversations();
    } else {
      setConversations([]);
      setActiveConvId(null);
      try {
        localStorage.removeItem(ACTIVE_CONV_KEY);
      } catch {
        // Ignore storage access errors
      }
    }
  }, [isAuthenticated, loading, loadConversations]);

  const createNewConversation = useCallback(() => {
    selectConversation(null);
  }, [selectConversation]);

  const deleteConversation = useCallback(
    async (convId) => {
      try {
        await api.deleteConversation(convId);
        setConversations((prev) =>
          prev.filter((c) => (c.conversation_id || c.id) !== convId)
        );
        if (convId === activeConvId) {
          selectConversation(null);
        }
      } catch (err) {
        showToast(err.message, 'error');
      }
    },
    [activeConvId, selectConversation, showToast]
  );

  const activeTitle = useMemo(
    () =>
      conversations.find((c) => (c.conversation_id || c.id) === activeConvId)?.title,
    [conversations, activeConvId]
  );

  return {
    conversations,
    activeConvId,
    activeTitle,
    selectConversation,
    loadConversations,
    createNewConversation,
    deleteConversation,
  };
}
