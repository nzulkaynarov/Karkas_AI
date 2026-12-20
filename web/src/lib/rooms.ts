/** Room names of the Old House EH (пом. 1–8), as on the plan. */
export const ROOM_LABELS: Record<number, string> = {
  1: "Детская",
  2: "Ванная",
  3: "Мастер-спальня",
  4: "Холл",
  5: "Гостиная-столовая",
  6: "Котельная 28кВт",
  7: "Душевая",
  8: "Кухня",
};

export function roomLabel(num: number): string {
  const name = ROOM_LABELS[num];
  return name ? `${name}, пом. ${num}` : `пом. ${num}`;
}
