import { Check, Images, MonitorPlay, Smartphone } from 'lucide-react';
import { useStudioStore } from '../../store/useStudioStore';
import type { PostType } from '../../types/specs';

const OPTIONS: { value: PostType; label: string; hint: string; Icon: typeof Smartphone }[] = [
  { value: 'short_video', label: 'Short / Reel', hint: 'Vertical 9:16', Icon: Smartphone },
  { value: 'long_video', label: 'Long Video', hint: 'Horizontal 16:9', Icon: MonitorPlay },
  { value: 'image_carousel', label: 'Image / Carousel', hint: '1–20 images', Icon: Images },
];

export function PostTypePicker() {
  const postType = useStudioStore((s) => s.postType);
  const setPostType = useStudioStore((s) => s.setPostType);

  return (
    <section className="card h-full p-5" aria-labelledby="post-type-title">
      <h2 id="post-type-title" className="card-title mb-1 flex items-center gap-2.5">
        <span className="step-num">1</span> Choose post type
      </h2>
      <p className="mb-4 text-xs text-muted">Auto-detected when you upload a file.</p>

      <div role="radiogroup" aria-label="Post type" className="grid grid-cols-3 gap-2.5">
        {OPTIONS.map(({ value, label, hint, Icon }) => {
          const active = postType === value;
          return (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => setPostType(value)}
              className={`relative flex flex-col items-center rounded-2xl border px-2 py-4 text-center transition ${
                active
                  ? 'border-indigo-400 bg-gradient-to-b from-indigo-50 to-fuchsia-50 shadow-[0_8px_24px_-12px_rgba(124,92,255,0.6)]'
                  : 'border-indigo-100 bg-white/70 hover:border-indigo-300 hover:bg-white'
              }`}
            >
              {active && (
                <span className="absolute right-2 top-2 flex h-4.5 w-4.5 items-center justify-center rounded-full bg-indigo-500 text-white">
                  <Check size={11} strokeWidth={3} />
                </span>
              )}
              <span
                className={`mb-2 flex h-11 w-11 items-center justify-center rounded-xl ${
                  active
                    ? 'bg-gradient-to-br from-indigo-500 to-fuchsia-500 text-white'
                    : 'bg-indigo-50 text-indigo-500'
                }`}
              >
                <Icon size={22} />
              </span>
              <span className="text-xs font-bold leading-tight text-ink">{label}</span>
              <span className="mt-0.5 text-[10px] text-muted">{hint}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export default PostTypePicker;
