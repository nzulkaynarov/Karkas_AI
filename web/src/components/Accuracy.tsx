import { useQuery } from "@tanstack/react-query";

import { cn } from "@/components/ui";
import { api } from "@/lib/api";
import type { MasterBudgetResponse } from "@/types/api";

/** «класс точности 4 · −20…+30 %»: it stands next to every sum (plan package 3.6). */
export function accuracyText(budget?: MasterBudgetResponse | null): string {
  if (!budget?.accuracy_class) return "класс точности не определён";
  return `класс точности ${budget.accuracy_class} · ${budget.accuracy_range}`;
}

/** The estimate's accuracy class, read from the budget (code decides it from the records). */
export function AccuracyNote({ className }: { className?: string }) {
  const budgetQ = useQuery({ queryKey: ["budget"], queryFn: api.getBudget });
  const budget = budgetQ.data;
  if (!budget) return null;
  return (
    <span className={cn("text-body-sm text-ink-2", className)} title={budget.accuracy_basis || undefined}>
      {accuracyText(budget)}
    </span>
  );
}
