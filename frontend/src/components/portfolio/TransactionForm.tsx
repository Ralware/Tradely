import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { useQuotes } from '../../hooks/useQuotes';
import { ApiError } from '../../services/api';
import { portfolioService } from '../../services/portfolioService';
import type {
  AddTransactionResponse,
  Instrument,
  Position,
  Quote,
  TransactionIntent,
  TransactionPreviewResponse,
  TransactionRequest,
} from '../../types/api';
import { cn, formatMoney, formatNumber } from '../../utils/format';
import { newIdempotencyKey } from '../../utils/transaction';
import { hasVerifiedNoDelay } from '../../utils/quoteQuality';
import { Button } from '../common/Button';
import { Card } from '../common/Card';
import { Field, Input, Textarea } from '../common/Field';
import { Notice } from '../common/States';
import { InstrumentSearch } from '../instruments/InstrumentSearch';

const PREVIEW_DEBOUNCE_MS = 450;
type Direction = 'BUY' | 'SELL_SHORT';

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
function liveQuote(quote: Quote | null, currency: string): quote is Quote {
  if (!quote || quote.price === null || quote.currency?.toUpperCase() !== currency.toUpperCase()) return false;
  if (quote.freshness !== 'live' || quote.quote_type !== 'real_time') return false;
  if (!['open', '24/7', '24/7 market'].includes(quote.market_status)) return false;
  if (!hasVerifiedNoDelay(quote)) return false;
  if (quote.is_tradable === false || /delay/i.test(quote.update_mode ?? '')) return false;
  if (!quote.quote_time || Date.now() - Date.parse(quote.quote_time) > 30_000 || Date.parse(quote.quote_time) > Date.now() + 5_000) return false;
  return true;
}
function SummaryRow({ label, value }: { label: string; value: string }) {
  return <div className="flex items-baseline justify-between gap-3"><span className="text-xs text-terminal-muted">{label}</span><span className="num text-right text-xs font-medium text-terminal-text">{value}</span></div>;
}

