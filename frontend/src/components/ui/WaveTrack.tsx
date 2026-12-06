import { useEffect, useId, useRef, useState } from 'react';

export function WaveTrack({ left, width, color, motion = 'right', running = true, testId }: {
  left: number;
  width: number;
  color: string;
  motion?: 'left' | 'right';
  running?: boolean;
  testId?: string;
}) {
  const pattern = useId();
  const clip = useRef<HTMLSpanElement>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const element = clip.current?.parentElement;
    if (!element) return;
    let intersecting = false;
    const update = () => setVisible(intersecting && !document.hidden);
    const observer = new IntersectionObserver(([entry]) => {
      intersecting = Boolean(entry?.isIntersecting);
      update();
    });
    observer.observe(element);
    document.addEventListener('visibilitychange', update);
    return () => {
      observer.disconnect();
      document.removeEventListener('visibilitychange', update);
    };
  }, []);

  return <span aria-hidden="true" ref={clip} className="wave-segment" data-testid={testId}
    data-motion={motion} data-active={running && visible && width > 0}
    style={{ left: `${left * 100}%`, width: `${width * 100}%`, color }}>
    <svg className="wave-drawing" width="100%" height="9" aria-hidden="true">
      <defs><pattern id={pattern} width="20" height="9" patternUnits="userSpaceOnUse">
        <path d="M0 4.5 C 2.5 4.5 2.5 2.4 5 2.4 S 7.5 4.5 10 4.5 S 12.5 6.6 15 6.6 S 17.5 4.5 20 4.5"
          stroke="currentColor" strokeWidth="1.6" fill="none" />
      </pattern></defs>
      <rect width="100%" height="9" fill={`url(#${pattern})`} />
    </svg>
  </span>;
}
