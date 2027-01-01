export function tone(value?: number | null) {
  return value ? value > 0 ? 'positive' : 'negative' : undefined;
}
