import { Copy, Pencil, Eye, EyeOff, Settings2, Trash2, Lock, LockOpen } from 'lucide-react';
import { ChartIcon, drawingIcons, type ChartAction } from '../ChartIcon';
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyEvent } from 'react';
import { Button } from '../../common/Button';
import { Dialog } from '../../common/Dialog';
import { Input } from '../../common/Field';
import { Select } from '../../common/Select';
import { drawingColors, drawingLabels, positionMetrics, tools, type Drawing, type DrawingStyle } from './drawingStore';
import type { ChartDrawings } from './useChartDrawings';

const groups = [
  { id: 'lines', label: 'Line tools' },
  { id: 'shapes', label: 'Shape tools' },
  { id: 'notes', label: 'Annotation tools' },
  { id: 'measures', label: 'Measurement tools' },
  { id: 'research', label: 'Position and range tools' },
] as const;
const colors = drawingColors.map((value, i) => ({ value, label: ['Sky', 'Amber', 'Gold', 'Mint', 'Rose', 'Lilac', 'White'][i] }));
const patterns = [{ value: 'solid', label: 'Solid' }, { value: 'dash', label: 'Dashed' }, { value: 'dot', label: 'Dotted' }];
const widths = [1, 2, 3, 4].map(width => ({ value: String(width), label: width + ' px' }));
const opacity = [.1, .25, .5, .65, .85, 1].map(value => ({ value: String(value), label: Math.round(value * 100) + '%' }));

function moveFocus(event: ReactKeyEvent<HTMLDivElement>) {
  const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('button:enabled'));
  const index = buttons.indexOf(event.target as HTMLButtonElement);
  const positions: Record<string, number> = {
    ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: buttons.length - 1,
  };
  const next = positions[event.key];
  if (next === undefined) return;
  event.preventDefault();
  buttons[(next + buttons.length) % buttons.length]?.focus();
}

// Fixed menus must fit even after the chart or the drawing rail has scrolled.
function placeMenu(menu: HTMLElement, x: number, y: number) {
  const clamp = (value: number, limit: number) => Math.max(8, Math.min(value, limit - 8));
  menu.style.left = clamp(x, document.documentElement.clientWidth - menu.offsetWidth) + 'px';
  menu.style.top = clamp(y, window.innerHeight - menu.offsetHeight) + 'px';
}

export function DrawingRail({ model }: { model: ChartDrawings }) {
  const [group, setGroup] = useState<typeof groups[number]['id']>();
  const flyout = useRef<HTMLDivElement>(null);
  const rail = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const menu = flyout.current;
    const anchor = menu?.previousElementSibling;
    if (!group || !menu || !anchor) return;
    const place = () => {
      const bounds = anchor.getBoundingClientRect();
      placeMenu(menu, bounds.right + 12, bounds.top);
    };
    place();
    const active = menu.querySelector<HTMLButtonElement>('button[aria-pressed=true]') ?? menu.querySelector('button');
    active?.focus({ preventScroll: true });
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => {
      window.removeEventListener('resize', place);
      window.removeEventListener('scroll', place, true);
    };
  }, [group]);
  useEffect(() => {
    if (!group) return;
    const outside = (event: PointerEvent) => { if (event.target instanceof Node && !flyout.current?.parentElement?.contains(event.target)) setGroup(undefined); };
    const cancel = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      rail.current?.querySelector<HTMLButtonElement>('button[aria-expanded=true]')?.focus();
      setGroup(undefined);
    };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('keydown', cancel, true);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('keydown', cancel, true);
    };
  }, [group]);

  if (!model.open) return null;
  return <aside aria-label="Drawing tools" ref={rail}>
    <RailButton label="Crosshair" pressed={model.tool === 'crosshair'} onClick={() => model.choose('crosshair')} />
    {groups.map(item => <div key={item.id}>
      <RailButton label={item.label} expanded={group === item.id} pressed={tools[item.id].some(([id]) => id === model.tool)}
        disabled={!model.canEdit} onClick={() => {
          setGroup(group === item.id ? undefined : item.id);
        }} />
      {group === item.id && model.canEdit && <div role="group" ref={flyout} onKeyDown={moveFocus}
        onMouseDown={event => event.preventDefault()}
        onBlur={event => {
          if (!event.currentTarget.parentElement?.contains(event.relatedTarget)) setGroup(undefined);
        }} aria-label={item.label}>
        {tools[item.id].map(([id, label]) => {
          const Icon = drawingIcons[id];
          return <button type="button" key={id} aria-pressed={model.tool === id}
          onClick={() => {
            rail.current?.querySelector<HTMLButtonElement>('button[aria-expanded=true]')?.focus({ preventScroll: true });
            model.choose(id);
            model.setShow(true);
            setGroup(undefined);
          }}><Icon aria-hidden="true" />{label}</button>;
        })}
      </div>}
    </div>)}
    <hr />
    <RailButton label="Standard cursor" pressed={model.tool === 'cursor'} onClick={() => model.choose('cursor')} />
    <RailButton label="Drawing selection" pressed={model.tool === 'select'} onClick={() => model.choose('select')} />
    <hr />
    <RailButton label="Magnet mode" pressed={model.magnet} disabled={!model.canEdit}
      onClick={() => model.setMagnet(!model.magnet)} />
    <RailButton label="Show drawings" pressed={model.show} onClick={() => model.setShow(!model.show)} />
  </aside>;
}

