import { Play, Sparkles } from 'lucide-react';

/** Composer headline with a purely decorative floating "play" tile. */
export function Hero() {
  return (
    <section className="relative overflow-hidden rounded-[2rem] px-1 pb-2 pt-3 sm:px-2">
      <div className="relative z-10 max-w-xl">
        <span className="chip mb-3 bg-white/80 text-indigo-600 shadow-sm">
          <Sparkles size={13} /> AI content studio
        </span>
        <h1 className="text-3xl font-extrabold leading-[1.1] tracking-tight text-ink sm:text-4xl xl:text-[2.6rem]">
          Create. Optimize. <span className="text-gradient">Publish.</span>
        </h1>
        <p className="mt-2 text-sm text-muted sm:text-base">
          Turn one video into polished, SEO-ready posts for every platform, reviewed by you before anything goes live.
        </p>
      </div>

      <div aria-hidden className="pointer-events-none absolute -right-2 top-0 hidden h-full w-64 sm:block">
        <div className="animate-float absolute right-10 top-4 flex h-24 w-24 rotate-12 items-center justify-center rounded-[1.75rem] bg-gradient-to-br from-indigo-400 via-violet-500 to-fuchsia-500 shadow-[0_24px_50px_-12px_rgba(124,92,255,0.7)]">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-white/25 backdrop-blur">
            <Play size={26} className="ml-1 text-white" fill="currentColor" strokeWidth={0} />
          </div>
        </div>
        <div className="animate-float absolute right-44 top-4 h-7 w-7 -rotate-12 rounded-lg bg-gradient-to-br from-slate-800 to-slate-950 [animation-delay:1.2s]" />
        <div className="animate-float absolute right-2 top-28 h-5 w-5 rounded-md bg-gradient-to-br from-fuchsia-300 to-indigo-400 [animation-delay:2.4s]" />
        <div className="absolute right-36 top-24 h-3 w-3 rounded-full bg-amber-300/80" />
      </div>
    </section>
  );
}

export default Hero;
