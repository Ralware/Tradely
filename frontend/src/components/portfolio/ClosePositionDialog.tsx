import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { ApiError } from '../../services/api';
import { portfolioService } from '../../services/portfolioService';
import { useQuotes } from '../../hooks/useQuotes';
import type { AddTransactionResponse, Position, Quote, TransactionPreviewRequest, TransactionPreviewResponse, TransactionRequest } from '../../types/api';
import { cn, formatMoney, formatNumber } from '../../utils/format';
import { newIdempotencyKey } from '../../utils/transaction';
import { hasVerifiedNoDelay } from '../../utils/quoteQuality';
import { Button } from '../common/Button';
import { Notice } from '../common/States';

const PREVIEW_DEBOUNCE_MS = 350;
const PRESETS = [25, 50, 75, 100] as const;

function liveQuote(quote: Quote | null, currency: string): quote is Quote {
  if (!quote || quote.price === null || quote.currency?.toUpperCase() !== currency.toUpperCase()) return false;
  if (quote.freshness !== 'live' || quote.quote_type !== 'real_time') return false;
  if (!['open', '24/7', '24/7 market'].includes(quote.market_status)) return false;
  if (!hasVerifiedNoDelay(quote)) return false;
  if (quote.is_tradable === false || /delay/i.test(quote.update_mode ?? '')) return false;
  if (!quote.quote_time) return false;
  const age = Date.now() - Date.parse(quote.quote_time);
  return Number.isFinite(age) && age >= -5_000 && age <= 30_000;
}
function roundQuantity(value: number): number {
  return Math.round(value * 1e12) / 1e12;
}
function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'Request failed';
}
function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

