import { extractErrorMessage, fetchWithAuthRetry, parseSSEStream } from './http';

export const chatApi = {
  sendMessageStream: async (
    conversationId,
    message,
    images = [],
    { onAgentStart, onToken, onDone, onError, signal } = {}
  ) => {
    const response = await fetchWithAuthRetry('/api/v1/chat/stream', {
      method: 'POST',
      body: JSON.stringify({ conversation_id: conversationId, message, images }),
      signal,
    });

    if (!response.ok || !response.body) {
      throw new Error(await extractErrorMessage(response, 'Stream failed'));
    }

    await parseSSEStream(response.body, { onAgentStart, onToken, onDone, onError });
  },
};
