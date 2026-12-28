# The worst misses

This page covers the replay: 635 evenings from April 2025 to December 2026, for five states, with
LightGBM as the headline method. Misses from the live record will be added on 16 April 2027.

Most days go quietly. Half of the 3,175 forecasts missed by less than 2%, and 85% by less than 5%. This
page is about the 93 (3%) that missed by more than 10%.

## What they have in common

- **Demand collapsed, and we did not see how far.** 77% of the big misses were too high.
- **Rain and festivals.** They cover 44% of the days, but 77% of the big misses.
- **The weather forecast was not to blame.** We made the ten worst forecasts again, this time with
  measured weather in place of forecast weather. No miss changed by more than 2.2 points. The model
  knew when rain was coming. It did not know how strongly demand would react.

| Kind of day | Share of days | Share of big misses | Average miss |
|---|---|---|---|
| Festival, or up to two days after | 12% | 29% | 3.8% |
| Rain, June to September | 27% | 38% | 3.4% |
| Rain, other months | 4% | 11% | 4.1% |
| Neither | 56% | 23% | 2.2% |

"Rain" means at least 5 mm forecast for the day itself or the day before, or 25 mm in the week before.

## The ten worst

Where several days in a row went wrong, only the worst one is listed. The last two columns are tests:
the same forecast with measured weather, and simply repeating the peak of the day before. Neither was
possible at the time, because that peak is only published the next morning.

| | Day | State | We said (MW) | Official (MW) | Miss | With measured weather | Repeating the day before |
|---|---|---|---|---|---|---|---|
| 1 | 7 May 2025 | Gujarat | 22,185 | 15,808 | +40.3% | +41.3% | +11.4% |
| 2 | 29 Oct 2026 | Chhattisgarh | 5,450 | 4,210 | +29.5% | +30.1% | +33.0% |
| 3 | 28 Jan 2026 | Madhya Pradesh | 19,305 | 15,269 | +26.4% | +27.0% | +20.8% |
| 4 | 4 Mar 2026 | Gujarat | 20,599 | 16,676 | +23.5% | +23.5% | +34.3% |
| 5 | 24 Jul 2026 | Gujarat | 21,466 | 17,429 | +23.2% | +23.2% | +18.2% |
| 6 | 28 Aug 2026 | Gujarat | 27,771 | 22,666 | +22.5% | +24.1% | +24.5% |
| 7 | 27 Oct 2025 | Madhya Pradesh | 13,098 | 10,691 | +22.5% | +23.5% | +9.3% |
| 8 | 19 Jun 2025 | Gujarat | 22,382 | 18,323 | +22.2% | +20.0% | −2.3% |
| 9 | 2 Sep 2025 | Goa | 540 | 676 | −20.1% | −21.7% | −18.8% |
| 10 | 9 Aug 2025 | Gujarat | 22,914 | 19,318 | +18.6% | +19.4% | +23.8% |

### Storms and rain

Rain lowers demand in two ways: it cools homes, and it does the farmers' watering for them. Storms also
bring down power lines, and the official figure counts only power that was delivered.

