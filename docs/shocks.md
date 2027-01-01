# Shocks

Each file in `shocks/` describes one event as numbers the engine can use. Checked 26 December 2026 (car, wood and copper files on 1 January 2027), the two chip files on 28 December.

| File | Event | Main rate | Status | Confidence |
|---|---|---|---|---|
| `match-act-2026` | Chipmaking equipment for China | 35% of sales blocked (0 to 69%) | becomes law on 1 January 2027 without signature | low on the share |
| `ai-chip-limits-china-2026` | Advanced AI chips for China | nothing further lost (up to 2.1% of Nvidia's and 3.8% of AMD's sales) | becomes law on 1 January 2027 without signature | medium: rests on what the two companies say |
| `section-301-forced-labor-2026` | Duties on 60 economies | 10% or 12.5% | in force | high |
| `section-301-excess-capacity-2026` | Further duties on 14 economies | 2.5 to 22.5 points | proposed | medium (all 14 lists read) |
| `section-301-brazil-2026` | Duties on Brazil | 25%, many goods exempt | in force | high |
| `section-338-canada-2026` | Duties on 744 tariff lines from Canada | 50% (25% in partly listed groups) | in force | high on goods, medium on trade |
| `reciprocal-tariffs-april-2025` | April 2025 plan as announced | 10 to 50% | withdrawn | high |
| `us-tariffs-in-force-august-2025` | All 2025 duties at end of August 2025 | 10 to 50%, China 30% | withdrawn | medium |
| `section-232-steel-aluminum-50` | Steel, aluminium and goods made of them | 50%, 25% or 15% in total | in force | high on basic metal, medium on goods |
| `section-232-copper` | Copper products | 50%, some cable 25% | in force | high |
| `section-232-refined-copper-2027` | Refined copper | 15%, 30% from 2028 | signed, starts 1 January 2027 | high on rate and goods |
| `section-232-autos-parts` | Cars and parts | 25%, 12.5 points for Japan, EU, South Korea | in force | high on cars, medium on parts |
| `section-232-canada-autos-2027` | Cars and core parts from Canada | 35% instead of 25%, parts under USMCA now pay too | signed, start date not published | high on rate, low on US content |
| `section-232-trucks-buses` | Heavy trucks and buses | 25% and 10% | in force | medium |
| `section-232-wood-2025` | Lumber, padded furniture, kitchen cabinets | 10%, 30% and 50% | in force | medium on lumber, low on furniture |
| `section-232-polysilicon-2026` | Silicon wafers, solar cells and panels | 15%, UK 10% | in force | high on rate, low on minimum prices |
| `section-232-drones-2026` | Drones | 100% and 25% | in force | medium, very small trade |
| `section-232-anthracite-coal-2026` | Anthracite coal | 100%, 15% for allies, UK 10% | signed, starts 11 January 2027 | high on rate, very small trade |
| `section-201-quartz-2026` | Quartz worktops | 25% (50% above the quota) | in force | low on trade |
| `hormuz-oil-shock-2026` | Oil price rise | +33% (0 to +64%) | in force | high on price |
| `russia-oil-buyers-duties-2026` | Duties on Russia and buyers of its oil | 500% and 100% | suspended by waiver | low on countries |
| `fertilizer-price-shock-2026` | Fertiliser price rise | +14% (0 to +50%) | in force | medium |
| `container-freight-2026` | Asia to US container prices | 2.4% of goods value (0.9 to 3.8%) | in force | low on the share |
| `ukraine-war-grain-fertilizer-2022` | Grain and fertiliser price rise | +20% each (grain 14 to 35%, fertiliser 8 to 31%) | ended | high on price, medium on who pays |
| `china-us-beef-lockout-2025` | China shuts out US beef | 75% of sales blocked (69 to 95%) | in force | medium |
| `canada-us-alcohol-ban-2025` | Canadian provinces drop US wine and spirits | wine 87%, spirits 69% of sales lost | in force | medium |

