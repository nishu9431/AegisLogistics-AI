# Phase 7: Shortage Prediction and Delivery Planning

> Every result here comes from a **simulator with synthetic data**. It does not show real-world
> or Indian Army performance. Costs are invented units.

## 1. Result

Average of 10 simulated years (2025 weather, new demand and road conditions, seeds 201-210):

| Policy | Stockout days | Supply days lost | Cost | Score | Average stock |
|---|---|---|---|---|---|
| Simple reorder rule | 504.5 | 663 | 947,912 | 2,274,501 | 13.0 days |
| Optimizer + 28-day average | 28.9 | 29 | 861,732 | 920,163 | 15.5 days |
| Optimizer + one forecast number | **25.1** | **27** | 863,714 | **918,568** | **11.7 days** |
| Full system without road risk | 42.9 | 40 | **850,328** | 930,029 | 13.8 days |
| **Full system** | 34.9 | 34 | 851,322 | 919,918 | 13.8 days |

- *Stockout day*: one supply at one site could not meet all requests that day (17,520 possible per year).
- *Supply day lost*: one average day of one supply at one site not delivered.
- *Score* = transport cost + 2,000 x supply days lost. Fixed before any result was seen. Lower is better.

![Policy comparison](figures/11_policy_comparison.png)

## 2. Verdict on each claim

Differences are the full system minus the other policy, paired by world, with 95% intervals.

| Claim | Stockout days | Cost | Score | Verdict |
|---|---|---|---|---|
| C4. The full system beats the simple rule | -470 (-557 to -382) | -10.2% | -59.6%, better in 10 of 10 | **Supported** |
| C2. Road risk helps | -8.0 (-14.5 to -1.5) | +0.1% | -1.1%, interval includes zero | **Weak support**: 21% less unmet demand (by weight) at equal cost, but a small total effect |
| C1. Ranges beat one number | +9.8 (+2.6 to +17.0) | -1.4% | +0.1%, a tie | **Not supported**: stockouts rose |
| Extra. ML forecast beats a 28-day average inside the optimizer | +6.0 (+1.9 to +10.1) | -1.2% | 0.0%, a tie | **Not supported** |

What this means:

1. **Most of the gain comes from the optimizer**: shared trips, detours around closed roads and
   choosing what to load first. The simple rule only drives direct roads and waits when they close.
2. **C1**: "one number" was given a tuned 70% safety margin. That simple margin did as well as our range.
3. **The better forecast of Phase 6 did not produce better decisions here.** With the 28-day average the
   planner held 1.6 more days of stock and paid 1.2% more, and had slightly fewer stockouts.
   Better accuracy is not automatically better logistics, which is why we tested it.

We keep the full system because it was chosen in advance and is as good as the best on total score.
"One number" is a simpler option with equal results.

## 3. Shortage prediction (F4)

Question: *if nothing more is sent, will this supply run out within n days?*
Scored on 1,104 cases from July to December 2025, using hidden true demand.

| 7 days ahead | Our model | Days-of-supply rule |
|---|---|---|
| Brier score (lower is better) | **0.087** | 0.149 |
| PR-AUC (higher is better) | **0.961** | 0.932 |
| Precision | 0.879 | 0.881 |
| Recall | **0.886** | 0.832 |

At 15 days 95% of cases run out, so that horizon is less useful for ranking; the Brier score is 0.031
against 0.052. The 30-day risk is almost always near 100% because stock covers about two weeks.

![Calibration](figures/12_shortage_calibration.png)

## 4. Road closures

A simple logistic regression, tested on July to December 2025. The comparison is each road's usual
closure rate for that month.

| Days ahead | AUC, ours | AUC, usual rate |
|---|---|---|
| 1 | **0.84** | 0.61 |
| 3 | 0.72 | 0.61 |
| 7 | 0.70 | 0.62 |

It uses no weather forecast, so it is much weaker beyond one day. Phase 8 adds weather forecasts
and tests C2 again (`08_gis_weather_report.md`).

## 5. How it works

1. **Risk.** Demand = forecast x R, where R comes from past forecast errors. Stock runs out if R is larger
   than the smallest (stock / forecast demand) over the period.
2. **Value of a load.** Each extra unit is worth: penalty x chance it is needed / average daily need. The
   first litres to an empty site are worth far more than the last litres to a full one.
3. **Optimizer.** A mixed-integer program chooses vehicles, tours (one or two stops) and loads. Hard limits:
   vehicles, capacity, gradient, closed roads, depot stock, storage space.
4. **Three plans.** The shortage penalty is 0.1x (lowest cost), 1x (balanced) or 10x (lowest risk).
5. **Recommendations.** Each stores its numbers and rule. A named person must approve a plan.

## 6. How the test was kept fair

- Every policy was tuned on July to December 2024 weather with seeds 101 to 103, then tested once on 2025
  with new seeds. The test script refuses to run twice.
- All policies share the same demand, roads, vehicles, starting stock and depot resupply rule.
- The first search range was too narrow for every policy, so it was widened once, on development data.
- The simulator rejects overloaded trucks, closed or steep roads, too many vehicles and missing stock.
- A test changes all future demand and roads and confirms that today's plan stays the same.

## 7. Limits

- The rule is a simple baseline. A rule that could detour or share trips would do better than ours.
- The best "value of later stock" was the largest one tried (1.5), so better settings may exist.
- By weight, our plans protect small items first, because one day of any supply counts equally.
- Plans can use up a depot's stock of light items, since shipping them is cheap. No depot reserve is kept.
- Resupply from the central depot follows a fixed rule and its cost is not counted.
- Forecast-error ranges include January to June 2025 from the main world. The test worlds have different
  demand but the same weather, so this is a small overlap.
- Tours have at most two stops, and all vehicles return before the next dispatch day.

## 8. Files and commands

| File in `src/logistics/plan/` | Job |
|---|---|
| `roads.py`, `closures.py` | Paths and tours; chance of closure |
| `demand.py`, `risk.py` | Demand uncertainty; shortage risk and reorder quantity |
| `optimizer.py`, `policies.py` | The optimizer; the competing policies |
| `simulation.py`, `experiment.py` | The simulator; tuning and the final test |
| `checks.py`, `report.py` | Risk quality; claims and charts |
| `live.py` | Plans and recommendations for the next day |

```bash
uv run python -m logistics.plan.live      # new risks, plans and recommendations
uv run python -m logistics.plan.report    # claims and charts
```

After `logistics.ml.finalize`, run `logistics.plan.live` again.
