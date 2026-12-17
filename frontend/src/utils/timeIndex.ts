/** First point at or after time in ascending data, or the length past the end. */
export function lowerBound(points: readonly { time: number }[], time: number): number {
  let lo = 0;
  let hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (points[mid].time < time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function exactTimeIndex(points: readonly { time: number }[], time: number): number {
  const index = lowerBound(points, time);
  return points[index]?.time === time ? index : -1;
}
