import Image from "next/image";
import { Brand } from "./brand";
import { SceneVideo } from "./scene-video";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <main className="auth-scene relative isolate min-h-dvh overflow-hidden lg:grid lg:grid-cols-[1fr_minmax(26rem,32rem)]">
      {/* Telefón: scéna je v pozadí hore, panel ju čiastočne prekrýva. Počítač: scéna vľavo. */}
      <div className="pointer-events-none absolute inset-x-0 top-[6.75rem] -z-10 flex justify-center lg:static lg:z-0 lg:items-center lg:p-8">
        <div className="relative w-[380px] shrink-0 lg:w-full lg:max-w-4xl">
          <Image src="/media/stavba.webp" alt="" width={1400} height={1258} priority sizes="(min-width: 1024px) 60vw, 380px"
            className="h-auto w-full" />
          <SceneVideo />
        </div>
      </div>
      <div className="mx-auto flex min-h-dvh w-full max-w-md flex-col px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-5 lg:mx-0 lg:max-w-none lg:justify-center lg:px-10 lg:py-8">
        <Brand />
        <div className="glass mt-[clamp(7rem,31dvh,18rem)] rounded-[1.75rem] border border-white/40 p-5 shadow-xl sm:p-7 lg:mt-6 lg:p-8">{children}</div>
        <p className="mt-3 text-center text-xs text-slate-600">Obrázok stavby je ilustračný.</p>
      </div>
    </main>
  );
}
