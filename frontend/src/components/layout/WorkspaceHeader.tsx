import { useLocation, useNavigate } from 'react-router-dom';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import { instrumentPath } from '../../utils/navigation';
import { Icon } from '../common/Icon';
import { SymbolSelector } from '../instruments/SymbolSelector';

export function MobileNavigationButton({ drawerOpen, onOpenDrawer }: { drawerOpen: boolean; onOpenDrawer: () => void }) {
  return <button className="workstation-mobile-trigger workstation-icon-button" type="button" aria-label="Open navigation"
    aria-haspopup="dialog" aria-expanded={drawerOpen} onClick={onOpenDrawer}><Icon name="menu" size={19} /></button>;
}

export function WorkspaceHeader(props: { drawerOpen: boolean; onOpenDrawer: () => void }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { interval, days, symbol } = useSelectedInstrument();

  return <header className="workstation-header">
    <MobileNavigationButton {...props} />
    <SymbolSelector symbol={pathname === '/analysis' ? symbol : undefined}
      onSelect={instrument => navigate(instrumentPath(instrument, { interval, days }))} />
  </header>;
}
