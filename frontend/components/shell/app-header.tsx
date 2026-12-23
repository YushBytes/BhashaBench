"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Logo } from "@/components/brand/logo";
import { cx } from "@/components/ui/primitives";

const LINKS = [
  { href: "/app", label: "My bots", current: (path: string) => !path.startsWith("/app/settings") },
  { href: "/app/settings", label: "Settings", current: (path: string) => path.startsWith("/app/settings") },
];

export function AppHeader() {
  const path = usePathname();
  return (
    <header className="border-b border-line">
      <div className="mx-auto flex h-16 w-full max-w-4xl items-center justify-between gap-4 px-5">
        <Logo href="/app" />
        <nav aria-label="Main" className="flex gap-1">
          {LINKS.map((link) => {
            const current = link.current(path);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={current ? "page" : undefined}
                className={cx(
                  "rounded-lg px-3 py-2 text-[15px] transition-colors hover:bg-bg-sunk",
                  current ? "font-medium text-text" : "text-text-3",
                )}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
