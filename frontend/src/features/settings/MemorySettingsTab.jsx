import React, { useState, useEffect } from 'react';
import { Trash2, AlertTriangle } from 'lucide-react';

export const MemorySettingsTab = ({ initialEnabled, onToggleMemory, onClearMemory }) => {
  const [memoryEnabled, setMemoryEnabled] = useState(initialEnabled ?? true);
  const [togglingMem, setTogglingMem] = useState(false);
  const [clearingMem, setClearingMem] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);

  useEffect(() => {
    setMemoryEnabled(initialEnabled ?? true);
  }, [initialEnabled]);

  const handleToggleMemory = async () => {
    if (togglingMem) return;
    // Show the new preference immediately and restore the old one if the API rejects it.
    const nextState = !memoryEnabled;
    setMemoryEnabled(nextState);
    setTogglingMem(true);
    const res = await onToggleMemory(nextState);
    setTogglingMem(false);
    if (!res.success) {
      setMemoryEnabled(!nextState);
    }
  };

  const handleClearMemory = async () => {
    setClearingMem(true);
    await onClearMemory();
    setClearingMem(false);
    setConfirmClear(false);
  };

  return (
    <div className="settings-memory-panel">
      <div>
        <h3 className="settings-section-title">Long-Term Memory</h3>
        <p className="settings-section-subtitle settings-section-subtitle-lg">
          Praxis remembers facts about your preferences and projects across chat sessions to give
          tailored responses.
        </p>
      </div>

      <div className="settings-memory-card">
        <div className="settings-memory-copy">
          <span className="settings-memory-label">Memory</span>
          <span className="settings-memory-hint">
            {memoryEnabled
              ? 'Praxis will remember facts from your messages.'
              : 'Memory is disabled. Past memories will not be accessed.'}
          </span>
        </div>

        <button
          type="button"
          role="switch"
          aria-checked={memoryEnabled}
          disabled={togglingMem}
          onClick={handleToggleMemory}
          className={`settings-switch${memoryEnabled ? ' enabled' : ''}`}
        >
          <div className="settings-switch-thumb" />
        </button>
      </div>

      <div className="settings-danger-card">
        <div className="settings-memory-copy">
          <span className="settings-danger-title">Clear Memory</span>
          <span className="settings-danger-subtitle">
            Permanently wipe all long-term memories Praxis has stored about you.
          </span>
        </div>

        {!confirmClear ? (
          <button
            type="button"
            onClick={() => setConfirmClear(true)}
            className="settings-danger-btn"
          >
            <Trash2 size={15} /> Clear All Memories
          </button>
        ) : (
          <div className="settings-confirm-row">
            <span className="settings-confirm-warning">
              <AlertTriangle size={14} /> Are you sure?
            </span>
            <button
              type="button"
              disabled={clearingMem}
              onClick={handleClearMemory}
              className="settings-confirm-delete-btn"
            >
              {clearingMem ? 'Clearing...' : 'Yes, Delete All'}
            </button>
            <button
              type="button"
              onClick={() => setConfirmClear(false)}
              className="settings-confirm-cancel-btn"
            >
              Cancel
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
