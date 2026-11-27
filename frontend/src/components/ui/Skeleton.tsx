interface SkeletonProps {
  className?: string;
  dark?: boolean;
}

/** Shimmering placeholder block shown while content loads from the backend. */
export function Skeleton({ className = '', dark = false }: SkeletonProps) {
  return (
    <div
      aria-hidden
      className={`relative overflow-hidden rounded-xl ${dark ? 'bg-white/[0.06]' : 'bg-indigo-100/60'} ${className}`}
    >
      <div
        className={`animate-shimmer absolute inset-0 -translate-x-full bg-gradient-to-r from-transparent ${
          dark ? 'via-white/10' : 'via-white/70'
        } to-transparent`}
      />
    </div>
  );
}

/** A list of placeholder rows (icon + two text lines + pill). */
export function SkeletonRows({ count = 4, label = 'Loading…' }: { count?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-2.5">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="flex items-center gap-3 rounded-2xl border border-indigo-50 bg-white/70 p-3.5">
          <Skeleton className="h-11 w-11 shrink-0 rounded-xl" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-3.5 w-3/5" />
            <Skeleton className="h-3 w-2/5" />
          </div>
          <Skeleton className="h-6 w-20 rounded-full" />
        </div>
      ))}
      <span className="sr-only">{label}</span>
    </div>
  );
}

export default Skeleton;
