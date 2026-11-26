import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react';

export interface ToastItem {
  id: string;
  tone: 'success' | 'error' | 'info';
  message: string;
  onDismiss: () => void;
}

const TONE = {
  success: { Icon: CheckCircle2, iconCls: 'bg-emerald-500 text-white' },
  error: { Icon: AlertTriangle, iconCls: 'bg-rose-500 text-white' },
  info: { Icon: Info, iconCls: 'bg-amber-400 text-amber-950' },
} as const;

export function Toasts({ items }: { items: ToastItem[] }) {
  if (items.length === 0) return null;
  return (
    <div
      className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2"
      aria-live="polite"
    >
      {items.map(({ id, tone, message, onDismiss }) => {
        const { Icon, iconCls } = TONE[tone];
        return (
          <div
            key={id}
            role={tone === 'error' ? 'alert' : 'status'}
            className="animate-fade-up pointer-events-auto flex items-start gap-3 rounded-2xl border border-white bg-white/95 p-3.5 shadow-[0_20px_40px_-16px_rgba(40,20,120,0.35)] backdrop-blur"
          >
            <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${iconCls}`}>
              <Icon size={15} />
            </span>
            <p className="flex-1 pt-1 text-sm font-medium leading-snug text-ink">{message}</p>
            <button
              type="button"
              onClick={onDismiss}
              aria-label="Dismiss"
              className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-ink"
            >
              <X size={15} />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export default Toasts;
