import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiError } from '../../services/api';
import { portfolioService } from '../../services/portfolioService';
import { useQuotes } from '../../hooks/useQuotes';
import type { AddTransactionResponse, Position, TransactionPreviewRequest, TransactionPreviewResponse, TransactionRequest } from '../../types/api';
import { cn, formatMoney, formatNumber } from '../../utils/format';
import { newIdempotencyKey } from '../../utils/transaction';
import { isTransactionQuote } from '../../utils/quoteQuality';
import { directionLabel, directionOf, positionIdentity, positionLabels } from '../../utils/positionTerminology';
import { Button } from '../common/Button';
import { Dialog } from '../common/Dialog';
import { Input, inputError } from '../common/Field';
import { Notice } from '../common/States';

const PREVIEW_DEBOUNCE_MS = 350;
const PRESETS = [25, 50, 75, 100] as const;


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
  open,
  position,
  recoveryPending,
  onClose,
  onRecorded,
}: {
  open: boolean;
  position: Position | null;
  recoveryPending: boolean;
  onClose: () => void;
  onRecorded: (response: AddTransactionResponse, message: string) => void;
}) {
  const submission = useRef(false);
  const [preset, setPreset] = useState<number | null>(100);
  const [customQuantity, setCustomQuantity] = useState('');
  const [fees, setFees] = useState('0');
  const [notes, setNotes] = useState('');
  const [manual, setManual] = useState(false);
  const [recordedPrice, setRecordedPrice] = useState('');
  const [previewSnapshot, setPreview] = useState<{ signature: string; result: TransactionPreviewResponse } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refs = useMemo(() => open && position ? [{
    instrument_id: position.instrument_id,
    symbol: position.symbol,
    market: position.market,
    exchange: position.exchange,
    currency: position.currency,
  }] : [], [open, position]);
  const { quotes } = useQuotes(refs);
  const quote = position ? quotes.get(position.instrument_id) ?? position.quote : null;
  const quoteIsLive = Boolean(position && isTransactionQuote(quote, position.currency));
  const available = position ? Math.abs(position.absolute_quantity ?? position.quantity) : 0;
  const quantity = preset === 100 ? available : preset != null
    ? roundQuantity(available * preset / 100)
    : Number(customQuantity);
  const quantityValid = Number.isFinite(quantity) && quantity > 0 && quantity <= available + 1e-12;
  const numericFees = Number(fees || '0');
  const feesValid = Number.isFinite(numericFees) && numericFees >= 0;
  const closeAll = preset === 100;
  const manualPrice = Number(recordedPrice);
  const referenceReady = manual ? (Number.isFinite(manualPrice) && manualPrice > 0) : quoteIsLive;
  const amount = quantity * (manual ? manualPrice : quote?.price ?? 0);
  const direction = position ? directionOf(position) : 'LONG';
  const selection = position ? positionIdentity(position) : null;
  const signature = JSON.stringify([selection, position?.lifecycle_id, quantity, fees, customQuantity, notes.trim(), closeAll, manual, recordedPrice]);
  const preview = previewSnapshot?.signature === signature ? previewSnapshot.result : null;

  useEffect(() => {
    if (!open || !selection) return;
    setPreset(100);
    setCustomQuantity('');
    setFees('0');
    setNotes('');
    setManual(false);
    setRecordedPrice('');
    setPreview(null);
    setError(null);
  }, [open, selection, position?.lifecycle_id]);

  useEffect(() => {
    if (!open) return;
    if (!position || !quantityValid || !feesValid || !referenceReady) {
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
        direction, action: 'CLOSE', lifecycle_id: position.lifecycle_id,
        fees: fees.trim() || '0',
        currency: position.currency,
        close_all: closeAll,
        close_quantity: closeAll ? undefined : preset === null ? customQuantity : String(quantity),
        notes: notes.trim() || null,
        recorded_price: manual ? recordedPrice.trim() : undefined,
      };
      portfolioService.previewTransaction(payload, controller.signal)
        .then((result) => { if (active) setPreview({ signature, result }); })
        .catch((caught: unknown) => {
          if (active && !isAbort(caught)) setPreview({ signature, result: { valid: false, error: messageOf(caught) } });
        })
        .finally(() => { if (active) setPreviewLoading(false); });
    }, PREVIEW_DEBOUNCE_MS);
    return () => { active = false; controller.abort(); window.clearTimeout(timer); };
  }, [open, position, direction, fees, feesValid, notes, closeAll, referenceReady, quantityValid, preset, customQuantity, quantity, manual, recordedPrice, signature]);

  const previewValid = preview?.valid === true;
  const canSubmit = Boolean(open && position && quantityValid && feesValid && referenceReady && previewValid)
    && !recoveryPending && !saving && !previewLoading
    && Boolean(preview?.preview_id && preview.expires_at && Date.parse(preview.expires_at) > Date.now());

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!position) return;
    if (!quantityValid) { setError('Enter a positive close quantity no greater than the open position.'); return; }
    if (!feesValid) { setError(`Fees must be zero or more ${position.currency}.`); return; }
    if (submission.current || !canSubmit) { setError(preview?.error ?? 'Enter a recorded price or wait for a fresh in-session quote.'); return; }

    submission.current = true;
    setSaving(true);
    const request: TransactionRequest = {
      instrument_id: position.instrument_id,
      direction, action: 'CLOSE', lifecycle_id: position.lifecycle_id,
      fees: fees.trim() || '0',
      currency: position.currency,
      close_all: closeAll,
      close_quantity: closeAll ? undefined : preset === null ? customQuantity : String(quantity),
      notes: notes.trim() || null,
      recorded_price: manual ? recordedPrice.trim() : undefined,
      idempotency_key: newIdempotencyKey(),
      preview_id: preview?.preview_id,
    };
    try {
      const saved = await portfolioService.addTransaction(request);
      const message = saved.duplicate
        ? `${position.symbol} close was already recorded; the original close was returned.`
        : `${directionLabel(direction)} close ${position.symbol} recorded · ${formatNumber(Math.abs(saved.transaction.quantity), 8)} ${position.currency}`;
      onRecorded(saved, message);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status >= 400 && caught.status < 500) {
        setPreview(null);
      }
      setError(messageOf(caught));
    } finally {
      submission.current = false;
      setSaving(false);
    }
  }

  if (!position) return null;
  const sideName = directionLabel(direction);

  return <Dialog open={open} title={`Close ${sideName} · ${position.symbol}`} initialFocus="heading" onClose={onClose} busy={saving}>
      <Button type="button" aria-label="Close dialog" icon="close" variant="ghost" onClick={onClose} disabled={saving} className="absolute right-3 top-2.5 w-7 px-0" />
      <p className="mb-3 text-xs text-terminal-muted">Available: {formatNumber(available, 8)} · {position.currency}</p>
      <form onInvalid={event => { event.preventDefault(); if (event.target instanceof HTMLInputElement) setError(inputError(event.target)); }} onSubmit={submit} className="space-y-3">
        <div>
          <span className="mb-1.5 block text-xs font-medium text-terminal-muted">{positionLabels.size} to close</span>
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
        <label className="flex items-center gap-2 text-xs text-terminal-muted">
          <input type="checkbox" checked={manual} onChange={(event) => setManual(event.target.checked)} disabled={saving} />
          Enter recorded price manually
        </label>
        {manual && <Input label={`Recorded unit price (${position.currency})`} type="number" min="0" step="any"
          value={recordedPrice} onChange={(event) => setRecordedPrice(event.target.value)} disabled={saving} />}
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
        <div className="space-y-1 rounded-md border border-terminal-borderSoft px-3 py-2 text-xs">
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Close quantity</span><span className="num">{quantityValid ? formatNumber(quantity, 8) : '—'}</span></div>
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Estimated {positionLabels.realized}</span><span className="num">{formatMoney(preview?.estimated_realized_pnl ?? null, position.currency)}</span></div>
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Reference notional</span><span className="num">{referenceReady ? formatMoney(amount, position.currency) : '—'}</span></div>
          <div className="flex justify-between gap-2"><span className="text-terminal-muted">Estimated fees</span><span className="num">{formatMoney(numericFees, position.currency)}</span></div>
        </div>
      {error ? <Notice tone="negative">{error}</Notice> : null}
      {recoveryPending && !saving ? <Notice tone="warning">Close this dialog to resolve the pending transaction in Portfolio.</Notice> : null}
        {preview && !preview.valid && !error ? <Notice tone="warning">{preview.error ?? 'A fresh live quote is unavailable.'}</Notice> : null}
        <div className="flex gap-2"><Button type="button" variant="secondary" onClick={onClose} disabled={saving} className="flex-1">Cancel</Button>
          <Button type="submit" variant="primary" loading={saving || previewLoading} disabled={!canSubmit} className="flex-1">Close {sideName}</Button></div>
      </form>
  </Dialog>;
}
