<- Back to [BCB Data Sources](../BCB.md)

# 📈 SGS — Sistema Gerenciador de Series Temporais

SGS is the Brazilian Central Bank's public time-series API. Free, no auth, no token. Returns daily / monthly / quarterly macro-economic observations as JSON (legacy: `[{"data":"DD/MM/YYYY","valor":"<string>"}, ...]`; OData: `{"value":[...]}` — both normalize at the ingest boundary).

> **[v2.2.0.5] THE ODATA MIGRATION (BCB Comunicado Nº 46.468, 09/12/2026).**
> The new SGS platform + OData service go live **15/12/2026**
> (`https://www3.bcb.gov.br/sgspub/rest/odata`, Swagger at `/odata-docs`);
> the old SOAP service dies **15/01/2027**. This project never spoke SOAP —
> it spoke the BCData REST facade — and the fetcher now carries **both
> transports** behind one contract: `auto` (default) serves OData first
> from 15/12/2026 with a one-call BCData fallback (an OData availability
> failure marks it suspect for 1h — the fetch after the cooldown
> re-probes, so the switch lands by itself); before 15/12 the calendar
> gate keeps BCData alone (no wasted 404s). A legacy failure with the
> gate open retries on OData once — whichever endpoint lives, serves.
> Pin with `AGENT_SGS_TRANSPORT=auto|odata|legacy`. The 🩺 Diagnóstico
> panel (sys:sgs) shows the transport + the countdown, no network I/O.

**Key characteristics:**
- **12 curated series** covering 4 categories: Juros (5), Inflacao (2), Cambio (2), Atividade (2).
- **8 modes** — sync_all, sync_series, sync_series_range, series, last, search, summary, status.
- **Thread-safe fetcher** — `Semaphore(5)` caps concurrent HTTP; 5-min Lock-guarded in-memory cache.
- **Idempotent sync** — `INSERT OR REPLACE` on `(series_code, ref_date)` PK.
- **v3 schema** — `sync_state (series_code, last_date, synced_at, row_count)` with `DROP TABLE` migration for old DBs.

---

## 📊 Series Catalog (12 series)

| Code | Name | Frequency | Unit | Category |
|------|------|-----------|------|----------|
| 11 | Selic diaria | daily | % a.d. | Juros |
| 12 | CDI diaria | daily | % a.d. | Juros |
| 226 | TR (Taxa Referencial) | daily | % | Juros |
| 432 | Meta Selic Copom | daily | % a.a. | Juros |
| 4389 | Selic acumulada mes base 252 | daily | % a.a. | Juros |
| 4390 | Selic acumulada mes | monthly | % | Juros |
| 433 | IPCA mensal | monthly | % | Inflacao |
| 189 | IGP-M mensal | monthly | % | Inflacao |
| 1 | USD/BRL ptax venda | daily | R$ | Cambio |
| 21620 | EUR/BRL ptax compra | daily | R$ | Cambio |
| 4380 | PIB nominal trimestral | quarterly | R$ milhões | Atividade |
| 1619 | Salario minimo mensal | monthly | R$ | Atividade |

---

## 🚀 Quick Start

```python
# Sync all 12 series concurrently
data_source(domain="bcb", sub_domain="sgs", mode="sync_all")

# Sync one series
data_source(domain="bcb", sub_domain="sgs", mode="sync_series", params='{"code":11}')

# Sync a date range
data_source(domain="bcb", sub_domain="sgs", mode="sync_series_range", params='{"code":11,"start":"2024-01-01","end":"2024-12-31"}')

# Query last 30 observations
data_source(domain="bcb", sub_domain="sgs", mode="series", params='{"code":11,"days":30}')

# Get the latest observation
data_source(domain="bcb", sub_domain="sgs", mode="last", params='{"code":11}')

# Search the catalog
data_source(domain="bcb", sub_domain="sgs", mode="search", params='{"query":"Selic"}')

# Catalog overview
data_source(domain="bcb", sub_domain="sgs", mode="summary")

# DB stats
data_source(domain="bcb", sub_domain="sgs", mode="status")
```

---

## ⚙️ Configuration

| Storage | Path |
|---------|------|
| SGS DB | `memory_db/bcb/sgs.db` |

| Source | URL | Notes |
|--------|-----|-------|
| OData values (from 15/12/2026) | `https://www3.bcb.gov.br/sgspub/rest/odata/sgs/{code}/valores` | `?dataInicial=DD/MM/YYYY&dataFinal=DD/MM/YYYY&$format=json` |
| OData last-N | `https://www3.bcb.gov.br/sgspub/rest/odata/sgs/{code}/valores/ultimos/{n}` | `?$format=json` |
| OData catalog search | `https://www3.bcb.gov.br/sgspub/rest/odata/sgs` | `?@nome={query}&$format=json` — the NEW capability (full catalog) |
| Legacy JSON data | `https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados` | `formato=json&dataInicial=DD/MM/YYYY&dataFinal=DD/MM/YYYY` |
| Legacy Last-N | `https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados/ultimos/{n}` | capped at 20 values (since 26/03/2025) |

Legacy limits (since 26/03/2025): date filters REQUIRED for daily series;
the JSON/CSV window is capped at **10 years per request** (the fetcher
auto-splits wider windows into ~9.9-year chunks and merges); `/ultimos`
capped at 20 values.

---

## 🔧 Sync Commands

```bash
# Sync all 12 series (~10s, concurrent via Semaphore(5))
python3 -c "from data_sources.bcb.sgs.sync_engine import sync_all; print(sync_all())"

# Sync one series
python3 -c "from data_sources.bcb.sgs.sync_engine import sync_series; print(sync_series(code=11))"

# Sync a date range
python3 -c "from data_sources.bcb.sgs.sync_engine import sync_series_range; print(sync_series_range(code=11, start='2024-01-01', end='2024-12-31'))"
```

---

## 📁 Subfile Directory

| File | Purpose |
|------|---------|
| [ARCHITECTURE.md](sgs/ARCHITECTURE.md) | File map, 3-table schema, design decisions, data flow |
| [API.md](sgs/API.md) | 8 modes documented with params + examples |
| [CHANGELOG.md](sgs/CHANGELOG.md) | Version history (v3.0) |
| [INSTRUCTIONS.md](sgs/INSTRUCTIONS.md) | AI editing rules — what NOT to break |

---

*Last updated: 2026-07-24 (v3.0).*
