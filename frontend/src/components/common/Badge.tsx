import type { ReactNode } from 'react';

export type BadgeTone = 'neutral' | 'positive' | 'negative' | 'warning' | 'accent' | 'violet';

export function Badge({ children, title }: { children: ReactNode; title?: string }) {
  return <span title={title}>{children}</span>;
}
