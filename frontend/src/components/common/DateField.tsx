export function DateField({ value, onChange, label }: {
  value: string; onChange: (value: string) => void; label: string;
}) {
  return <label>{label} <input type="date" value={value} onChange={event => onChange(event.target.value)} /></label>;
}
