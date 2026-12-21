// The two layouts of the design code: «Рабочее место» (rail + top bar + content up to 1200px)
// and «Кабинет» (light header with the mark, one 720px column, one main action).
import { Menu, Sparkles, type LucideIcon } from "lucide-react";
import * as React from "react";
import { NavLink } from "react-router-dom";

import mark from "@/assets/karkas-mark.svg";
import { AI_NAME, Avatar } from "@/components/ui";
import { useIsPhone } from "@/lib/useIsPhone";
import { cn } from "@/lib/utils";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Records where the move is yours. */
  count?: number;
}

export function Mark({ className }: { className?: string }) {
  return <img src={mark} alt="" aria-hidden="true" className={cn("size-8", className)} />;
}

function TurnCount({ count }: { count: number }) {
  return (
    <span
      aria-label={`ваш ход: ${count}`}
      className="inline-flex min-w-6 items-center justify-center rounded-full bg-attention px-2 text-caption font-semibold text-ink"
    >
      {count}
    </span>
  );
}

function RailLink({ item }: { item: NavItem }) {
  const Icon = item.icon;
  return (
    <NavLink
      to={item.to}
      end={item.to === "/"}
      className={({ isActive }) =>
        cn(
          "flex h-control items-center gap-3 rounded-md px-3 text-label",
          "focus-visible:outline-2 focus-visible:outline-on-brand",
          isActive ? "bg-brand text-on-brand" : "text-on-deep-2 hover:bg-brand-strong hover:text-on-brand",
        )
      }
    >
      <Icon className="size-5 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate">{item.label}</span>
      {item.count ? <TurnCount count={item.count} /> : null}
    </NavLink>
  );
}

export interface WorkspaceLayoutProps {
  /** Object code and name shown above its sections, e.g. KRK-001 · Янгибазар. */
  object?: { code: string; name: string };
  /** Sections of the object, in the fixed order; only those open to the participant. */
  sections: NavItem[];
  /** The AI lead engineer's block: link and how many proposals wait for approval. */
  ai?: { to: string; waiting?: number };
  /** Top-level items above the object (my work, objects). */
  top?: NavItem[];
  user?: { name: string; role: string };
  /** «Поручить ИИ-ГИП или спросить»: opens the assistant sheet. */
  onAsk?: () => void;
  /** Right side of the top bar: running job, sign-out. */
  actions?: React.ReactNode;
  /** Four main sections for the phone's bottom bar; the rest go under «Ещё». */
  phoneMain?: NavItem[];
  banner?: React.ReactNode;
  children: React.ReactNode;
}

