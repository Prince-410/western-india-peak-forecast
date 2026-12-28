# Western India peak-demand forecast

Every evening, this project forecasts the next day's highest electricity demand in Gujarat,
Maharashtra, Madhya Pradesh, Chhattisgarh and Goa. Each forecast is saved here before the day begins
and graded against Grid-India's official figure the day after.

**[See tomorrow's forecast](https://prince-410.github.io/western-india-peak-forecast/)**

The official record starts with the forecast for 11 January 2027. Earlier ones are rehearsals: public,
but not counted. Results after the first 95 days are due on 16 April.

## How good is it?

Before launch, we replayed the 270 evenings before 1 April to 26 December 2026, each time using only
what was known then. This is the average miss, as a share of the official figure:

<!-- results -->

"Range held" counts the days on which the official figure fell inside the likely range, which is built
to hold it 8 times out of 10. A replay is not a public record. The live score is on the
[web page](https://prince-410.github.io/western-india-peak-forecast/).

## How a day works

All times are Indian Standard Time.

| Time | What happens |
|---|---|
| 14:07 | Yesterday's official report comes in, and the forecast made for that day is graded |
| 19:30 | Cut-off: nothing that arrives later is used |
| 19:37 | Tomorrow is forecast in five ways, from "same day last week" to LightGBM and Google's TimesFM 2.5. All five are saved to GitHub, then the web page is updated. |
| Midnight | The window closes. A day without a forecast stays a missed day. |

GitHub's timer often starts jobs late, so the evening job has four tries before midnight.

## Check it yourself

1. **Was it made in advance?** Open any file in [`forecasts/`](forecasts) and click "History". There is
   one commit. GitHub, not this project, set its date and signed it, so it could not have been
   backdated.
2. **Was anything changed later?** In a full clone, this prints nothing:
   `git log --diff-filter=MDRT --name-only -- 'forecasts/*/*.json'`
3. **Is the grading right?** [`scores/scores.csv`](scores) has every forecast beside the official
   figure, which you can compare with the
   [daily reports on Grid-India's website](https://grid-india.in/).

## What is in here

| Folder | Contents |
|---|---|
| [`forecasts/`](forecasts) | One file per day: all five methods, their ranges, and the data they used |
| [`scores/`](scores) | Every forecast graded |
| [`data/`](data) | Official peaks for all states since 2019, weather forecasts as they stood each day, holidays |
| [`docs/METHOD.md`](docs/METHOD.md) | How the forecast is made, and the rules of the record |
| [`docs/MISSES.md`](docs/MISSES.md) | The worst misses and what caused them |
| [`src/peakcast/`](src/peakcast) | The code that makes, saves and grades the forecasts |
| [`src/peakcast_page/`](src/peakcast_page) | The web page |
| [`relay/`](relay) | A small function in Mumbai, because Grid-India's site refuses connections from abroad |

## Run it

You need Python 3.12 or newer.

```
pip install -e .
peakcast build-db                       # everything in one SQLite file, build/peakcast.db
peakcast forecast --as-of 2026-10-14    # replay the evening before Gujarat's record
```

`pip install -e ".[timesfm]"` adds TimesFM (a download of about 1 GB). Without it, replays use its
stored answers. `pip install -e ".[dev]"` and then `pytest` runs the tests.

## Credits

Official figures come from [Grid-India](https://grid-india.in/)'s daily reports, and the 2019 to 2023
history from [Grid-Sentinel](https://github.com/HalcyonVector/Grid-Sentinel) (MIT). Weather data by
[Open-Meteo.com](https://open-meteo.com/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)),
from ECMWF. Holidays start from the [`holidays`](https://github.com/vacanza/holidays) package.
[TimesFM](https://github.com/google-research/timesfm) is by Google Research.

This is an independent project with no link to Grid-India or any utility. Do not use it to run a grid.
The code is under the [MIT licence](LICENSE).
