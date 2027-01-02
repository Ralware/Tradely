import { ThemedSelect } from './ThemedSelect';
import { useId, type ReactNode } from 'react';

interface SelectProps {
  label?: string;
  hint?: ReactNode;
  error?: string | null;
  id?: string;
  name?: string;
  value: string;
  placeholder?: string;
  disabled?: boolean;
  'aria-label'?: string;
  options: Array<{ value: string; label: string; hint?: string; group?: string; disabled?: boolean }>;
  onChange: (event: { target: { value: string } }) => void;
}

export function Select({ label, hint, error, id, name, value, options, disabled, placeholder, ...props }: SelectProps) {
  const generated = useId();
  const field = id ?? generated;
  return <div>
    {label && <label htmlFor={field}>{label} </label>}
    <ThemedSelect id={field} name={name} aria-label={props['aria-label']} disabled={disabled} value={value}
      aria-invalid={Boolean(error)} aria-describedby={error || hint ? field + '-message' : undefined}
      onChange={props.onChange}>
      {!options.some(item => item.value === value) && <option value={value} disabled>{placeholder ?? 'Select'}</option>}
      {options.map(item => <option key={item.value} value={item.value} disabled={item.disabled}>
        {[item.group, item.label, item.hint].filter(Boolean).join(' — ')}
      </option>)}
    </ThemedSelect>
    {(error || hint) && <span id={field + '-message'}>{error || hint}</span>}
  </div>;
}
