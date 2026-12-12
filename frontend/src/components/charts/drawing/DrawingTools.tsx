import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Button } from '../../common/Button';
import { Dialog } from '../../common/Dialog';
import { Input } from '../../common/Field';
import { Icon } from '../../common/Icon';
import { Select } from '../../common/Select';
import { drawingColors, drawingLabels, positionMetrics, tools, type Drawing, type DrawingStyle } from './drawingStore';
import type { ChartDrawings } from './useChartDrawings';

const groups = [
  { id: 'lines', label: 'Line tools', icon: '╱' },
  { id: 'shapes', label: 'Shape tools', icon: '□' },
  { id: 'notes', label: 'Annotation tools', icon: 'T' },
  { id: 'measures', label: 'Measurement tools', icon: '↔' },
  { id: 'research', label: 'Position and range tools', icon: '◇' },
] as const;
const colors = drawingColors.map((value, i) => ({ value, label: ['Sky', 'Amber', 'Gold', 'Mint', 'Rose', 'Lilac', 'White'][i] }));
const patterns = [{ value: 'solid', label: 'Solid' }, { value: 'dash', label: 'Dashed' }, { value: 'dot', label: 'Dotted' }];
const widths = [1, 2, 3, 4].map(width => ({ value: String(width), label: width + ' px' }));
const opacity = [.1, .25, .5, .65, .85, 1].map(value => ({ value: String(value), label: Math.round(value * 100) + '%' }));

export function DrawingRail({ model }: { model: ChartDrawings }) {
  const [group, setGroup] = useState<typeof groups[number]['id']>();
  const rail = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!group) return;
    const outside = (event: PointerEvent) => { if (event.target instanceof Node && !rail.current?.contains(event.target)) setGroup(undefined); };
    const cancel = (event: KeyboardEvent) => { if (event.key === 'Escape') { event.preventDefault(); setGroup(undefined); } };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('keydown', cancel, true);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('keydown', cancel, true);
    };
  }, [group]);

  if (!model.open) return null;
  return <aside className="research-drawing-rail" aria-label="Drawing tools" ref={rail}>
    <RailButton label="Standard cursor" pressed={model.tool === 'cursor'} onClick={() => model.choose('cursor')}>↖</RailButton>
    <RailButton label="Crosshair" pressed={model.tool === 'crosshair'} onClick={() => model.choose('crosshair')}>＋</RailButton>
    <RailButton label="Drawing selection" pressed={model.tool === 'select'} onClick={() => model.choose('select')}>◎</RailButton>
    <hr />
    {groups.map(item => <div key={item.id} className="research-drawing-group">
      <RailButton label={item.label} expanded={group === item.id} pressed={tools[item.id].some(([id]) => id === model.tool)}
        disabled={!model.canEdit} onClick={() => setGroup(group === item.id ? undefined : item.id)}>{item.icon}</RailButton>
      {group === item.id && model.canEdit && <div className="research-drawing-palette" role="group" aria-label={item.label}>
        {tools[item.id].map(([id, label]) => <button type="button" key={id} aria-pressed={model.tool === id}
          onClick={() => { model.choose(id); model.setShow(true); setGroup(undefined); }}>{label}</button>)}
      </div>}
    </div>)}
    <hr />
    <RailButton label="Magnet mode" pressed={model.magnet} disabled={!model.canEdit}
      onClick={() => model.setMagnet(!model.magnet)}>⊃</RailButton>
    <RailButton label="Show drawings" pressed={model.show} onClick={() => model.setShow(!model.show)}>◉</RailButton>
    <RailButton label="Undo drawing" disabled={!model.canEdit || !model.canUndo} onClick={() => model.moveHistory('undo')}>↶</RailButton>
    <RailButton label="Redo drawing" disabled={!model.canEdit || !model.canRedo} onClick={() => model.moveHistory('redo')}>↷</RailButton>
    <RailButton label="Manage drawings" onClick={() => model.setReview(true)}><Icon name="more" size={15} /></RailButton>
  </aside>;
}

function RailButton({ label, pressed, expanded, disabled, onClick, children }: {
  label: string; pressed?: boolean; expanded?: boolean; disabled?: boolean; onClick: () => void; children: ReactNode;
}) {
  return <button type="button" className="research-drawing-button" aria-label={label} aria-pressed={pressed}
    aria-expanded={expanded} disabled={disabled} onClick={onClick}><span aria-hidden="true">{children}</span></button>;
}