export function TransactionForm({
  positions,
  onRecorded,
}: {
  positions: Position[];
  onRecorded: (response: AddTransactionResponse, message: string) => void;
}) {
  const [direction, setDirection] = useState<Direction>('BUY');
  const [amount, setAmount] = useState('');
  const [fees, setFees] = useState('0');
  const [notes, setNotes] = useState('');
  const [instrument, setInstrument] = useState<Instrument | null>(null);
  const [preview, setPreview] = useState<TransactionPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState(newIdempotencyKey);
  const submission = useRef(false);
  const retry = useRef<{ signature: string; request: TransactionRequest } | null>(null);

  const intent: TransactionIntent = direction;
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
  const quoteIsLive = supportedCurrency && liveQuote(candidateQuote, instrument!.currency);
  const quoteStatus = quoteIsLive ? 'Live' : candidateQuote?.freshness === 'delayed' ? 'Delayed' : 'Unavailable';
  const quoteSignal = `${candidateQuote?.instrument_id ?? ''}:${candidateQuote?.price ?? ''}:${candidateQuote?.quote_time ?? ''}:${candidateQuote?.freshness ?? ''}`;
  const signature = JSON.stringify([instrument?.instrument_id, intent, numericAmount, numericFees, notes.trim()]);

  useEffect(() => { setPreview(null); }, [signature]);
  useEffect(() => { setIdempotencyKey(newIdempotencyKey()); retry.current = null; }, [signature]);

  useEffect(() => {
    if (!instrument || !supportedCurrency || !amountValid || !feesValid) {
      setPreviewLoading(false);
      setPreview(null);
      return;
    }
    const controller = new AbortController();
    let active = true;
    setPreviewLoading(true);
    const timer = window.setTimeout(() => {
      const payload: TransactionRequest = {
        instrument_id: instrument.instrument_id,
        intent,
        amount: numericAmount,
        fees: numericFees,
        currency: instrument.currency,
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
  }, [instrument, intent, numericAmount, numericFees, amountValid, feesValid, notes, supportedCurrency, quoteSignal]);

  const existing = instrument ? positions.find((row) => row.instrument_id === instrument.instrument_id) : null;
  const previewValid = preview?.valid === true;
  const canSubmit = Boolean(instrument && supportedCurrency && quoteIsLive)
    && !saving && !previewLoading && amountValid && feesValid && previewValid
    && Boolean(preview?.preview_id && preview.expires_at && Date.parse(preview.expires_at) > Date.now());

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (!instrument) { setError('Select an instrument.'); return; }
    if (!supportedCurrency) { setError('Portfolio recording supports verified INR, USD, and USDT quote currencies.'); return; }
    if (!amountValid) { setError('Enter a positive position notional.'); return; }
    if (!feesValid) { setError(`Fees must be zero or more ${instrument.currency}.`); return; }
    if (submission.current || !canSubmit) { setError(preview?.error ?? 'A fresh in-session market quote is required.'); return; }

    submission.current = true;
    setSaving(true);
    const request: TransactionRequest = retry.current?.signature === signature ? retry.current.request : {
      instrument_id: instrument.instrument_id,
      intent,
      amount: numericAmount,
      fees: numericFees,
      currency: instrument.currency,
      notes: notes.trim() || null,
      idempotency_key: idempotencyKey,
      preview_id: preview?.preview_id,
    };
    retry.current = { signature, request };
    try {
      const saved = await portfolioService.addTransaction(request);
      retry.current = null;
      const transaction = saved.transaction;
      const label = transaction.intent === 'SELL_SHORT' ? 'Short' : 'Long';
      const message = saved.duplicate
        ? `${instrument.symbol} was already recorded; the original entry was returned.`
        : `${label} ${instrument.symbol} recorded · ${formatNumber(Math.abs(transaction.quantity), 8)} at ${formatMoney(transaction.price, transaction.currency, priceDigits(transaction.price))}`;
      setAmount('');
      setFees('0');
      setNotes('');
      setIdempotencyKey(newIdempotencyKey());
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

  return <Card title="Open Position">
    <form onSubmit={submit} className="space-y-3">
      <div>
        <label className="mb-1 block text-xs font-medium text-terminal-muted">Instrument</label>
        <InstrumentSearch
          value={instrument?.symbol ?? ''}
          onQueryEdit={() => { setInstrument(null); setPreview(null); }}
          onSelect={(selected) => {
            setInstrument(selected);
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
          <button type="button" aria-pressed={direction === 'BUY'} onClick={() => setDirection('BUY')} disabled={saving}
            className={cn('rounded px-3 py-2 text-sm font-semibold transition-colors', direction === 'BUY' ? 'bg-emerald-500/15 text-terminal-green' : 'text-terminal-muted hover:text-terminal-text')}>Long</button>
          <button type="button" aria-pressed={direction === 'SELL_SHORT'} onClick={() => setDirection('SELL_SHORT')} disabled={saving}
            className={cn('rounded px-3 py-2 text-sm font-semibold transition-colors', direction === 'SELL_SHORT' ? 'bg-red-500/15 text-terminal-red' : 'text-terminal-muted hover:text-terminal-text')}>Short</button>
        </div>
      </div>

      <div className="rounded-md border border-terminal-border bg-terminal-panelAlt px-3 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs text-terminal-muted">Live Market Price</span>
          <span className={cn('text-2xs font-medium', quoteIsLive ? 'text-terminal-green' : quoteStatus === 'Delayed' ? 'text-terminal-amber' : 'text-terminal-muted')}>{quoteStatus}</span>
        </div>
        <div className="mt-1 num text-xl font-semibold" aria-live="polite">
          {quoteIsLive && candidateQuote?.price != null && instrument ? formatMoney(candidateQuote.price, instrument.currency, priceDigits(candidateQuote.price)) : '—'}
        </div>
      </div>

      <Field label={instrument ? `Position Notional (${instrument.currency})` : 'Position Notional'} error={preview && !preview.valid && amount ? preview.error : null}>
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
        <SummaryRow label="Estimated quantity" value={previewValid && preview?.quantity != null ? formatNumber(Math.abs(preview.quantity), 8) : previewLoading ? 'Calculating…' : '—'} />
        <SummaryRow label="Reference notional" value={previewValid && preview?.actual_amount != null && instrument ? formatMoney(preview.actual_amount, instrument.currency) : '—'} />
        <SummaryRow label="Fees" value={instrument ? formatMoney(numericFees, instrument.currency) : '—'} />
        {previewValid && (preview?.remaining_amount ?? 0) > 0.01 && instrument ? <SummaryRow label="Unallocated after rounding" value={formatMoney(preview?.remaining_amount ?? 0, instrument.currency, 4)} /> : null}
      </div>
      {existing && existing.position_side === (direction === 'BUY' ? 'LONG' : 'SHORT') ? <p className="text-2xs text-terminal-muted">This increases the existing {direction === 'BUY' ? 'Long' : 'Short'} position.</p> : null}
      <p className="text-2xs text-terminal-muted">Reference pricing is for manual exposure tracking only; no order is sent or exchange fill implied.</p>
      {error ? <Notice tone="negative">{error}</Notice> : null}
      {preview && !preview.valid && !error ? <Notice tone="warning">{preview.error ?? 'A fresh live price is unavailable.'}</Notice> : null}
      <Button type="submit" variant="primary" icon="plus" loading={saving} disabled={!canSubmit} className="w-full">
        {saving ? 'Recording…' : `Record ${direction === 'BUY' ? 'Long' : 'Short'}`}
      </Button>
    </form>
  </Card>;
}
