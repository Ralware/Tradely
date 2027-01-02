# Smart Screener filter matrix

Generated from the version 1 registry. The source column classifies the input. All age, duration, distance, lifecycle, confluence and comparison operations are derived by Tradely. Every condition has its own evaluation timeframe. The FVG source can differ. See the [guide](smart-screener.md) for formulas, availability and matching rules.

| Operator set | Available choices |
| --- | --- |
| 1 | Within, Latest, Exactly, Older than, Age range, Min occurrences, Max occurrences, Exists, Absent |
| 2 | Present, Distance, Above price, Below price, Inside, At boundary, Approaching, Price level, Origin age, Confirmation age, Last interaction |
| 3 | Active, Inactive, At least, At most, Changed within, Duration range |
| 4 | Value |
| 5 | Present, Distance, Above price, Below price, Inside, At boundary, Approaching, Price level, Origin age, Confirmation age, Last interaction, Width, Midpoint, Midpoint distance, Untouched, Partial, Fully touched, Penetration %, Retests, Retest age, Overlapping, With FVG, With OB, With structure, Opposite bias |
| 6 | Present, Distance, Above price, Below price, Inside, At boundary, Approaching, Price level, Origin age, Confirmation age, Last interaction, Width, Midpoint, Midpoint distance, Untouched, Partial, Fully touched, Penetration %, Retests, Retest age |
| 7 | Present, Distance, Above price, Below price, Inside, At boundary, Approaching, Price level, Origin age, Confirmation age, Last interaction, Width, Midpoint, Midpoint distance, Untouched, Partial, Fully touched, Penetration %, Retests, Retest age, Overlapping, With FVG, With OB, With structure, Opposite bias, Internal + swing OB |
| 8 | Present, Distance, Above price, Below price, Inside, At boundary, Approaching, Price level, Origin age, Confirmation age, Last interaction, Multiple levels, With FVG, With OB |
| 9 | Distance |

Distance, width and midpoint distance support percentage, ATR or absolute units. Measurements support greater than, at least, less than, at most, equal, between and outside. For candidates, choose nearest, newest, oldest, largest, smallest, least or most filled, any or all.

## Internal structure

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Internal High pivot | Internal High | SMC | event | 1 |
| Latest Internal High | Latest Internal High | SMC | level | 2 |
| Internal Low pivot | Internal Low | SMC | event | 1 |
| Latest Internal Low | Latest Internal Low | SMC | level | 2 |
| Internal bullish trend | Internal bullish trend | SMC | state | 3 |
| Internal bearish trend | Internal bearish trend | SMC | state | 3 |
| Internal neutral trend | Internal neutral trend | SMC | state | 3 |
| Internal trend duration | Internal trend duration | Derived | number | 4 |
| Internal breakout | Internal breakout | Derived | event | 1 |
| Internal Bullish BOS | Internal Bullish BOS | SMC | event | 1 |
| Internal Bullish CHoCH | Internal Bullish CHoCH | SMC | event | 1 |
| Internal Bearish BOS | Internal Bearish BOS | SMC | event | 1 |
| Internal Bearish CHoCH | Internal Bearish CHoCH | SMC | event | 1 |

## Swing structure

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Swing High pivot | Swing High | SMC | event | 1 |
| Latest Swing High | Latest Swing High | SMC | level | 2 |
| Swing Low pivot | Swing Low | SMC | event | 1 |
| Latest Swing Low | Latest Swing Low | SMC | level | 2 |
| Swing bullish trend | Swing bullish trend | SMC | state | 3 |
| Swing bearish trend | Swing bearish trend | SMC | state | 3 |
| Swing neutral trend | Swing neutral trend | SMC | state | 3 |
| Swing trend duration | Swing trend duration | Derived | number | 4 |
| Swing breakout | Swing breakout | Derived | event | 1 |
| Swing Bullish BOS | Swing Bullish BOS | SMC | event | 1 |
| Swing Bullish CHoCH | Swing Bullish CHoCH | SMC | event | 1 |
| Swing Bearish BOS | Swing Bearish BOS | SMC | event | 1 |
| Swing Bearish CHoCH | Swing Bearish CHoCH | SMC | event | 1 |
| Structure alignment | Structure alignment | Derived | state | 3 |
| Structure disagreement | Structure disagreement | Derived | state | 3 |
| Higher high (HH) | HH | SMC | event | 1 |
| Higher low (HL) | HL | SMC | event | 1 |
| Lower high (LH) | LH | SMC | event | 1 |
| Lower low (LL) | LL | SMC | event | 1 |

Plain gap and block names use only active zones for operator set 1. The separately named formation filters include invalidated zones. The Active variants expose measurements and candidate selection.

