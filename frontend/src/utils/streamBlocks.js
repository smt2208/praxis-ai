/**
 * frontend/src/utils/streamBlocks.js
 *
 * Pure state reducer for ordered assistant message content blocks:
 *   - thinking: { type: 'thinking', status: 'running'|'done', message, startedAt, duration_ms }
 *   - plan:     { type: 'plan', steps: [{ id, title, status }] }
 *   - tool:     { type: 'tool', call_id, tool, label, query, status, logs, sources, summary, error, duration_ms }
 *   - text:     { type: 'text', content }
 */

function mergeSources(existing = [], incoming = []) {
  if (!Array.isArray(incoming) || incoming.length === 0) return existing;
  const result = [...existing];
  const seen = new Set(
    result.map((s) => String(s.url || `${s.title || ''}:${s.page || ''}`))
  );

  for (const src of incoming) {
    if (!src || typeof src !== 'object') continue;
    const key = String(src.url || `${src.title || ''}:${src.page || ''}`);
    if (key && !seen.has(key)) {
      seen.add(key);
      result.push(src);
    }
  }
  return result;
}

function finishRunningThinking(blocks) {
  let changed = false;
  const next = blocks.map((b) => {
    if (b.type === 'thinking' && b.status !== 'done') {
      changed = true;
      const elapsed = b.startedAt ? Math.max(100, Date.now() - b.startedAt) : null;
      return {
        ...b,
        status: 'done',
        duration_ms: b.duration_ms ?? elapsed,
      };
    }
    return b;
  });
  return changed ? next : blocks;
}

function findToolIndex(blocks, callId) {
  if (callId) {
    for (let i = blocks.length - 1; i >= 0; i -= 1) {
      if (blocks[i].type === 'tool' && blocks[i].call_id === callId) return i;
    }
  }
  for (let i = blocks.length - 1; i >= 0; i -= 1) {
    if (blocks[i].type === 'tool' && blocks[i].status === 'running') return i;
  }
  return -1;
}

/**
 * Append buffered text content to the last text block (or create a new one).
 */
export function appendTextDeltaToMessage(message, textChunk) {
  if (!textChunk) return message;
  const baseBlocks = finishRunningThinking(message.blocks || []);
  const nextBlocks = [...baseBlocks];
  const lastBlock = nextBlocks[nextBlocks.length - 1];

  if (lastBlock && lastBlock.type === 'text') {
    nextBlocks[nextBlocks.length - 1] = {
      ...lastBlock,
      content: lastBlock.content + textChunk,
    };
  } else {
    nextBlocks.push({ type: 'text', content: textChunk });
  }

  return {
    ...message,
    content: (message.content || '') + textChunk,
    blocks: nextBlocks,
  };
}

/**
 * Apply a single SSE event to an assistant message object, returning a new message object.
 */
export function applyStreamEventToMessage(message, eventType, data = {}) {
  const blocks = [...(message.blocks || [])];

  if (eventType === 'run.started') {
    return { ...message, run_id: data.run_id || message.run_id };
  }

  if (eventType === 'thinking') {
    const status = data.status || 'update';
    const text = data.message || 'Thinking...';

    if (status === 'done') {
      return { ...message, blocks: finishRunningThinking(blocks) };
    }

    if (status === 'update') {
      for (let i = blocks.length - 1; i >= 0; i -= 1) {
        if (blocks[i].type === 'thinking' && blocks[i].status !== 'done') {
          blocks[i] = { ...blocks[i], message: text };
          return { ...message, status_message: text, blocks };
        }
      }
    }

    blocks.push({
      type: 'thinking',
      status: 'running',
      message: text,
      startedAt: Date.now(),
      duration_ms: null,
    });
    return { ...message, status_message: text, blocks };
  }

  if (eventType === 'plan') {
    const steps = Array.isArray(data.steps) ? data.steps : [];
    for (let i = blocks.length - 1; i >= 0; i -= 1) {
      if (blocks[i].type === 'plan') {
        blocks[i] = { ...blocks[i], steps };
        return { ...message, blocks };
      }
    }
    blocks.push({ type: 'plan', steps });
    return { ...message, blocks };
  }

  if (eventType === 'tool.start') {
    const settled = finishRunningThinking(blocks);
    settled.push({
      type: 'tool',
      call_id: data.call_id || '',
      tool: data.tool || 'tool',
      label: data.label || data.tool || 'Running tool',
      query: data.query || '',
      status: 'running',
      logs: [],
      sources: [],
      summary: '',
      error: '',
      duration_ms: null,
    });
    return {
      ...message,
      status_message: data.label || message.status_message,
      blocks: settled,
    };
  }

  if (eventType === 'tool.progress') {
    const idx = findToolIndex(blocks, data.call_id);
    if (idx === -1) return message;

    const current = blocks[idx];
    const msg = (data.message || '').trim();
    const nextLogs =
      msg && current.logs[current.logs.length - 1] !== msg
        ? [...current.logs, msg]
        : current.logs;

    blocks[idx] = {
      ...current,
      logs: nextLogs,
      sources: mergeSources(current.sources, data.sources),
    };
    return { ...message, blocks };
  }

  if (eventType === 'tool.done') {
    const idx = findToolIndex(blocks, data.call_id);
    if (idx === -1) return message;

    const current = blocks[idx];
    blocks[idx] = {
      ...current,
      status: 'done',
      summary: data.summary || current.summary,
      duration_ms: data.duration_ms ?? current.duration_ms,
      sources: mergeSources(current.sources, data.sources),
    };
    return { ...message, blocks };
  }

  if (eventType === 'tool.error') {
    const idx = findToolIndex(blocks, data.call_id);
    if (idx === -1) return message;

    blocks[idx] = {
      ...blocks[idx],
      status: 'error',
      error: data.error || 'Tool execution failed',
      duration_ms: data.duration_ms ?? blocks[idx].duration_ms,
    };
    return { ...message, blocks };
  }

  if (eventType === 'text.delta' || eventType === 'token') {
    return appendTextDeltaToMessage(message, data.content || '');
  }

  if (eventType === 'run.completed' || eventType === 'done') {
    return {
      ...message,
      route_taken: data.route || message.route_taken,
      blocks: finishRunningThinking(blocks),
    };
  }

  // Legacy agent_start fallback
  if (eventType === 'agent_start') {
    return {
      ...message,
      route_taken: data.agent || message.route_taken,
      status_message: data.message || message.status_message,
    };
  }

  return message;
}

/**
 * Normalize messages loaded from PostgreSQL so both v2 (`blocks[]`) and legacy
 * plain-text messages render consistently in MessageItem.
 */
export function normalizeLoadedMessage(msg) {
  if (!msg || msg.role !== 'assistant') return msg;
  const rawBlocks = Array.isArray(msg.blocks) && msg.blocks.length > 0
    ? msg.blocks
    : Array.isArray(msg.metadata?.blocks) && msg.metadata.blocks.length > 0
      ? msg.metadata.blocks
      : null;

  if (rawBlocks) {
    return {
      ...msg,
      route_taken: msg.route_taken || msg.metadata?.route || '',
      blocks: rawBlocks,
    };
  }

  return {
    ...msg,
    route_taken: msg.route_taken || msg.metadata?.route || '',
    blocks: msg.content ? [{ type: 'text', content: msg.content }] : [],
  };
}