**1. Gujarat, 7 May 2025.** Storms that began on the evening of 5 May
[cut the power to 7,327 villages](https://news.webindia123.com/news/Articles/India/20250520/4318443.html).
Demand had already dropped from 24,725 to 17,613 MW on the 6th, but that figure came out on the
morning of the 7th. The forecast still rested on the last calm day.
*What would have helped: the figure for the day before.*

**2. Chhattisgarh, 29 October 2026.** Cyclone Arnab
[brought rain and strong winds](https://thesamaja.com/en/jobs/cyclone-arnab-triggers-rain-in-parts-of-chhattisgarh-schools-shut-in-several-districts).
The rain was forecast (31 mm, against 42 mm measured), and the model did lower its number, by about
500 MW from the newest figure it had. The real drop was 1,750 MW.
*What would have helped, we think: more storms to learn from.*

**3. Madhya Pradesh, 28 January 2026.** The day before,
[rain and hail hit more than a dozen districts](https://www.prokerala.com/news/articles/a1722961.html).
Winter is the watering season here. In 2023, the state put its
[normal demand at 12,000 MW, and at 15,000 to 16,000 MW while winter crops grow](https://www.freepressjournal.in/bhopal/in-absence-of-power-connection-farmers-in-this-madhya-pradesh-village-risk-lives-to-cultivate-rabi-crop).
Our weather data covers four cities. It showed 2 mm of rain, and even the measured value is only 4 mm.
*What would have helped, we think: weather for farming districts, not just cities.*

**5. Gujarat, 24 July 2026.** One part of Valsad district
[got 1,200 mm of rain in 36 hours, and more than 35 substations stopped working](https://thefederal.com/category/states/west/gujarat/heavy-rains-pound-gujarat-22000-people-evacuated-red-alert-in-10-districts-251184).
The rain forecast for the state was right, but the model had never seen a flood like it.
*What would have helped, we think: more storms to learn from.*

**7. Madhya Pradesh, 27 October 2025.** Rain in sowing season
[served as irrigation for the young crops](https://www.patrika.com/en/bhopal-news/cyclone-montha-to-wreak-havoc-in-next-22-hours-rain-warning-issued-for-30-districts-in-mp-20052439).
Demand fell from 13,518 to 10,691 MW in two days, and the newest figure we had was the 13,518.
*What would have helped: the figure for the day before.*

**8. Gujarat, 19 June 2025.** The monsoon
[arrived on 16 June](https://deshgujarat.com/2025/06/19/4th-day-into-monsoon-gujarat-completes-nearly-13-average-monsoon-rainfall/).
Demand fell from 26,457 MW on the 14th to 17,533 MW on the 17th and stayed down. With little rain
forecast for the 19th, the model expected it to bounce back.
*What would have helped: the figure for the day before.*

### Festivals

**4. Gujarat, 4 March 2026 (Dhuleti).** A lunar eclipse
[spread Holi over two days](https://www.pratidintime.com/lifestyle/holi-2026-date-in-india-is-it-on-march-3-or-march-4-holika-dahan-lunar-eclipse-timings-and-state-wise-details-11168478).
We treat such years separately, and Gujarat had only one earlier example. So the method borrowed the
typical drop across all states, 11%. Gujarat's own drop had been 12 to 28% in earlier years, and this
time it was 29%.
*What would have helped: Gujarat's own history. In a test, it cut the miss from 23.5% to 10.3%.*

**6 and 10. Gujarat, Raksha Bandhan.** The same mistake two years running. Measured against the three
days before, Gujarat's demand has dropped by 9 to 22% on this day every year since 2019. The method
expected 5% in 2025 and 1% in 2026. It compares a festival with ordinary days up to three weeks away,
and in August the monsoon moves demand more than the festival does.
*What would have helped: comparing with days no more than a week away. In a test, that cut the misses
from 18.6% and 22.5% to 10.9% and 10.1%.*

### A fault in the official figures

**9. Goa, 2 September 2025.** The only one of the ten that was too low, and not a change in demand at
all. From 30 May to 1 September 2025, Grid-India's reports gave Goa a peak below that day's *average*
load on 79 of 95 days, which is impossible. On 2 September the figures made sense again: Goa used as
much electricity as the day before, but its official peak jumped from 549 to 676 MW. Our forecast had
learned the wrong level.
*What would have helped: comparing each official peak with the energy used that day.*

In the other nine cases, energy use fell along with the peak, so those drops were real.

## What we would change

1. **Get a fresher figure.** We are always two days behind: on Tuesday evening, the newest official
   figure is Monday's, and the forecast is for Wednesday. Over the whole replay, repeating the peak of
   one day before misses by 3.3%, and repeating the peak of two days before by 4.4%.
2. **Measure festivals against the days close to them,** and prefer a state's own history, however short.
3. **Learn from more storms.** Our weather history starts in March 2024, so the model has seen few.
4. **Check the official figures** against the energy used.

None of this has been changed. We found it after the one-time check on April to December 2026, and a
different method would need a new check. It is the list for the next version.

## Days to watch in the live record

| Day | What | Effect the method expects |
|---|---|---|
| 14 and 15 January | Uttarayan | Gujarat −24%, then −12% |
| 26 January | Republic Day | Goa −12%, Maharashtra −10%, Gujarat −5% |
| 22 to 24 March | Holi and Dhuleti, again on two days | Gujarat −8%, −25% and −10%; Maharashtra −13% on the 22nd; Chhattisgarh −13% on the 23rd |
| Any day | Rain while winter crops are being watered | Not known in advance |

Dhuleti should go better this time, because Gujarat now has two such years of its own to learn from.

In the same weeks of 2026, 12 of 475 forecasts missed by more than 10%, and the average miss was 2.3%.
