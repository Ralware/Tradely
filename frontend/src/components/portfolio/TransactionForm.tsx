import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useQuotes } from '../../hooks/useQuotes';
import { ApiError } from '../../services/api';
import { portfolioService } from '../../services/portfolioService';
import type {
  AddTransactionResponse,
  Instrument,
  Position,
  PositionDirection,
  TransactionPreviewResponse,
  TransactionRequest,
  TransactionPreviewRequest,
} from '../../types/api';
import { cn, formatMoney, formatNumber } from '../../utils/format';
import { newIdempotencyKey } from '../../utils/transaction';
import { isTransactionQuote, quoteStatus } from '../../utils/quoteQuality';
import { estimatePositionSize } from '../../utils/portfolioValuation';
import { directionLabel, directionOf, positionLabels } from '../../utils/positionTerminology';
import { Button } from '../common/Button';
import { Card } from '../common/Card';
import { Field, Input, Textarea } from '../common/Field';
import { Notice } from '../common/States';
import { InstrumentSearch } from '../instruments/InstrumentSearch';

const PREVIEW_DEBOUNCE_MS = 450;


function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : 'Request failed';
}
function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}
function priceDigits(value: number | null | undefined): number {
  if (value == null || !Number.isFinite(value)) return 2;
  if (value >= 1000) return 2;
  if (value >= 1) return 4;
  if (value >= 0.01) return 6;
  return 10;
}

function SummaryRow({ label, value }: { label: string; value: string }) {
  return <div className="flex items-baseline justify-between gap-3"><span className="text-xs text-terminal-muted">{label}</span><span className="num text-right text-xs font-medium text-terminal-text">{value}</span></div>;
}

