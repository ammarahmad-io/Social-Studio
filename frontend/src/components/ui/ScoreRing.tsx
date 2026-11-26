interface ScoreRingProps {
  score: number;
  size?: number;
  label?: string;
}

export function scoreTone(score: number): 'good' | 'ok' | 'low' {
  if (score >= 85) return 'good';
  if (score >= 70) return 'ok';
  return 'low';
}

const TONE_COLORS = {
  good: ['#34d399', '#7c5cff'],
  ok: ['#fbbf24', '#f472b6'],
  low: ['#fb7185', '#f97316'],
} as const;

/** Circular 0–100 score gauge used for the SEO quality score. */
export function ScoreRing({ score, size = 112, label = 'Quality score' }: ScoreRingProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const stroke = 10;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference * (1 - clamped / 100);
  const [from, to] = TONE_COLORS[scoreTone(clamped)];
  const gradientId = `score-${from.slice(1)}-${to.slice(1)}`;

  return (
    <div
      className="relative inline-flex items-center justify-center"
      style={{ width: size, height: size }}
      role="img"
      aria-label={`${label}: ${clamped} out of 100`}
    >
      <svg width={size} height={size} className="-rotate-90">
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={from} />
            <stop offset="100%" stopColor={to} />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="rgb(255 255 255 / 0.08)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={`url(#${gradientId})`}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 0.6s ease' }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-3xl font-extrabold leading-none text-white">
          {clamped}
          <span className="text-xs font-semibold text-slate-400">/100</span>
        </span>
        <span className="mt-1 text-[10px] font-medium text-slate-400">{label}</span>
      </div>
    </div>
  );
}

export default ScoreRing;
