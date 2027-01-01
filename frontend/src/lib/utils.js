import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

/**
 * shadcn/ui standard helper: merge conditional class names and dedupe
 * Tailwind utility conflicts (the latter wins).
 */
export function cn(...inputs) {
  return twMerge(clsx(inputs));
}

/**
 * scrollIntoView behavior that respects prefers-reduced-motion. An explicit
 * JS behavior:'smooth' animates regardless of any CSS `scroll-behavior`
 * override, so the check must happen at the call site.
 */
export function scrollBehavior() {
  try {
    return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
  } catch {
    return 'auto';
  }
}
