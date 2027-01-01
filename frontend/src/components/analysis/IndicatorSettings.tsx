import type { Field, Settings } from '../../indicators/preferences';
import { ColorSwatch } from '../common/ColorSwatch';
import { Select } from '../common/Select';
import { Input } from '../common/Field';

export function SettingControl({ field, value, onChange }: { field: Field; value: Settings[string]; onChange: (value: Settings[string]) => void }) {
  if (field.type === 'boolean') {
    return <label>
      <input type="checkbox" checked={value === true} onChange={event => onChange(event.target.checked)} />
      {field.label}
    </label>;
  }
  if (field.type === 'color') {
    const color = String(value);
    const rgb = color.slice(0, -2);
    const alpha = color.slice(-2);
    const transparency = Math.round(100 - parseInt(alpha, 16) / 255 * 100);
    return <fieldset>
      <legend>{field.label}</legend>
      <div>
        <ColorSwatch label={field.label + ' picker'} value={rgb} onChange={next => onChange(next + (alpha || 'ff'))} />
        <input aria-label={field.label} value={rgb} autoComplete="off" spellCheck={false}
          onChange={event => onChange(event.target.value.trim() + (alpha || 'ff'))} />
      </div>
      <label>Transparency
        <input type="number" min={0} max={100}
          aria-label={field.label + ' transparency'} value={Number.isNaN(transparency) ? '' : transparency}
          onChange={event => {
            const value = event.target.valueAsNumber;
            if (value >= 0 && value <= 100) onChange(rgb + Math.round((100 - value) * 255 / 100).toString(16).padStart(2, '0'));
          }} />
      </label>
    </fieldset>;
  }
  if (field.type === 'select') {
    return <Select label={field.label} value={String(value)}
      options={(field.options ?? []).map(option => ({ value: option, label: option }))}
      onChange={event => onChange(event.target.value)} />;
  }
  return <Input label={field.label} type="number" value={typeof value === 'number' ? value : ''}
    min={field.min} max={field.max} step={field.step} required onChange={event => onChange(event.target.value === '' ? '' : event.target.valueAsNumber)} />;
}