## Fair value gaps

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Bullish FVG | Bullish FVG | SMC | event | 1 |
| Bullish FVG formation | Bullish FVG formation | SMC | event | 1 |
| Active Bullish FVG | Active Bullish FVG | SMC | zone | 5 |
| Invalidated Bullish FVG | Invalidated Bullish FVG | SMC | zone | 6 |
| Active Bullish FVG count | Bullish FVG count | Derived | number | 4 |
| Bullish FVG invalidation | Bullish FVG Invalidation | SMC | event | 1 |
| Bullish FVG retest | Bullish FVG retest | Derived | event | 1 |
| Bearish FVG | Bearish FVG | SMC | event | 1 |
| Bearish FVG formation | Bearish FVG formation | SMC | event | 1 |
| Active Bearish FVG | Active Bearish FVG | SMC | zone | 5 |
| Invalidated Bearish FVG | Invalidated Bearish FVG | SMC | zone | 6 |
| Active Bearish FVG count | Bearish FVG count | Derived | number | 4 |
| Bearish FVG invalidation | Bearish FVG Invalidation | SMC | event | 1 |
| Bearish FVG retest | Bearish FVG retest | Derived | event | 1 |

## Order blocks

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Internal Bullish Order Block | internal Bullish OB | SMC | event | 1 |
| Internal Bullish Order Block formation | internal Bullish OB formation | SMC | event | 1 |
| Active Internal Bullish Order Block | Active internal Bullish OB | SMC | zone | 7 |
| Invalidated Internal Bullish Order Block | Invalidated internal Bullish OB | SMC | zone | 6 |
| Active Internal Bullish Order Block count | internal Bullish OB count | Derived | number | 4 |
| Internal Bullish Order Block breakout | internal Bullish OB Breakout | SMC | event | 1 |
| Internal Bullish Order Block retest | internal Bullish OB retest | Derived | event | 1 |
| Swing Bullish Order Block | swing Bullish OB | SMC | event | 1 |
| Swing Bullish Order Block formation | swing Bullish OB formation | SMC | event | 1 |
| Active Swing Bullish Order Block | Active swing Bullish OB | SMC | zone | 7 |
| Invalidated Swing Bullish Order Block | Invalidated swing Bullish OB | SMC | zone | 6 |
| Active Swing Bullish Order Block count | swing Bullish OB count | Derived | number | 4 |
| Swing Bullish Order Block breakout | swing Bullish OB Breakout | SMC | event | 1 |
| Swing Bullish Order Block retest | swing Bullish OB retest | Derived | event | 1 |
| Internal Bearish Order Block | internal Bearish OB | SMC | event | 1 |
| Internal Bearish Order Block formation | internal Bearish OB formation | SMC | event | 1 |
| Active Internal Bearish Order Block | Active internal Bearish OB | SMC | zone | 7 |
| Invalidated Internal Bearish Order Block | Invalidated internal Bearish OB | SMC | zone | 6 |
| Active Internal Bearish Order Block count | internal Bearish OB count | Derived | number | 4 |
| Internal Bearish Order Block breakout | internal Bearish OB Breakout | SMC | event | 1 |
| Internal Bearish Order Block retest | internal Bearish OB retest | Derived | event | 1 |
| Swing Bearish Order Block | swing Bearish OB | SMC | event | 1 |
| Swing Bearish Order Block formation | swing Bearish OB formation | SMC | event | 1 |
| Active Swing Bearish Order Block | Active swing Bearish OB | SMC | zone | 7 |
| Invalidated Swing Bearish Order Block | Invalidated swing Bearish OB | SMC | zone | 6 |
| Active Swing Bearish Order Block count | swing Bearish OB count | Derived | number | 4 |
| Swing Bearish Order Block breakout | swing Bearish OB Breakout | SMC | event | 1 |
| Swing Bearish Order Block retest | swing Bearish OB retest | Derived | event | 1 |

## Equal levels

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Equal highs (EQH) | EQH | SMC | event | 1 |
| Latest EQH | Latest EQH | SMC | level | 2 |
| EQH touch | EQH touch | Derived | event | 1 |
| EQH breakout | EQH breakout | Derived | event | 1 |
| EQH retest | EQH retest | Derived | event | 1 |
| EQH rejection | EQH rejection | Derived | event | 1 |
| EQH sweep | EQH sweep | Derived | event | 1 |
| Equal lows (EQL) | EQL | SMC | event | 1 |
| Latest EQL | Latest EQL | SMC | level | 2 |
| EQL touch | EQL touch | Derived | event | 1 |
| EQL breakout | EQL breakout | Derived | event | 1 |
| EQL retest | EQL retest | Derived | event | 1 |
| EQL rejection | EQL rejection | Derived | event | 1 |
| EQL sweep | EQL sweep | Derived | event | 1 |

