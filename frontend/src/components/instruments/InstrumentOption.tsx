import type { ButtonHTMLAttributes } from 'react';

type InstrumentOptionProps = Pick<ButtonHTMLAttributes<HTMLButtonElement>,
  'id' | 'disabled' | 'onClick' | 'onMouseDown' | 'onMouseMove' | 'onPointerDown'> & {
    listing: { symbol: string; name: string };
    active: boolean;
  };

export function InstrumentOption({ listing, active, ...events }: InstrumentOptionProps) {
  return (
    <button type="button" role="option" tabIndex={-1} aria-selected={active} aria-label={listing.symbol + ' ' + listing.name} {...events}>
      <span>{listing.symbol}</span>
      <span title={listing.name}>{listing.name}</span>
    </button>
  );
}
