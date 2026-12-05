import { ChevronDown } from 'lucide-react';
import type { DramaTask, DramaTaskId } from './drama-tasks';
import './canvas-purpose-select.css';

export interface CanvasPurposeChoice {
  value: DramaTaskId | '';
  options: readonly DramaTask[];
  onChange: (id: DramaTaskId) => void;
}

export function CanvasPurposeSelect({ purpose, label, disabled, onFocus }: {
  purpose: CanvasPurposeChoice;
  label: string;
  disabled?: boolean;
  onFocus: () => void;
}) {
  function choose(index: number) {
    const option = purpose.options[index];
    if (option && option.id !== purpose.value) purpose.onChange(option.id);
  }
  return <span className="canvas-purpose-select">
    <select className="canvas-config-menu-trigger" aria-label={label} data-testid="generation-purpose" required value={purpose.value}
      disabled={disabled} onFocus={onFocus} onChange={event => choose(event.currentTarget.selectedIndex - 1)}
      onKeyDown={event => {
        event.stopPropagation();
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        const current = event.currentTarget.selectedIndex - 1;
        const last = purpose.options.length - 1;
        let index: number;
        switch (event.key) {
          case 'ArrowDown': index = Math.min(current + 1, last); break;
          case 'ArrowUp': index = Math.max(current - 1, 0); break;
          case 'Home': index = 0; break;
          case 'End': index = last; break;
          default: return;
        }
        event.preventDefault();
        choose(index);
      }}>
      <option value="" disabled>选择用途</option>
      {purpose.options.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
    </select>
    <ChevronDown size={12} aria-hidden="true" />
  </span>;
}
