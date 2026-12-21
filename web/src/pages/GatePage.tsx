import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Lock, Package, PenLine, Send, UserPen } from "lucide-react";
import * as React from "react";
import { Link, useParams } from "react-router-dom";

import { AtComputer } from "@/components/AtComputer";
import { GateList } from "@/components/gates";
import { PageHeader } from "@/components/layout";
import { RECEIVED_VIA } from "@/components/ProxyEntry";
import {
  Badge,
  Button,
  Checkbox,
  Dialog,
  Field,
  FileRow,
  Input,
  Notice,
  OriginMark,
  Panel,
  Person,
  Select,
  Sheet,
  StageBar,
  Textarea,
  formatBytes,
  formatDay,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useIsPhone } from "@/lib/useIsPhone";
import type { StageGateView, StagePackagePart, StageSigner } from "@/types/api";

const SIGNER_TONE: Record<StageSigner["state"], "ok" | "attention" | "neutral" | "danger"> = {
  no_member: "attention",
  no_package: "neutral",
  waiting: "attention",
  signed: "ok",
  returned: "danger",
};

/** «Ворота»: the conditions, the package for the outside parties and who signs it (3.3). */
const CLOSED_BEFORE_RULE = "Стадия закрыта до введения правила: пакета и подписи нет.";

