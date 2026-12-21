import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, FolderPlus, Sparkles, UserPlus, UserX } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { PageHeader } from "@/components/layout";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  Field,
  Input,
  Notice,
  OriginMark,
  Panel,
  Person,
  Select,
  Sheet,
  Table,
  TBody,
  TD,
  TH,
  THead,
  TR,
  cn,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { HelpLink } from "@/pages/HelpPage";
import type { TeamMember, TeamMemberRequest, TeamView } from "@/types/api";

const EMPTY: TeamMemberRequest = {
  kind: "person",
  name: "",
  contact_name: "",
  contact: "",
  works_as: "",
  sections: [],
  access: "executor",
  proxy_id: null,
  confirm_inputs: true,
  active: true,
  signs_as: "",
};
const SIGN_IN = new Set(["lead", "section", "reviewer", "executor"]);
// Only a party outside the firm signs: the client, a reviewer, or someone without access.
const SIGNER_ACCESS = new Set(["reviewer", "client", "none"]);

/** «Команда»: who works on the object, as what, in which sections and with what access. */
export function TeamPage() {
  const teamQ = useQuery({ queryKey: ["team"], queryFn: api.getTeam });
  const [editing, setEditing] = useState<TeamMember | "new" | null>(null);
  const [addingSection, setAddingSection] = useState(false);
  const view = teamQ.data;

  return (
    <>
      <PageHeader
        title="Команда"
        sub="Кто работает на объекте, в каких разделах и с каким доступом."
        actions={
          view?.can_edit ? (
            <>
              <Button
                variant="secondary"
                onClick={() => setAddingSection(true)}
              >
                <FolderPlus aria-hidden="true" />
                Добавить раздел
              </Button>
              <Button onClick={() => setEditing("new")}>
                <UserPlus aria-hidden="true" />
                Добавить участника
              </Button>
            </>
          ) : undefined
        }
      />
      {teamQ.isError && (
        <Notice tone="danger" title="Команда не загрузилась">
          {teamQ.error.message}
        </Notice>
      )}
      {!view ? (
        <p className="text-body-sm text-ink-3">Загрузка…</p>
      ) : (
        <div className="flex flex-col gap-6">
          <MembersTable view={view} onEdit={setEditing} />
          <Panel title="Разделы объекта">
            <div className="flex flex-wrap gap-2">
              {view.sections.map((s) =>
                s.members > 0 ? (
                  <Badge key={s.key} variant="neutral" icon={false}>
                    {s.name}
                  </Badge>
                ) : (
                  <Badge key={s.key} variant="attention" icon={UserX}>
                    {s.name} · никто не назначен
                  </Badge>
                ),
              )}
            </div>
            <p className="text-body-sm text-ink-2">
              Разделы пришли из шаблона объекта. Добавьте свой, если его нет.
            </p>
          </Panel>
          <HelpLink />
        </div>
      )}
      {view && editing && (
        <MemberSheet
          view={view}
          member={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
        />
      )}
      <SectionSheet
        open={addingSection}
        onClose={() => setAddingSection(false)}
      />
    </>
  );
}

function accessCell(m: TeamMember) {
  const cell = accessText(m);
  if (!m.signs_as_label) return cell;
  return (
    <span className="flex flex-wrap items-center gap-2">
      {cell}
      <OriginMark kind="signed">Подписывает: {m.signs_as_label.toLowerCase()}</OriginMark>
    </span>
  );
}

function accessText(m: TeamMember) {
  if (m.source === "ai")
    return (
      <Badge variant="info" icon={Sparkles}>
        {m.access_label}
      </Badge>
    );
  if (m.access === "none")
    return (
      <OriginMark kind="proxy">Без доступа · ведёт {m.proxy_name}</OriginMark>
    );
  if (m.access === "client")
    return (
      <OriginMark kind="proxy">
        Заказчик · подписи вносит {m.proxy_name ?? "тот, кто ведёт объект"}
      </OriginMark>
    );
  if (m.source === "server") return m.access_label;
  const state = m.signed_in
    ? "в портале"
    : m.invite_until
      ? `ссылка до ${formatDay(m.invite_until)}`
      : "ещё не входил";
  return (
    <span>
      {m.access_label} <span className="text-ink-2">· {state}</span>
    </span>
  );
}

/** Columns shown from 1366 px on, and what replaces them below (plan Ш4). */
const WIDE = "hidden wide:table-cell";
const NARROW = "wide:hidden";

function contact(m: TeamMember): string | undefined {
  return m.kind === "company" && m.contact_name ? `контакт ${m.contact_name}` : undefined;
}

function MembersTable({
  view,
  onEdit,
}: {
  view: TeamView;
  onEdit: (m: TeamMember) => void;
}) {
  const { user } = useAuth();
  const rows = [...view.members].sort(
    (a, b) => Number(b.active) - Number(a.active),
  );
  return (
    <>
      {/* On a phone: one card per participant instead of a wide table. */}
      <ul className="flex flex-col gap-3 md:hidden" aria-label="Участники">
        {rows.map((m) => (
          <li
            key={m.party}
            className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4"
          >
            <Person
              name={m.name}
              role={[m.works_as, m.section_names.join(", ")]
                .filter(Boolean)
                .join(" · ")}
              right={action(m)}
            />
            <div className="text-body-sm">{accessCell(m)}</div>
          </li>
        ))}
      </ul>
      <div className="hidden md:block">
        {/* Narrower than 1366 px (19″ and 13″ screens, plan Ш4): what a person does goes
            under their name and the count of tasks goes away, so the table needs no scrolling. */}
        <Table className="min-w-160">
          <THead>
            <TR>
              <TH>Участник</TH>
              <TH className={WIDE}>Кем работает на объекте</TH>
              <TH>Разделы</TH>
              <TH>Доступ</TH>
              <TH className={cn(WIDE, "text-right")}>Заданий</TH>
              <TH>
                <span className="sr-only">Действия</span>
              </TH>
            </TR>
          </THead>
          <TBody>
            {rows.map((m) => (
              <TR
                key={m.party}
                data-inactive={!m.active || undefined}
                className={m.active ? undefined : "text-ink-2"}
              >
                <TD className="min-w-56">
                  <Person
                    name={m.name}
                    role={
                      <>
                        <span className={NARROW}>
                          {[m.works_as, contact(m)].filter(Boolean).join(" · ")}
                        </span>
                        <span className="hidden wide:inline">{contact(m)}</span>
                      </>
                    }
                  />
                  {!m.active && (
                    <Badge variant="neutral" className={cn(NARROW, "mt-2")}>
                      Убран из объекта
                    </Badge>
                  )}
                </TD>
                <TD className={WIDE}>
                  {m.works_as}
                  {!m.active && (
                    <Badge variant="neutral" className="ml-2">
                      Убран из объекта
                    </Badge>
                  )}
                </TD>
                <TD>{m.section_names.join(", ") || "—"}</TD>
                <TD>{accessCell(m)}</TD>
                <TD className={cn(WIDE, "text-right font-mono")}>
                  {m.access === "client" ? "" : m.open_tasks}
                </TD>
                <TD className="text-right">{action(m)}</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      </div>
    </>
  );

  function action(m: TeamMember) {
    // The proxy (or the one who leads the object) enters for a participant without access.
    const enter =
      m.access === "none" &&
      m.active &&
      m.open_task_id &&
      (view.can_edit || user?.party === `member:${m.proxy_id}`) ? (
        <Button asChild variant="secondary" size="sm">
          <Link to={`/tasks/${m.open_task_id}?enter=1`}>Внести за участника</Link>
        </Button>
      ) : null;
    if (m.source === "ai")
      return (
        <Button asChild variant="quiet" size="sm">
          <Link to="/ai">Поручения</Link>
        </Button>
      );
    if (view.can_edit && m.source === "team")
      return (
        <div className="flex flex-wrap justify-end gap-2">
          {enter}
          <Button variant="quiet" size="sm" onClick={() => onEdit(m)}>
            Изменить
          </Button>
        </div>
      );
    return enter;
  }
}

function MemberSheet({
  view,
  member,
  onClose,
}: {
  view: TeamView;
  member: TeamMember | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [form, setForm] = useState<TeamMemberRequest>(
    member
      ? {
          kind: member.kind,
          name: member.name,
          contact_name: member.contact_name,
          contact: member.contact,
          works_as: member.works_as,
          sections: member.sections,
          access: member.access,
          proxy_id: member.proxy_id,
          confirm_inputs: member.confirm_inputs,
          active: member.active,
          signs_as: member.signs_as ?? "",
        }
      : EMPTY,
  );
  const set = (patch: Partial<TeamMemberRequest>) =>
    setForm((f) => ({ ...f, ...patch }));
  const saveM = useMutation({
    mutationFn: () => {
      // A member of the firm never signs for an outside party.
      const payload = SIGNER_ACCESS.has(form.access) ? form : { ...form, signs_as: "" };
      return member?.id
        ? api.updateTeamMember(member.id, payload)
        : api.addTeamMember(payload);
    },
    onSuccess: (next) => {
      qc.setQueryData(["team"], next);
      void qc.invalidateQueries({ queryKey: ["issue-parties"] });
      void qc.invalidateQueries({ queryKey: ["task-board"] });
      onClose();
    },
  });
  const proxies = view.members.filter(
    (m) =>
      m.source === "team" &&
      m.active &&
      SIGN_IN.has(m.access) &&
      m.id !== member?.id,
  );
  const level = view.levels.find((l) => l.key === form.access);
  const company = form.kind === "company";
  const ready = form.name.trim() && (form.access !== "none" || form.proxy_id);

  return (
    <Sheet
      open
      onClose={onClose}
      title={member ? member.name : "Добавить участника"}
      description={
        member
          ? "Кем работает, разделы и доступ"
          : "Любой специалист или компания"
      }
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready) saveM.mutate();
        }}
      >
        <Field label="Кто" htmlFor="m-kind">
          <Select
            id="m-kind"
            value={form.kind}
            onChange={(e) =>
              set({ kind: e.target.value as TeamMemberRequest["kind"] })
            }
          >
            <option value="person">Человек</option>
            <option value="company">Компания</option>
          </Select>
        </Field>
        <Field label={company ? "Название" : "Имя"} htmlFor="m-name">
          <Input
            id="m-name"
            value={form.name}
            onChange={(e) => set({ name: e.target.value })}
            required
          />
        </Field>
        <div className="flex flex-wrap items-start gap-3">
          {company && (
            <Field
              label="Контактное лицо"
              htmlFor="m-contact-name"
              className="min-w-40 flex-1"
            >
              <Input
                id="m-contact-name"
                value={form.contact_name}
                onChange={(e) => set({ contact_name: e.target.value })}
              />
            </Field>
          )}
          <Field
            label="Телефон или почта"
            htmlFor="m-contact"
            className="min-w-40 flex-1"
          >
            <Input
              id="m-contact"
              value={form.contact}
              onChange={(e) => set({ contact: e.target.value })}
            />
          </Field>
        </div>
        <Field
          label="Кем работает на объекте"
          hint="Пишется своими словами."
          htmlFor="m-works"
        >
          <Input
            id="m-works"
            value={form.works_as}
            onChange={(e) => set({ works_as: e.target.value })}
          />
        </Field>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-label text-ink">Разделы</legend>
          {view.sections.map((s) => (
            <label
              key={s.key}
              className="flex cursor-pointer items-center gap-3 text-body-sm text-ink"
            >
              <Checkbox
                checked={form.sections.includes(s.key)}
                onCheckedChange={(v) =>
                  set({
                    sections:
                      v === true
                        ? [...form.sections, s.key]
                        : form.sections.filter((k) => k !== s.key),
                  })
                }
              />
              {s.name}
            </label>
          ))}
          <p className="text-body-sm text-ink-2">
            Можно несколько. Нужного нет — добавьте раздел в объект.
          </p>
        </fieldset>
        <Field label="Доступ" hint={level?.hint} htmlFor="m-access">
          <Select
            id="m-access"
            value={form.access}
            onChange={(e) =>
              set({ access: e.target.value as TeamMemberRequest["access"] })
            }
          >
            {view.levels.map((l) => (
              <option key={l.key} value={l.key}>
                {l.label}
              </option>
            ))}
          </Select>
        </Field>
        {(form.access === "none" || form.access === "client") && (
          <Field
            label="Кто вносит за участника"
            hint={
              form.access === "client"
                ? "Пока у заказчика нет кабинета, его подписи вносит уполномоченный с подтверждением. Не выбран — вносит тот, кто ведёт объект."
                : proxies.length
                  ? "Исходные уполномоченный передаст сам, а ответ и результат внесёт от имени участника."
                  : "Сначала добавьте в команду того, кто будет вносить за участника."
            }
            htmlFor="m-proxy"
          >
            <Select
              id="m-proxy"
              value={form.proxy_id ?? ""}
              onChange={(e) =>
                set({
                  proxy_id: e.target.value ? Number(e.target.value) : null,
                })
              }
            >
              <option value="">
                {form.access === "client" ? "Тот, кто ведёт объект" : "Выберите участника"}
              </option>
              {proxies.map((p) => (
                <option key={p.party} value={p.id ?? ""}>
                  {p.name}
                  {p.works_as ? ` · ${p.works_as}` : ""}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {SIGNER_ACCESS.has(form.access) && (view.signers ?? []).length > 0 && (
          <Field
            label="Подписывает снаружи как"
            hint="Только для стороны вне фирмы: заказчика, проверяющего или участника без доступа. Работник фирмы ничего не подписывает."
            htmlFor="m-signs"
          >
            <Select
              id="m-signs"
              value={form.signs_as ?? ""}
              onChange={(e) => set({ signs_as: e.target.value })}
            >
              <option value="">Не подписывает</option>
              {(view.signers ?? []).map((s) => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
          <Checkbox
            checked={form.confirm_inputs}
            onCheckedChange={(v) => set({ confirm_inputs: v === true })}
          />
          <span>Просить подтвердить, какую версию исходных получил</span>
        </label>
        {member && (
          <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox
              checked={form.active}
              onCheckedChange={(v) => set({ active: v === true })}
            />
            <span>
              Работает на объекте (снимите, чтобы убрать из команды; история
              останется)
            </span>
          </label>
        )}
        {!member && (
          <Notice tone="info" title="Доступ можно открыть позже">
            Если участник согласится работать в портале, отправьте ему ссылку:
            вся история уже будет на месте.
          </Notice>
        )}
        {saveM.isError && (
          <Notice tone="danger" title="Не сохранено">
            {saveM.error.message}
          </Notice>
        )}
        <div className="flex flex-wrap justify-end gap-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Отмена
          </Button>
          <Button type="submit" disabled={!ready} loading={saveM.isPending}>
            {member ? "Сохранить" : "Добавить в объект"}
          </Button>
        </div>
      </form>
      {member?.id && member.active && SIGN_IN.has(member.access) && (
        <SignInBlock member={member} />
      )}
    </Sheet>
  );
}

/** The personal sign-in link: made on request, shown once, passed on by the lead engineer. */
function SignInBlock({ member }: { member: TeamMember }) {
  const qc = useQueryClient();
  const [link, setLink] = useState<{ link: string; expires_at: string } | null>(
    null,
  );
  const [copied, setCopied] = useState(false);
  const [closing, setClosing] = useState(false);
  const inviteM = useMutation({
    mutationFn: () => api.inviteMember(member.id!),
    onSuccess: (next) => {
      setLink(next);
      setCopied(false);
      void qc.invalidateQueries({ queryKey: ["team"] });
    },
  });
  const revokeM = useMutation({
    mutationFn: () => api.revokeMember(member.id!),
    onSuccess: (next) => {
      qc.setQueryData(["team"], next);
      setLink(null);
      setClosing(false);
    },
  });
  return (
    <section
      aria-label="Вход в портал"
      className="mt-6 flex flex-col gap-3 border-t border-line pt-6"
    >
      <h3 className="text-h3 text-ink">Вход в портал</h3>
      <p className="text-body-sm text-ink-2">
        {member.signed_in
          ? `Входил в портал${member.last_seen_at ? `, последний раз ${formatDay(member.last_seen_at, true)}` : ""}.`
          : member.invite_until
            ? `Ссылка отправлена, действует до ${formatDay(member.invite_until)}. Новая ссылка заменит её.`
            : "Ещё не входил. Получите ссылку и передайте её участнику."}
      </p>
      {link ? (
        <div className="flex flex-col gap-2">
          <div className="flex gap-2">
            <Input
              readOnly
              value={link.link}
              aria-label="Ссылка для входа"
              onFocus={(e) => e.currentTarget.select()}
            />
            <Button
              type="button"
              variant="secondary"
              onClick={() =>
                void navigator.clipboard
                  ?.writeText(link.link)
                  .then(() => setCopied(true))
              }
            >
              <Copy aria-hidden="true" />
              {copied ? "Скопировано" : "Скопировать"}
            </Button>
          </div>
          <p className="text-body-sm text-ink-2">
            Ссылка личная, на один вход, действует до{" "}
            {formatDay(link.expires_at)}. Передайте её только участнику.
          </p>
        </div>
      ) : (
        <div>
          <Button
            type="button"
            variant="secondary"
            loading={inviteM.isPending}
            onClick={() => inviteM.mutate()}
          >
            Получить ссылку для входа
          </Button>
        </div>
      )}
      {(member.signed_in || member.invite_until) && (
        <div>
          <Button
            type="button"
            variant="quiet"
            onClick={() => setClosing(true)}
          >
            Закрыть вход
          </Button>
        </div>
      )}
      {(inviteM.isError || revokeM.isError) && (
        <Notice tone="danger" title="Не получилось">
          {(inviteM.error ?? revokeM.error)?.message}
        </Notice>
      )}
      <Dialog
        open={closing}
        onClose={() => setClosing(false)}
        title={`Закрыть вход для ${member.name}?`}
        description="Ссылка и вход на всех устройствах перестанут действовать. Участник останется в команде, его история сохранится."
      >
        <div className="flex flex-wrap justify-end gap-3">
          <Button variant="secondary" onClick={() => setClosing(false)}>
            Отмена
          </Button>
          <Button loading={revokeM.isPending} onClick={() => revokeM.mutate()}>
            Закрыть вход
          </Button>
        </div>
      </Dialog>
    </section>
  );
}

function SectionSheet({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const addM = useMutation({
    mutationFn: () => api.addSection(name),
    onSuccess: (next) => {
      qc.setQueryData(["team"], next);
      void qc.invalidateQueries({ queryKey: ["issue-parties"] });
      setName("");
      onClose();
    },
  });
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title="Добавить раздел"
      description="Раздел появится в объекте: в команде, заданиях и замечаниях"
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) addM.mutate();
        }}
      >
        <Field
          label="Название раздела"
          hint="Например: Ландшафт, Бассейн, Слаботочные сети"
          htmlFor="section-name"
        >
          <Input
            id="section-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        {addM.isError && (
          <Notice tone="danger" title="Раздел не добавлен">
            {addM.error.message}
          </Notice>
        )}
        <div className="flex flex-wrap justify-end gap-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Отмена
          </Button>
          <Button
            type="submit"
            disabled={!name.trim()}
            loading={addM.isPending}
          >
            Добавить раздел
          </Button>
        </div>
      </form>
    </Sheet>
  );
}
