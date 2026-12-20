import { AiCopilotPanel } from "@/components/AiCopilotPanel";
import { AI_NAME, Sheet } from "@/components/ui";
import type { JobRecord } from "@/types/api";

/** «Поручить ИИ-ГИП или спросить» from the top bar of every page. */
export function AssistantSheet({
  open,
  onClose,
  onJobQueued,
  onDataChanged,
}: {
  open: boolean;
  onClose: () => void;
  onJobQueued: (job: JobRecord) => void;
  onDataChanged: () => void;
}) {
  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={AI_NAME}
      description="Готовит изменение и показывает «было → станет». В модель оно попадает только после вашего утверждения."
      className="[&>div:last-child]:p-0"
    >
      <AiCopilotPanel onJobQueued={onJobQueued} onDataChanged={onDataChanged} />
    </Sheet>
  );
}
