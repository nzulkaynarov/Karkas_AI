import { Badge, Num, OriginMark, YourTurn, stepsOf } from "@/components/ui";
import type { TaskSummary } from "@/types/api";

/** Where an assignment stands: «Ждёт вас» first, then its state in words. */
export function TaskStateMark({ task }: { task: TaskSummary }) {
  if (task.my_turn) return <YourTurn />;
  switch (task.state) {
    case "signed":
      return <OriginMark kind="signed" />;
    case "approved":
      return <OriginMark kind="admit" />;
    case "signing":
      return <Badge variant="attention">{task.state_label}</Badge>;
    case "check_failed":
      return <Badge variant="danger">{task.state_label}</Badge>;
    case "inputs":
      return <Badge variant="attention">{task.state_label}</Badge>;
    default:
      return <Badge variant="info">{task.state_label}</Badge>;
  }
}

/** «4 из 8 · Результат»: the step an assignment is on. */
export function TaskStep({ task }: { task: Pick<TaskSummary, "step" | "steps"> }) {
  const names = stepsOf(task);
  const shown = Math.min(task.step + 1, names.length);
  return (
    <span className="whitespace-nowrap text-body-sm text-ink-2">
      <Num>
        {shown} из {names.length}
      </Num>{" "}
      · {task.step >= names.length ? "пройдено" : names[task.step]}
    </span>
  );
}
