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
          <div className="rounded-md bg-sunken p-3">
            <dt className="text-caption font-semibold text-ink-2">Ширина × высота</dt>
            <dd className="text-h2 font-bold text-ink">
              {Math.round(record.width_mm)} × {Math.round(record.height_mm)} мм
            </dd>
          </div>
          <div className="rounded-md bg-sunken p-3">
            <dt className="text-caption font-semibold text-ink-2">Низ от пола</dt>
            <dd className="text-h2 font-bold text-ink">{Math.round(record.sill_mm)} мм</dd>
          </div>
          <div className="col-span-2 rounded-md bg-sunken p-3">
            <dt className="text-caption font-semibold text-ink-2">Откуда размеры</dt>
            <dd className="font-semibold text-ink">{provenanceLabel(record.status)}</dd>
            {(record.source || record.note) && (
              <dd className="mt-1 text-body-sm text-ink-2">
                {[record.source, record.note].filter(Boolean).join(" · ")}
              </dd>
            )}
          </div>
        </dl>

        <section className="space-y-2" aria-label="Замечания по элементу">
          <h3 className="text-body-sm font-bold uppercase tracking-wide text-ink-2">
            Замечания по элементу
          </h3>
          {elementIssues.length === 0 ? (
            <p className="text-body-sm text-ink-2">Замечаний нет.</p>
          ) : (
            <ul className="divide-y divide-line rounded-md border border-line">
              {elementIssues.map((issue) => (
                <li key={issue.id}>
                  <Link
                    to={`/issues/${issue.id}`}
                    className="flex min-h-control flex-wrap items-center justify-between gap-2 px-3 py-2 hover:bg-sunken focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand"
                  >
                    <span className="font-medium text-ink">
                      {issue.number} {issue.title}
                    </span>
                    <span className="text-body-sm text-ink-2">{ISSUE_STATUS_LABEL[issue.status]}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        {canWrite &&
          (proposing ? (
            <section className="space-y-3 rounded-lg border border-line p-4" aria-label="Предложить изменение">
              <h3 className="text-body font-bold text-ink">Предложить изменение</h3>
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
              <Button className="min-h-control" onClick={() => setProposing(true)}>
                Предложить изменение
              </Button>
              <Button
                variant="secondary"
                className="min-h-control"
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
