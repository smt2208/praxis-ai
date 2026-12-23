import React, { useState } from 'react';
import {
  Globe,
  FileText,
  BookOpen,
  GraduationCap,
  Layers,
  Wrench,
  Loader2,
  CheckCircle2,
  AlertCircle,
  ChevronDown,
  ChevronRight,
  Sparkles,
  ExternalLink,
  Circle,
} from 'lucide-react';

function formatDuration(ms) {
  if (typeof ms !== 'number' || ms <= 0) return '';
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function getToolIcon(toolName) {
  switch (toolName) {
    case 'web_search':
      return <Globe size={14} className="activity-icon-sky" />;
    case 'knowledge_search':
      return <FileText size={14} className="activity-icon-emerald" />;
    case 'deep_research':
      return <Layers size={14} className="activity-icon-primary" />;
    case 'arxiv_search':
    case 'pubmed_search':
      return <GraduationCap size={14} className="activity-icon-amber" />;
    case 'wikipedia_search':
      return <BookOpen size={14} className="activity-icon-sky" />;
    default:
      return <Wrench size={14} className="activity-icon-primary" />;
  }
}

export const ThinkingBlock = ({ block }) => {
  const isRunning = block.status !== 'done';
  const durationLabel = formatDuration(block.duration_ms);

  return (
    <div className={`thinking-pill${isRunning ? ' running' : ''}`}>
      {isRunning ? (
        <Loader2 size={13} className="spin-icon activity-icon-primary" />
      ) : (
        <Sparkles size={13} className="activity-icon-primary" />
      )}
      <span>
        {isRunning
          ? block.message || 'Thinking...'
          : durationLabel
            ? `Thought for ${durationLabel}`
            : 'Analyzed request'}
      </span>
    </div>
  );
};

export const PlanChecklistBlock = ({ block }) => {
  const steps = block.steps || [];
  if (steps.length === 0) return null;

  return (
    <div className="plan-checklist-card">
      <div className="plan-checklist-header">
        <Layers size={13} className="activity-icon-primary" />
        <span>Research Plan</span>
      </div>
      <ul className="plan-checklist-list">
        {steps.map((step) => (
          <li key={step.id || step.title} className={`plan-step-item ${step.status || 'pending'}`}>
            {step.status === 'done' ? (
              <CheckCircle2 size={13} className="activity-icon-emerald" />
            ) : step.status === 'in_progress' ? (
              <Loader2 size={13} className="spin-icon activity-icon-primary" />
            ) : (
              <Circle size={13} className="plan-step-pending-icon" />
            )}
            <span>{step.title}</span>
          </li>
        ))}
      </ul>
    </div>
  );
};

export const ToolStepBlock = ({ block }) => {
  const [expanded, setExpanded] = useState(false);
  const isRunning = block.status === 'running';
  const isError = block.status === 'error';
  const durationLabel = formatDuration(block.duration_ms);
  const logs = block.logs || [];
  const sources = block.sources || [];
  const latestLog = logs.length > 0 ? logs[logs.length - 1] : '';
  const hasDetails = logs.length > 0 || Boolean(block.summary) || Boolean(block.error);

  return (
    <div className={`tool-step-card ${block.status || 'running'}`}>
      <button
        type="button"
        className="tool-step-header"
        onClick={() => hasDetails && setExpanded((prev) => !prev)}
        disabled={!hasDetails}
      >
        <div className="tool-step-title-group">
          {getToolIcon(block.tool)}
          <span className="tool-step-label">{block.label || block.tool}</span>
          {block.query && <span className="tool-step-query">{block.query}</span>}
        </div>

        <div className="tool-step-meta">
          {durationLabel && <span className="tool-step-duration">{durationLabel}</span>}
          {isRunning ? (
            <Loader2 size={13} className="spin-icon activity-icon-primary" />
          ) : isError ? (
            <AlertCircle size={14} className="activity-icon-rose" />
          ) : (
            <CheckCircle2 size={14} className="activity-icon-emerald" />
          )}
          {hasDetails && (expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />)}
        </div>
      </button>

      {isRunning && latestLog && (
        <div className="tool-step-live-log">{latestLog}</div>
      )}

      {sources.length > 0 && (
        <div className="tool-source-chips">
          {sources.slice(0, 6).map((src, idx) =>
            src.url ? (
              <a
                key={`${src.url}-${idx}`}
                href={src.url}
                target="_blank"
                rel="noopener noreferrer"
                className="tool-source-pill web"
                title={src.title || src.url}
              >
                <span>{src.domain || src.title}</span>
                <ExternalLink size={10} />
              </a>
            ) : (
              <span
                key={`${src.title}-${src.page}-${idx}`}
                className="tool-source-pill doc"
                title={`${src.title}${src.page ? ` (Page ${src.page})` : ''}`}
              >
                <FileText size={10} />
                <span>
                  {src.title}
                  {src.page ? ` · p.${src.page}` : ''}
                </span>
              </span>
            )
          )}
        </div>
      )}

      {expanded && hasDetails && (
        <div className="tool-logs-drawer">
          {logs.map((line, i) => (
            <div key={i} className="tool-log-line">
              • {line}
            </div>
          ))}
          {block.error && <div className="tool-log-error">{block.error}</div>}
          {!block.error && block.summary && (
            <div className="tool-log-summary">{block.summary}</div>
          )}
        </div>
      )}
    </div>
  );
};

export const ActivityStepCard = ({ block }) => {
  if (!block) return null;
  if (block.type === 'thinking') return <ThinkingBlock block={block} />;
  if (block.type === 'plan') return <PlanChecklistBlock block={block} />;
  if (block.type === 'tool') return <ToolStepBlock block={block} />;
  return null;
};
