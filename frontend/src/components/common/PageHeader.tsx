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
    <div className="workstation-page-header">
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          {shell && <MobileNavigationButton {...shell} />}
          <h1 className="text-lg font-semibold leading-6 text-terminal-text">{title}</h1>
        </div>
        {subtitle ? <p className="mt-0.5 text-xs leading-5 text-terminal-muted">{subtitle}</p> : null}
        {meta ? <div className="mt-1 flex flex-wrap items-center gap-1">{meta}</div> : null}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        {actions}
        <SymbolSelector onSelect={instrument => navigate(instrumentPath(instrument))} />
      </div>
    </div>
  );
}
