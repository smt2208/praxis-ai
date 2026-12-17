import React, { useState } from 'react';

const GITHUB_URL = 'https://github.com/smt2208/praxis-ai';
const CONTACT_EMAIL = 'tripathishyam22@gmail.com';
const REQUEST_HREF = `mailto:${CONTACT_EMAIL}?subject=Praxis%20Demo%20Request&body=Hi%2C%20I%27d%20love%20to%20check%20out%20a%20live%20demo%20of%20Praxis!%20Could%20you%20please%20turn%20on%20the%20server%3F`;

export function ServerOfflineModal({ onRetry }) {
  const [retrying, setRetrying] = useState(false);

  const handleRetry = async () => {
    setRetrying(true);
    await onRetry();
    setTimeout(() => setRetrying(false), 2500);
  };

  return (
    <div className="offline-modal-overlay">
      <div className="offline-modal">
        <div className="offline-status-row">
          <span className="offline-status-dot" />
          <span className="offline-status-label">Server Offline</span>
        </div>

        <div className="offline-icon-wrap">
          <svg
            width="44"
            height="44"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <rect x="2" y="2" width="20" height="8" rx="2" />
            <rect x="2" y="14" width="20" height="8" rx="2" />
            <line x1="6" y1="6" x2="6.01" y2="6" />
            <line x1="6" y1="18" x2="6.01" y2="18" />
          </svg>
        </div>

        <h2 className="offline-heading">Praxis is currently offline</h2>

        <p className="offline-body">
          Hey! 👋 Praxis runs on an <strong className="offline-strong">AWS EC2</strong> instance.
          As a student developer, I keep it stopped when not actively demoing to avoid AWS costs — bills are real! 😅
        </p>
        <p className="offline-body">
          Feel free to explore the full codebase on GitHub, or reach out and I'll spin up
          the server for a live walkthrough — usually up within a few minutes.
        </p>

        <div className="offline-btn-row">
          <a
            href={GITHUB_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="offline-btn-ghost"
          >
            <svg
              width="15"
              height="15"
              viewBox="0 0 24 24"
              fill="currentColor"
              className="offline-github-icon"
            >
              <path d="M12 0C5.374 0 0 5.373 0 12c0 5.302 3.438 9.8 8.207 11.387.599.111.793-.261.793-.577v-2.234c-3.338.726-4.033-1.416-4.033-1.416-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23A11.509 11.509 0 0 1 12 5.803c1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.911 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222v3.293c0 .319.192.694.801.576C20.566 21.797 24 17.3 24 12c0-6.627-5.373-12-12-12z" />
            </svg>
            View on GitHub
          </a>

          <a href={REQUEST_HREF} className="offline-btn-primary">
            ✉️&nbsp; Request Live Demo
          </a>
        </div>

        <button onClick={handleRetry} disabled={retrying} className="offline-retry-btn">
          {retrying ? (
            <>
              <span className="offline-spinner" /> Checking server…
            </>
          ) : (
            '↻  Try connecting again'
          )}
        </button>
      </div>
    </div>
  );
}

