# Method

## What is being forecast

Grid-India's daily Power Supply Position report lists each state's "Max. Demand Met during the day
(MW)". That is the highest demand served at any moment between midnight and midnight. It is not the
evening peak: in October 2026 the Western Region's highest demand came between 15:30 and 16:04 on 29
of 30 days for which the report gives a time.

The report for a day comes out the next morning. So on the evening of the 14th, the newest official
figure is for the 13th, and the forecast is for the 15th.

## What is known each evening

Nothing that becomes public after 19:30 IST is used.

| Input | Newest value at 19:30 | Source |
|---|---|---|
| Official peaks | Yesterday's | Grid-India's Excel reports since January 2024. 2019 to 2023 comes from the [Grid-Sentinel](https://github.com/HalcyonVector/Grid-Sentinel) project's copy, which agreed with the official files on all but one of 41,523 figures we could compare. |
| Weather | Today's 00 UTC run of ECMWF's global model, which covers tomorrow | [Open-Meteo](https://open-meteo.com/) single-run archive, 18 cities, averaged to states by population |
| Holidays | The whole year | The open-source `holidays` package, with [corrections](../data/holiday_fixes.csv) where a state's own list differs |

Three details matter here:

- **Late reports.** Since June 2025, 91% of reports were out by noon, but four of 572 were not out by
  19:30 the next evening. On such a day the forecast is still made, from older figures, and says so.
- **Weather that had not been published yet.** Open-Meteo also offers a simpler "previous day"
  archive. For the hours after 17:30 IST it holds a run that only comes out late that night, so a
  backtest using it would be peeking. We use whole runs with a known start time instead. That archive
  begins on 14 March 2024.
- **Upload times.** Grid-India moved its website in spring 2025, so older files carry the date of the
  move. For reports before June 2025 we assume noon on the next day.

An [automatic test](../tests/test_no_peeking.py) replaces everything published after the cut-off with
nonsense and checks that the forecast stays the same.

## The five methods

All five are saved every evening.

1. **Same day last week.** The official peak seven days before the day being forecast.
2. **Latest official figure.** Repeat yesterday's peak. This is the harder one to beat in most states.
3. **LightGBM.** First, an estimate from the calendar alone: the recent level, times the usual effect
   of that weekday, times the effect each festival had in earlier years. LightGBM then predicts how
   far the real peak will land from that estimate, from tomorrow's weather, how it differs from the
   past week's, and recent demand. One model covers all five states and is refitted every night, with
   recent days counting more. Its settings were fixed before the replay and not tuned on it.
4. **TimesFM 2.5.** Google's open forecasting model, used without any training on our data. It sees up
   to 1,024 days of past peaks with festival drops taken out, and the expected festival effect is put
   back on its answer. It does not see the weather.
5. **The average of LightGBM and TimesFM.**

Festival effects are measured, not guessed. Each past festival day is compared with ordinary days
within three weeks of it. On Gujarati New Year's Day, for example, Gujarat's peak has fallen by 28 to
40% every year since 2019. Only festivals at least 300 days old are used, so the year being tested never feeds
into its own estimate.

## The likely range

The range is meant to hold the official figure on 8 days out of 10. Each method starts with its own
rough range. That range is then widened or narrowed, per state, by whatever amount would have made
it right on 80% of the last 90 graded days. A longer memory of 180 days was worse in the replay: the
ranges were too narrow in the monsoon and too wide in winter.

## Choosing the headline method

The web page shows one method per day, the same one for the whole live run. It was chosen by one rule,
fixed in advance: the lowest average miss across the five states from April 2025 to March 2026. April
to December 2026 was then used once, to check the choice.

<!-- results -->

One caution: a rough first test, run before this method was designed, covered both periods. So the
checking period was not completely unseen. The live record is the only fully clean test.

## Rules of the public record

- A forecast is saved between 19:30 and midnight IST on the evening before. The program refuses to
  save at any other time, and refuses to replace a forecast that is already there.
- The save goes through GitHub's `createCommitOnBranch` API. GitHub sets the date and signs the
  commit; the caller cannot choose either.
- The repository blocks force-pushes and deletion of the main branch, so history cannot be rewritten.
- The web page is updated only after the forecast is saved.
- A day without a forecast is shown as missed and never filled in later.
- If a method fails that evening, the next one takes its place: LightGBM, then TimesFM, then the
  latest official figure. The file names the method used and says why.

## Grading

- The miss is the gap between forecast and official figure, as a share of the official figure.
- If Grid-India publishes two files for the same day, the first one counts. So far a second file has
  never changed the peak of any of these five states.
- If the official report cannot be fetched, the Grid-Sentinel copy is used until it can.

## What is frozen

On 10 January 2027, before the first official forecast, GitHub tags the code as `v1.0`. That tag cannot
be moved afterwards. The code, the settings and the headline method then stay the same until the first
95 days have been graded, on 16 April 2027. LightGBM still learns from each new day.

Every forecast file records a fingerprint of the code that made it, which is git's own hash of the
`src/peakcast` folder. It should match the one you get from the tag:

```
git rev-parse v1.0:src/peakcast
```

If a fault has to be repaired before 16 April, it will be listed here with its date. Past forecasts
will not change.

## Limits

- It cannot foresee strikes, plant failures, or changes in the hours when farms are supplied.
- "Demand met" excludes demand that was cut off. The report lists shortages separately.
- A festival has only a handful of past examples, and those disagree with each other.
- Eighteen cities stand in for the weather of five states.
