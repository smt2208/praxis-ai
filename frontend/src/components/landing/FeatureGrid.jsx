import { BookOpen, FileText, Globe } from 'lucide-react';

const features = [
  [FileText, 'Understand your files', 'Ask about a PDF, compare notes, or explore a chart. Follow the page references back to your document.'],
  [Globe, 'Check the web', 'Bring recent information into a conversation and compare it with the sources you already have.'],
  [BookOpen, 'Research in depth', 'Search arXiv and PubMed, compare published findings, and gather the evidence in a single report.'],
];

export const FeatureGrid = () => (
  <section id="features" className="page-width feature-grid" aria-label="Features">
    {features.map(([Icon, title, description]) => (
      <article key={title}>
        <span className="feature-icon"><Icon size={23} /></span>
        <h2>{title}</h2>
        <p>{description}</p>
      </article>
    ))}
  </section>
);