function RailButton({ label, pressed, expanded, disabled, onClick }: {
  label: ChartAction; pressed?: boolean; expanded?: boolean; disabled?: boolean; onClick: () => void;
}) {
  return <button type="button" aria-label={label} aria-pressed={pressed}
    aria-expanded={expanded} disabled={disabled} data-tooltip={label === 'Show drawings' && pressed ? 'Hide drawings' : label} onClick={onClick}><ChartIcon name={label === 'Show drawings' && pressed ? 'Hide drawings' : label} /></button>;
}

export function DrawingPanels({ model, replay }: { model: ChartDrawings; replay: boolean }) {
  const [details, setDetails] = useState<string>();
  const { chosen, tool, context, setContext } = model;
  const editing = model.canEdit && details && chosen?.id === details;
  const paneMenu = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const menu = paneMenu.current;
    if (!menu || !context) return;
    const place = () => placeMenu(menu, context.x, context.y);
    place();
    menu.querySelector('button')?.focus({ preventScroll: true });
    window.addEventListener('resize', place);
    return () => window.removeEventListener('resize', place);
  }, [context]);
  useEffect(() => {
    if (!context) return;
    const hide = (event: PointerEvent) => {
      if (event.target instanceof Node && !paneMenu.current?.contains(event.target)) setContext(undefined);
    };
    window.addEventListener('pointerdown', hide, true);
    return () => window.removeEventListener('pointerdown', hide, true);
  }, [context, setContext]);

  return <>
    {model.canEdit && Object.hasOwn(drawingLabels, tool) && <output aria-live="polite">
      {drawingLabels[tool as keyof typeof drawingLabels]} · {tool === 'long' || tool === 'short' ? 'Place entry, stop and target'
        : tool === 'channel' ? 'Place baseline and channel offset' : 'Click to place anchors · Esc cancels'}
    </output>}
    {model.canEdit && chosen && <div role="group" aria-label="Selected drawing">
      <strong>{drawingLabels[chosen.kind]}</strong>
      <DrawingStyleFields item={chosen} onChange={style => model.change(chosen, { style })} compact />
      <button type="button" aria-pressed={chosen.locked} onClick={() => model.change(chosen, { locked: !chosen.locked })}>
        {chosen.locked ? <LockOpen aria-hidden="true" /> : <Lock aria-hidden="true" />} {chosen.locked ? 'Unlock' : 'Lock'}
      </button>
      <button className="icon-button" type="button" aria-label="Drawing settings" title="Drawing settings" onClick={() => setDetails(chosen.id)}><Settings2 aria-hidden="true" /></button>
      <button className="icon-button" type="button" aria-label="Delete drawing" title="Delete drawing" onClick={() => model.deleteDrawing(chosen.id)}><Trash2 aria-hidden="true" /></button>
    </div>}
    {model.canEdit && chosen && context && <div ref={paneMenu} className="research-drawing-context" role="group" aria-label="Drawing actions"
      onMouseDown={event => event.preventDefault()}
      onKeyDown={event => {
        if (event.key === 'Escape') {
          event.preventDefault();
          event.stopPropagation();
          setContext(undefined);
          event.currentTarget.parentElement?.querySelector<HTMLButtonElement>('[aria-label="Drawing settings"]')?.focus();
        } else moveFocus(event);
      }} onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) setContext(undefined);
      }}>
      <button type="button" onClick={() => { model.setContext(undefined); setDetails(chosen.id); }}><Pencil aria-hidden="true" />Edit drawing</button>
      <button type="button" onClick={() => model.duplicate(chosen)}><Copy aria-hidden="true" />Duplicate</button>
      <button type="button" onClick={() => { model.change(chosen, { visible: !chosen.visible }); model.setContext(undefined); }}>{chosen.visible ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}{chosen.visible ? 'Hide' : 'Show'}</button>
      <button type="button" onClick={() => { model.change(chosen, { locked: !chosen.locked }); model.setContext(undefined); }}>{chosen.locked ? <LockOpen aria-hidden="true" /> : <Lock aria-hidden="true" />} {chosen.locked ? 'Unlock' : 'Lock'}</button>
      <button type="button" onClick={() => model.deleteDrawing(chosen.id)}><Trash2 aria-hidden="true" />Delete</button>
    </div>}
    {editing && chosen && <Dialog title={drawingLabels[chosen.kind] + ' settings'} onClose={() => setDetails(undefined)}>
      <div>
        <DrawingStyleFields item={chosen} onChange={style => model.change(chosen, { style })} />
        {['text', 'anchoredText', 'note', 'priceLabel'].includes(chosen.kind) && <Input label="Annotation" value={chosen.text}
          maxLength={280} onChange={event => model.change(chosen, { text: event.target.value })} />}
        {(chosen.kind === 'long' || chosen.kind === 'short') && <PositionReadout item={chosen} />}
        <label><input type="checkbox" checked={chosen.timeframe === null}
          onChange={event => model.change(chosen, { timeframe: event.target.checked ? null : model.timeframe })} /> Show across timeframes</label>
        <label><input type="checkbox" checked={chosen.visible}
          onChange={event => model.change(chosen, { visible: event.target.checked })} /> Visible</label>
        <div>
          <Button onClick={() => { model.duplicate(chosen); setDetails(undefined); }}><Copy aria-hidden="true" />Duplicate</Button>
          {replay && <Button onClick={() => { model.duplicate(chosen, true); setDetails(undefined); }}>Copy to live chart</Button>}
          <Button onClick={() => setDetails(undefined)}>Done</Button>
        </div>
      </div>
    </Dialog>}
    {model.review && <Dialog title="Manage drawings" onClose={() => model.setReview(false)}>
      <div>
        {!model.available.length && <p>No drawings in this chart scope.</p>}
        {model.available.map(item => <div key={item.id}>
          <button type="button" onClick={() => { model.select(item.id); model.setReview(false); setDetails(item.id); }}>{drawingLabels[item.kind]}</button>
          <span>{item.visible ? (item.locked ? 'Locked' : 'Visible') : 'Hidden'}</span>
          <button type="button" aria-label={'Delete ' + drawingLabels[item.kind]} disabled={!model.canEdit} onClick={() => model.deleteDrawing(item.id)}>
            {'Delete ' + drawingLabels[item.kind]}
          </button>
        </div>)}
        {model.incompatible.length > 0 && <p role="status">{model.incompatible.length} drawing{model.incompatible.length === 1 ? '' : 's'} require price-basis review.
          The saved anchors remain associated with their original basis.</p>}
        <Button onClick={() => model.setReview(false)}>Done</Button>
      </div>
    </Dialog>}
    {model.storageError && <span role="status">Browser storage is unavailable. Drawing changes are held in this workspace.</span>}
  </>;
}

