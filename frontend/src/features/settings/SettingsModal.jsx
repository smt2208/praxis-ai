import React, { useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { X, User, Brain } from 'lucide-react';
import { ProfileSettingsTab } from './ProfileSettingsTab';
import { MemorySettingsTab } from './MemorySettingsTab';

export const SettingsModal = ({ isOpen, onClose }) => {
  const { user, updateProfile, toggleMemory, clearMemory } = useAuth();
  const [activeTab, setActiveTab] = useState('general'); // 'general' | 'personalisation'

  if (!isOpen) return null;

  return (
    <div className="auth-modal-overlay" onClick={onClose}>
      <div
        className="auth-modal-container settings-modal-container"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="settings-modal-header">
          <h2 className="settings-modal-title">Settings</h2>
          <button className="modal-close-btn settings-close-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="settings-modal-body">
          <div className="settings-modal-tabs">
            <button
              onClick={() => setActiveTab('general')}
              className={`settings-tab-btn${activeTab === 'general' ? ' active' : ''}`}
            >
              <User size={16} /> General Profile
            </button>

            <button
              onClick={() => setActiveTab('personalisation')}
              className={`settings-tab-btn${activeTab === 'personalisation' ? ' active' : ''}`}
            >
              <Brain size={16} /> Personalisation
            </button>
          </div>

          <div className="settings-modal-content">
            {activeTab === 'general' && (
              <ProfileSettingsTab user={user} onUpdateProfile={updateProfile} />
            )}

            {activeTab === 'personalisation' && (
              <MemorySettingsTab
                initialEnabled={user?.memory_enabled ?? true}
                onToggleMemory={toggleMemory}
                onClearMemory={clearMemory}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
