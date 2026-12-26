import { useState } from 'react';
import { Input } from '../common/Field';

export function ExecutionFields() {
  const [enabled, setEnabled] = useState(false);
  return <fieldset className="backtest-execution-fields space-y-2 text-xs text-terminal-muted">
    <label className="inline-flex items-center gap-2">
      <input type="checkbox" name="venue" checked={enabled} onChange={event => setEnabled(event.target.checked)} />
      Use venue constraints
    </label>
    {enabled && <>
      <p>Enter rules for this listing. They apply to raw prices and are recorded as your assumptions.</p>
      <div className="backtest-execution-grid">
        <Input name="source" label="Rule source" maxLength={150} required />
        <Input name="quantity_step" label="Quantity step (lot)" type="number" min={0} step="any" required />
        <Input name="price_tick" label="Price tick" type="number" min={0} step="any" required />
        <Input name="min_quantity" label="Minimum quantity" type="number" min={0} step="any" required />
        <Input name="max_quantity" label="Maximum quantity (optional)" type="number" min={0} step="any" />
        <Input name="min_notional" label="Minimum notional" type="number" min={0} step="any" required />
        <label><input type="checkbox" name="fractional" /> Fractional units allowed</label>
        <label><input type="checkbox" name="short_allowed" /> Short selling allowed</label>
      </div>
    </>}
  </fieldset>;
}
