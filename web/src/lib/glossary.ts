// The design code's glossary (docs/design/glossary.json): people's words for internal codes.
import glossary from "../../../docs/design/glossary.json";

const DOMAINS: Record<string, string> = glossary.domains;
const PACKAGES: Record<string, string> = glossary.packages;

/** People's word for a domain, by its full code or its short D0N prefix. */
export function domainName(code: string): string {
  if (code in DOMAINS) return DOMAINS[code];
  const full = Object.keys(DOMAINS).find((key) => key.split("_")[0] === code);
  return full ? DOMAINS[full] : code;
}

/** People's word for a package code. */
export function packageName(pkg: string): string {
  return PACKAGES[pkg] ?? pkg;
}

/** Sections of the object for pickers: code and people's word. */
export const DOMAIN_OPTIONS: { code: string; name: string }[] = Object.entries(DOMAINS).map(
  ([code, name]) => ({ code, name }),
);

/** The object's name for headers: the passport's name up to its first bracket (plan Ш5).
 * The full name, with its parts and their codes, stays on the passport page. */
export function shortObjectName(name: string | null | undefined): string {
  if (!name) return "";
  const cut = name.indexOf(" (");
  return (cut > 0 ? name.slice(0, cut) : name).trim();
}