## Extremes

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Strong High | Strong High | SMC | level | 2 |
| Strong High touch | Strong High touch | Derived | event | 1 |
| Strong High breakout | Strong High breakout | Derived | event | 1 |
| Strong High retest | Strong High retest | Derived | event | 1 |
| Strong High rejection | Strong High rejection | Derived | event | 1 |
| Strong High sweep | Strong High sweep | Derived | event | 1 |
| Strong Low | Strong Low | SMC | level | 2 |
| Strong Low touch | Strong Low touch | Derived | event | 1 |
| Strong Low breakout | Strong Low breakout | Derived | event | 1 |
| Strong Low retest | Strong Low retest | Derived | event | 1 |
| Strong Low rejection | Strong Low rejection | Derived | event | 1 |
| Strong Low sweep | Strong Low sweep | Derived | event | 1 |
| Weak High | Weak High | SMC | level | 2 |
| Weak High touch | Weak High touch | Derived | event | 1 |
| Weak High breakout | Weak High breakout | Derived | event | 1 |
| Weak High retest | Weak High retest | Derived | event | 1 |
| Weak High rejection | Weak High rejection | Derived | event | 1 |
| Weak High sweep | Weak High sweep | Derived | event | 1 |
| Weak Low | Weak Low | SMC | level | 2 |
| Weak Low touch | Weak Low touch | Derived | event | 1 |
| Weak Low breakout | Weak Low breakout | Derived | event | 1 |
| Weak Low retest | Weak Low retest | Derived | event | 1 |
| Weak Low rejection | Weak Low rejection | Derived | event | 1 |
| Weak Low sweep | Weak Low sweep | Derived | event | 1 |

## Previous periods

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| PDH | PDH | SMC | level | 2 |
| PDH touch | PDH touch | Derived | event | 1 |
| PDH breakout | PDH breakout | Derived | event | 1 |
| PDH retest | PDH retest | Derived | event | 1 |
| PDH rejection | PDH rejection | Derived | event | 1 |
| PDH sweep | PDH sweep | Derived | event | 1 |
| PDL | PDL | SMC | level | 2 |
| PDL touch | PDL touch | Derived | event | 1 |
| PDL breakout | PDL breakout | Derived | event | 1 |
| PDL retest | PDL retest | Derived | event | 1 |
| PDL rejection | PDL rejection | Derived | event | 1 |
| PDL sweep | PDL sweep | Derived | event | 1 |
| PWH | PWH | SMC | level | 2 |
| PWH touch | PWH touch | Derived | event | 1 |
| PWH breakout | PWH breakout | Derived | event | 1 |
| PWH retest | PWH retest | Derived | event | 1 |
| PWH rejection | PWH rejection | Derived | event | 1 |
| PWH sweep | PWH sweep | Derived | event | 1 |
| PWL | PWL | SMC | level | 2 |
| PWL touch | PWL touch | Derived | event | 1 |
| PWL breakout | PWL breakout | Derived | event | 1 |
| PWL retest | PWL retest | Derived | event | 1 |
| PWL rejection | PWL rejection | Derived | event | 1 |
| PWL sweep | PWL sweep | Derived | event | 1 |
| PMH | PMH | SMC | level | 2 |
| PMH touch | PMH touch | Derived | event | 1 |
| PMH breakout | PMH breakout | Derived | event | 1 |
| PMH retest | PMH retest | Derived | event | 1 |
| PMH rejection | PMH rejection | Derived | event | 1 |
| PMH sweep | PMH sweep | Derived | event | 1 |
| PML | PML | SMC | level | 2 |
| PML touch | PML touch | Derived | event | 1 |
| PML breakout | PML breakout | Derived | event | 1 |
| PML retest | PML retest | Derived | event | 1 |
| PML rejection | PML rejection | Derived | event | 1 |
| PML sweep | PML sweep | Derived | event | 1 |

## Structural candidates

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Support | Support | Derived | level | 8 |
| Support touch | Support touch | Derived | event | 1 |
| Support breakdown | Support breakout | Derived | event | 1 |
| Support retest | Support retest | Derived | event | 1 |
| Support rejection | Support rejection | Derived | event | 1 |
| Support sweep | Support sweep | Derived | event | 1 |
| Resistance | Resistance | Derived | level | 8 |
| Resistance touch | Resistance touch | Derived | event | 1 |
| Resistance breakout | Resistance breakout | Derived | event | 1 |
| Resistance retest | Resistance retest | Derived | event | 1 |
| Resistance rejection | Resistance rejection | Derived | event | 1 |
| Resistance sweep | Resistance sweep | Derived | event | 1 |
| Room to next support | Next Support | Derived | level | 9 |
| Room to next resistance | Next Resistance | Derived | level | 9 |

