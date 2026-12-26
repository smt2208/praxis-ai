import { ThemeToggle } from './ThemeToggle';
import { Brand } from './Brand';

export const Navbar = ({ onOpenAuth }) => (
  <header className="navbar page-width">
    <a href="#top"><Brand /></a>
    <nav aria-label="Main">
      <a href="#features">Features</a>
      <a href="#examples">Examples</a>
      <a href="#faq">FAQ</a>
    </nav>
    <div className="nav-actions">
      <ThemeToggle />
      <button className="btn btn-quiet" onClick={() => onOpenAuth('login')}>Sign in</button>
      <button className="btn btn-primary" onClick={() => onOpenAuth('register')}>Get started</button>
    </div>
  </header>
);
