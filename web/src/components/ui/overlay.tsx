import { X } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import * as React from "react";

import { cn } from "@/lib/utils";

interface OverlayProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  className?: string;
}

const scrim = "fixed inset-0 z-50 bg-scrim";
const closeBtn =
  "inline-flex size-control shrink-0 cursor-pointer items-center justify-center rounded-md text-ink-2 hover:bg-sunken focus-visible:outline-2 focus-visible:outline-brand";

/** Dialog: only to confirm what cannot be undone. */
export function Dialog({ open, onClose, title, description, children, className }: OverlayProps) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className={scrim} />
        <DialogPrimitive.Content
          className={cn(
            "fixed top-1/2 left-1/2 z-50 flex max-h-[90dvh] w-[calc(100%-var(--spacing)*8)] max-w-reading -translate-x-1/2 -translate-y-1/2 flex-col gap-4 overflow-y-auto rounded-lg border border-line bg-surface p-6 shadow-overlay",
            className,
          )}
        >
          <div className="flex items-start gap-4">
            <div className="min-w-0 flex-1">
              <DialogPrimitive.Title className="text-h2 text-ink">{title}</DialogPrimitive.Title>
              {description ? (
                <DialogPrimitive.Description className="mt-1 text-body-sm text-ink-2">
                  {description}
                </DialogPrimitive.Description>
              ) : (
                <DialogPrimitive.Description className="sr-only">{title}</DialogPrimitive.Description>
              )}
            </div>
            <DialogPrimitive.Close className={closeBtn} aria-label="Закрыть">
              <X className="size-5" aria-hidden="true" />
            </DialogPrimitive.Close>
          </div>
          <div>{children}</div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/** Side sheet (480px): create or change a record without leaving the page. */
export function Sheet({
  open,
  onClose,
  title,
  description,
  subtitle,
  children,
  className,
}: OverlayProps & { subtitle?: string }) {
  const sub = description ?? subtitle;
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className={scrim} />
        <DialogPrimitive.Content
          className={cn(
            "fixed inset-y-0 right-0 z-50 flex h-full w-full max-w-sheet flex-col border-l border-line bg-surface shadow-overlay",
            className,
          )}
        >
          <div className="flex items-start gap-4 border-b border-line px-6 py-4">
            <div className="min-w-0 flex-1">
              <DialogPrimitive.Title className="text-h2 text-ink">{title}</DialogPrimitive.Title>
              <DialogPrimitive.Description
                className={sub ? "mt-1 text-body-sm text-ink-2" : "sr-only"}
              >
                {sub ?? title}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close className={closeBtn} aria-label="Закрыть панель">
              <X className="size-5" aria-hidden="true" />
            </DialogPrimitive.Close>
          </div>
          <div className="flex-1 overflow-y-auto p-6">{children}</div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
