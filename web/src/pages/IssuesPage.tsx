import { useQuery } from "@tanstack/react-query";
import { Paperclip, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import {
  IssueStatusMark,
  NewIssueSheet,
  describeLocation,
  formatWhen,
  isActiveIssue,
} from "@/components/issues";
import { PageHeader } from "@/components/layout";
import {
  Badge,
  Button,
  Field,
  Input,
  Notice,
  Select,
  TBody,
  TD,
  TH,
  THead,
  TR,
  Table,
  Tabs,
  TabsList,
  TabsTrigger,
  YourTurn,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import { DOMAIN_OPTIONS, domainName } from "@/lib/glossary";
import { useRoomLabel } from "@/lib/rooms";
import type { IssueSummary } from "@/types/api";

type Tab = "mine" | "others" | "active" | "closed";
type Kind = "all" | "proposal" | "issue";

const TABS: { key: Tab; label: string; test: (i: IssueSummary) => boolean }[] = [
  { key: "mine", label: "Ждут меня", test: (i) => isActiveIssue(i) && i.ball_is_mine },
  {
    key: "others",
    label: "Я жду других",
    test: (i) => isActiveIssue(i) && !i.ball_is_mine && i.took_part,
  },
  { key: "active", label: "Все открытые", test: isActiveIssue },
  { key: "closed", label: "Закрытые", test: (i) => !isActiveIssue(i) },
];

const EMPTY: Record<Tab, string> = {
  mine: "Сейчас ничего не ждёт вашего хода.",
  others: "Нет замечаний, где ход у других, а вы участвуете.",
  active: "Открытых замечаний нет. Новое можно поставить здесь или прямо на плане.",
  closed: "Закрытых замечаний пока нет.",
};

/** «Замечания»: questions, edits and proposals on the object; each has a place and a move. */
export function IssuesPage() {
  const navigate = useNavigate();
  const roomLabel = useRoomLabel();
  const [params, setParams] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const [domain, setDomain] = useState("all");
  const [kind, setKind] = useState<Kind>("all");
  const [query, setQuery] = useState("");
  const issuesQ = useQuery({ queryKey: ["issues"], queryFn: () => api.listIssues() });

  const all = useMemo(() => issuesQ.data ?? [], [issuesQ.data]);
  const counts = useMemo(
    () => Object.fromEntries(TABS.map((t) => [t.key, all.filter(t.test).length])) as Record<Tab, number>,
    [all],
  );
  const requested = params.get("tab") as Tab | null;
  const tab: Tab = requested && TABS.some((t) => t.key === requested)
    ? requested
    : counts.mine > 0
      ? "mine"
      : "active";
  const needle = query.trim().toLowerCase();
  const shown = all.filter(TABS.find((t) => t.key === tab)!.test).filter((issue) => {
    if (domain !== "all" && issue.origin_domain !== domain && !issue.affected_domains.includes(domain as never))
      return false;
    if (kind === "proposal" && !issue.has_proposal) return false;
    if (kind === "issue" && issue.has_proposal) return false;
    if (!needle) return true;
    const where = describeLocation(issue.location, roomLabel);
    return [issue.title, issue.number, where].some((s) => s.toLowerCase().includes(needle));
  });

  return (
    <>
      <PageHeader
        title="Замечания"
        sub="Вопросы, правки и предложения по объекту. У каждого есть место на модели и тот, чей сейчас ход."
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus aria-hidden="true" />
            Новое замечание
          </Button>
        }
      />
      <Tabs value={tab} onValueChange={(value) => setParams({ tab: value }, { replace: true })}>
        <TabsList aria-label="Замечания">
          {TABS.map((t) => (
            <TabsTrigger key={t.key} value={t.key}>
              {t.label} <span className="text-ink-3">· {counts[t.key]}</span>
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="mt-6 flex flex-col gap-6">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Раздел" htmlFor="issues-domain" className="min-w-50 flex-1">
            <Select id="issues-domain" value={domain} onChange={(e) => setDomain(e.target.value)}>
              <option value="all">Все разделы</option>
              {DOMAIN_OPTIONS.map((d) => (
                <option key={d.code} value={d.code}>
                  {d.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Вид" htmlFor="issues-kind" className="min-w-50 flex-1">
            <Select id="issues-kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
              <option value="all">Все</option>
              <option value="proposal">Предложение изменить</option>
              <option value="issue">Замечание или вопрос</option>
            </Select>
          </Field>
          <Field label="Поиск" htmlFor="issues-search" className="min-w-70 flex-2">
            <Input
              id="issues-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Марка, комната или слово"
            />
          </Field>
        </div>

        {issuesQ.isError && (
          <Notice tone="danger" title="Замечания не загрузились">
            {issuesQ.error.message}
          </Notice>
        )}
        {issuesQ.isSuccess &&
          (shown.length === 0 ? (
            <p className="text-body-sm text-ink-2">
              {needle || domain !== "all" || kind !== "all" ? "По этим условиям ничего не нашлось." : EMPTY[tab]}
            </p>
          ) : (
            <IssueTable issues={shown} roomLabel={roomLabel} />
          ))}
      </div>

      <NewIssueSheet
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(issue) => navigate(`/issues/${issue.id}`)}
      />
    </>
  );
}

function IssueTable({ issues, roomLabel }: { issues: IssueSummary[]; roomLabel: (n: number) => string }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-surface">
      <Table className="min-w-215">
        <THead>
          <TR>
            <TH className="w-16">№</TH>
            <TH>Замечание</TH>
            <TH>Где</TH>
            <TH>Раздел</TH>
            <TH>Чей ход</TH>
            <TH>Срок</TH>
            <TH>Состояние</TH>
          </TR>
        </THead>
        <TBody>
          {issues.map((issue) => (
            <TR key={issue.id}>
              <TD className="font-mono text-data text-ink-2">{issue.number.replace(/^№\s?/, "")}</TD>
              <TD>
                <Link to={`/issues/${issue.id}`} className="text-label text-brand hover:underline">
                  {issue.title}
                </Link>
                <div className="text-body-sm text-ink-2">
                  {issue.author_name} · {formatWhen(issue.created_at)}
                  {issue.comment_count > 0 && ` · сообщений: ${issue.comment_count}`}
                  {issue.attachment_count > 0 && (
                    <span className="ml-1 inline-flex items-center gap-1">
                      · <Paperclip className="size-3.5" aria-label="вложения" /> {issue.attachment_count}
                    </span>
                  )}
                </div>
              </TD>
              <TD className="text-body-sm">{describeLocation(issue.location, roomLabel)}</TD>
              <TD className="text-body-sm">{domainName(issue.origin_domain)}</TD>
              <TD className="text-body-sm">
                {!isActiveIssue(issue) ? "—" : issue.ball_is_mine ? <YourTurn /> : (issue.ball?.label ?? "—")}
              </TD>
              <TD className="text-body-sm whitespace-nowrap">
                {issue.overdue ? (
                  <Badge variant="danger">Просрочено</Badge>
                ) : issue.due_date && isActiveIssue(issue) ? (
                  formatDay(issue.due_date)
                ) : (
                  "—"
                )}
              </TD>
              <TD>
                <div className="flex flex-wrap gap-1">
                  <IssueStatusMark issue={issue} />
                  {issue.blocks_work && isActiveIssue(issue) && <Badge variant="danger">Мешает работе</Badge>}
                </div>
              </TD>
            </TR>
          ))}
        </TBody>
      </Table>
    </div>
  );
}
