# ShopLens — E-Commerce Growth Analytics

![Python](https://img.shields.io/badge/python-3.11-blue) ![License](https://img.shields.io/badge/license-MIT-green)

Analytics project on a public e-commerce marketplace dataset (Applied Data Science, Spring 2026). Team of 4, I was the team lead.

The goal is to understand what drives revenue and how to grow it: experiment analysis, demand forecasting, recommendations and ad budget optimization. Data: ~1.1M order items, 96k customers, 8 related tables (orders, payments, reviews, sellers, products...).

## Pipeline overview

```
raw CSVs -> clean -> features -> marts -> analyses -> dashboard
```

1. **Ingest and clean** (`pipeline/clean.py`) — deduplicates orders, fixes missing delivery dates and inconsistent categories. Data quality checks (row counts, nulls, duplicate keys) stop the run if they fail.
2. **Features** (`pipeline/features.py`) — customer, product and weekly time-series features in PySpark.
3. **Marts** (`pipeline/marts.sql`) — one table per business metric: GMV, AOV, conversion, repeat purchase rate, on-time delivery rate.
4. **Analyses** (`notebooks/`) — experiment, forecasting, recommender and ad spend notebooks.
5. **Dashboard** (`dashboard/shoplens.twbx`) — Tableau, one view for executives and one for analysts.

The pipeline is orchestrated with Airflow (`dags/shoplens_daily.py`) and runs daily on the full data in ~6 min. We prototyped everything in pandas on a 5% sample first, then moved the slow steps to PySpark.

## Analyses

**Metrics.** Conversion rate was defined three different ways across notebooks, so we wrote one definition in `marts.sql` that everyone uses. We also added on-time delivery rate after finding that late deliveries cut repeat purchases by 38%.

**Free shipping A/B test** (`notebooks/01_experiment.ipynb`). 200k sessions. Revenue per user is very skewed, so we used bootstrap confidence intervals and a Mann-Whitney test instead of a t-test, and CUPED to reduce variance (−27%). Conversion +4.1%, but a cost-benefit analysis with lost shipping fees showed it only pays off for larger baskets → targeted rollout.

**Demand forecasting** (`notebooks/02_forecast.ipynb`). Weekly orders per category, 12 weeks ahead, time-series cross-validation. LightGBM with lag features: MAPE 11.8% vs 17.5% for seasonal naive. SARIMA kept for small categories.

**Recommender** (`notebooks/03_recommender.ipynb`). Item-to-item collaborative filtering for "customers also bought". 2.3x precision@10 vs a popularity baseline.

**Ad budget optimization** (`notebooks/04_ad_spend.ipynb`). Marketing mix model with diminishing returns for search, social and email ads, then linear programming (`scipy.optimize.linprog`) to reallocate a fixed budget. Suggests moving ~15% from social to search ads, +9% estimated attributed revenue.

Findings were presented to faculty and two product managers from a partner retailer, with a written report in `report/`. I also ran PySpark workshops for the team.

## Repo structure

```
dags/         Airflow DAG
pipeline/     cleaning, features (PySpark), marts (SQL)
notebooks/    analyses
dashboard/    Tableau workbook
report/       final report
```

## Run it

```bash
pip install -r requirements.txt
airflow standalone          # then trigger shoplens_daily
```

## License

MIT