export function DrawingPanels({ model, replay }: { model: ChartDrawings; replay: boolean }) {
  const [details, setDetails] = useState<string>();
  const { chosen, tool, context } = model;
  const editing = model.canEdit && details && chosen?.id === details;
  const paneMenu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (context && chosen) paneMenu.current?.querySelector('button')?.focus();
  }, [context, chosen]);
  useEffect(() => {
    if (!context) return;
    const hide = (event: PointerEvent) => {
      if (event.target instanceof Node && !paneMenu.current?.contains(event.target)) model.setContext(undefined);
    };
    window.addEventListener('pointerdown', hide, true);
    return () => window.removeEventListener('pointerdown', hide, true);
  }, [context, model.setContext]);

  return <>
    {model.canEdit && Object.hasOwn(drawingLabels, tool) && <output className="research-drawing-hint" aria-live="polite">
      {drawingLabels[tool as keyof typeof drawingLabels]} · {tool === 'long' || tool === 'short' ? 'Place entry, stop and target'
        : tool === 'channel' ? 'Place baseline and channel offset' : 'Click to place anchors · Esc cancels'}
    </output>}
    {model.canEdit && chosen && <div className="research-drawing-inspector" role="group" aria-label="Selected drawing">
      <strong>{drawingLabels[chosen.kind]}</strong>
      <DrawingStyleFields item={chosen} onChange={style => model.change(chosen, { style })} compact />
      <button type="button" aria-pressed={chosen.locked} onClick={() => model.change(chosen, { locked: !chosen.locked })}>
        {chosen.locked ? 'Unlock' : 'Lock'}
      </button>
      <button type="button" aria-label="Drawing settings" onClick={() => setDetails(chosen.id)}><Icon name="settings" size={15} /></button>
      <button type="button" aria-label="Delete drawing" onClick={() => model.deleteDrawing(chosen.id)}><Icon name="trash" size={15} /></button>
    </div>}
    {model.canEdit && chosen && context && <div ref={paneMenu} className="research-drawing-context" role="group" aria-label="Drawing actions"
      style={{ left: Math.max(0, Math.min(context.x, window.innerWidth - 168)), top: Math.max(0, Math.min(context.y, window.innerHeight - 174)) }}>
      <button type="button" onClick={() => { model.setContext(undefined); setDetails(chosen.id); }}>Edit drawing</button>
      <button type="button" onClick={() => model.duplicate(chosen)}>Duplicate</button>
      <button type="button" onClick={() => { model.change(chosen, { visible: !chosen.visible }); model.setContext(undefined); }}>{chosen.visible ? 'Hide' : 'Show'}</button>
      <button type="button" onClick={() => { model.change(chosen, { locked: !chosen.locked }); model.setContext(undefined); }}>{chosen.locked ? 'Unlock' : 'Lock'}</button>
      <button type="button" onClick={() => model.deleteDrawing(chosen.id)}>Delete</button>
    </div>}
    {editing && chosen && <Dialog title={drawingLabels[chosen.kind] + ' settings'} onClose={() => setDetails(undefined)}>
      <div className="research-drawing-form">
        <DrawingStyleFields item={chosen} onChange={style => model.change(chosen, { style })} />
        {['text', 'anchoredText', 'note', 'priceLabel'].includes(chosen.kind) && <Input label="Annotation" value={chosen.text}
          maxLength={280} onChange={event => model.change(chosen, { text: event.target.value })} />}
        {(chosen.kind === 'long' || chosen.kind === 'short') && <PositionReadout item={chosen} />}
        <label><input type="checkbox" checked={chosen.timeframe === null}
          onChange={event => model.change(chosen, { timeframe: event.target.checked ? null : model.timeframe })} /> Show across timeframes</label>
        <label><input type="checkbox" checked={chosen.visible}
          onChange={event => model.change(chosen, { visible: event.target.checked })} /> Visible</label>
        <div className="research-drawing-actions">
          <Button onClick={() => { model.duplicate(chosen); setDetails(undefined); }}>Duplicate</Button>
          {replay && <Button onClick={() => { model.duplicate(chosen, true); setDetails(undefined); }}>Copy to live chart</Button>}
          <Button variant="primary" onClick={() => setDetails(undefined)}>Done</Button>
        </div>
      </div>
    </Dialog>}
    {model.review && <Dialog title="Manage drawings" onClose={() => model.setReview(false)}>
      <div className="research-drawing-form">
        {!model.available.length && <p>No drawings in this chart scope.</p>}
        {model.available.map(item => <div className="research-drawing-list-row" key={item.id}>
          <button type="button" onClick={() => { model.select(item.id); model.setReview(false); setDetails(item.id); }}>{drawingLabels[item.kind]}</button>
          <span>{item.visible ? (item.locked ? 'Locked' : 'Visible') : 'Hidden'}</span>
          <button type="button" aria-label={'Delete ' + drawingLabels[item.kind]} disabled={!model.canEdit} onClick={() => model.deleteDrawing(item.id)}>
            <Icon name="trash" size={15} />
          </button>
        </div>)}
        {model.incompatible.length > 0 && <p role="status">{model.incompatible.length} drawing{model.incompatible.length === 1 ? '' : 's'} require price-basis review.
          The saved anchors remain associated with their original basis.</p>}
        <Button onClick={() => model.setReview(false)}>Done</Button>
      </div>
    </Dialog>}
    {model.storageError && <span className="research-drawing-storage" role="status">Browser storage is unavailable. Drawing changes are held in this workspace.</span>}
  </>;
}

function PositionReadout({ item }: { item: Drawing }) {
  const [entry, stop, target] = item.anchors.map(anchor => anchor.price);
  const metrics = positionMetrics(item.kind === 'short' ? 'short' : 'long', entry, stop, target);
  return <dl className="research-position-values">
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
    <Select {...(compact ? { 'aria-label': 'Drawing color' } : { label: 'Color' })} wrapperClassName="research-drawing-select"
      options={colors} value={style.color} onChange={event => change({ color: event.target.value })} />
    <Select {...(compact ? { 'aria-label': 'Drawing line width' } : { label: 'Line width' })} wrapperClassName="research-drawing-select"
      options={widths} value={String(style.width)} onChange={event => change({ width: Number(event.target.value) as DrawingStyle['width'] })} />
    {!compact && <>
      <Select label="Line pattern" options={patterns} value={style.pattern}
        onChange={event => change({ pattern: event.target.value as DrawingStyle['pattern'] })} />
      <Select label="Opacity" options={opacity} value={String(style.opacity)} onChange={event => change({ opacity: Number(event.target.value) })} />
      {['trend', 'ray', 'extended', 'channel', 'zone', 'horizontalRay'].includes(item.kind) && <div className="research-drawing-actions">
        <label><input type="checkbox" checked={style.extendLeft} onChange={event => change({ extendLeft: event.target.checked })} /> Extend left</label>
        <label><input type="checkbox" checked={style.extendRight} onChange={event => change({ extendRight: event.target.checked })} /> Extend right</label>
      </div>}
    </>}
  </>;
}
