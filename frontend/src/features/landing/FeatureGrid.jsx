import { FileText, Image, Brain, Search } from 'lucide-react';

const features = [
  [FileText, 'Document questions', 'Upload a PDF, presentation, or text file. Ask about a passage or summarize the whole document.'],
  [Search, 'Research', 'Explore web results, arXiv papers, and PubMed records with links back to the sources.'],
  [Image, 'Image analysis', 'Attach up to five images to compare charts, screenshots, and visual details.'],
  [Brain, 'Personal memory', 'Keep preferences across chats. Turn memory off or clear it in settings.'],
];

export function FeatureGrid() {
  return <section className="features-section">
    <div className="section-header"><h2>Inside your workspace</h2></div>
    <div className="feature-cards">
      {features.map(([Icon, title, text]) => <article key={title} className="feature-item">
        <div className="feature-item-header"><Icon size={20} /><h4>{title}</h4></div>
        <p>{text}</p>
      </article>)}
    </div>
  </section>;
}
