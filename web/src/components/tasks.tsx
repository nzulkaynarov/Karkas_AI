import { Badge, Num, OriginMark, STEPS, YourTurn } from "@/components/ui";
import type { TaskSummary } from "@/types/api";

/** Where an assignment stands: «Ждёт вас» first, then its state in words. */
export function TaskStateMark({ task }: { task: TaskSummary }) {
  if (task.my_turn) return <YourTurn />;
  switch (task.state) {
    case "approved":
      return <OriginMark kind="human">Утверждено</OriginMark>;
    case "check_failed":
      return <Badge variant="danger">{task.state_label}</Badge>;
    case "inputs":
      return <Badge variant="attention">{task.state_label}</Badge>;
    default:
      return <Badge variant="info">{task.state_label}</Badge>;
  }
}

/** «4 из 6 · Результат»: the step an assignment is on. */
export function TaskStep({ step }: { step: number }) {
  const shown = Math.min(step + 1, STEPS.length);
  return (
    <span className="whitespace-nowrap text-body-sm text-ink-2">
      <Num>
        {shown} из {STEPS.length}
      </Num>{" "}
      · {step >= STEPS.length ? "пройдено" : STEPS[step]}
    </span>
  );
}