export function WorkspaceLayout({
  object,
  sections,
  ai,
  top = [],
  user,
  onAsk,
  actions,
  phoneMain,
  banner,
  children,
}: WorkspaceLayoutProps) {
  const phone = useIsPhone();
  const [moreOpen, setMoreOpen] = React.useState(false);
  const main = (phoneMain ?? sections).slice(0, 4);
  const rest = [...top, ...sections].filter((s) => !main.some((m) => m.to === s.to));

  const rail = (
    <nav aria-label="Разделы" className="flex h-full flex-col gap-1 overflow-y-auto p-4">
      <div className="mb-4 flex items-center gap-3 px-1">
        <Mark />
        <span className="text-h3 text-on-brand">Каркас</span>
      </div>
      {ai && (
        <NavLink
          to={ai.to}
          className={({ isActive }) =>
            cn(
              "mb-3 flex items-center gap-3 rounded-md border border-brand p-3",
              "focus-visible:outline-2 focus-visible:outline-on-brand",
              isActive ? "bg-brand" : "hover:bg-brand-strong",
            )
          }
        >
          <Avatar name={AI_NAME} size="sm" />
          <span className="min-w-0 flex-1">
            <span className="block text-label text-on-brand">{AI_NAME}</span>
            <span className="block text-caption text-on-deep-2">
              {ai.waiting ? `Ждут утверждения: ${ai.waiting}` : "Поручения и предложения"}
            </span>
          </span>
        </NavLink>
      )}
      {top.map((item) => (
        <RailLink key={item.to} item={item} />
      ))}
      {object && (
        <div className="mt-4 mb-1 px-3">
          <div className="font-mono text-data text-on-brand">{object.code}</div>
          <div className="truncate text-caption text-on-deep-2">{object.name}</div>
        </div>
      )}
      {sections.map((item) => (
        <RailLink key={item.to} item={item} />
      ))}
      {user && (
        <div className="mt-auto flex items-center gap-3 border-t border-brand px-1 pt-4">
          <Avatar name={user.name} size="sm" />
          <div className="min-w-0">
            <div className="truncate text-label text-on-brand">{user.name}</div>
            <div className="truncate text-caption text-on-deep-2">{user.role}</div>
          </div>
        </div>
      )}
    </nav>
  );

  return (
    <div className="min-h-dvh bg-ground text-ink md:grid md:grid-cols-[var(--spacing-rail)_minmax(0,1fr)]">
      {!phone && <aside className="sticky top-0 h-dvh bg-brand-deep">{rail}</aside>}
      <div className="flex min-w-0 flex-col">
        <header className="sticky top-0 z-30 border-b border-line bg-surface">
          <div className="flex items-center gap-3 px-4 py-2 md:px-8">
            {phone && <Mark />}
            {onAsk ? (
            <button
              type="button"
              onClick={onAsk}
              className="flex h-control min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-md border border-line-strong bg-surface px-3 text-left text-body text-ink-3 hover:bg-sunken focus-visible:outline-2 focus-visible:outline-brand md:max-w-reading"
            >
              <Sparkles className="size-5 shrink-0 text-brand" aria-hidden="true" />
              <span className="truncate">Поручить {AI_NAME} или спросить</span>
            </button>
            ) : (
              <div className="flex-1" />
            )}
            <div className="flex shrink-0 items-center gap-2">{actions}</div>
          </div>
          {banner}
        </header>
        <main className="mx-auto w-full max-w-content min-w-0 flex-1 px-4 pt-6 pb-28 md:px-8 md:pb-8">
          {children}
        </main>
      </div>
      {phone && (
        <>
          <nav
            aria-label="Разделы"
            className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)]"
          >
            {main.map(({ to, label, icon: Icon, count }) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  cn(
                    "relative flex min-h-14 flex-col items-center justify-center gap-1 text-caption",
                    isActive ? "text-brand" : "text-ink-2",
                  )
                }
              >
                <Icon className="size-5" aria-hidden="true" />
                <span className="max-w-full truncate px-1">{label}</span>
                {count ? (
                  <span className="absolute top-1 left-1/2 ml-2">
                    <TurnCount count={count} />
                  </span>
                ) : null}
              </NavLink>
            ))}
            <button
              type="button"
              onClick={() => setMoreOpen((v) => !v)}
              aria-expanded={moreOpen}
              className="flex min-h-14 cursor-pointer flex-col items-center justify-center gap-1 text-caption text-ink-2"
            >
              <Menu className="size-5" aria-hidden="true" />
              Ещё
            </button>
          </nav>
          {moreOpen && (
            <div className="fixed inset-x-0 bottom-14 z-30 border-t border-line bg-surface p-4 shadow-overlay">
              <div className="grid gap-1" onClick={() => setMoreOpen(false)}>
                {ai && (
                  <NavLink to={ai.to} className="flex h-control items-center gap-3 rounded-md px-3 text-label text-ink hover:bg-sunken">
                    <Avatar name={AI_NAME} size="sm" />
                    {AI_NAME}
                  </NavLink>
                )}
                {rest.map(({ to, label, icon: Icon, count }) => (
                  <NavLink
                    key={to}
                    to={to}
                    className="flex h-control items-center gap-3 rounded-md px-3 text-label text-ink hover:bg-sunken"
                  >
                    <Icon className="size-5 text-ink-2" aria-hidden="true" />
                    <span className="flex-1">{label}</span>
                    {count ? <TurnCount count={count} /> : null}
                  </NavLink>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** Page head of «Рабочее место»: the section's title, one line on what it holds, its actions. */
export function PageHeader({
  title,
  sub,
  actions,
}: {
  title: React.ReactNode;
  sub?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-center gap-3">
      <div className="min-w-0 flex-1 basis-80">
        <h1 className="text-h1 text-ink">{title}</h1>
        {sub && <p className="mt-1 text-body text-ink-2">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

/** «Кабинет»: client, contractor, sign-in, QR check. One column, one main action. */
export function CabinetLayout({
  title,
  aside,
  action,
  wide = false,
  children,
}: {
  /** Shown next to the mark: the object or the company. */
  title?: React.ReactNode;
  aside?: React.ReactNode;
  /** The one main action; pinned to the bottom on a phone. */
  action?: React.ReactNode;
  /** With a 3D model the column may widen. */
  wide?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="min-h-dvh bg-ground text-ink">
      <header className="border-b border-line bg-surface">
        <div className={cn("mx-auto flex items-center gap-3 px-4 py-3", wide ? "max-w-screen-lg" : "max-w-reading")}>
          <Mark />
          <span className="text-h3 text-ink">Каркас</span>
          {title && <span className="min-w-0 truncate text-body-sm text-ink-2">· {title}</span>}
          <span className="flex-1" />
          {aside}
        </div>
      </header>
      <main
        className={cn(
          "mx-auto flex flex-col gap-6 px-4 pt-8",
          wide ? "max-w-screen-lg" : "max-w-reading",
          action ? "pb-28 md:pb-12" : "pb-12",
        )}
      >
        {children}
        {action && (
          <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface p-4 pb-[max(var(--spacing)*4,env(safe-area-inset-bottom))] md:static md:border-0 md:bg-transparent md:p-0">
            {action}
          </div>
        )}
      </main>
    </div>
  );
}
