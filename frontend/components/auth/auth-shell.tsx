import { Logo } from "@/components/brand/logo";

/** The sign-in and sign-up frame. */
export function AuthShell({ title, lead, children }: { title: string; lead?: string; children: React.ReactNode }) {
  return (
    <main id="main" className="mx-auto flex min-h-dvh w-full max-w-md flex-col px-5 py-6">
      <Logo />
      <div className="flex-1 pb-12 pt-[12vh]">
        <h1 className="text-[28px] font-semibold leading-tight tracking-[-0.02em]">{title}</h1>
        {lead ? <p className="mt-1.5 text-[15px] leading-relaxed text-text-3">{lead}</p> : null}
        <div className="mt-8">{children}</div>
      </div>
    </main>
  );
}
