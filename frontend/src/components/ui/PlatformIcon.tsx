import { Instagram, Music2, Play, Share2 } from 'lucide-react';
import type { ReactNode } from 'react';
import type { PlatformId } from '../../lib/platformMeta';

const SIZE_CLASSES = {
  xs: 'h-5 w-5 rounded-md text-[10px]',
  sm: 'h-7 w-7 rounded-lg text-xs',
  md: 'h-9 w-9 rounded-xl text-sm',
  lg: 'h-11 w-11 rounded-2xl text-base',
} as const;

const ICON_PX = { xs: 11, sm: 14, md: 18, lg: 22 } as const;

const TILE_BG: Record<PlatformId, string> = {
  youtube: 'bg-[#ff0033]',
  instagram: 'bg-gradient-to-tr from-[#feda75] via-[#d62976] to-[#4f5bd5]',
  tiktok: 'bg-[#0b0b10]',
  linkedin: 'bg-[#0a66c2]',
  facebook: 'bg-[#1877f2]',
  x: 'bg-black',
  other: 'bg-slate-500',
};

interface PlatformIconProps {
  platform: PlatformId;
  size?: keyof typeof SIZE_CLASSES;
  className?: string;
}

/** Brand-colored tile with a simple glyph for each social network. */
export function PlatformIcon({ platform, size = 'sm', className = '' }: PlatformIconProps) {
  const px = ICON_PX[size];
  let glyph: ReactNode;
  switch (platform) {
    case 'youtube':
      glyph = <Play size={px * 0.85} fill="currentColor" strokeWidth={0} />;
      break;
    case 'instagram':
      glyph = <Instagram size={px} strokeWidth={2.2} />;
      break;
    case 'tiktok':
      glyph = (
        <Music2
          size={px}
          strokeWidth={2.6}
          style={{ filter: 'drop-shadow(1px 1px 0 #fe2c55) drop-shadow(-1px -1px 0 #25f4ee)' }}
        />
      );
      break;
    case 'linkedin':
      glyph = <span className="font-extrabold tracking-tight">in</span>;
      break;
    case 'facebook':
      glyph = <span className="font-extrabold leading-none">f</span>;
      break;
    case 'x':
      glyph = <span className="font-extrabold leading-none">X</span>;
      break;
    default:
      glyph = <Share2 size={px} />;
  }

  return (
    <span
      aria-hidden
      className={`inline-flex shrink-0 items-center justify-center text-white shadow-sm ${SIZE_CLASSES[size]} ${TILE_BG[platform]} ${className}`}
    >
      {glyph}
    </span>
  );
}

export default PlatformIcon;
