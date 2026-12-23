import { request } from './http';

export const conversationsApi = {
  getConversations: () =>
    request('/api/v1/conversations', {
      method: 'GET',
    }),

  createConversation: (title = 'New Conversation') =>
    request('/api/v1/conversations', {
      method: 'POST',
      body: JSON.stringify({ title }),
    }),

  getMessages: (conversationId) =>
    request(`/api/v1/conversations/${conversationId}/messages`, {
      method: 'GET',
    }),

  getDocuments: (conversationId) =>
    request(`/api/v1/conversations/${conversationId}/documents`, {
      method: 'GET',
    }),

  getActiveRun: (conversationId) =>
    request(`/api/v1/conversations/${conversationId}/active-run`, {
      method: 'GET',
    }),

  deleteConversation: (conversationId) =>
    request(`/api/v1/conversations/${conversationId}`, {
      method: 'DELETE',
    }),
};
