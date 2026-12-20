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
  onCancel,
  onConfirm,
}: {
  open: boolean;
  actionLabel: string;
  loading?: boolean;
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
      title="Изменение базовой геометрии"
      description={actionLabel}
    >
      <div className="space-y-4">
        <div className="flex gap-2.5 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
          <ShieldAlert className="mt-0.5 size-4 shrink-0" />
          <ul className="list-disc space-y-0.5 pl-4">
            <li>
              Будет пересобран <code>01_BASE_GEOMETRY/dream_home.ifc</code> — эталон для всех
              доменов D01–D05.
            </li>
            <li>Перевыпустятся черновики всех пакетов и сводная смета.</li>
            <li>При сбое пересборки производные файлы автоматически откатятся.</li>
          </ul>
        </div>
        <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-stone-200 p-3 text-xs text-stone-800">
          <input
            type="checkbox"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
            className="mt-0.5 size-4"
          />
          <span>
            Я, как ГИП, подтверждаю изменение базовой геометрии (Base Geometry Lock).
          </span>
        </label>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onCancel}>
            Отмена
          </Button>
          <Button variant="success" disabled={!checked} loading={loading} onClick={onConfirm}>
            Подтвердить и пересобрать
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
