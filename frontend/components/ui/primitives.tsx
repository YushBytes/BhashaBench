/**
 * The pieces every page is built from. Server-safe: no state, no effects.
 * Interactive ones live in `interactive.tsx`.
 */

import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";
import { CircleAlert } from "lucide-react";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export type ButtonTone = "primary" | "secondary" | "danger";

const TONE: Record<ButtonTone, string> = {
  primary: "bg-accent text-white hover:bg-accent-hover disabled:bg-line disabled:text-text-2",
  secondary: "border border-line-strong bg-bg text-text hover:border-text-3 hover:bg-bg-soft disabled:text-text-3",
  danger: "border border-bad/40 bg-bg text-bad hover:border-bad hover:bg-bad-soft disabled:opacity-60",
};

export function buttonClass(tone: ButtonTone = "secondary", extra?: string): string {
  return cx(
    "inline-flex h-10 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-4 text-[15px] font-medium",
    "transition-colors duration-150 disabled:cursor-not-allowed",
    TONE[tone],
    extra,
  );
}

export function Button({
  tone = "secondary",
  className,
  type = "button",
  ...rest
}: ComponentProps<"button"> & { tone?: ButtonTone }) {
  return <button type={type} className={buttonClass(tone, className)} {...rest} />;
}

export function ButtonLink({
  tone = "secondary",
  className,
  ...rest
}: ComponentProps<typeof Link> & { tone?: ButtonTone }) {
  return <Link className={buttonClass(tone, className)} {...rest} />;
}

export const linkClass = "font-medium text-accent underline decoration-accent/30 underline-offset-4 hover:decoration-accent";

/** The signed-in pages' frame: one column, one heading, its actions beside it. */
export function Page({
  title,
  lead,
  back,
  actions,
  children,
}: {
  title: ReactNode;
  lead?: ReactNode;
  back?: { href: string; label: string };
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div>
      {back ? (
        <Link href={back.href} className="mb-4 inline-block text-[14px] text-text-3 hover:text-text">
          <span aria-hidden="true">← </span>
          {back.label}
        </Link>
      ) : null}
      <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
        <div className="min-w-0">
          <h1 className="break-words text-[28px] font-semibold leading-tight tracking-[-0.02em]">{title}</h1>
          {lead ? <p className="mt-1.5 max-w-prose text-[15px] leading-relaxed text-text-3">{lead}</p> : null}
        </div>
        {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
      </header>
      <div className="mt-8">{children}</div>
    </div>
  );
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-12">
      <h2 className="text-[18px] font-semibold tracking-[-0.01em]">{title}</h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

/** Feedback under a form or an action. */
export function Notice({ tone, children }: { tone: "ok" | "bad" | "warn"; children: ReactNode }) {
  const style = {
    ok: "bg-ok-soft text-ok",
    bad: "bg-bad-soft text-bad",
    warn: "bg-warn-soft text-warn",
  }[tone];
  return (
    <p role={tone === "bad" ? "alert" : "status"} className={cx("rounded-lg px-3.5 py-2.5 text-[14px] leading-relaxed", style)}>
      {children}
    </p>
  );
}

/** A page that could not load. It never stands in with made-up content. */
export function ErrorState({ title, detail }: { title: string; detail?: ReactNode }) {
  return (
    <div role="alert" className="flex gap-3 rounded-lg bg-bad-soft px-4 py-4">
      <CircleAlert aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-bad" />
      <div className="min-w-0">
        <p className="font-semibold">{title}</p>
        {detail ? <p className="mt-0.5 break-words text-[14px] leading-relaxed text-text-2">{detail}</p> : null}
      </div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cx("bb-skeleton", className)} />;
}

/** What any signed-in page looks like while it loads. */
export function PageSkeleton() {
  return (
    <div role="status">
      <span className="sr-only">Loading</span>
      <Skeleton className="h-9 w-56" />
      <Skeleton className="mt-3 h-5 w-80 max-w-full" />
      <Skeleton className="mt-8 h-16 w-full" />
      <Skeleton className="mt-3 h-16 w-full" />
      <Skeleton className="mt-3 h-16 w-full" />
    </div>
  );
}
