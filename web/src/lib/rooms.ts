import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { EhSectionResponse } from "@/types/api";

/** Room names come from the model (IfcSpace.LongName, set from the project passport). */
export function roomNames(section: EhSectionResponse | undefined): Map<number, string> {
  return new Map((section?.rooms ?? []).flatMap((r) => (r.name ? [[r.num, r.name] as const] : [])));
}

export function roomLabel(num: number, names?: Map<number, string>): string {
  const name = names?.get(num);
  return name ? `${name}, пом. ${num}` : `пом. ${num}`;
}

/** `roomLabel` bound to the current plan section (shares the "eh-section" query cache). */
export function useRoomLabel(): (num: number) => string {
  const sectionQ = useQuery({ queryKey: ["eh-section"], queryFn: api.getEhSection });
  const names = roomNames(sectionQ.data);
  return (num) => roomLabel(num, names);
}