export function ClosePositionDialog({
  position,
  onClose,
  onRecorded,
}: {
  position: Position | null;
  onClose: () => void;
  onRecorded: (response: AddTransactionResponse, message: string) => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  const submission = useRef(false);
  const retry = useRef<{ signature: string; request: TransactionRequest } | null>(null);
  const [preset, setPreset] = useState<number | null>(100);
  const [customQuantity, setCustomQuantity] = useState('');
  const [fees, setFees] = useState('0');
  const [notes, setNotes] = useState('');
  const [preview, setPreview] = useState<TransactionPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey);

  const refs = useMemo(() => position ? [{
    instrument_id: position.instrument_id,
    symbol: position.symbol,
    market: position.market,
    exchange: position.exchange,
    currency: position.currency,
  }] : [], [position]);
  const { quotes } = useQuotes(refs);
  const quote = position ? quotes.get(position.instrument_id) ?? position.quote : null;
  const quoteIsLive = Boolean(position && liveQuote(quote, position.currency));
  const available = position ? Math.abs(position.absolute_quantity ?? position.quantity) : 0;
  const quantity = preset === 100 ? available : preset != null
    ? roundQuantity(available * preset / 100)
    : Number(customQuantity);
  const quantityValid = Number.isFinite(quantity) && quantity > 0 && quantity <= available + 1e-12;
  const numericFees = Number(fees || '0');
  const feesValid = Number.isFinite(numericFees) && numericFees >= 0;
  const closeAll = preset === 100;
  const intent = position?.position_side === 'SHORT' || (position?.position_side == null && (position?.quantity ?? 0) < 0)
    ? 'BUY_TO_COVER' as const : 'SELL' as const;
  const signature = JSON.stringify([position?.instrument_id, intent, quantity, numericFees, notes.trim()]);
  const quoteSignal = `${quote?.instrument_id ?? ''}:${quote?.price ?? ''}:${quote?.quote_time ?? ''}:${quote?.freshness ?? ''}`;
  const amount = quoteIsLive && quote?.price != null ? quantity * quote.price : 0;

  useEffect(() => {
    if (!position) return;
    previousFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setPreset(100);
    setCustomQuantity('');
    setFees('0');
    setNotes('');
    setPreview(null);
    setError(null);
    setIdempotencyKey(newIdempotencyKey());
    retry.current = null;
    window.setTimeout(() => titleRef.current?.focus(), 0);
    return () => previousFocus.current?.focus();
  }, [position?.instrument_id]);

  useEffect(() => { setPreview(null); }, [signature]);
  useEffect(() => { setIdempotencyKey(newIdempotencyKey()); retry.current = null; }, [signature]);

  useEffect(() => {
    if (!position || !quantityValid || !feesValid || !quoteIsLive || amount <= 0) {
      setPreviewLoading(false);
      setPreview(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setPreviewLoading(true);
    const timer = window.setTimeout(() => {
      const payload: TransactionPreviewRequest = {
        instrument_id: position.instrument_id,
        intent,
        amount,
        fees: numericFees,
        currency: position.currency,
        close_all: closeAll,
        close_quantity: closeAll ? undefined : quantity,
        notes: notes.trim() || null,
      };
      portfolioService.previewTransaction(payload, controller.signal)
        .then((result) => { if (active) setPreview(result); })
        .catch((caught: unknown) => {
          if (active && !isAbort(caught)) setPreview({ valid: false, error: messageOf(caught) });
        })
        .finally(() => { if (active) setPreviewLoading(false); });
    }, PREVIEW_DEBOUNCE_MS);
    return () => { active = false; controller.abort(); window.clearTimeout(timer); };
  }, [position, intent, quantity, numericFees, feesValid, notes, closeAll, quoteIsLive, amount, quantityValid, quoteSignal]);

  const previewValid = preview?.valid === true;
  const canSubmit = Boolean(position && quantityValid && feesValid && quoteIsLive && previewValid)
    && !saving && !previewLoading
    && Boolean(preview?.preview_id && preview.expires_at && Date.parse(preview.expires_at) > Date.now());

  function onDialogKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') { event.preventDefault(); if (!saving) onClose(); return; }
    if (event.key !== 'Tab' || !dialogRef.current) return;
    const focusable = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex="0"]',
    ));
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!position) return;
    if (!quantityValid) { setError('Enter a positive close quantity no greater than the open position.'); return; }
    if (!feesValid) { setError(`Fees must be zero or more ${position.currency}.`); return; }
    if (submission.current || !canSubmit) { setError(preview?.error ?? 'A fresh in-session quote is required before closing.'); return; }

    submission.current = true;
    setSaving(true);
    const request: TransactionRequest = retry.current?.signature === signature ? retry.current.request : {
      instrument_id: position.instrument_id,
      intent,
      amount,
      fees: numericFees,
      currency: position.currency,
      close_all: closeAll,
      close_quantity: closeAll ? undefined : quantity,
      notes: notes.trim() || null,
      idempotency_key: idempotencyKey,
      preview_id: preview?.preview_id,
    };
    retry.current = { signature, request };
    try {
      const saved = await portfolioService.addTransaction(request);
      retry.current = null;
      const message = saved.duplicate
        ? `${position.symbol} close was already recorded; the original close was returned.`
        : `${intent === 'SELL' ? 'Long' : 'Short'} close ${position.symbol} recorded · ${formatNumber(Math.abs(saved.transaction.quantity), 8)} ${position.currency}`;
      onRecorded(saved, message);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status >= 400 && caught.status < 500) {
        retry.current = null;
        setPreview(null);
      }
      setError(messageOf(caught));
    } finally {
      submission.current = false;
      setSaving(false);
    }
  }

  if (!position) return null;
  const sideName = intent === 'SELL' ? 'Long' : 'Short';

  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-3" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) onClose(); }}>
    <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="close-position-title" onKeyDown={onDialogKeyDown}
      className="max-h-[calc(100dvh-2rem)] overflow-y-auto w-full max-w-md rounded-xl border border-terminal-border bg-terminal-panel p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div><h2 ref={titleRef} id="close-position-title" tabIndex={-1} className="text-lg font-semibold">Close {sideName} · {position.symbol}</h2>
          <p className="mt-1 text-xs text-terminal-muted">Available: {formatNumber(available, 8)} · {position.currency}</p></div>
        <button type="button" aria-label="Close dialog" onClick={onClose} disabled={saving} className="rounded px-2 py-1 text-sm text-terminal-muted hover:text-terminal-text">×</button>
      </div>
      <form onInvalid={event => { event.preventDefault(); if (event.target instanceof HTMLInputElement) setError(event.target.validationMessage); }} onSubmit={submit} className="space-y-3">
        <div>
          <span className="mb-1.5 block text-xs font-medium text-terminal-muted">Quantity to close</span>
          <div className="grid grid-cols-4 gap-1.5" role="group" aria-label="Close quantity percentage">
            {PRESETS.map((value) => <button key={value} type="button" aria-pressed={preset === value}
              onClick={() => { setPreset(value); setError(null); }} disabled={saving}
              className={cn('rounded-md border px-2 py-2 text-sm font-semibold', preset === value ? 'border-terminal-accent bg-terminal-selected text-terminal-text' : 'border-terminal-border text-terminal-muted hover:text-terminal-text')}>
              {value}%
            </button>)}
          </div>
        </div>
        <label className="block text-xs font-medium text-terminal-muted">Custom quantity
          <input type="number" min="0" max={available} step="any" inputMode="decimal" value={customQuantity}
            onChange={(event) => { setPreset(null); setCustomQuantity(event.target.value); setError(null); }} disabled={saving}
            className="num mt-1 h-9 w-full rounded-md border border-terminal-border bg-terminal-input px-3 text-sm text-terminal-text focus:border-terminal-accent focus:outline-none" />
        </label>
        <div className="rounded-md border border-terminal-border bg-terminal-panelAlt px-3 py-2.5">
          <div className="flex items-center justify-between gap-2"><span className="text-xs text-terminal-muted">Reference quote</span>
            <span className={cn('text-2xs font-medium', quoteIsLive ? 'text-terminal-green' : 'text-terminal-amber')}>{quoteIsLive ? 'Live' : 'Unavailable'}</span></div>
          <div className="mt-1 flex items-baseline justify-between gap-2"><span className="num text-lg font-semibold">{quoteIsLive && quote?.price != null ? formatMoney(quote.price, position.currency, 6) : '—'}</span>
            <span className="text-xs text-terminal-muted">{quoteIsLive ? `Selected ${formatNumber(quantity, 8)} · ${formatMoney(amount, position.currency)}` : 'A live quote is required'}</span></div>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <label className="block text-xs text-terminal-muted">Fees ({position.currency})
            <input type="number" min="0" step="any" value={fees} onChange={(event) => setFees(event.target.value)} disabled={saving}
              className="num mt-1 h-9 w-full rounded-md border border-terminal-border bg-terminal-input px-3 text-sm text-terminal-text focus:border-terminal-accent focus:outline-none" />
          </label>
          <div className="flex flex-col justify-end pb-2 text-right text-xs text-terminal-muted">Closes the exact remaining quantity at 100%</div>
        </div>
        <label className="block text-xs text-terminal-muted">Note (optional)
          <textarea value={notes} onChange={(event) => setNotes(event.target.value)} rows={2} disabled={saving}
            className="mt-1 w-full resize-y rounded-md border border-terminal-border bg-terminal-panelAlt px-3 py-2 text-sm text-terminal-text focus:border-terminal-accent focus:outline-none" />
        </label>
        <div aria-live="polite" className="space-y-1 rounded-md border border-terminal-borderSoft px-3 py-2 text-xs">
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Close quantity</span><span className="num">{quantityValid ? formatNumber(quantity, 8) : '—'}</span></div>
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Reference notional</span><span className="num">{quoteIsLive ? formatMoney(amount, position.currency) : '—'}</span></div>
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Estimated fees</span><span className="num">{formatMoney(numericFees, position.currency)}</span></div>
        </div>
        <p className="text-2xs text-terminal-muted"></p>
        {error ? <Notice tone="negative">{error}</Notice> : null}
        {preview && !preview.valid && !error ? <Notice tone="warning">{preview.error ?? 'A fresh live quote is unavailable.'}</Notice> : null}
        <div className="flex gap-2"><Button type="button" variant="secondary" onClick={onClose} disabled={saving} className="flex-1">Cancel</Button>
          <Button type="submit" variant="primary" loading={saving || previewLoading} disabled={!canSubmit} className="flex-1">Record close</Button></div>
      </form>
    </div>
  </div>;
}
