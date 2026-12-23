import { extractErrorMessage, fetchWithAuthRetry, parseSSEStream } from './http';

export const chatApi = {
  sendMessageStream: async (
    conversationId,
    message,
    images = [],
    { onEvent, onAgentStart, onToken, onDone, onError, signal } = {}
  ) => {
    const response = await fetchWithAuthRetry('/api/v1/chat/stream', {
      method: 'POST',
      body: JSON.stringify({ conversation_id: conversationId, message, images }),
      signal,
    });

    if (!response.ok || !response.body) {
      throw new Error(await extractErrorMessage(response, 'Stream failed'));
    }

    return parseSSEStream(response.body, {
      onEvent,
      onAgentStart,
      onToken,
      onDone,
      onError,
    });
  },

  resumeRunStream: async (
    runId,
    afterSeq = 0,
    { onEvent, onAgentStart, onToken, onDone, onError, signal } = {}
  ) => {
    const response = await fetchWithAuthRetry(
      `/api/v1/chat/runs/${encodeURIComponent(runId)}/stream?after_seq=${afterSeq}`,
      {
        method: 'GET',
        signal,
      }
    );

    if (!response.ok || !response.body) {
      throw new Error(await extractErrorMessage(response, 'Stream reconnect failed'));
    }

    return parseSSEStream(response.body, {
      onEvent,
      onAgentStart,
      onToken,
      onDone,
      onError,
    });
  },
};
