import { request } from './http';

export const ingestApi = {
  ingestUrl: (sourceUrl, conversationId) =>
    request('/api/v1/ingest', {
      method: 'POST',
      body: JSON.stringify({ source_url: sourceUrl, conversation_id: conversationId }),
    }),

  ingestFile: (file, conversationId) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('conversation_id', conversationId);

    return request('/api/v1/ingest/file', {
      method: 'POST',
      body: formData,
    });
  },
};
