// Keep the access token in memory. Reloads restore the session through the HttpOnly cookie.
let accessToken = '';
let refreshing;

async function request(path, method = 'GET', data, authenticated = true) {
  const form = data instanceof FormData;
  const headers = { 'X-User-Timezone': Intl.DateTimeFormat().resolvedOptions().timeZone };
  if (data && !form) headers['Content-Type'] = 'application/json';

  const send = () => {
    if (authenticated && accessToken) headers.Authorization = 'Bearer ' + accessToken;
    const options = { method, headers };
    if (data !== undefined) options.body = form ? data : JSON.stringify(data);
    return fetch('/api/v2' + path, options);
  };

  let response = await send();
  // Retry once with the new token. Public auth calls handle their own 401 responses.
  if (response.status === 401 && authenticated) {
    if (await refresh()) response = await send();
    else window.dispatchEvent(new Event('auth:logout'));
  }
  if (response.status === 204) return;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = payload.detail;
    throw new Error(Array.isArray(detail) ? detail[0].msg : detail || payload.error || 'Request failed');
  }
  return payload;
}

async function rotate() {
  try {
    const session = await request('/auth/refresh', 'POST', {}, false);
    accessToken = session.access_token;
    return true;
  } catch {
    accessToken = '';
    return false;
  }
}

export function refresh() {
  if (!refreshing) {
    // The promise groups requests in this tab. Web Locks serialize cookie rotation across tabs.
    const job = navigator.locks ? navigator.locks.request('praxis-refresh', rotate) : rotate();
    refreshing = job.finally(() => { refreshing = null; });
  }
  return refreshing;
}

export const api = {
  checkHealth: () => fetch('/health').then(r => r.ok).catch(() => false),
  register: (email, password, full_name) => request('/auth/register', 'POST', { email, password, full_name }, false),
  verifyEmail: token => request('/auth/verify-email', 'POST', { token }, false),
  resend: email => request('/auth/resend-verification', 'POST', { email }, false),
  forgotPassword: email => request('/auth/forgot-password', 'POST', { email }, false),
  resetPassword: (token, new_password) => request('/auth/reset-password', 'POST', { token, new_password }, false),
  async login(email, password) {
    const session = await request('/auth/login', 'POST', { email, password }, false);
    accessToken = session.access_token;
    return request('/auth/me');
  },
  async logout(logout_all_devices) {
    await request('/auth/logout', 'POST', { logout_all_devices });
    accessToken = '';
  },
  me: () => request('/auth/me'),
  updateProfile: profile => request('/auth/profile', 'PATCH', profile),
  toggleMemory: enabled => request('/memory/toggle', 'PATCH', { enabled }),
  clearMemory: () => request('/memory', 'DELETE'),
  createConversation: () => request('/conversations', 'POST', {}),
  getConversations: () => request('/conversations'),
  getMessages: id => request('/conversations/' + id + '/messages'),
  getDocuments: id => request('/conversations/' + id + '/documents'),
  deleteConversation: id => request('/conversations/' + id, 'DELETE'),
  sendMessage: turn => request('/chat', 'POST', turn),
  ingestUrl: (source_url, conversation_id) => request('/documents', 'POST', { source_url, conversation_id }),
  ingestFile(file, id) {
    const body = new FormData();
    body.append('file', file);
    body.append('conversation_id', id);
    return request('/documents/file', 'POST', body);
  },
};