export function GatePage() {
  const { stage = "" } = useParams();
  const qc = useQueryClient();
  const gateQ = useQuery({ queryKey: ["stage-gate", stage], queryFn: () => api.getStageGate(stage) });
  const [confirm, setConfirm] = React.useState(false);
  const [signing, setSigning] = React.useState<StageSigner | null>(null);
  const phone = useIsPhone();
  const onDone = (next: StageGateView) => {
    qc.setQueryData(["stage-gate", stage], next);
    void qc.invalidateQueries({ queryKey: ["object-stage"] });
    void qc.invalidateQueries({ queryKey: ["tasks"] });
    void qc.invalidateQueries({ queryKey: ["issues"] });
  };
  const sendM = useMutation({
    mutationFn: () => api.sendStagePackage(stage),
    onSuccess: (next) => {
      setConfirm(false);
      onDone(next);
    },
  });

  if (gateQ.isError) {
    return (
      <Notice tone="danger" title="Ворота не открылись">
        {gateQ.error.message}
      </Notice>
    );
  }
  const gate = gateQ.data;
  if (!gate) return <p className="text-body-sm text-ink-2">Загрузка…</p>;
  const pkg = gate.package;
  // The pilot's stages before the rule were closed by a record, without a package (decision Р16).
  const closedBeforeRule = gate.state === "done" && !pkg;
  // On a phone these steps are done at a computer (plan Ш3): one block instead of the buttons.
  const canSend = gate.can_change && gate.state === "current" && gate.can_send;
  const signerAct = gate.signers.some((s) => s.can_sign || s.can_enter || s.can_stand_in);
  const parts = gate.state === "current" && (!pkg || pkg.stale || pkg.status !== "sent") ? gate.parts : (pkg?.parts ?? gate.parts);

  return (
    <>
      <nav aria-label="Путь" className="mb-2 text-body-sm text-ink-2">
        <Link to="/overview" className="hover:underline">
          Обзор
        </Link>{" "}
        / Ворота {gate.number}
      </nav>
      <PageHeader
        title={`Ворота ${gate.number}: итог стадии «${gate.stage_name}»`}
        sub="Стадия закрывается, когда условия выполнены и итог подписан снаружи."
        actions={
          !phone &&
          gate.can_change &&
          gate.state === "current" && (
            <Button disabled={!gate.can_send} onClick={() => setConfirm(true)}>
              {gate.can_send ? <Send aria-hidden="true" /> : <Lock aria-hidden="true" />}
              {pkg && pkg.status !== "signed" ? "Отправить новую версию пакета" : "Отправить пакет на подпись"}
            </Button>
          )
        }
      />
      {canSend ? (
        <AtComputer
          what="Отправка пакета"
          why="Отправка замораживает версию пакета: проверьте его на большом экране."
        />
      ) : (
        signerAct && (
          <AtComputer
            what="Решение по итогу стадии"
            why="Подпись относится к замороженной версии пакета: проверьте его на большом экране."
          />
        )
      )}
      <div className="mb-6 rounded-lg border border-line bg-surface p-5">
        <StageBar current={gate.number + (gate.state === "done" ? 1 : 0)} names={gate.stages.map((s) => s.name)} start={0} />
      </div>
      {pkg?.stale && (
        <Notice tone="attention" title={`Пакет v${pkg.version} устарел: подпись к новой версии не относится`} className="mb-6">
          {pkg.stale_reasons.join("; ")}. Отправьте новую версию пакета.
        </Notice>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_calc(var(--spacing)*96)]">
        <div className="flex min-w-0 flex-col gap-6">
          {gate.state !== "done" && (
            <Panel title="Условия ворот" meta={<OriginMark kind="code">Проверяет расчёт</OriginMark>}>
              {gate.outcome && <p className="text-body-sm text-ink-2">{gate.outcome}</p>}
              <GateList gates={gate.gates} here={`/gates/${gate.stage}`} />
            </Panel>
          )}
          <Panel
            title="Пакет для проверяющих"
            meta={
              pkg ? (
                <Badge variant={pkg.stale ? "attention" : pkg.status === "signed" ? "ok" : "neutral"} icon={Package}>
                  v{pkg.version} · {pkg.status_label}
                </Badge>
              ) : undefined
            }
          >
            {parts.length === 0 ? (
              <p className="text-body-sm text-ink-2">{closedBeforeRule ? CLOSED_BEFORE_RULE : "Пакета ещё нет: стадия впереди."}</p>
            ) : (
              <div>
                {parts.map((p) => (
                  <PartRow key={p.key} part={p} />
                ))}
              </div>
            )}
            {pkg && (
              <div className="flex flex-wrap items-center gap-3">
                <Button asChild variant="secondary" size="sm">
                  <a href={pkg.inventory_url}>
                    <FileText aria-hidden="true" />
                    Опись пакета v{pkg.version}
                  </a>
                </Button>
                <span className="text-body-sm text-ink-2">
                  Отправил {pkg.sent_by} {formatDay(pkg.sent_at, true)}
                </span>
              </div>
            )}
            {gate.state !== "done" && (
              <p className="text-body-sm text-ink-2">Изменится документ после отправки — пакет станет «Устарел».</p>
            )}
          </Panel>
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Panel title="Кто подписывает снаружи" className="border-attention">
            {closedBeforeRule ? (
              <p className="text-body-sm text-ink-2">{CLOSED_BEFORE_RULE}</p>
            ) : gate.signers.length === 0 ? (
              <p className="text-body-sm text-ink-2">Итог этой стадии снаружи не подписывается.</p>
            ) : (
              <div>
                {gate.signers.map((s) => (
                  <SignerRow key={s.key} signer={s} onOpen={phone ? undefined : () => setSigning(s)} />
                ))}
              </div>
            )}
            {gate.state !== "done" && gate.signers.length > 0 && (
              <p className="text-body-sm text-ink-2">Когда решат все стороны, объект перейдёт на следующую стадию.</p>
            )}
          </Panel>
          <Panel title="Факты">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-body-sm">
              <dt className="text-ink-2">Стадия открыта</dt>
              <dd className="text-ink">{gate.opened_at ? formatDay(gate.opened_at) : "с начала объекта"}</dd>
              <dt className="text-ink-2">Следующая стадия</dt>
              <dd className="text-ink">{gate.next_name ?? "последняя"}</dd>
              {pkg && (
                <>
                  <dt className="text-ink-2">Пакет</dt>
                  <dd className="text-ink">
                    v{pkg.version} · {pkg.status_label.toLowerCase()}
                  </dd>
                </>
              )}
            </dl>
          </Panel>
        </div>
      </div>
      <Dialog
        open={confirm}
        onClose={() => setConfirm(false)}
        title={`Отправить пакет итога стадии «${gate.stage_name}» на подпись?`}
        description="Нельзя отменить: версия пакета заморозится, и подпись будет относиться к ней."
      >
        <div className="flex flex-col gap-4">
          <p className="text-body-sm text-ink-2">
            Подписывают: {gate.signers.map((s) => (s.member_name ? `${s.label.toLowerCase()} (${s.member_name})` : s.label.toLowerCase())).join(", ") || "никто"}.
          </p>
          {sendM.isError && (
            <Notice tone="danger" title="Пакет не отправлен">
              {sendM.error.message}
            </Notice>
          )}
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setConfirm(false)}>
              Отмена
            </Button>
            <Button loading={sendM.isPending} onClick={() => sendM.mutate()}>
              Отправить
            </Button>
          </div>
        </div>
      </Dialog>
      {signing && <SignSheet gate={gate} signer={signing} onClose={() => setSigning(null)} onDone={onDone} />}
    </>
  );
}

