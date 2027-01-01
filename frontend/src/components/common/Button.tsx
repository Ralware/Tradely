import type { ButtonHTMLAttributes } from 'react';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  loading?: boolean;
  destructive?: boolean;
}

export function Button({ loading, destructive, disabled, children, ...props }: ButtonProps) {
  return <button type="button" data-destructive={destructive || undefined} disabled={disabled || loading} aria-busy={loading || undefined} {...props}>
    {loading && <span role="status" className="sr-only">Loading... </span>}{children ?? props['aria-label']}
  </button>;
}
