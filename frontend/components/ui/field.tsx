/**
 * Form controls. A `Field` owns the label, the hint and the error, and wires
 * them to the control with `aria-describedby` and `aria-invalid`, so an error
 * is announced with the field it belongs to.
 */

import { Children, cloneElement, type ComponentProps, type ReactElement, type ReactNode } from "react";

import { cx } from "./primitives";

export const controlClass =
  "block h-11 w-full min-w-0 rounded-lg border border-line-strong bg-bg px-3.5 text-[16px] text-text " +
  "transition-colors placeholder:text-text-3 hover:border-text-3 " +
  "focus-visible:border-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/30 " +
  "aria-[invalid=true]:border-bad";

export function Input({ className, ...rest }: ComponentProps<"input">) {
  return <input className={cx(controlClass, className)} {...rest} />;
}

export function Textarea({ className, ...rest }: ComponentProps<"textarea">) {
  return <textarea className={cx(controlClass, "h-auto py-2.5 font-mono text-[14px] leading-relaxed", className)} {...rest} />;
}

export function Select({ className, ...rest }: ComponentProps<"select">) {
  return <select className={cx(controlClass, "text-ellipsis", className)} {...rest} />;
}

/** Prose, not code: the paste-an-example fields use `Textarea`. */
export function TextBox({ className, ...rest }: ComponentProps<"textarea">) {
  return <textarea className={cx(controlClass, "h-auto py-2.5 leading-relaxed", className)} {...rest} />;
}

/** A labelled control. Pass exactly one control as the child. */
export function Field({
  id,
  label,
  hint,
  error,
  children,
}: {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  children: ReactElement;
}) {
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="text-[15px] font-medium">
        {label}
      </label>
      <div className="mt-1.5">
        {cloneElement(Children.only(children) as ReactElement<Record<string, unknown>>, {
          id,
          "aria-describedby": [errorId, hintId].filter(Boolean).join(" ") || undefined,
          "aria-invalid": error ? true : undefined,
        })}
      </div>
      {error ? (
        <p id={errorId} className="mt-1.5 text-[14px] font-medium text-bad">
          {error}
        </p>
      ) : null}
      {hint ? (
        <p id={hintId} className="mt-1.5 text-[14px] leading-relaxed text-text-3">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

/** A radio button or a checkbox with its label. */
export function Choice({ label, ...rest }: ComponentProps<"input"> & { label: string }) {
  return (
    <label className="flex min-h-8 cursor-pointer items-center gap-2.5 text-[15px]">
      <input className="size-[18px] shrink-0" {...rest} />
      {label}
    </label>
  );
}
