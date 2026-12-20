import * as React from "react";

import { cn } from "@/lib/utils";

/** Card: surface with a thin line, no shadow (the design code keeps shadows for overlays). */
export function Card({ className, ...props }: React.HTMLAttributes<HTMLElement>) {
  return (
    <section
      data-slot="card"
      className={cn("min-w-0 rounded-lg border border-line bg-surface", className)}
      {...props}
    />
  );
}

/** Card with the standard 24px padding, a heading and an optional action on the right. */
export function Panel({
  title,
  meta,
  action,
  className,
  children,
}: {
  title?: React.ReactNode;
  meta?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <Card className={cn("flex flex-col gap-4 p-6", className)}>
      {(title || action) && (
        <div className="flex flex-wrap items-center gap-3">
          {title && <h2 className="text-h2 text-ink">{title}</h2>}
          {meta}
          <div className="flex-1" />
          {action}
        </div>
      )}
      {children}
    </Card>
  );
}

/** Key figure: a measured or counted value in the data face with its caption. */
export function KeyFigure({
  label,
  value,
  hint,
  className,
}: {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <span className="text-caption text-ink-3">{label}</span>
      <span className="font-mono text-data-lg text-ink">{value}</span>
      {hint && <span className="text-body-sm text-ink-2">{hint}</span>}
    </div>
  );
}

/** A measured or computed value inline: marks, sizes, versions, sums. */
export function Num({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span className={cn("font-mono text-data whitespace-nowrap", className)} {...props} />
  );
}
