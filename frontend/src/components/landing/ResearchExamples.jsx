import { useState } from 'react';
import { ArrowRight, BookOpen, FileText, Globe } from 'lucide-react';
import { Brand } from '../common/Brand';

const examples = [
  {
    icon: FileText,
    label: 'Document analysis',
    question: 'What changed between the two project plans?',
    answer: 'The revised plan moves the pilot to May and adds a second round of interviews. The launch date stays the same.',
    sources: ['Original plan · p. 4', 'Revised plan · p. 6'],
  },
  {
    icon: Globe,
    label: 'Web search',
    question: 'How can I check the forecast before a night of stargazing?',
    answer: 'Start with local cloud cover for your observing hours. Then check moonrise and moonset. A clear, moonless window will make faint objects easier to see.',
    sources: ['Weather forecast', 'Moon phase calendar'],
  },
  {
    icon: BookOpen,
    label: 'Literature review',
    question: 'How do I compare studies on urban heat?',
    answer: 'Group the papers by what they measured. A satellite reading of pavement temperature and a street-level measurement of air temperature answer different questions.',
    sources: ['Satellite studies', 'Field observations'],
  },
];

export function ResearchExamples() {
  const [example, setExample] = useState(examples[0]);
  return (
    <section id="examples" className="examples">
      <div className="page-width examples-inner">
        <div>
          <h2>See Praxis at work</h2>
          <div className="example-options">
            {examples.map(item => (
              <button key={item.label} aria-pressed={item === example} onClick={() => setExample(item)}>
                <item.icon size={19} /> {item.label} <ArrowRight size={16} />
              </button>
            ))}
          </div>
        </div>
        <div className="example-chat" aria-live="polite">
          <div key={example.label}>
            <p className="example-question">{example.question}</p>
            <Brand />
            <p>{example.answer}</p>
            <div className="example-sources">
              {example.sources.map(source => <span key={source}>{source}</span>)}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