function PositionReadout({ item }: { item: Drawing }) {
  const [entry, stop, target] = item.anchors.map(anchor => anchor.price);
  const metrics = positionMetrics(item.kind === 'short' ? 'short' : 'long', entry, stop, target);
  return <dl>
    <dt>Entry</dt><dd>{entry.toPrecision(8)}</dd>
    <dt>Stop</dt><dd>{stop.toPrecision(8)}</dd>
    <dt>Target</dt><dd>{target.toPrecision(8)}</dd>
    <dt>Reward / risk</dt><dd>{metrics ? metrics.ratio.toFixed(2) : 'Check stop and target'}</dd>
  </dl>;
}

function DrawingStyleFields({ item, compact, onChange }: { item: Drawing; compact?: boolean; onChange: (style: DrawingStyle) => void }) {
  const style = item.style;
  const change = (part: Partial<DrawingStyle>) => onChange({ ...style, ...part });
  return <>
    <Select {...(compact ? { 'aria-label': 'Drawing color' } : { label: 'Color' })}
      options={colors} value={style.color} onChange={event => change({ color: event.target.value })} />
    <Select {...(compact ? { 'aria-label': 'Drawing line width' } : { label: 'Line width' })}
      options={widths} value={String(style.width)} onChange={event => change({ width: Number(event.target.value) as DrawingStyle['width'] })} />
    {!compact && <>
      <Select label="Line pattern" options={patterns} value={style.pattern}
        onChange={event => change({ pattern: event.target.value as DrawingStyle['pattern'] })} />
      <Select label="Opacity" options={opacity} value={String(style.opacity)} onChange={event => change({ opacity: Number(event.target.value) })} />
      {['trend', 'ray', 'extended', 'channel', 'zone', 'horizontalRay'].includes(item.kind) && <div>
        <label><input type="checkbox" checked={style.extendLeft} onChange={event => change({ extendLeft: event.target.checked })} /> Extend left</label>
        <label><input type="checkbox" checked={style.extendRight} onChange={event => change({ extendRight: event.target.checked })} /> Extend right</label>
      </div>}
    </>}
  </>;
}
