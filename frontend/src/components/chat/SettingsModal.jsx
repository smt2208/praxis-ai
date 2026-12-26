import { useState } from 'react';
import { User, Brain } from 'lucide-react';
import { useAuth } from '../../context/hooks';
import { Modal } from '../common/Modal';
import { ProfileSettingsTab } from './ProfileSettingsTab';
import { MemorySettingsTab } from './MemorySettingsTab';

export const SettingsModal = ({ isOpen, onClose }) => {
  const { user, updateProfile, toggleMemory, clearMemory } = useAuth();
  const [activeTab, setActiveTab] = useState('general');
  if (!isOpen) return null;

  return (
    <Modal label="Settings" className="settings-modal" onClose={onClose}>
      <h2>Settings</h2>
      <div className="settings-body">
        <div className="settings-tabs">
          <button onClick={() => setActiveTab('general')} aria-pressed={activeTab === 'general'}>
            <User size={17} /> Profile
          </button>
          <button onClick={() => setActiveTab('memory')} aria-pressed={activeTab === 'memory'}>
            <Brain size={17} /> Personalisation
          </button>
        </div>
        <div className="settings-content" key={activeTab}>
          {activeTab === 'general'
            ? <ProfileSettingsTab user={user} onUpdateProfile={updateProfile} />
            : <MemorySettingsTab initialEnabled={user?.memory_enabled ?? true}
                onToggleMemory={toggleMemory} onClearMemory={clearMemory} />}
        </div>
      </div>
    </Modal>
  );
};