function PartRow({ part }: { part: StagePackagePart }) {
  const title = part.link ? (
    <Link to={part.link} className="text-label text-brand hover:underline">
      {part.label}
    </Link>
  ) : (
    <span className="text-label text-ink">{part.label}</span>
  );
  return (
    <div className="flex flex-wrap items-start gap-3 border-b border-line py-3 last:border-b-0">
      <div className="min-w-0 flex-1 basis-72">
        {title}
        {part.detail && <div className="text-body-sm text-ink-2">{part.detail}</div>}
        {part.files.length > 0 && (
          <div className="text-caption text-ink-3">
            {part.files.length === 1 ? "1 файл" : `файлов: ${part.files.length}`} ·{" "}
            {formatBytes(part.files.reduce((sum, f) => sum + f.size, 0))}
          </div>
        )}
      </div>
      {part.ai_draft ? (
        <OriginMark kind="ai">Черновик ИИ-ГИП</OriginMark>
      ) : (
        <Badge variant={part.ready ? "ok" : "attention"}>{part.ready ? "В пакете" : "Не готово"}</Badge>
      )}
    </div>
  );
}

function SignerRow({ signer, onOpen }: { signer: StageSigner; onOpen?: () => void }) {
  const sig = signer.signature;
  return (
    <div className="flex flex-col gap-2 border-b border-line py-3 last:border-b-0">
      <Person
        name={signer.member_name ?? signer.label}
        role={signer.member_name ? `${signer.label} · ${signer.how}` : undefined}
        right={<Badge variant={SIGNER_TONE[signer.state]}>{signer.state_label}</Badge>}
      />
      {sig && (
        <p className="text-body-sm text-ink-2">
          {sig.how} · {formatDay(sig.at, true)}
          {sig.note && <> · «{sig.note}»</>}
        </p>
      )}
      {sig?.proof.map((f) => (
        <FileRow key={f.name} name={f.name} href={f.url} meta={formatBytes(f.size)} />
      ))}
      {signer.state === "no_member" && (
        <Link to="/team" className="text-body-sm text-brand hover:underline">
          Отметить человека в «Команде»
        </Link>
      )}
      {onOpen && signer.can_stand_in && (
        <Button size="sm" variant="secondary" onClick={onOpen}>
          <UserPen aria-hidden="true" />
          Решить за сторону
        </Button>
      )}
      {onOpen && (signer.can_sign || signer.can_enter) && (
        <Button size="sm" variant={signer.can_sign ? "primary" : "secondary"} onClick={onOpen}>
          {signer.can_sign ? <PenLine aria-hidden="true" /> : <UserPen aria-hidden="true" />}
          {signer.can_sign ? "Подписать итог стадии" : "Внести решение"}
        </Button>
      )}
    </div>
  );
}

