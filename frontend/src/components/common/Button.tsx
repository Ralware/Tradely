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
  iconSize?: number;
  children?: ReactNode;
}
const variants: Record<Variant, string> = {
  primary: 'border border-terminal-accent bg-terminal-accent text-terminal-accentInk hover:opacity-90',
  secondary: 'bg-terminal-surface2 text-terminal-text hover:bg-terminal-hover',
  ghost: 'text-terminal-muted hover:bg-terminal-hover hover:text-terminal-text',
  danger: 'bg-terminal-surface2 text-terminal-red hover:bg-terminal-hover',
};
const sizes: Record<Size, string> = {
  sm: 'h-8 gap-1.5 px-3 text-xs',
  md: 'h-8 gap-1.5 px-3 text-[13px]',
};
export function Button({
  variant = 'secondary',
  size = 'sm',
  loading,
  icon,
  iconSize = size === 'sm' ? 13 : 14,
  children,
  className,
  disabled,
  ...rest
}: ButtonProps) {
  return (
    <button
      type="button"
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        'interaction-surface inline-flex shrink-0 items-center justify-center whitespace-nowrap rounded-md font-medium disabled:cursor-not-allowed',
        variants[variant],
        sizes[size],
        className,
      )}
      {...rest}
    >
      {loading ? (
        <span className="button-spinner inline-block shrink-0" style={{ width: iconSize, height: iconSize }} aria-hidden="true" />
      ) : icon ? (
        <Icon name={icon} size={iconSize} className="shrink-0" />
      ) : loading === false ? <span className="shrink-0" style={{ width: iconSize }} aria-hidden="true" /> : null}
      {children}
    </button>
  );
}
