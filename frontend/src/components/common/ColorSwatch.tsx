export function ColorSwatch({ label, value, onChange }: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return <label>{label} <input type="color" value={value} onChange={event => onChange(event.target.value)} /></label>;
}