## Range

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Inside Premium | Premium | SMC | state | 3 |
| Premium zone | Premium boundary | SMC | level | 2 |
| Premium entry | Premium entry | Derived | event | 1 |
| Premium exit | Premium exit | Derived | event | 1 |
| Inside Discount | Discount | SMC | state | 3 |
| Discount zone | Discount boundary | SMC | level | 2 |
| Discount entry | Discount entry | Derived | event | 1 |
| Discount exit | Discount exit | Derived | event | 1 |
| Inside Equilibrium | Equilibrium | SMC | state | 3 |
| Equilibrium zone | Equilibrium boundary | SMC | level | 2 |
| Equilibrium entry | Equilibrium entry | Derived | event | 1 |
| Equilibrium exit | Equilibrium exit | Derived | event | 1 |
| Above equilibrium | Above equilibrium | Derived | state | 3 |
| Below equilibrium | Below equilibrium | Derived | state | 3 |
| Upper half | Upper half | Derived | state | 3 |
| Lower half | Lower half | Derived | state | 3 |
| Swing percentile | Swing percentile | Derived | number | 4 |

## Momentum

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Positive Rising Momentum | positiveRising | LazyBear | state | 3 |
| Positive Falling Momentum | positiveFalling | LazyBear | state | 3 |
| Negative Rising Momentum | negativeRising | LazyBear | state | 3 |
| Negative Falling Momentum | negativeFalling | LazyBear | state | 3 |
| Positive momentum | Positive momentum | Derived | state | 3 |
| Negative momentum | Negative momentum | Derived | state | 3 |
| Zero momentum | Zero momentum | Derived | state | 3 |
| Momentum rising | Momentum rising | Derived | state | 3 |
| Momentum falling | Momentum falling | Derived | state | 3 |
| Momentum alignment | Momentum alignment | Derived | state | 3 |
| Momentum disagreement | Momentum disagreement | Derived | state | 3 |
| Bullish zero crossover | Bullish zero crossover | Derived | event | 1 |
| Bearish zero crossover | Bearish zero crossover | Derived | event | 1 |
| Negative to positive | Negative to positive | Derived | event | 1 |
| Positive to negative | Positive to negative | Derived | event | 1 |
| Positive falling to rising | Positive falling to rising | Derived | event | 1 |
| Negative falling to rising | Negative falling to rising | Derived | event | 1 |
| Momentum reversal | Momentum reversal | Derived | event | 1 |
| Bullish divergence | Bullish divergence | Derived | event | 1 |
| Bearish divergence | Bearish divergence | Derived | event | 1 |
| Momentum | Momentum | LazyBear | number | 4 |
| Previous momentum | Previous momentum | Derived | number | 4 |
| Momentum slope | Momentum slope | Derived | number | 4 |
| Momentum acceleration | Momentum acceleration | Derived | number | 4 |
| Momentum duration | Momentum duration | Derived | number | 4 |
| Momentum change | Momentum change | Derived | number | 4 |
| Momentum deceleration | Momentum deceleration | Derived | number | 4 |
| Normalized momentum | Normalized momentum | Derived | number | 4 |
| Relative strength | Relative strength | Derived | number | 4 |

## Squeeze

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| Squeeze On | squeezeOn | LazyBear | state | 3 |
| Squeeze Off | squeezeOff | LazyBear | state | 3 |
| No Squeeze | noSqueeze | LazyBear | state | 3 |
| Squeeze duration | Squeeze duration | Derived | number | 4 |
| Squeeze activation | Squeeze activation | Derived | event | 1 |
| Squeeze release | Squeeze release | Derived | event | 1 |
| Bullish release | Bullish release | Derived | event | 1 |
| Bearish release | Bearish release | Derived | event | 1 |
| Rising release | Rising release | Derived | event | 1 |
| Falling release | Falling release | Derived | event | 1 |

## SuperTrend

| Filter | Key | Source | Kind | Operator set |
| --- | --- | --- | --- | --- |
| SuperTrend buy | SuperTrend buy | SuperTrend | event | 1 |
| SuperTrend sell | SuperTrend sell | SuperTrend | event | 1 |
| SuperTrend bullish | SuperTrend bullish | SuperTrend | state | 3 |
| SuperTrend bearish | SuperTrend bearish | SuperTrend | state | 3 |
| SuperTrend band | SuperTrend band | SuperTrend | number | 4 |
