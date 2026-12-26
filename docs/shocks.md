# Shocks

Each file in `shocks/` describes one event as numbers the engine can use. Checked 26 December 2026.

| File | Event | Main rate | Status | Confidence |
|---|---|---|---|---|
| `match-act-2026` | Chipmaking equipment for China | 35% of sales blocked (0 to 69%) | passed, not signed | low on the share |
| `section-301-forced-labor-2026` | Duties on 60 economies | 10% or 12.5% | in force | high |
| `section-301-excess-capacity-2026` | Further duties on 14 economies | 2.5 to 22.5 points | proposed | medium |
| `reciprocal-tariffs-april-2025` | April 2025 plan as announced | 10 to 50% | withdrawn | high |
| `us-tariffs-in-force-august-2025` | All 2025 duties at end of August 2025 | 10 to 50%, China 30% | withdrawn | medium |
| `section-232-steel-aluminum-50` | Steel and aluminium | 50% | in force | medium |
| `section-232-autos-parts` | Cars and parts | 25%, 12.5 points for Japan, EU, South Korea | in force | medium |
| `section-232-trucks-buses` | Heavy trucks and buses | 25% and 10% | in force | medium |
| `hormuz-oil-shock-2026` | Oil price rise | +33% (0 to +64%) | in force | high on price |
| `russia-oil-buyers-duties-2026` | Duties on Russia and buyers of its oil | 500% and 100% | suspended by waiver | low on countries |
| `fertilizer-price-shock-2026` | Fertiliser price rise | +14% (0 to +50%) | in force | medium |
| `container-freight-2026` | Asia to US container prices | 2.4% of goods value (0.9 to 3.8%) | in force | low on the share |
| `ukraine-war-grain-fertilizer-2022` | Grain and fertiliser price rise | +20% each (grain 14 to 35%, fertiliser 8 to 31%) | ended | high on price, medium on who pays |
| `china-us-beef-lockout-2025` | China shuts out US beef | 75% of sales blocked (69 to 95%) | in force | medium |
| `canada-us-alcohol-ban-2025` | Canadian provinces drop US wine and spirits | wine 87%, spirits 69% of sales lost | in force | medium |

## How to read them

- Rates are the added duty, as a fraction. Each file says which day it is compared with.
- Channels in one file add up. A product in two channels pays both duties.
- A country named in one channel is excluded from the `"*"` channel wherever both would otherwise apply.
- `exclude_hs` holds exempt goods and goods that pay a different duty instead.
- `NA` is Namibia. Read country codes as text, or it turns into a missing value.
- The trade data puts all refined oil under 271000, so the exempt oil codes are written as 2710.

## Do not add these files together blindly

- The August 2025 file already contains the metal and car duties. The April 2025 file does not.
- The July 2026 duties replaced a 10% surcharge that ended the same day. Their rates are compared with no duty at all. Against the day before, the change is close to zero or 2.5 points.
- The oil, fertiliser and container price files of 2026 cover different goods and can be added. The 2022 file is a past event and should not be added to them.
- The November 2026 proposal is counted on top of the July 2026 duties, so those two can be added.

## Limits

- `container-freight-2026` writes extra freight as a duty rate, because the engine has no freight channel. No duty is charged.
- Exemptions are written at eight or ten digits and we work at six. A six-digit group is exempt if any line in it is listed.
- Federal Register annexes were not read. Codes for cars come from two trade firms' copies. Codes for the 2025 metal duties come from the White House list of April 2026.
- Average tariffs stand in for product tariffs where a rate is capped including the normal tariff.

## Left out

- Duties on patented medicines (in force since July 2026): most large makers have company deals at lower or zero rates, so no single rate is honest.
- The February 2026 end of the emergency duties, and the 10% surcharge that followed until July 2026.
- Brazil (25%), Canada (50% on selected goods), drones, polysilicon, chips and wood: smaller, or lists not read.
- US AI chip limits on China, and China's stop on Boeing jets: the engine spreads the loss over every company with the same industry code. Qualcomm, First Solar and Lockheed Martin would show losses they do not have.
- China's stop on US crude oil and LNG in 2025: 2024 exports are divided by 2017 output, which roughly doubles the share for oil, and most cargoes went to other buyers.
- Companies leaving Russia in 2022: our trade data is for 2024, after they left, so the figures would be close to zero.
- China's limits on rare earths, gallium, germanium and antimony: the industry codes cover far more than these metals.
- China's stop on US soybeans: no S&P 500 company in our data grows them, so every figure would be zero. Grain traders are not counted.
- The European gas price rise of 2022: costs of factories abroad are not in the engine.
- The aluminium price rise of spring 2026: by 24 December the price was below its level before the war.
- China's robot export limits from 29 December 2026: no price or trade figure was found.
- Red Sea attacks of 2024: the water transport code also covers river barges and cruises, and misses freight inside import prices. The 2026 container file covers freight instead.

- A Taiwan blockade: we could only count sales to Taiwan, not the loss of chips made there. That would show the smallest part of the damage, so it waits for a supply loss channel.
