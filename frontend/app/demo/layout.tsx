import { Logo } from "@/components/brand/logo";
import { ButtonLink } from "@/components/ui/primitives";

export default function DemoLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <header className="border-b border-line">
        <div className="mx-auto flex h-16 w-full max-w-4xl items-center justify-between gap-4 px-5">
          <Logo />
          <ButtonLink href="/signup">Test your bot</ButtonLink>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-4xl px-5 pb-24 pt-10">
        <p className="mb-8 rounded-lg bg-bg-sunk px-4 py-3 text-[15px] leading-relaxed text-text-2">
          This is a recorded example, not a live test. We tested the AI chatbot of a made-up clothes shop, with four mistakes put in on purpose. Nothing here was edited.
        </p>
        {children}
      </main>
    </>
  );
}
