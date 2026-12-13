import type { ReactNode } from 'react';
import { useNavigate, useOutletContext } from 'react-router-dom';
import type { ChartShellControls } from '../layout/AppShell';
import { MobileNavigationButton } from '../layout/WorkspaceHeader';
import { SymbolSelector } from '../instruments/SymbolSelector';
import { instrumentPath } from '../../utils/navigation';

export function PageHeader({
  title,
  subtitle,
  actions,
  meta,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  meta?: ReactNode;
}) {
  const shell = useOutletContext<ChartShellControls>();
  const navigate = useNavigate();
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-terminal-borderSoft pb-3.5">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          {shell && <MobileNavigationButton {...shell} />}
          <h1 className="text-xl font-bold leading-tight tracking-[-0.035em] text-terminal-text">{title}</h1>
        </div>
        {subtitle ? <p className="mt-1 text-xs leading-relaxed text-terminal-muted">{subtitle}</p> : null}
        {meta ? <div className="mt-1 flex flex-wrap items-center gap-1">{meta}</div> : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {actions}
        <SymbolSelector onSelect={instrument => navigate(instrumentPath(instrument))} />
      </div>
    </div>
  );
}
