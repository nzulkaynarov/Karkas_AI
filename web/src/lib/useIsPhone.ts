import { useEffect, useState } from "react";

/** Below Tailwind's `md` breakpoint the app shows the phone layout (bottom tabs, site plan). */
const PHONE_QUERY = "(max-width: 767px)";

export function useIsPhone(): boolean {
  const [phone, setPhone] = useState(
    () => typeof window !== "undefined" && Boolean(window.matchMedia?.(PHONE_QUERY).matches),
  );
  useEffect(() => {
    const mq = window.matchMedia?.(PHONE_QUERY);
    if (!mq) return;
    const onChange = () => setPhone(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return phone;
}
