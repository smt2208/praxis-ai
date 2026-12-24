import { request } from './http';

export const chatApi = {
  sendMessage: (conversationId, message, images = []) =>
    request('/api/v1/chat', {
      method: 'POST',
      body: JSON.stringify({ conversation_id: conversationId, message, images }),
    }),
};
