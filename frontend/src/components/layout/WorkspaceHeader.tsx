import { Icon } from '../common/Icon';

export function MobileNavigationButton({ drawerOpen, onOpenDrawer }: { drawerOpen: boolean; onOpenDrawer: () => void }) {
  return <button className="workstation-mobile-trigger workstation-icon-button" type="button" aria-label="Open navigation"
    aria-haspopup="dialog" aria-expanded={drawerOpen} onClick={onOpenDrawer}><Icon name="menu" size={19} /></button>;
}