/** The decision of one outside party: signed under their own sign-in, or entered with proof. */
function SignSheet({
  gate,
  signer,
  onClose,
  onDone,
}: {
  gate: StageGateView;
  signer: StageSigner;
  onClose: () => void;
  onDone: (next: StageGateView) => void;
}) {
  const standIn = signer.can_stand_in;
  const entering = !signer.can_sign && !standIn;
  const [decision, setDecision] = React.useState<"signed" | "returned">("signed");
  const [note, setNote] = React.useState("");
  const [norm, setNorm] = React.useState("");
  const [place, setPlace] = React.useState("");
  const [due, setDue] = React.useState("");
  const [via, setVia] = React.useState("paper");
  const [on, setOn] = React.useState(() => new Date().toISOString().slice(0, 10));
  const [proof, setProof] = React.useState<File[]>([]);
  const [sure, setSure] = React.useState(false);
  const signM = useMutation({
    mutationFn: () =>
      api.signStage(gate.stage, {
        signer: signer.key,
        decision,
        note,
        ...(decision === "returned" ? { norm, place, due } : {}),
        ...(entering ? { via, on, files: proof } : {}),
      }),
    onSuccess: (next) => {
      onDone(next);
      onClose();
    },
  });
  const ready = (decision === "signed" ? sure : note.trim().length > 0) && (!entering || (proof.length > 0 && !!on));
  return (
    <Sheet
      open
      onClose={onClose}
      title={
        standIn
          ? `Решить за сторону: ${signer.label.toLowerCase()}`
          : entering
            ? `Внести решение: ${signer.label.toLowerCase()}`
            : "Подписать итог стадии"
      }
      description={`${signer.member_name ?? "Человека за стороной нет"} · пакет v${gate.package?.version ?? ""} итога стадии «${gate.stage_name}»`}
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          signM.mutate();
        }}
      >
        {standIn && (
          <p className="text-body-sm text-ink-2">
            За сторону «{signer.label}» в команде никого нет. Решение запишется на вас с пометкой «за сторону».
          </p>
        )}
        {entering && (
          <p className="text-body-sm text-ink-2">
            {signer.label} не работает в портале: решение вносит уполномоченный с тем, как и когда получено, и подтверждением.
          </p>
        )}
        <Field label="Решение" htmlFor="gate-decision">
          <Select id="gate-decision" value={decision} onChange={(e) => setDecision(e.target.value as "signed" | "returned")}>
            <option value="signed">{standIn ? "Принять итог стадии" : "Подписал итог стадии"}</option>
            <option value="returned">{standIn ? "Вернуть с замечаниями" : "Вернул с замечаниями"}</option>
          </Select>
        </Field>
        {entering && (
          <>
            <div className="flex flex-wrap gap-3">
              <Field label="Как получено" htmlFor="gate-via" className="min-w-40 flex-1">
                <Select id="gate-via" value={via} onChange={(e) => setVia(e.target.value)}>
                  {RECEIVED_VIA.map(([key, text]) => (
                    <option key={key} value={key}>
                      {text}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Когда" htmlFor="gate-on" className="min-w-40 flex-1">
                <Input id="gate-on" type="date" value={on} onChange={(e) => setOn(e.target.value)} />
              </Field>
            </div>
            <Field label="Подтверждение" hint="Скан подписанной описи, фото листа или снимок сообщения." htmlFor="gate-proof">
              <Input id="gate-proof" type="file" multiple onChange={(e) => setProof(Array.from(e.target.files ?? []))} />
            </Field>
          </>
        )}
        <Field
          label={decision === "returned" ? "Замечания" : "Комментарий"}
          hint={decision === "returned" ? "Станет замечанием; исправленный пакет придёт новой версией." : undefined}
          htmlFor="gate-note"
        >
          <Textarea id="gate-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        {decision === "returned" && (
          <div className="flex flex-wrap gap-3">
            <Field label="Норма" htmlFor="gate-norm" className="min-w-48 flex-1">
              <Input id="gate-norm" value={norm} onChange={(e) => setNorm(e.target.value)} />
            </Field>
            <Field label="Место" htmlFor="gate-place" className="min-w-48 flex-1">
              <Input id="gate-place" value={place} onChange={(e) => setPlace(e.target.value)} />
            </Field>
            <Field label="Срок устранения" htmlFor="gate-due" className="min-w-40">
              <Input id="gate-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} />
            </Field>
          </div>
        )}
        {decision === "signed" && (
          <label className="flex cursor-pointer items-start gap-3 text-body-sm text-ink">
            <Checkbox checked={sure} onCheckedChange={(v) => setSure(v === true)} />
            <span>
              {standIn
                ? `Я посмотрел пакет v${gate.package?.version ?? ""} и принимаю итог стадии за сторону «${signer.label}». Отменить нельзя.`
                : entering
                ? `${signer.member_name} подписал пакет v${gate.package?.version ?? ""}; подтверждение приложено.`
                : `Я посмотрел пакет и подписываю итог стадии, версия v${gate.package?.version ?? ""}.`}
            </span>
          </label>
        )}
        {signM.isError && (
          <Notice tone="danger" title="Решение не записано">
            {signM.error.message}
          </Notice>
        )}
        <div className="flex justify-end gap-3">
          <Button type="button" variant="secondary" onClick={onClose}>
            Отмена
          </Button>
          <Button type="submit" disabled={!ready} loading={signM.isPending}>
            {entering ? "Внести решение" : decision === "returned" ? "Вернуть" : standIn ? "Принять" : "Подписать"}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}
