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
    'bg-terminal-accent text-terminal-bg border border-terminal-accent hover:bg-terminal-accentHover disabled:opacity-60',
  secondary:
    'bg-terminal-panel text-terminal-text border border-terminal-border hover:bg-terminal-hover hover:border-terminal-borderStrong disabled:opacity-60',
  ghost:
    'bg-terminal-bg text-terminal-muted border border-transparent hover:text-terminal-text hover:bg-terminal-hover disabled:opacity-60',
  danger:
    'bg-terminal-bg text-terminal-red border border-terminal-negativeBorder hover:bg-terminal-hover hover:border-terminal-red disabled:opacity-60',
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
        'interaction-surface inline-flex items-center justify-center whitespace-nowrap rounded font-medium focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-terminal-accent focus-visible:ring-offset-2 focus-visible:ring-offset-terminal-bg disabled:cursor-not-allowed',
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
