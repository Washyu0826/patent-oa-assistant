import * as React from 'react';

import { cn } from '../../lib/utils';

/**
 * Status badge / chip — the single source of truth for tone→class mapping.
 *
 * Tones are semantic (DESIGN_SYSTEM §2.2), backed by the CSS tokens in
 * index.css so dark mode needs no per-tone `dark:` classes:
 *   success      → verified / clean
 *   warning      → pending / cascade risk / deadline soon
 *   error        → rejected / failed
 *   info         → neutral information
 *   brand        → brand accent (e.g. redaction on)
 *   confidential → confidential-case routing — the ONLY use of purple
 *   neutral      → default
 *
 * Every class string is static so the Tailwind scanner sees it.
 */
const STATUS_TONE = {
  /* Solid chips use text-fg-inverted: white on the deep accessible light-mode
     fills, ink on the bright HIG dark-mode fills — Apple's own pairing, and
     ≥ 4.5:1 both ways. The tone-on-tone ring vanishes into the fill. */
  success: {
    soft: 'bg-success-soft text-success ring-success/30',
    solid: 'bg-success text-fg-inverted ring-success',
    outline: 'bg-transparent text-success ring-success/40',
  },
  warning: {
    soft: 'bg-warning-soft text-warning ring-warning/30',
    solid: 'bg-warning text-fg-inverted ring-warning',
    outline: 'bg-transparent text-warning ring-warning/40',
  },
  error: {
    soft: 'bg-danger-soft text-danger ring-danger/30',
    solid: 'bg-danger text-fg-inverted ring-danger',
    outline: 'bg-transparent text-danger ring-danger/40',
  },
  info: {
    soft: 'bg-info-soft text-info ring-info/30',
    solid: 'bg-info text-fg-inverted ring-info',
    outline: 'bg-transparent text-info ring-info/40',
  },
  brand: {
    soft: 'bg-brand-soft text-brand-fg ring-brand-fg/25',
    solid: 'bg-primary text-white ring-primary-hover',
    outline: 'bg-transparent text-brand-fg ring-brand-fg/40',
  },
  confidential: {
    soft: 'bg-confidential-soft text-confidential ring-confidential/30',
    solid: 'bg-confidential text-fg-inverted ring-confidential',
    outline: 'bg-transparent text-confidential ring-confidential/40',
  },
  neutral: {
    soft: 'bg-surface-sunken text-fg-secondary ring-line',
    solid: 'bg-fg-secondary text-fg-inverted ring-fg-secondary',
    outline: 'bg-transparent text-fg-secondary ring-line-strong',
  },
};

/**
 * @param {object}  props
 * @param {keyof typeof STATUS_TONE} [props.tone='neutral']
 * @param {'soft'|'solid'|'outline'} [props.variant='soft']
 * @param {'sm'|'md'} [props.size='md']
 */
const Badge = React.forwardRef(
  ({ className, tone = 'neutral', variant = 'soft', size = 'md', ...props }, ref) => {
    const toneMap = STATUS_TONE[tone] || STATUS_TONE.neutral;
    const toneClasses = toneMap[variant] || toneMap.soft;
    return (
      <span
        ref={ref}
        className={cn(
          // Apple pill chips: soft tints carry themselves without a ring;
          // solid / outline keep the inset ring (outline IS the ring).
          'inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium',
          variant !== 'soft' && 'ring-1 ring-inset',
          size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-0.5 text-xs leading-5',
          toneClasses,
          className
        )}
        {...props}
      />
    );
  }
);
Badge.displayName = 'Badge';

// eslint-disable-next-line react-refresh/only-export-components -- tone map is shared with legacy call sites
export { Badge, STATUS_TONE };
export default Badge;
