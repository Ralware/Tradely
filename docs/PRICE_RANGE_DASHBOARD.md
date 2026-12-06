# Price range dashboard

The daily card uses the current UTC crypto day or the current regular equity session. After equity close it shows the most recent available session. The monthly card selects month to date or trailing calendar month. The annual card selects trailing 52 weeks or year to date. These calculations use daily candles regardless of the chart interval.

Let P be the current observed mark and L and H the extrema. The marker position is 100 × (P − L) ÷ (H − L). Absolute distances are P − L and H − P. Distance percentages use L and H as their denominators. The separate moves to the endpoints use P as the denominator. A flat range has no numeric position. Out-of-range marks retain the calculated distance and only the graphical marker is clamped.

Confirmed extrema are cached by series identity, revision and period boundary. The daily forming candle can revise applicable extrema until it is confirmed. Yahoo equity comparisons use split-adjusted OHLC and timestamped regular-session marks. Range details expose dates, adjustment and partial coverage. The user can add separate high and low overlays to the chart.
