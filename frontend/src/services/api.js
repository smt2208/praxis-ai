import { checkHealth } from './http';
import { authApi } from './authApi';
import { conversationsApi } from './conversationsApi';
import { chatApi } from './chatApi';
import { ingestApi } from './ingestApi';

export const api = {
  checkHealth,
  ...authApi,
  ...conversationsApi,
  ...chatApi,
  ...ingestApi,
};

