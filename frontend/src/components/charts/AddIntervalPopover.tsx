import { Select } from '../common/Select';
import type { Market } from '../../types/api';
import type { TimeframeOption } from '../../utils/timeframes';

export function AddIntervalPopover({ options, market, onAdd }: {
  options: TimeframeOption[];
  market: Market;
  onAdd: (interval: string) => void;
}) {
  return <Select aria-label="Add interval" value="" placeholder="+ Add interval"
    menuMinWidth={208} disabled={!options.length} wrapperClassName="shrink-0"
    className="!min-h-0 !px-2 !py-1 text-2xs"
    options={options.map(({ id, label }) => ({ value: id, label,
      group: id.endsWith('m') ? 'Minutes' : id.endsWith('h') ? 'Hours' : 'Days',
      hint: (id === '45m' || market !== 'crypto' && ['3m', '30m'].includes(id)) ? 'Derived'
        : market !== 'crypto' && id.endsWith('m') ? 'Limited history' : undefined,
    }))} onChange={(event) => onAdd(event.target.value)} />;
}
