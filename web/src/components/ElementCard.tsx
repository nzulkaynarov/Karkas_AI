import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ISSUE_STATUS_LABEL, isActiveIssue } from "@/components/issues";
import { ProposalForm, openingKind, provenanceLabel } from "@/components/proposals";
import { Button, Sheet } from "@/components/ui";
import { hasRole, useAuth } from "@/lib/auth";
import { useRoomLabel } from "@/lib/rooms";
import type { EhOpeningItem, IssueSummary } from "@/types/api";

/** Element card: dimensions with their source, issues on the element, and next actions. */
export function ElementCard({
  record,
  issues,
  onClose,
  onNewIssue,
}: {
  record: EhOpeningItem | null;
  issues: IssueSummary[];
  onClose: () => void;
  onNewIssue: (record: EhOpeningItem) => void;
}) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [proposing, setProposing] = useState(false);
  const roomLabel = useRoomLabel();
  if (!record) return null;

  const canWrite = hasRole(user, "foreman");
  const elementIssues = issues.filter((i) => i.location.element_mark === record.mark);
  const active = elementIssues.filter(isActiveIssue);
  const rooms = record.room_nums.map(roomLabel).join(" · ");

  function close() {
    setProposing(false);
    onClose();
  }

  return (
    <Sheet open onClose={close} title={`${openingKind(record)} ${record.mark}`} subtitle={rooms}>
      <div className="space-y-6">
        <dl className="grid grid-cols-2 gap-3">
          <div className="rounded-lg bg-stone-50 p-3">
            <dt className="text-xs font-semibold text-stone-600">Ширина × высота</dt>
            <dd className="text-lg font-bold text-stone-900">
              {Math.round(record.width_mm)} × {Math.round(record.height_mm)} мм
            </dd>
          </div>
          <div className="rounded-lg bg-stone-50 p-3">
            <dt className="text-xs font-semibold text-stone-600">Низ от пола</dt>
            <dd className="text-lg font-bold text-stone-900">{Math.round(record.sill_mm)} мм</dd>
          </div>
          <div className="col-span-2 rounded-lg bg-stone-50 p-3">
            <dt className="text-xs font-semibold text-stone-600">Откуда размеры</dt>
            <dd className="font-semibold text-stone-900">{provenanceLabel(record.status)}</dd>
            {(record.source || record.note) && (
              <dd className="mt-1 text-sm text-stone-600">
                {[record.source, record.note].filter(Boolean).join(" · ")}
              </dd>
            )}
          </div>
        </dl>

        <section className="space-y-2" aria-label="Замечания по элементу">
          <h3 className="text-sm font-bold uppercase tracking-wide text-stone-600">
            Замечания по элементу
          </h3>
          {elementIssues.length === 0 ? (
            <p className="text-sm text-stone-600">Замечаний нет.</p>
          ) : (
            <ul className="divide-y divide-stone-200 rounded-lg border border-stone-200">
              {elementIssues.map((issue) => (
                <li key={issue.id}>
                  <Link
                    to={`/issues/${issue.id}`}
                    className="flex min-h-[44px] flex-wrap items-center justify-between gap-2 px-3 py-2 hover:bg-stone-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-slate-900"
                  >
                    <span className="font-medium text-stone-900">
                      {issue.number} {issue.title}
                    </span>
                    <span className="text-sm text-stone-600">{ISSUE_STATUS_LABEL[issue.status]}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        {canWrite &&
          (proposing ? (
            <section className="space-y-3 rounded-xl border border-stone-200 p-4" aria-label="Предложить изменение">
              <h3 className="text-base font-bold text-stone-900">Предложить изменение</h3>
              <ProposalForm
                record={record}
                elementIssues={active}
                onCancel={() => setProposing(false)}
                onDone={(issueId) => {
                  close();
                  navigate(`/issues/${issueId}`);
                }}
              />
            </section>
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button className="min-h-[44px]" onClick={() => setProposing(true)}>
                Предложить изменение
              </Button>
              <Button
                variant="outline"
                className="min-h-[44px]"
                onClick={() => {
                  close();
                  onNewIssue(record);
                }}
              >
                Оставить замечание
              </Button>
            </div>
          ))}
      </div>
    </Sheet>
  );
}
