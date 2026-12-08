import { useNavigate } from 'react-router-dom';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import type { Instrument } from '../../types/api';
import { instrumentPath } from '../../utils/navigation';
import { Icon } from '../common/Icon';
import { InstrumentSearch } from '../instruments/InstrumentSearch';

export function WorkspaceHeader({ drawerOpen, onOpenDrawer }: { drawerOpen: boolean; onOpenDrawer: () => void }) {
  const navigate = useNavigate();
  const { interval, days } = useSelectedInstrument();

  function openInstrument(instrument: Instrument) {
    navigate(instrumentPath(instrument, { interval, days }));
  }

  return (
    <header className="workstation-header">
      <button className="workstation-mobile-trigger workstation-icon-button" type="button" aria-label="Open navigation"
        aria-haspopup="dialog" aria-expanded={drawerOpen} onClick={onOpenDrawer}>
        <Icon name="menu" size={19} />
      </button>
      <InstrumentSearch className="workstation-search" placeholder="Search ticker or name" clearOnSelect
        onSelect={openInstrument} inputClassName="h-8" />
    </header>
  );
}
