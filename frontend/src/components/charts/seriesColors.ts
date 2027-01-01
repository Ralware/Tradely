import { ColorType, type DeepPartial, type ChartOptions } from 'lightweight-charts';
import type { CandlePointColors } from './chartSeriesSync';

export const pointColors: CandlePointColors = {
  up: '#39c59b', down: '#f47781', downBorder: '#f47781', neutral: '#939aa5',
  volumeUp: '#39c59b80', volumeDown: '#f4778180', volumeNeutral: '#80808080',
};

export const chartStyle = {
  layout: {
    background: { type: ColorType.Solid, color: '#000000' },
    textColor: '#b8b8b8',
    fontFamily: 'system-ui, sans-serif',
    panes: { enableResize: true, separatorColor: '#222222' },
  },
  grid: { vertLines: { color: '#222222' }, horzLines: { color: '#222222' } },
} satisfies DeepPartial<ChartOptions>;
