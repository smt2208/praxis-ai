import { ArrowRight } from 'lucide-react';

export function HeroSection({ onOpenAuth }) {
  return <section className="hero-section">
    <h1 className="hero-title">Ask, compare, and explore with <span className="gradient-text">Praxis</span></h1>
    <p className="hero-description">
      Bring your documents, images, and research into one conversation.
      Compare what you have with web sources and published studies.
    </p>
    <div className="hero-ctas">
      <button className="btn btn-primary" onClick={() => onOpenAuth('register')}>Create account <ArrowRight size={18} /></button>
      <button className="btn btn-secondary" onClick={() => onOpenAuth('login')}>Sign in</button>
    </div>
  </section>;
}
