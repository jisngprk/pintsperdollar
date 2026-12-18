# PintsPerDollar

Dehumidifiers (crawl-space / basement / whole-house / large portable) ranked by
dollars per DOE pint, with $/AHAM pint where no DOE rating is published, the
marketing-vs-DOE pint gap, IEF and manufacturer coverage.

- Build: `python3 build.py` → `site/`
- Fixture check: `python3 build.py --csv data/fixture.csv --now 2026-12-18T15:00:00Z --out /tmp/pints-fixture`
- Data schema and rules: `data/README.md`
- Prices: manufacturer official-store only, dated; stale >72h, hidden >7d.
- Specs are manufacturer-published; products are not hands-on tested.
- Dataset `/data/products.json` is CC BY 4.0 with citation required.
