import { describe, expect, it } from "vitest";

import { accuracyText } from "@/components/Accuracy";
import type { MasterBudgetResponse } from "@/types/api";

describe("accuracyText", () => {
  it("names the class and its range next to a sum, and says when there is none", () => {
    const budget = { accuracy_class: 4, accuracy_range: "−20…+30 %" } as MasterBudgetResponse;
    expect(accuracyText(budget)).toBe("класс точности 4 · −20…+30 %");
    expect(accuracyText({ ...budget, accuracy_class: null })).toBe("класс точности не определён");
    expect(accuracyText(undefined)).toBe("класс точности не определён");
  });
});
