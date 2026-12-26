import { ArrowDown, ArrowRight } from 'lucide-react';
import { Landscape } from './Landscape';

export const HeroSection = ({ onOpenAuth, offline }) => (
  <section className="hero-section">
    <Landscape />
    <div className="hero-copy">
      <h1>Your research, <em>in focus.</em></h1>
      <p>Ask questions about your files, explore the web, and turn academic sources into clear answers in one AI workspace.</p>
      <div className="hero-actions">
        <button className="btn btn-primary" onClick={() => onOpenAuth('register')}>
          Try Praxis free <ArrowRight size={18} />
        </button>
        <a href="#examples" className="btn btn-secondary">
          See examples <ArrowDown size={17} />
        </a>
      </div>
      {offline && (
        <button className="offline-link" onClick={() => onOpenAuth('offline')}>
          <span className="status-dot" /> Server offline · Connection options
        </button>
      )}
    </div>
  </section>
);
