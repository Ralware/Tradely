import type { HTMLAttributes, ReactNode } from 'react';

export function Stat({
  label,
  value,
  hint,
  ...rest
}: HTMLAttributes<HTMLDivElement> & {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
}) {

  return (
    <div {...rest}>
      <span>{label}</span> {value}
      {hint ? <p>{hint}</p> : null}
    </div>
  );
}
