import Link from "next/link";

/** Three signal bars in a square, and the name. */
export function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="inline-flex items-center gap-2 rounded-md text-[17px] font-semibold tracking-[-0.02em]">
      <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6 shrink-0">
        <rect width="24" height="24" rx="6" fill="#0a0a0a" />
        <rect x="6" y="9" width="2.6" height="6" rx="1.3" fill="#fafafa" />
        <rect x="10.7" y="5.5" width="2.6" height="13" rx="1.3" fill="#5b8cff" />
        <rect x="15.4" y="8" width="2.6" height="8" rx="1.3" fill="#fafafa" />
      </svg>
      BhashaBench
    </Link>
  );
}
