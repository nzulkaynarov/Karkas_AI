import { clsx, type ClassValue } from "clsx";
import { Loader2, X } from "lucide-react";
import * as React from "react";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "secondary" | "outline" | "destructive" | "success" | "ghost";
  size?: "default" | "sm" | "lg";
  loading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "default", size = "default", loading, disabled, children, ...props }, ref) => {
    const variants: Record<NonNullable<ButtonProps["variant"]>, string> = {
      default: "bg-slate-900 text-white hover:bg-slate-800 shadow-xs",
      secondary: "bg-stone-100 text-stone-900 hover:bg-stone-200 border border-stone-200",
      outline: "border border-stone-300 bg-white text-stone-900 hover:bg-stone-50",
      destructive: "bg-red-600 text-white hover:bg-red-700 shadow-xs",
      success: "bg-emerald-700 text-white hover:bg-emerald-800 shadow-xs",
      ghost: "text-stone-700 hover:bg-stone-100",
    };
    const sizes: Record<NonNullable<ButtonProps["size"]>, string> = {
      default: "min-h-[44px] px-4 py-2 text-sm",
      sm: "min-h-[36px] px-3 py-1.5 text-xs",
      lg: "min-h-[48px] px-6 py-3 text-base",
    };

    return (
      <button
        ref={ref}
        disabled={disabled || loading}
        className={cn(
          "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900 focus-visible:ring-offset-2",
          "disabled:pointer-events-none disabled:opacity-50 cursor-pointer",
          variants[variant],
          sizes[size],
          className,
        )}
        {...props}
      >
        {loading && <Loader2 className="size-4 animate-spin" />}
        {children}
      </button>
    );
  },
);
Button.displayName = "Button";

export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("rounded-xl border border-stone-200 bg-white shadow-xs", className)}
      {...props}
    />
  );
}

export function Badge({
  variant = "neutral",
  className,
  title,
  children,
}: {
  variant?: "green" | "amber" | "red" | "neutral" | "blue";
  className?: string;
  title?: string;
  children: React.ReactNode;
}) {
  const styles: Record<string, string> = {
    green: "bg-emerald-50 text-emerald-800 border-emerald-200",
    amber: "bg-amber-50 text-amber-800 border-amber-200",
    red: "bg-red-50 text-red-800 border-red-200",
    blue: "bg-sky-50 text-sky-800 border-sky-200",
    neutral: "bg-stone-100 text-stone-700 border-stone-200",
  };
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold",
        styles[variant],
        className,
      )}
    >
      {children}
    </span>
  );
}

export const Input = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, ...props }, ref) => (
  <input
    ref={ref}
    className={cn(
      "w-full min-h-[40px] rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900",
      "placeholder:text-stone-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900",
      "disabled:bg-stone-100 disabled:text-stone-500",
      className,
    )}
    {...props}
  />
));
Input.displayName = "Input";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    className={cn(
      "w-full min-h-[88px] rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900",
      "placeholder:text-stone-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-slate-900",
      className,
    )}
    {...props}
  />
));
Textarea.displayName = "Textarea";

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
    >
      <div className="w-full max-w-lg rounded-xl border border-stone-200 bg-white p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold text-stone-900">{title}</h2>
            {description && <p className="mt-1 text-sm text-stone-600">{description}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрыть"
            className="rounded-lg p-2 text-stone-500 hover:bg-stone-100 focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            <X className="size-4" />
          </button>
        </div>
        <div className="mt-4">{children}</div>
      </div>
    </div>
  );
}

export function Sheet({
  open,
  onClose,
  title,
  subtitle,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40" role="dialog" aria-modal="true">
      <div className="flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl border-l border-stone-200">
        <div className="flex items-start justify-between border-b border-stone-200 p-6">
          <div>
            <h2 className="text-xl font-semibold text-stone-900">{title}</h2>
            {subtitle && <p className="mt-1 text-sm text-stone-600">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Закрыть панель"
            className="rounded-lg p-2 text-stone-500 hover:bg-stone-100 focus-visible:ring-2 focus-visible:ring-slate-900"
          >
            <X className="size-5" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  );
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} МБ`;
}
