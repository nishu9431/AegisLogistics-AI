# Phase 2: Existing Systems and Our Differentiation

Research date: 26 December 2026.
Based on public pages, mostly written by the vendors or owners themselves.
"Not stated" means we found no public mention. It does not mean the feature is missing.

## 1. Systems reviewed

| System | Type | What public sources describe |
|---|---|---|
| DIME | Indian Army logistics platform, announced 8 January 2026 | Stock visibility from units to Army HQ, dashboards, exception alerts, stock forecasting [1][2] |
| GCSS-Army | US Army logistics system | Supply and maintenance records in one system; a data foundation for prediction [3] |
| WFP Optimus | Humanitarian planning tool | Mixed-integer programming that plans food baskets and supply chain together [4][5] |
| SAP IBP | Commercial planning suite | Statistical and AI forecasting, demand sensing, multi-stage inventory optimization [6] |
| Blue Yonder | Commercial planning suite | Machine learning demand forecasts using weather, events and price; probabilistic forecasts [7][8] |
| Kinaxis | Commercial planning suite | Forecast explanations showing which drivers changed the result [9] |
| frePPLe | Planning software with an open-source edition | Production planning and forecasting; features differ by edition [10] |

## 2. Feature comparison

| Capability | DIME | WFP Optimus | SAP IBP | Blue Yonder | Our target |
|---|---|---|---|---|---|
| Demand or stock forecasting | Yes | Not stated | Yes | Yes | Yes |
| Forecast ranges (probabilistic) | Not stated | Not stated | Not stated | Yes | Yes |
| Shortage alerts | Yes | Not stated | Not stated | Not stated | Yes |
| Weather used in planning | Not stated | Not stated | Not stated | Yes, for demand | Yes, for demand and routes |
| Supply optimization | Not stated | Yes | Yes, inventory | Not stated | Yes, allocation and routing |
| Explained output | Not stated | Not stated | Not stated | Yes ("Glassbox") | Yes |
| Published test against simple policies | Not stated | Not stated | Not stated | Not stated | Yes |

"Our target" is planned work. Nothing in that column is built yet.

## 3. What we learned

1. Forecasting, dashboards and alerts are already standard, including in DIME.
2. Forecast ranges, weather inputs and explanations also exist commercially.
3. Data quality matters as much as the model. A US Army article says its sustainment
   data is not collected in a standardized or useful way [11].
4. Better forecast accuracy does not always give better inventory results. Research
   on business-metric-aware forecasting makes this point directly [12].

## 4. Our position

> An open, reproducible system that links demand uncertainty, weather-affected routes
> and transport limits in one decision, then measures whether that decision is better
> than simple rules.

We do not claim to invent these methods. Our contribution is connecting them for
remote-area supply and testing the result openly.

## 5. Claims we must prove

| Claim | Experiment | The claim fails if |
|---|---|---|
| C1. Forecast ranges help | Same optimizer, median forecast vs forecast range | Stockout days do not fall at similar cost |
| C2. Route weather risk helps | Same plan engine, with and without weather risk | Late or unmet deliveries do not fall |
| C3. Handling hidden demand helps | Train on issued quantity vs stockout-corrected demand | Error against simulated true demand does not fall |
| C4. The full system helps | Full system vs fixed reorder-point policy | Neither stockout days nor cost improves |

All policies run on the same simulated demand and weather, over several random seeds.
Negative results are reported too. C1 to C4 are simulation results on synthetic data
and must not be presented as real-world performance.

**Results:** C1, C2 and C4 are judged in `07_planning_report.md`; C3 in `06_model_report.md`. C2 was tested again in `08_gis_weather_report.md`.

## 6. Sources

1. https://indianmasterminds.com/news/indian-army-dime-digital-decision-platform-logistics-175678/
2. https://www.gktoday.in/indian-army-launches-dime-platform-to-transform-logistics-management
3. https://www.army.mil/article/223842/how_data_analytics_will_improve_logistics_planning
4. https://innovation.wfp.org/project/optimus
5. https://research.tilburguniversity.edu/en/publications/un-world-food-programme-toward-zero-hunger-with-analytics/
6. https://www.sap.com/products/scm/integrated-business-planning/features.html
7. https://www.blueyonder.com/solutions/supply-chain-planning/demand-forecasting
8. https://blog.blueyonder.com/?p=70838
9. https://www.kinaxis.com/en/node/9956
10. https://github.com/frePPLe/frepple
11. https://www.army.mil/article/282482/army_sustainment_enterprises_delayed_approach_to_data_modernization
12. https://arxiv.org/abs/2308.13118

Only source 1 was read as a page. The others were reviewed through search summaries,
so open each one before quoting it in the presentation.
