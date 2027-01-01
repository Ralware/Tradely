import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import { useMatch, useSearchParams } from "react-router-dom";
import { useQuotes } from "../hooks/useQuotes";
import { analyticsViewStore } from "../services/analyticsViewStore";
import { rememberSymbol } from "../services/recentSymbols";
import { readSuperView, saveSuperView } from "../services/superViewStore";
import { instrumentService } from "../services/instrumentService";
import type { Instrument, InstrumentCapabilities, Market } from "../types/api";
import {
  defaultDaysFor,
  exchangeForMarket,
  normalizeIntervalForIntervals,
  timeframesFor,
  timeframesForIntervals,
} from "../utils/timeframes";
import type { TimeframeOption } from "../utils/timeframes";
import { instrumentIdFromLegacy } from "../utils/navigation";

export interface SelectedQuote {
  last: number | null;
  previous: number | null;
  change: number | null;
  changePct: number | null;
  high: number | null;
  low: number | null;
  yearHigh?: number | null;
  yearLow?: number | null;
  volume: number | null;
  source: string;
  freshness?: string;
  instrumentId: string;
  providerSymbol?: string | null;
  currency: string;
  providerSession?: string | null;
  marketStatus?: string;
  observationAt?: string | null;
  asOf: string | null;
  isStale: boolean;
  isAdjusted: boolean | null;
  interval: string;
}

type ResolutionStatus =
  | "resolved"
  | "ambiguous"
  | "unsupported"
  | "not_found"
  | "loading"
  | "error";

interface SelectedInstrumentValue {
  symbol: string;
  name: string;
  market: Market;
  exchange: string;
  currency: string;
  instrumentId: string;
  instrument: Instrument | null;
  capabilities: InstrumentCapabilities | null;
  timeframes: TimeframeOption[];
  interval: string;
  days: number;
  enabled: boolean;
  loading: boolean;
  quote: SelectedQuote | null;
  quoteLoading: boolean;
  error: string | null;
  resolutionStatus: ResolutionStatus;
  reload: () => void;
}

const SelectedInstrumentContext = createContext<SelectedInstrumentValue | null>(
  null,
);

function asMarket(value: string | null): Market | null {
  return value === "india" || value === "global" || value === "crypto"
    ? value
    : null;
}

function asDays(value: string | null, interval: string): number {
  const parsed = Number(value);
  if (Number.isFinite(parsed) && parsed >= 1 && parsed <= 3650) {
    return parsed;
  }
  return defaultDaysFor(interval);
}

interface IdentityParts {
  instrumentId: string;
  market: Market;
  exchange: string;
  symbol: string;
}

function identityFromId(instrumentId: string): IdentityParts | null {
  const parts = instrumentId.split(":");
  if (parts.length !== 3) {
    return null;
  }
  const market = asMarket(parts[0]);
  if (!market) {
    return null;
  }
  return {
    instrumentId,
    market,
    exchange: parts[1].toUpperCase(),
    symbol: parts[2].toUpperCase(),
  };
}

function messageForStatus(
  status: ResolutionStatus,
  fallback: string | null,
): string | null {
  if (status === "ambiguous")
    return "Multiple supported instruments match this search. Select the correct listing.";
  if (status === "unsupported")
    return (
      fallback ??
      "Instrument was recognized, but no supported market-data source is available."
    );
  if (status === "not_found")
    return fallback ?? "No supported instrument matches the current selection.";
  if (status === "error")
    return fallback ?? "Unable to resolve the selected instrument.";
  return fallback;
}