export function TransactionForm({
  positions,
  recoveryPending,
  onRecorded,
}: {
  positions: Position[];
  recoveryPending: boolean;
  onRecorded: (response: AddTransactionResponse, message: string) => void;
}) {
  const [direction, setDirection] = useState<PositionDirection>('LONG');
  const [amount, setAmount] = useState('');
  const [fees, setFees] = useState('0');
  const [notes, setNotes] = useState('');
  const [manual, setManual] = useState(false);
  const [recordedPrice, setRecordedPrice] = useState('');
  const [instrument, setInstrument] = useState<Instrument | null>(null);
  const [previewSnapshot, setPreview] = useState<{ signature: string; result: TransactionPreviewResponse } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submission = useRef(false);


  const numericAmount = Number(amount);
  const numericFees = Number(fees || '0');
  const amountValid = Number.isFinite(numericAmount) && numericAmount > 0;
  const feesValid = Number.isFinite(numericFees) && numericFees >= 0;
  const supportedCurrency = Boolean(instrument && ['INR', 'USD', 'USDT'].includes(instrument.currency.toUpperCase()));
  const quoteRefs = useMemo(() => instrument ? [{
    instrument_id: instrument.instrument_id,
    symbol: instrument.symbol,
    market: instrument.market,
    exchange: instrument.exchange,
    currency: instrument.currency,
  }] : [], [instrument]);
  const { quotes } = useQuotes(quoteRefs);
  const candidateQuote = instrument ? quotes.get(instrument.instrument_id) ?? null : null;
  const quoteIsLive = supportedCurrency && isTransactionQuote(candidateQuote, instrument!.currency);
  const priceValid = !manual || (Number.isFinite(Number(recordedPrice)) && Number(recordedPrice) > 0);
  const referenceReady = manual ? priceValid : quoteIsLive;
  const marketStatus = quoteStatus(candidateQuote, quoteIsLive);
  const signature = JSON.stringify([instrument?.instrument_id, direction, amount, fees, notes.trim(), manual, recordedPrice]);
  const preview = previewSnapshot?.signature === signature ? previewSnapshot.result : null;

  useEffect(() => {
    if (!instrument || !supportedCurrency || !amountValid || !feesValid || !referenceReady) {
      setPreviewLoading(false);
      setPreview(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setPreviewLoading(true);
    const timer = window.setTimeout(() => {
      const payload: TransactionPreviewRequest = {
        instrument_id: instrument.instrument_id,
        direction, action: 'OPEN',
        amount: amount.trim(),
        fees: fees.trim() || '0',
        currency: instrument.currency,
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
  }, [instrument, direction, amount, fees, amountValid, feesValid, notes, supportedCurrency, referenceReady, manual, recordedPrice, signature]);

  const existing = instrument ? positions.find((row) => row.instrument_id === instrument.instrument_id && directionOf(row) === direction) : null;
  const previewValid = preview?.valid === true;
  const rules = preview?.trading_rules;
  const estimate = !manual && quoteIsLive && previewValid && amountValid && rules && candidateQuote?.price
    ? estimatePositionSize(amount.trim(), candidateQuote.price_decimal ?? String(candidateQuote.price), rules)
    : null;
  const canSubmit = Boolean(instrument && supportedCurrency && referenceReady)
    && !recoveryPending && !saving && !previewLoading && amountValid && feesValid && previewValid
    && Boolean(preview?.preview_id && preview.expires_at && Date.parse(preview.expires_at) > Date.now());

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!instrument) { setError('Select an instrument.'); return; }
    if (!supportedCurrency) { setError('Portfolio recording supports verified INR, USD, and USDT quote currencies.'); return; }
    if (!amountValid) { setError('Enter a positive position notional.'); return; }
    if (!feesValid) { setError(`Fees must be zero or more ${instrument.currency}.`); return; }
    if (submission.current || !canSubmit) { setError(preview?.error ?? 'Enter a recorded price or wait for a fresh in-session quote.'); return; }

    submission.current = true;
    setSaving(true);
    const request: TransactionRequest = {
      instrument_id: instrument.instrument_id,
      direction, action: 'OPEN',
      amount: amount.trim(),
      fees: fees.trim() || '0',
      currency: instrument.currency,
      notes: notes.trim() || null,
      recorded_price: manual ? recordedPrice.trim() : undefined,
      idempotency_key: newIdempotencyKey(),
      preview_id: preview?.preview_id,
    };
    try {
      const saved = await portfolioService.addTransaction(request);
      const transaction = saved.transaction;
      const label = directionLabel(direction);
      const message = saved.duplicate
        ? `${instrument.symbol} was already recorded; the original entry was returned.`
        : `${label} ${instrument.symbol} recorded · ${formatNumber(Math.abs(transaction.quantity), 8)} at ${formatMoney(transaction.price, transaction.currency, priceDigits(transaction.price))}`;
      setAmount('');
      setFees('0');
      setNotes('');
      setRecordedPrice('');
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

  return <Card title="Open Position">
    <form onSubmit={submit} className="space-y-3" onInvalid={(event) => {
      event.preventDefault();
      if (event.target instanceof HTMLInputElement) setError(event.target.validationMessage);
    }}>
      <div>
        <label className="mb-1 block text-xs font-medium text-terminal-muted">Instrument</label>
        <InstrumentSearch
          value={instrument?.symbol ?? ''}
          onQueryEdit={() => { setInstrument(null); setPreview(null); }}
          onSelect={(selected) => {
            setInstrument(selected);
            setRecordedPrice('');
            setPreview(null);
            setError(['INR', 'USD', 'USDT'].includes(selected.currency.toUpperCase()) ? null : 'This instrument is not quoted in a supported native currency.');
          }}
          placeholder="Search instrument"
          disabled={saving}
          className="w-full"
          inputClassName="h-9"
        />
      </div>

      <div>
        <span className="mb-1 block text-xs font-medium text-terminal-muted">Direction</span>
        <div className="grid grid-cols-2 gap-1 rounded-md border border-terminal-border bg-terminal-bg p-1" role="group" aria-label="Position direction">
          <button type="button" aria-pressed={direction === 'LONG'} onClick={() => setDirection('LONG')} disabled={saving}
            className={cn('rounded px-3 py-2 text-sm font-semibold transition-colors', direction === 'LONG' ? 'bg-terminal-selected text-terminal-green' : 'text-terminal-muted hover:text-terminal-text')}>Long</button>
          <button type="button" aria-pressed={direction === 'SHORT'} onClick={() => setDirection('SHORT')} disabled={saving}
            className={cn('rounded px-3 py-2 text-sm font-semibold transition-colors', direction === 'SHORT' ? 'bg-terminal-selected text-terminal-red' : 'text-terminal-muted hover:text-terminal-text')}>Short</button>
        </div>
      </div>

      <div className="rounded-md border border-terminal-border bg-terminal-panelAlt px-3 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-terminal-muted">{positionLabels.marketPrice}</span>
          <span className={cn('text-2xs font-medium', quoteIsLive ? 'text-terminal-green' : marketStatus !== 'Unavailable' ? 'text-terminal-amber' : 'text-terminal-muted')}>{marketStatus}</span>
        </div>
        <div className="mt-1 num text-xl font-semibold">
          {candidateQuote?.price != null && instrument ? formatMoney(candidateQuote.price, instrument.currency, priceDigits(candidateQuote.price)) : '—'}
        </div>
      </div>

      {instrument && (
        <div className="space-y-2">
          <label className="flex items-center gap-2 text-xs text-terminal-muted">
            <input type="checkbox" checked={manual} onChange={(event) => setManual(event.target.checked)} disabled={saving} />
            Enter recorded price manually
          </label>
          {manual && <Input label={`Recorded unit price (${instrument.currency})`} type="number" min="0" step="any"
            value={recordedPrice} onChange={(event) => setRecordedPrice(event.target.value)} disabled={saving} />}
        </div>
      )}

      <Field label={instrument ? `Position Notional (${instrument.currency})` : 'Position Notional'} error={preview && !preview.valid && amount && !error ? preview.error : null}>
        <div className="flex items-center gap-2">
          <input aria-label={instrument ? `Position Notional in ${instrument.currency}` : 'Position Notional'} inputMode="decimal" autoComplete="off" value={amount} onChange={(event) => setAmount(event.target.value)} placeholder="0.00" disabled={saving}
            className="num h-10 w-full min-w-0 rounded-md border border-terminal-border bg-terminal-panelAlt px-3 text-lg text-terminal-text placeholder:text-terminal-muted/50 focus:border-terminal-accent focus:outline-none" />
          <span className="text-xs font-medium text-terminal-muted">{instrument?.currency ?? '—'}</span>
        </div>
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Input label="Fees" type="number" min={0} step="any" value={fees} onChange={(event) => setFees(event.target.value)} disabled={saving} />
        <div className="flex items-end pb-2 text-xs text-terminal-muted">{instrument?.currency ?? '—'}</div>
      </div>
      <Textarea label="Notes (Optional)" value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="" disabled={saving} />

      <div className="space-y-1.5 rounded-md border border-terminal-borderSoft px-3 py-2.5">
        <SummaryRow label="Estimated Position Size" value={previewValid && preview?.quantity != null ? formatNumber(estimate?.quantity ?? Math.abs(preview.quantity), 8) : previewLoading ? 'Calculating…' : '—'} />
        <SummaryRow label="Reference notional" value={previewValid && preview?.actual_amount != null && instrument ? formatMoney(estimate?.notional ?? preview.actual_amount, instrument.currency) : '—'} />
        <SummaryRow label="Fees" value={instrument ? formatMoney(numericFees, instrument.currency) : '—'} />
        {previewValid && (preview?.remaining_amount ?? 0) > 0.01 && instrument ? <SummaryRow label="Unallocated after rounding" value={formatMoney(preview?.remaining_amount ?? 0, instrument.currency, 4)} /> : null}
      </div>
      {error ? <Notice tone="negative">{error}</Notice> : null}
      <Button type="submit" variant="primary" icon="plus" loading={saving} disabled={!canSubmit} className="w-full">
        {saving ? 'Recording…' : `${existing ? 'Increase' : 'Open'} ${directionLabel(direction)}`}
      </Button>
    </form>
  </Card>;
}
