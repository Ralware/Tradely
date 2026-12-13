import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { cn } from '../../utils/format';
import { Icon } from './Icon';
import type { IconName } from './Icon';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';
type Size = 'sm' | 'md';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: IconName;
  children?: ReactNode;
}

const variants: Record<Variant, string> = {
  primary:
    'border border-terminal-accent bg-terminal-accent text-terminal-accentInk hover:bg-terminal-accentHover',
  secondary:
    'border border-terminal-borderStrong bg-terminal-surface text-terminal-text hover:border-terminal-borderActive hover:bg-terminal-hover',
  ghost:
    'border border-transparent text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text',
  danger:
    'border border-terminal-negativeBorder bg-terminal-surface text-terminal-red hover:border-terminal-red hover:bg-terminal-hover',
};

const sizes: Record<Size, string> = {
  sm: 'h-7 px-2.5 text-2xs gap-1',
  md: 'h-8 px-3 text-xs gap-1.5',
};

export function Button({
  variant = 'secondary',
  size = 'sm',
  loading,
  icon,
  children,
  className,
  disabled,
  ...rest
}: ButtonProps) {
  const iconSize = size === 'sm' ? 12 : 14;
  return (
    <button
      type="button"
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        'interaction-surface inline-flex items-center justify-center whitespace-nowrap rounded-control font-semibold disabled:cursor-not-allowed',
        variants[variant],
        sizes[size],
        className,
      )}
      {...rest}
    >
      {loading ? (
        <span className="button-spinner inline-block shrink-0" style={{ width: iconSize, height: iconSize }} aria-hidden="true" />
      ) : icon ? (
        <Icon name={icon} size={iconSize} />
      ) : loading === false ? <span className="shrink-0" style={{ width: iconSize }} aria-hidden="true" /> : null}
      {children}
    </button>
  );
}
