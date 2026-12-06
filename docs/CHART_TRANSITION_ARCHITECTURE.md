# Chart transition architecture

The instrument and timeframe controls change the requested selection immediately. Analytics keeps the displayed snapshot, timeframe label, price scale and live candle subscription together until the requested snapshot passes validation. Failed optional loads show the provider error and a retry action beside the retained chart. An obsolete response can populate a compatible cache without committing to the active selection.

The mounted chart replaces candle and indicator data when the displayed dataset changes. The old plot is captured as a pointer-transparent canvas and fades out over 210 ms. The new plot eases to its viewport over 275 ms. A normal candle update uses the incremental series path when its timestamp and revision permit it. User pointer and wheel interactions, a new selection and unmount cancel the transition. Reduced motion commits the new plot and viewport immediately.

The viewport is stored per instrument and timeframe, including whether it was following the newest candle. A historical view restores its saved range. A following view tracks appended candles. Candle and volume data share the same instrument, timeframe and price basis. Child updates stay independent of the viewport animation and countdown.

The snapshot loader retains at most 160 verified dataset identities for immediate reuse within a 12-second window. The live candle endpoint can refresh that identity. A reload or expired identity consults the local metadata endpoint and checks IndexedDB before requesting a new backend snapshot. Provider, symbol, session, adjustment, aggregation, dataset revision and corporate-action basis remain part of validation. A pending or incompatible basis invalidates the displayed chart. Optional historical requests can be aborted when the user leaves that selection.

Chart labels display the browser’s local time. Candle timestamps, provider boundaries, exchange calendars and server-clock correction remain the inputs for calculating the close and countdown.
