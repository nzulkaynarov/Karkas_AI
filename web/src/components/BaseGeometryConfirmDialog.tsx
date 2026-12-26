import { ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";

import { Button, Dialog } from "@/components/ui";

/**
 * Poka-Yoke confirmation for actions that rewrite 01_BASE_GEOMETRY (Base Geometry Lock).
 * The server refuses such actions (HTTP 428) unless the request carries this confirmation.
 */
export function BaseGeometryConfirmDialog({
  open,
  actionLabel,
  loading = false,
  title = "Изменение обмеров дома",
  points = [
    "Нельзя отменить: пересоберётся модель дома, от неё считаются все разделы.",
    "Выйдут новые черновики всех пакетов и сводная смета.",
  ],
  consent = "Я, как ГИП, подтверждаю изменение обмеров дома.",
  onCancel,
  onConfirm,
}: {
  open: boolean;
  actionLabel: string;
  loading?: boolean;
  /** For an edit that leaves the house alone: what changes instead, in the same three places. */
  title?: string;
  points?: string[];
  consent?: string;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const [checked, setChecked] = useState(false);

  useEffect(() => {
    if (!open) setChecked(false);
  }, [open]);

  return (
    <Dialog
      open={open}
      onClose={onCancel}
      title={title}
      description={actionLabel}
    >
      <div className="space-y-4">
        <div className="flex gap-3 rounded-md border border-attention-tint bg-attention-tint p-3 text-caption text-attention-ink">
          <ShieldAlert className="mt-1 size-4 shrink-0" />
          <ul className="list-disc space-y-1 pl-4">
            {points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </div>
        <label className="flex cursor-pointer items-start gap-3 rounded-md border border-line p-3 text-caption text-ink">
          <input
            type="checkbox"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
            className="mt-1 size-4"
          />
          <span>{consent}</span>
        </label>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel}>
            Отмена
          </Button>
          <Button variant="primary" disabled={!checked} loading={loading} onClick={onConfirm}>
            Подтвердить и пересобрать
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
