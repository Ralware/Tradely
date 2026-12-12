import { Input } from './Field';
import { DateField } from './DateField';

export function DateTimeField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const date = /^\d{4}-\d{2}-\d{2}/.exec(value)?.[0] ?? '';
  return <div className="replay-date-field flex w-full items-start gap-2">
    <Input wrapperClassName="min-w-0 flex-1" label="Date and time (UTC)" className="num" type="text" value={value}
      placeholder="YYYY-MM-DD HH:MM" onChange={event => onChange(event.target.value)} autoComplete="off" required />
    <DateField label="Calendar date" value={date} onChange={next => {
      onChange(next + ' ' + (/[T ](\d{2}:\d{2})/.exec(value)?.[1] ?? '00:00'));
    }} />
  </div>;
}
