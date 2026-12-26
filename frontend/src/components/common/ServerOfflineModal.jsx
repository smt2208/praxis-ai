import { useState } from 'react';
import { ArrowUpRight, Loader2, Mail, RefreshCw, ServerOff } from 'lucide-react';
import { Modal } from './Modal';

const GITHUB_URL = 'https://github.com/smt2208/praxis-ai';
const CONTACT_EMAIL = 'tripathishyam22@gmail.com';
const REQUEST_HREF = `mailto:${CONTACT_EMAIL}?subject=Praxis%20Demo%20Request&body=Hi%2C%20I%27d%20love%20to%20check%20out%20a%20live%20demo%20of%20Praxis!%20Could%20you%20please%20turn%20on%20the%20server%3F`;

export function ServerOfflineModal({ onRetry, onClose }) {
  const [retrying, setRetrying] = useState(false);
  const [retried, setRetried] = useState(false);

  const handleRetry = async () => {
    setRetrying(true);
    await onRetry();
    setRetrying(false);
    setRetried(true);
  };

  return (
    <Modal className="offline-modal" label="Server offline" onClose={onClose}>
      <span className="state-icon"><ServerOff size={25} /></span>
      <h2>Praxis is offline</h2>
      <p>The demo server is currently unavailable. Try reconnecting or request a live demo by email.</p>
      <button onClick={handleRetry} disabled={retrying} className="btn btn-primary">
        {retrying ? <><Loader2 size={17} className="spin-icon" /> Checking connection…</>
          : <><RefreshCw size={16} /> Try again</>}
      </button>
      {retried && !retrying && <p aria-live="polite">Still offline. Please try again later.</p>}
      <div className="offline-links">
        <a href={REQUEST_HREF}><Mail size={16} /> Request demo</a>
        <a href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
          View on GitHub <ArrowUpRight size={16} />
        </a>
      </div>
    </Modal>
  );
}
