import { Sun, Moon } from 'lucide-react';
import { useTheme } from '../../context/hooks';

export const ThemeToggle = () => {
  const { theme, toggleTheme } = useTheme();
  const next = theme === 'dark' ? 'light' : 'dark';
  const Icon = next === 'dark' ? Moon : Sun;
  const label = `Switch to ${next} mode`;

  return (
    <button type="button" onClick={toggleTheme} className="icon-btn theme-toggle" title={label} aria-label={label}>
      <Icon key={theme} size={18} />
    </button>
  );
};
