import { useState, useRef, useCallback } from 'react';
import { api } from '../services/api';
import {
  appendTextDeltaToMessage,
  applyStreamEventToMessage,
} from '../utils/streamBlocks';

/**
 * useChatStream
 *
 * Manages chat message state, real-time typed SSE event streaming with
 * requestAnimationFrame (60fps) text batching, automatic transient reconnect,
 * mid-generation tab reload re-attachment, stop, and retry.
 */
export function useChatStream({ scrollToBottom, onConversationCreated, onRefreshConversations }) {
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null);
  const [lastFailedMessage, setLastFailedMessage] = useState(null);

  const isSendingRef = useRef(false);
  const abortControllerRef = useRef(null);
  const localConvIdRef = useRef(null);

  // Coalesce high-frequency text.delta chunks to at most one React render per frame (~16ms)
  const pendingTextRef = useRef('');
  const rafIdRef = useRef(null);

  const flushPendingText = useCallback(() => {
    if (rafIdRef.current !== null) {
      cancelAnimationFrame(rafIdRef.current);
      rafIdRef.current = null;
    }
    const buffered = pendingTextRef.current;
    if (!buffered) return;
    pendingTextRef.current = '';

    setMessages((prev) => {
      if (prev.length === 0) return prev;
      const updated = [...prev];
      const last = updated[updated.length - 1];
      if (last?.role === 'assistant') {
        updated[updated.length - 1] = appendTextDeltaToMessage(last, buffered);
      }
      return updated;
    });
    scrollToBottom?.();
  }, [scrollToBottom]);

  const queueTextDelta = useCallback(
    (chunk) => {
      if (!chunk) return;
      pendingTextRef.current += chunk;
      if (rafIdRef.current === null) {
        rafIdRef.current = requestAnimationFrame(() => {
          rafIdRef.current = null;
          flushPendingText();
        });
      }
    },
    [flushPendingText]
  );

  const handleStreamEvent = useCallback(
    ({ event, data }) => {
      if (event === 'text.delta' || event === 'token') {
        queueTextDelta(data?.content || '');
        return;
      }

      // Flush any buffered text first so chronological block ordering stays exact
      flushPendingText();

      setMessages((prev) => {
        if (prev.length === 0) return prev;
        const updated = [...prev];
        const last = updated[updated.length - 1];
        if (last?.role === 'assistant') {
          updated[updated.length - 1] = applyStreamEventToMessage(last, event, data);
        }
        return updated;
      });
      scrollToBottom?.();
    },
    [flushPendingText, queueTextDelta, scrollToBottom]
  );

  // ── Conversation bootstrapping ──────────────────────────────────────────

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

  // ── Stop generating ─────────────────────────────────────────────────────

  const handleStop = useCallback(() => {
    flushPendingText();
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
  }, [flushPendingText]);

  // ── Core send (used by handleSend and handleRetry) ──────────────────────

  const doSend = async (text, images = []) => {
    setError(null);
    setLastFailedMessage(null);
    setMessages((prev) => [...prev, { role: 'user', content: text, images }]);
    setSending(true);
    isSendingRef.current = true;

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const activeId = await ensureActiveConversation();

      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: '', route_taken: '', blocks: [] },
      ]);

      let streamFailed = false;
      let wasAborted = false;
      let serverErrorMsg = null;

      const onEventWrapper = ({ seq, event, data }) => {
        if (event === 'error') {
          streamFailed = true;
          if (data?.message) serverErrorMsg = data.message;
          return;
        }
        handleStreamEvent({ seq, event, data });
      };

      try {
        let result = await api.sendMessageStream(activeId, text, images, {
          signal: controller.signal,
          onEvent: onEventWrapper,
        });

        // If connection dropped mid-stream before `run.completed`, try reconnecting once
        if (!result.completed && !result.hadError && result.runId && !controller.signal.aborted) {
          result = await api.resumeRunStream(result.runId, result.lastSeq, {
            signal: controller.signal,
            onEvent: onEventWrapper,
          });
        }

        if (!result.completed && !result.hadError && !controller.signal.aborted) {
          streamFailed = true;
          serverErrorMsg = 'Connection closed before the response finished.';
        }
      } catch (streamErr) {
        if (streamErr.name === 'AbortError') {
          wasAborted = true;
        } else {
          streamFailed = true;
          if (streamErr.message) serverErrorMsg = streamErr.message;
        }
      } finally {
        flushPendingText();
      }

      if (wasAborted) {
        setMessages((prev) => {
          const last = prev[prev.length - 1];
          if (last?.role === 'assistant' && !last.content && (!last.blocks || last.blocks.length === 0)) {
            return prev.slice(0, -1);
          }
          return prev;
        });
      } else if (streamFailed) {
        throw new Error(serverErrorMsg || 'Streaming failed to complete. Please try again.');
      }

      if (onRefreshConversations) setTimeout(onRefreshConversations, 1000);
    } catch (err) {
      setError(err.message || 'Something went wrong. Please try again.');
      setLastFailedMessage({ text, images });
      setMessages((prev) => {
        const last = prev[prev.length - 1];
        if (last?.role === 'assistant' && !last.content && (!last.blocks || last.blocks.length === 0)) {
          return prev.slice(0, -1);
        }
        return prev;
      });
    } finally {
      flushPendingText();
      setSending(false);
      isSendingRef.current = false;
      abortControllerRef.current = null;
    }
  };

  // ── Re-attach to an active run after page reload ────────────────────────

  const attachToActiveRun = useCallback(
    async (runId, afterSeq = 0) => {
      if (!runId || isSendingRef.current) return;

      setSending(true);
      isSendingRef.current = true;
      setError(null);

      const controller = new AbortController();
      abortControllerRef.current = controller;

      setMessages((prev) => [
        ...prev,
        { role: 'assistant', content: '', route_taken: '', blocks: [], run_id: runId },
      ]);

      try {
        await api.resumeRunStream(runId, afterSeq, {
          signal: controller.signal,
          onEvent: ({ seq, event, data }) => {
            if (event === 'error') {
              setError(data?.message || 'Active stream failed.');
              return;
            }
            handleStreamEvent({ seq, event, data });
          },
        });
      } catch (err) {
        if (err.name !== 'AbortError') {
          console.warn('[useChatStream] Failed to attach to active run:', err);
        }
      } finally {
        flushPendingText();
        setSending(false);
        isSendingRef.current = false;
        abortControllerRef.current = null;
        if (onRefreshConversations) setTimeout(onRefreshConversations, 800);
      }
    },
    [flushPendingText, handleStreamEvent, onRefreshConversations]
  );

  // ── Retry ───────────────────────────────────────────────────────────────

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
    attachToActiveRun,
    handleStop,
    handleRetry,
  };
}
