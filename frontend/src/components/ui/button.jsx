/* eslint-disable react-refresh/only-export-components */
import * as React from 'react';
import { Slot } from '@radix-ui/react-slot';
import { cva } from 'class-variance-authority';

import { cn } from '../../lib/utils';

// DESIGN_SYSTEM §5.1 (2026-12-21 Apple re-skin): brand radius (12px), 40px
// default height, Apple-blue primary, status tokens for destructive /
// confidential. Colours come from semantic tokens so dark mode needs no
// per-variant `dark:` pairs.
const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-brand text-sm font-medium transition-colors duration-150 disabled:pointer-events-none disabled:opacity-50 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        // `primary` and `default` are aliases so existing call sites keep working.
        // Filled variants dim slightly on press — Apple's tactile cue.
        primary: 'bg-primary text-white shadow-elev-1 hover:bg-primary-hover active:opacity-85',
        default: 'bg-primary text-white shadow-elev-1 hover:bg-primary-hover active:opacity-85',
        destructive: 'bg-danger text-white shadow-elev-1 hover:bg-danger/90 active:opacity-85',
        confidential: 'bg-confidential text-white shadow-elev-1 hover:bg-confidential/90 active:opacity-85',
        outline:
          'border border-line bg-surface-raised text-fg-secondary shadow-elev-1 hover:bg-surface-hover hover:text-fg',
        secondary: 'bg-surface-sunken text-fg hover:bg-surface-hover active:opacity-85',
        ghost: 'text-fg-secondary hover:bg-surface-hover hover:text-fg',
        // Apple convention: links are quiet until hovered, then underline.
        link: 'text-fg-link underline-offset-4 hover:underline',
      },
      size: {
        default: 'h-10 px-4',
        sm: 'h-9 px-3',
        lg: 'h-11 px-6 text-base',
        xs: 'h-7 px-2.5 text-xs',
        icon: 'h-10 w-10',
        'icon-sm': 'h-8 w-8',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  }
);

const Button = React.forwardRef(({ className, variant, size, asChild = false, ...props }, ref) => {
  const Comp = asChild ? Slot : 'button';
  return <Comp className={cn(buttonVariants({ variant, size, className }))} ref={ref} {...props} />;
});
Button.displayName = 'Button';

export { Button, buttonVariants };