One more file is not in this folder: `us-interest-rates`. The daily run writes it from the table of the
Federal Reserve (`src/globalintel/rates.py`). It compares the key rate with a year ago, so it changes or
goes away by itself. On 28 December 2026 it is 0.5 points higher. The largest costs fall on cell tower owners,
malls and utilities (up to 0.66% of a year's sales), and firms with much cash gain. Rates of other central
banks reach no company, because filings do not say how much debt is in euros, pounds or yen.

## How to read them

- Rates are the added duty, as a fraction. Each file says which day it is compared with.
- Channels in one file add up. A product in two channels pays both duties.
- A country named in one channel is excluded from the `"*"` channel wherever both would otherwise apply.
- `exclude_hs` holds exempt goods and goods that pay a different duty instead.
- `NA` is Namibia. Read country codes as text, or it turns into a missing value.
- The trade data puts all refined oil under 271000, so the exempt oil codes are written as 2710.

- Status `becomes law without signature`: the President lets a bill pass unsigned. `law_on` holds the day and the page writes it out. It counts as not in force. On that day the status must be changed by hand: `in force` for the AI chip file, `signed, not in force yet` for the equipment file until its rules apply.
- `stated_share` in a sales limit: ticker and share of its sales that the measure covers, as the company reported it. Only these companies get a figure. Nothing is spread over the industry.

## Do not add these files together blindly

- The August 2025 file already contains the metal, car and copper duties. The April 2025 file does not.
- The July 2026 duties replaced a 10% surcharge that ended the same day. Their rates are compared with no duty at all. Against the day before, the change is close to zero or 2.5 points.
- The oil, fertiliser and container price files of 2026 cover different goods and can be added. The 2022 file is a past event and should not be added to them.
- `section-232-polysilicon-2026`: these goods stopped paying the July 2026 duties on 4 December 2026. Do not add it to `section-301-forced-labor-2026`.
- `section-301-brazil-2026` is paid on top of the July 2026 duties, so the two can be added.
- The metal, copper, car, truck and wood files can be added. Four six-digit groups (electric cable, springs, mountings) are in two files, each time for other lines.
- `match-act-2026` and `ai-chip-limits-china-2026` are two parts of one law, for different goods, and can be added. News can link to only one of them: news on AI chips goes to the second, all other news on the law to the first.
- The November 2026 proposal is counted on top of the July 2026 duties, so those two can be added.

## Limits

- `container-freight-2026` uses the channel `freight`. Its figures are the same as when it was written as a duty.
- Exemptions are written at eight or ten digits and we work at six. A six-digit group is exempt if any line in it is listed.
- Official lists were read for metals, copper, cars and parts, wood, polysilicon, drones, quartz, Brazil, Canada, and the 14 proposals of November 2026.
- Lists that are scans were read with text recognition. Single codes may be wrong.
- A code that is only partly on a list counts nothing in the low case, its share of the tariff lines in the central case, and everything in the high case. The share of lines is not the share of trade.
- US makers can sell more, or at higher prices, when rivals pay a duty. That is not counted. Losses shown for steel makers (Nucor, Steel Dynamics) and First Solar are too large or have the wrong sign.
- Average tariffs stand in for product tariffs where a rate is capped including the normal tariff.

## Left out

- Duties on patented medicines (in force since July 2026): most large makers have company deals at lower or zero rates, so no single rate is honest.
- The February 2026 end of the emergency duties, and the 10% surcharge that followed until July 2026.
- Chips (25% since 15 January 2026): the duty covers two narrow classes of AI chips, and most uses in the US are exempt. Trade data cannot show what is left.
- Aircraft, wind turbines, robots and machines, critical minerals: the President chose talks. No duty was found.
- Mexico (excess capacity): a decision of 11 December 2026 names no rate.
- Nicaragua: 0% in 2026 and 10% from January 2027, only on goods outside the trade agreement. The share is not known.
- China's older Section 301 duties of 2018 to 2024: they were already paid before every event here.
- The AI chip limits of 2022 to 2025 on China: those sales are gone from today's accounts. The law of 2026 is in `ai-chip-limits-china-2026`.
- China's stop on Boeing jets: the engine spreads the loss over every company with the same industry code. Lockheed Martin would show losses it does not have. `stated_share` could solve this once the figures are found.
- China's stop on US crude oil and LNG in 2025: 2024 exports are divided by 2017 output, which roughly doubles the share for oil, and most cargoes went to other buyers.
- Companies leaving Russia in 2022: our trade data is for 2024, after they left, so the figures would be close to zero.
- China's limits on gallium, germanium and antimony: the industry codes cover far more than these metals. Rare earths are in `scenarios/rare-earths.json`.
- China's stop on US soybeans: no S&P 500 company in our data grows them, so every figure would be zero. Grain traders are not counted.
- The European gas price rise of 2022: costs of factories abroad are not in the engine.
- The aluminium price rise of spring 2026: by 24 December the price was below its level before the war.
- China's robot export limits from 29 December 2026: no price or trade figure was found.
- Red Sea attacks of 2024: the water transport code also covers river barges and cruises, and misses freight inside import prices. The 2026 container file covers freight instead.
- A Taiwan blockade: it has not happened. It is in `scenarios/taiwan-chips.json`.

## Change of 26 December 2026

The lists for metals and cars were compared with the official annexes. Added duty on 2024 trade, central case:

| File | Before | After | Why |
|---|---|---|---|
| `section-232-steel-aluminum-50` | $50.7bn | $83.8bn (70.6 to 103.9) | Goods made of metal pay on their full value since April 2026. Machines were missing. |
| `section-232-autos-parts` | $52.0bn | $52.7bn (43.7 to 64.1) | 27 parts groups added. Partly listed groups now count in part. Taiwan pays 15% in total on parts. |
| `section-301-excess-capacity-2026` | $73.2bn | $81.5bn (65.0 to 203.7) | Goods we had taken as exempt for China would pay up to 10%. Each economy now has its own list of exempt goods. |
