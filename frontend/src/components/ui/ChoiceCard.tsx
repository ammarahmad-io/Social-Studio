import { Check } from 'lucide-react';
import type { ReactNode } from 'react';

interface ChoiceCardProps {
  name: string;
  checked: boolean;
  onSelect: () => void;
  icon: ReactNode;
  title: string;
  description: string;
  badge?: string;
}

/** Large radio option used on settings pages. */
export function ChoiceCard({ name, checked, onSelect, icon, title, description, badge }: ChoiceCardProps) {
  return (
    <label
      className={`relative flex cursor-pointer items-start gap-3 rounded-2xl border p-4 transition ${
        checked
          ? 'border-indigo-400 bg-indigo-50/80 shadow-[0_8px_24px_-14px_rgba(124,92,255,0.8)]'
          : 'border-indigo-100 bg-white/70 hover:border-indigo-300'
      }`}
    >
      <input type="radio" name={name} checked={checked} onChange={onSelect} className="sr-only" />
      <span
        className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${
          checked ? 'bg-gradient-to-br from-indigo-500 to-fuchsia-500 text-white' : 'bg-indigo-50 text-indigo-500'
        }`}
      >
        {icon}
      </span>
      <span className="min-w-0 flex-1 pr-6">
        <span className="flex flex-wrap items-center gap-2 text-sm font-bold text-ink">
          {title}
          {badge && <span className="chip bg-emerald-50 py-0.5 text-[10px] text-emerald-700">{badge}</span>}
        </span>
        <span className="mt-0.5 block text-xs text-muted">{description}</span>
      </span>
      <span
        className={`absolute right-3.5 top-3.5 flex h-5 w-5 items-center justify-center rounded-full border ${
          checked ? 'border-indigo-500 bg-indigo-500 text-white' : 'border-indigo-200 bg-white'
        }`}
      >
        {checked && <Check size={12} strokeWidth={3} />}
      </span>
    </label>
  );
}

export default ChoiceCard;
