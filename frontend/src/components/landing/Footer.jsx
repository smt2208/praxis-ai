import { Brand } from '../common/Brand';

const questions = [
  ['What can I upload?', 'Add PDF, DOCX, PPTX, TXT, and Markdown documents with the plus button in chat. You can also share JPEG, PNG, WebP, and GIF images.'],
  ['How do I start a research report?', 'Ask for a detailed research report and describe your topic, time frame, and preferred sources. Praxis breaks the question into steps and gathers findings.'],
  ['Can I control what Praxis remembers?', 'Yes. Open Settings and choose Personalisation to turn memory on or off or clear saved memories. Your conversation history is managed separately.'],
];

export const Footer = () => (
  <>
    <section id="faq" className="page-width faq">
      <h2>Frequently asked questions</h2>
      <div>
        {questions.map(([question, answer]) => (
          <details key={question}>
            <summary>{question}</summary>
            <p>{answer}</p>
          </details>
        ))}
      </div>
    </section>
    <footer className="footer page-width">
      <a href="#top"><Brand /></a>
      <span>© {new Date().getFullYear()} Praxis</span>
    </footer>
  </>
);