export function SelectedInstrumentProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [params, setParams] = useSearchParams();
  const superView = Boolean(useMatch("/superview"));
  const watchlist = Boolean(useMatch("/"));
  const instrumentWorkspace = superView || watchlist;
  const rawInstrument = (params.get("instrument") ?? "").trim();
  const rawSymbol = (params.get("symbol") ?? "").trim().toUpperCase();
  const rawMarket = asMarket(params.get("market"));
  const rawExchange = params.get("exchange")?.trim().toUpperCase() ?? null;
  const hasLegacyParams =
    params.has("symbol") || params.has("market") || params.has("exchange");

  const canonicalParts = useMemo(() => {
    if (!rawInstrument) return null;
    return identityFromId(rawInstrument);
  }, [rawInstrument]);

  const requestedInstrumentId = useMemo(() => {
    if (!rawInstrument && rawSymbol && rawMarket && rawExchange) {
      return instrumentIdFromLegacy(rawSymbol, rawMarket, rawExchange);
    }
    if (canonicalParts) {
      return canonicalParts.instrumentId;
    }
    if (rawInstrument && rawInstrument.includes(":")) {
      return rawInstrument;
    }
    return "";
  }, [canonicalParts, rawInstrument, rawSymbol, rawMarket, rawExchange]);

  const legacyQuery =
    rawInstrument && !rawInstrument.includes(":") ? rawInstrument : rawSymbol;

  const [selection, setSelection] = useState<{
    instrument: Instrument | null;
    status: ResolutionStatus;
    message: string | null;
    loading: boolean;
    error: string | null;
  }>({
    instrument: null,
    status: "loading",
    message: null,
    loading: false,
    error: null,
  });
  const selectionRequestRef = useRef(0);

  useEffect(() => {
    const requestId = ++selectionRequestRef.current;
    const controller = new AbortController();
    function acceptResolved(instrument: Instrument) {
      const canonicalId = instrument.instrument_id;
      if (rawInstrument !== canonicalId || hasLegacyParams) {
        setParams(
          (current) => {
            const next = new URLSearchParams(current);
            next.delete("symbol");
            next.delete("market");
            next.delete("exchange");
            next.set("instrument", canonicalId);
            return next;
          },
          { replace: true },
        );
      }
      setSelection({
        instrument,
        status: "resolved",
        message: null,
        loading: false,
        error: null,
      });
    }

    const isCanonical =
      Boolean(canonicalParts) ||
      Boolean(rawInstrument && rawInstrument.includes(":"));

    if (!instrumentWorkspace || (!requestedInstrumentId && !legacyQuery)) {
      const persisted = watchlist ? analyticsViewStore.get() : null;
      const storedId = (superView ? readSuperView().instrumentId : persisted?.instrumentId)?.trim();
      if (storedId) {
        setParams(current => {
          const next = new URLSearchParams(current);
          next.set("instrument", storedId);
          if (!next.has("range") && persisted?.overviewRange) next.set("range", persisted.overviewRange);
          return next;
        }, { replace: true });
      } else {
        setSelection(current => current.instrument || current.loading || current.error || current.message
          ? { instrument: null, status: "loading", message: null, loading: false, error: null }
          : current);
      }
      return undefined;
    }

    if (!requestedInstrumentId && legacyQuery) {
      const query = legacyQuery;
      setSelection((current) => ({
        ...current,
        loading: true,
        error: null,
        status: "loading",
      }));

      void instrumentService
        .resolve(query, controller.signal)
        .then((res) => {
          if (
            controller.signal.aborted ||
            requestId !== selectionRequestRef.current
          )
            return;
          if (res.status === "resolved" && res.instrument) {
            acceptResolved(res.instrument);
            return;
          }
          if (res.status === "ambiguous") {
            setSelection({
              instrument: null,
              status: "ambiguous",
              message:
                res.message ??
                "Multiple supported instruments matched your search.",
              loading: false,
              error: null,
            });
            return;
          }
          if (res.status === "unsupported") {
            setSelection({
              instrument: null,
              status: "unsupported",
              message:
                res.message ??
                "This instrument was recognized, but market data is unavailable.",
              loading: false,
              error: null,
            });
            return;
          }
          if (res.status === "not_found") {
            setSelection({
              instrument: null,
              status: "not_found",
              message: res.message ?? "No supported instrument was found.",
              loading: false,
              error: null,
            });
            return;
          }
          setSelection({
            instrument: null,
            status: "error",
            message: "Unable to resolve the selected instrument.",
            loading: false,
            error: "Unable to resolve the selected instrument.",
          });
        })
        .catch((caught: unknown) => {
          if (controller.signal.aborted || requestId !== selectionRequestRef.current) return;
          const errorMessage =
            caught instanceof Error
              ? caught.message
              : "Unable to resolve the selected instrument.";
          setSelection({
            instrument: null,
            status: "error",
            message: errorMessage,
            loading: false,
            error: errorMessage,
          });
        });

      return () => {
        controller.abort();
      };
    }

    if (
      requestedInstrumentId &&
      !isCanonical &&
      rawInstrument &&
      rawInstrument.includes(":")
    ) {
      setSelection({
        instrument: null,
        status: "error",
        message: "Invalid instrument identifier in the URL.",
        loading: false,
        error: "Invalid instrument identifier in the URL.",
      });
      return () => controller.abort();
    }

    if (!requestedInstrumentId) {
      setSelection({
        instrument: null,
        status: "error",
        message: "No instrument selected.",
        loading: false,
        error: "No instrument selected.",
      });
      return () => controller.abort();
    }

    if (selection.instrument?.instrument_id === requestedInstrumentId) {
      if (hasLegacyParams || !rawInstrument) acceptResolved(selection.instrument);
      else setSelection(current => current.loading ? { ...current, loading: false, status: "resolved" } : current);
      return undefined;
    }

    setSelection((current) => ({
      ...current,
      loading: true,
      error: null,
      status: "loading",
    }));

    void instrumentService
      .get(requestedInstrumentId, controller.signal)
      .then((instrument) => {
        if (controller.signal.aborted || requestId !== selectionRequestRef.current) return;
        acceptResolved(instrument);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted || requestId !== selectionRequestRef.current) return;
        const message =
          caught instanceof Error
            ? caught.message
            : "Unable to load instrument details.";
        setSelection({
          instrument: null,
          status: "error",
          message,
          loading: false,
          error: message,
        });
      });

    return () => {
      controller.abort();
    };
  }, [
    canonicalParts,
    hasLegacyParams,
    legacyQuery,
    instrumentWorkspace,
    rawInstrument,
    rawMarket,
    rawExchange,
    rawSymbol,
    requestedInstrumentId,
    selection.instrument,
    setParams,
    superView,
    watchlist,
  ]);

  // A canonical URL can change before the resolver completes. Project the
  // requested identity during that gap so consumers never label old data with
  // the new selection or keep showing the old resolved quote.
  const hasTarget = instrumentWorkspace && Boolean(requestedInstrumentId || legacyQuery);
  const resolvingNewIdentity = Boolean(hasTarget && selection.instrument
    && selection.instrument.instrument_id !== requestedInstrumentId);
  const instrument = resolvingNewIdentity || !hasTarget ? null : selection.instrument;
  const capabilities = instrument?.capabilities ?? null;
  const resolvedIdentity = useMemo<IdentityParts | null>(() => {
    if (instrument) {
      return {
        instrumentId: instrument.instrument_id,
        market: instrument.market,
        exchange: instrument.exchange,
        symbol: instrument.symbol,
      };
    }
    if (!hasTarget) return null;
    if (canonicalParts) {
      return canonicalParts;
    }
    if (rawSymbol) {
      const market: Market = rawMarket ?? "india";
      const exchange = rawExchange ?? exchangeForMarket(market);
      return {
        instrumentId: instrumentIdFromLegacy(rawSymbol, market, exchange),
        market,
        exchange,
        symbol: rawSymbol,
      };
    }
    if (rawInstrument && rawInstrument.includes(":")) {
      return identityFromId(rawInstrument);
    }
    return null;
  }, [
    canonicalParts,
    hasTarget,
    instrument,
    rawExchange,
    rawInstrument,
    rawMarket,
    rawSymbol,
  ]);

  const market = instrument?.market ?? resolvedIdentity?.market ?? "crypto";
  const symbol = instrument?.symbol ?? resolvedIdentity?.symbol ?? "";
  const exchange = instrument?.exchange ?? resolvedIdentity?.exchange ?? "";
  const name = instrument?.name ?? symbol;
  const currency = instrument?.currency ?? "";
  const enabled = Boolean(instrument || resolvedIdentity);
  const instrumentId =
    instrument?.instrument_id ?? resolvedIdentity?.instrumentId ?? "";

  const timeframes = useMemo<TimeframeOption[]>(() => {
    if (capabilities?.supported_intervals?.length) {
      return timeframesForIntervals(capabilities.supported_intervals);
    }
    return timeframesFor(market);
  }, [capabilities, market]);

  // A bare route (sidebar navigation drops the query string) restores the
  // persisted timeframe during render, before the workspace mounts. Otherwise
  // the workspace's child effect would overwrite the persisted 4h selection
  // with the default 1d before this provider could restore it.
  const bareRoute =
    !params.has("instrument")
    && !params.has("symbol")
    && !params.has("interval")
    && !params.has("days");
  const persistedView = bareRoute ? analyticsViewStore.get() : null;
  const requestedInterval = params.get("interval") ?? (superView ? readSuperView().interval : persistedView?.interval) ?? "1d";
  const interval = normalizeIntervalForIntervals(
    timeframes.map((option) => option.id),
    requestedInterval,
  );
  const daysParam = params.get("days");
  const days = daysParam !== null
    ? asDays(daysParam, interval)
    : !superView && persistedView && persistedView.interval === interval
      ? persistedView.days
      : defaultDaysFor(interval);

  const refs = useMemo(
    () =>
      watchlist && instrument && instrumentId
        ? [
          {
            instrument_id: instrumentId,
            symbol,
            market,
            exchange,
            currency: currency || undefined,
          },
        ]
        : [],
    [currency, exchange, instrument, instrumentId, market, symbol, watchlist],
  );

  useEffect(() => {
    if (instrument && rawInstrument === instrument.instrument_id) rememberSymbol(instrument);
  }, [instrument, rawInstrument]);

  useEffect(() => {
    if (superView && instrument && rawInstrument === instrument.instrument_id) {
      saveSuperView({ instrumentId: instrument.instrument_id, interval });
    }
  }, [superView, instrument, rawInstrument, interval]);

  const { quotes, loading: quoteLoading, refresh } = useQuotes(refs);
  const live = quotes.get(instrumentId) ?? null;

  const quote = useMemo<SelectedQuote | null>(() => {
    if (!live) {
      return null;
    }
    return {
      last: live.price,
      previous: live.previous_close,
      change: live.day_change,
      changePct: live.day_change_pct,
      high: live.day_high,
      low: live.day_low,
      yearHigh: live.high_52_week,
      yearLow: live.low_52_week,
      volume: live.volume,
      source: live.provider,
      freshness: live.freshness,
      instrumentId: live.instrument_id,
      providerSymbol: live.provider_symbol,
      currency: live.currency,
      providerSession: live.provider_session,
      marketStatus: live.market_status,
      observationAt: live.quote_time,
      asOf: live.quote_time ?? live.retrieved_at,
      isStale: live.is_stale,
      isAdjusted: live.is_adjusted ?? null,
      interval,
    };
  }, [interval, live]);

  const resolutionStatus = resolvingNewIdentity ? 'loading' : selection.status;
  const loading = hasTarget && (resolvingNewIdentity || selection.loading);
  const errorMessage = !hasTarget || resolvingNewIdentity ? null : messageForStatus(
    resolutionStatus,
    selection.error ?? selection.message ?? null,
  );

  const value = useMemo<SelectedInstrumentValue>(
    () => ({
      symbol,
      name,
      market,
      exchange,
      currency,
      instrumentId,
      instrument,
      capabilities,
      timeframes,
      interval,
      days,
      enabled,
      loading,
      quote,
      quoteLoading,
      error: errorMessage,
      resolutionStatus,
      reload: () => {
        if (selection.instrument?.instrument_id) {
          selectionRequestRef.current += 1;
        }
        refresh();
      },
    }),
    [
      selection.instrument?.instrument_id,
      capabilities,
      currency,
      days,
      enabled,
      errorMessage,
      exchange,
      instrument,
      instrumentId,
      interval,
      market,
      name,
      quote,
      quoteLoading,
      refresh,
      loading,
      resolutionStatus,
      symbol,
      timeframes,
    ],
  );

  return (
    <SelectedInstrumentContext.Provider value={value}>
      {children}
    </SelectedInstrumentContext.Provider>
  );
}

export function useSelectedInstrument(): SelectedInstrumentValue {
  const context = useContext(SelectedInstrumentContext);
  if (!context) {
    throw new Error(
      "useSelectedInstrument must be used inside <SelectedInstrumentProvider>",
    );
  }
  return context;
}
