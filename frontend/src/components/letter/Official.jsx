import { ExternalLink } from 'lucide-react';

/** A page of the patent office, opened beside this one: what the reader wrote stays here. */
export function Official({ href, children }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="text-fg-link inline-flex items-center gap-1 underline-offset-4 hover:underline"
    >
      {children}
      <ExternalLink className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
    </a>
  );
}
