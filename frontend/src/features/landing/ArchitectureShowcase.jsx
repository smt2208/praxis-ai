import { Layers, BookOpen, Compass } from 'lucide-react';

const steps = [
  [Layers, 'Plan the work', 'Praxis identifies when a question needs documents, images, or outside research.'],
  [Compass, 'Gather evidence', 'Specialists can examine a chart, read a report, and search for studies at the same time.'],
  [BookOpen, 'Review the answer', 'Praxis checks the findings for gaps and brings the results into one answer with sources.'],
];

export function ArchitectureShowcase() {
  return <section className="architecture-section">
    <div className="section-header"><h2>How Praxis answers a question</h2></div>
    <div className="swarm-grid">
      {steps.map(([Icon, title, text]) => <article className="glass-panel swarm-card" key={title}>
        <div className="swarm-card-icon"><Icon size={24} /></div>
        <h3>{title}</h3><p>{text}</p>
      </article>)}
    </div>
  </section>;
}
