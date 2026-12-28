# Scenarios and what-if

## Scenarios

`python -m globalintel.scenarios` reads `scenarios/*.json` and writes `DATA/site/scenarios.json`, plus one file per case in `DATA/site/scenarios/`. Those files have the same form as the event files of the impact page.

Each live event has three cases: `resolves`, `continues`, `escalates`. A case says "if this happens, these are the figures". We do not say how likely it is, and the program refuses a file that does.

A case holds: title (starts with "If"), horizon, what must happen, evidence for it, what would invalidate it, assumptions, and channels. An event holds: sources and other explanations. A case with no channels means that nothing changes, so every figure is zero.

| Short form in `channels` | Meaning |
| --- | --- |
| `{"use": "match-act-2026"}` | The channels of that event file |
| `... "level": "high"` | Only its high (or low, central) numbers |
| `... "set": {"rate": 0.05}` | The same with some numbers replaced |
| `{"case": "rare-earths/escalates"}` | The channels of another case |

| File | Largest assumption |
| --- | --- |
| `taiwan-chips` | 85% of the hardware of NVIDIA, AMD, Broadcom, Qualcomm, Marvell and Apple needs Taiwan (60 to 95%): our estimate |
| `hormuz-oil` | A full year at $79, $89 or $124, against $72 |
| `match-act` | Share of China sales that stops: 35% or 69% |
| `section-301-excess-capacity` | Proposed or higher rates, 2024 trade |
| `container-freight` | $109,000 of goods in a container |
| `rare-earths` | Which industries cannot do without magnets. In 2025 the real stops were short, so the last case may be too high |
| `us-defence-spending` | Half of the new money becomes sales within a year |
| `us-interest-rates` | Only debt due within a year and 5% of the rest reprices. Interest on 75% of the cash is taken off |

Checked on 26 December 2026. Cases go out of date quickly: check `as_of`.

## What-if table

`python -m globalintel.whatif` writes `DATA/site/whatif.json` (under 1.5 MB), so that the page can answer simple questions itself.

```
{"partners": [[code, name]], "goods": [[id, name]], "steps": [{"id", "label", "step", "shows"}],
 "groups": {"EU": [codes]}, "range_error", "notes",
 "companies": {ticker: {"duty": [...], "range": [[low], [high]], "steps": [...]}}}
```

- `duty[p * goods + g]` is the central profit effect, in $m a year, of 10 points of duty on goods group `g` from partner `p`. All goods and all countries are covered.
- Low = central x `range[0][g]`, high = central x `range[1][g]`. This is close, not exact: `range_error` gives the gap to the full engine.
- `steps[n]` is `[low, central, high]`, `0` for no link, or `null` where we make no estimate.
- For a duty of 25 points, multiply by 2.5. Add countries, goods and steps.
- `shows` is `profit`, `sales_change` or `sales_at_risk`. Never add one to another.

Where adding is not right:

- When duties on a company's own product reach 10% on average, the full engine stops charging it for imports of that product. The table goes on, so it shows too much cost for protected makers, such as steel mills.
- Steel and aluminium together give slightly less than the sum.
- Large steps are less reliable, because buyers switch.
