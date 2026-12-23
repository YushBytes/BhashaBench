import { Logo } from "@/components/brand/logo";
import { ButtonLink } from "@/components/ui/primitives";

export default function NotFound() {
  return (
    <div className="mx-auto w-full max-w-md px-5 py-16">
      <Logo />
      <h1 className="mt-10 text-[28px] font-semibold tracking-[-0.02em]">Page not found</h1>
      <p className="mt-2 text-[15px] leading-relaxed text-text-2">It may have been removed, or your account cannot see it.</p>
      <ButtonLink tone="primary" href="/app" className="mt-6">
        Go to my bots
      </ButtonLink>
    </div>
  );
}
