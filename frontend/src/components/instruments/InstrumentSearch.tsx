import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { useInstrumentSearch } from '../../hooks/useInstrumentSearch';
import { instrumentService } from '../../services/instrumentService';
import type { Instrument, InstrumentCandidate } from '../../types/api';
import { AnchoredPopover, revealPopoverOption } from '../common/AnchoredPopover';
import { InstrumentOption } from './InstrumentOption';

type SelectableInstrument = Instrument | InstrumentCandidate;

export function InstrumentSearch({
  value,
  placeholder = 'Search Ticker Or Name',
  onSelect,
  onQueryEdit,
  inputId,
  ariaLabel = 'Instrument Search',
  autoFocus = false,
  disabled = false,
  clearOnSelect = false,
}: {
  value?: string;
  placeholder?: string;
  onQueryEdit?: () => void;
  onSelect: (instrument: Instrument) => void;
  inputId?: string;
  ariaLabel?: string;
  autoFocus?: boolean;
  disabled?: boolean;
  clearOnSelect?: boolean;
}) {
  const [query, setQuery] = useState(value ?? '');
  const listboxId = useId();
  const [open, setOpen] = useState(false);
  const search = useInstrumentSearch(query, open && !disabled);
  const selectionRequest = useRef<AbortController | null>(null);
  const [resolutionError, setResolutionError] = useState<string | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const cancelSelection = useCallback(() => {
    selectionRequest.current?.abort();
    selectionRequest.current = null;
    setSelecting(false);
    setResolutionError(null);
  }, []);

  useLayoutEffect(() => {
    cancelSelection();
    if (value !== undefined) setQuery(value);
    if (disabled) setOpen(false);
    return () => selectionRequest.current?.abort();
  }, [cancelSelection, value, disabled]);

  // Moving focus closes the menu and lets an explicitly chosen listing finish resolving.
  function dismiss() {
    setOpen(false);
    setActiveIndex(0);
  }

  async function choose(source: SelectableInstrument) {
    if (disabled || !open || selectionRequest.current) return;
    const request = new AbortController();
    selectionRequest.current = request;
    setSelecting(true);
    setResolutionError(null);
    try {
      const instrument = await instrumentService.get(source.instrument_id, request.signal);
      if (request.signal.aborted) return;
      onSelect(instrument);
      setOpen(false);
      setActiveIndex(0);
      setQuery(clearOnSelect ? '' : instrument.symbol);
    } catch (error) {
      if (!request.signal.aborted) {
        setResolutionError(error instanceof Error ? error.message : 'Could not resolve the selected instrument');
      }
    } finally {
      if (selectionRequest.current === request) {
        selectionRequest.current = null;
        setSelecting(false);
      }
    }
  }

  const dropdownItems = useMemo<SelectableInstrument[]>(() => {
    const result = search.result;
    if (!result) return [];
    if (result.status === 'resolved' && result.instrument) {
      const match = result.instrument;
      return [match, ...result.candidates.filter(candidate => candidate.instrument_id !== match.instrument_id)];
    }
    return result.status === 'ambiguous' ? result.candidates : [];
  }, [search.result]);

  useEffect(() => {
    if (activeIndex >= dropdownItems.length) {
      setActiveIndex(Math.max(dropdownItems.length - 1, 0));
    }
  }, [activeIndex, dropdownItems.length]);

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Escape') {
      if (open && query.trim()) {
        event.preventDefault();
        event.stopPropagation();
      }
      cancelSelection();
      dismiss();
      return;
    }
    if (event.key === 'Enter' && open) event.preventDefault();
    if (!open && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
      event.preventDefault();
      setOpen(true);
      return;
    }
    if (!dropdownItems.length) {
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((index) => (index + 1) % dropdownItems.length);
      return;
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      setOpen(true);
      setActiveIndex((index) => (index - 1 + dropdownItems.length) % dropdownItems.length);
      return;
    }
    if (event.key !== 'Enter' || !open) {
      return;
    }
    event.preventDefault();
    const selected = dropdownItems[activeIndex] ?? dropdownItems[0];
    if (selected) {
      void choose(selected);
    }
  }

  const showDropdown = open && !disabled && query.trim().length > 0;
  const rows = dropdownItems;
  const activeId = rows[activeIndex] ? `${listboxId}-option-${rows[activeIndex].instrument_id}` : undefined;
  useLayoutEffect(() => {
    if (!showDropdown || !activeId) return;
    revealPopoverOption(listRef.current, document.getElementById(activeId));
  }, [showDropdown, activeId]);

  return (
    <div>
      <input
        ref={inputRef}
        id={inputId}
        value={query}
        onChange={(event) => {
          cancelSelection();
          onQueryEdit?.();
          setQuery(event.target.value);
          setActiveIndex(0);
          setOpen(true);
        }}
        onClick={() => setOpen(true)}
        onFocus={() => setOpen(true)}
        onBlur={dismiss}
        onKeyDown={onKeyDown}
        placeholder={placeholder}
        aria-label={ariaLabel}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={showDropdown}
        aria-controls={showDropdown ? listboxId : undefined}
        aria-activedescendant={showDropdown ? activeId : undefined}
        autoComplete="off"
        autoFocus={autoFocus}
        disabled={disabled} />

      {!showDropdown && resolutionError && <p role="alert">{resolutionError}</p>}
      <AnchoredPopover
        open={showDropdown}
        anchorRef={inputRef}
        ref={listRef}
        matchAnchorWidth
        minWidth={180}
        onDismiss={dismiss}
        id={listboxId}
        role="listbox"
        aria-label="Instrument search results"
        onMouseDown={event => event.preventDefault()}>
        {resolutionError ? <p role="alert">{resolutionError}</p> : null}
        {search.loading ? (
          <p role="status">Recognizing Instrument…</p>
        ) : search.error ? (
          <p role="alert">{search.error}</p>
        ) : search.result?.status === 'ambiguous' ? (
          <>
            <p>
              {search.result?.message ?? 'Multiple Supported Instruments Found'}
            </p>
            {rows.map((candidate, index) => (
              <InstrumentOption
                key={candidate.instrument_id}
                id={`${listboxId}-option-${candidate.instrument_id}`}
                listing={candidate}
                disabled={selecting}
                active={index === activeIndex}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => void choose(candidate)} />
            ))}
          </>
        ) : search.result?.status === 'unsupported' ? (
          <p>
            {search.result?.message ?? 'Instrument Recognized — Market Data Unavailable'}
          </p>
        ) : search.result?.status === 'not_found' ? (
          <p>
            {search.result?.message ?? 'No Supported Instrument Found'}
          </p>
        ) : rows.length > 0 ? (
          rows.map((candidate, index) => (
            <InstrumentOption
              key={candidate.instrument_id}
              id={`${listboxId}-option-${candidate.instrument_id}`}
              listing={candidate}
              disabled={selecting}
              active={index === activeIndex}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => void choose(candidate)} />
          ))
        ) : null}
      </AnchoredPopover>
    </div>
  );
}
