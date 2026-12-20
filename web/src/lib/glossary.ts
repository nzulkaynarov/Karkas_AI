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
