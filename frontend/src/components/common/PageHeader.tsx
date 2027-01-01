import type { ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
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
  const navigate = useNavigate();
  return (
    <header className="page-heading">
      <div>
        <h1>{title}</h1>
        {subtitle ? <p>{subtitle}</p> : null}
        {meta ? <div>{meta}</div> : null}
      </div>
      <div className="actions">
        {actions}
        <SymbolSelector onSelect={instrument => navigate(instrumentPath(instrument))} />
      </div>
    </header>
  );
}
