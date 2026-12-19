#!/usr/bin/env python3
"""PintsPerDollar static site builder (Python standard library only).

Reads data/products.csv (specs) + data/prices.csv (one row per
model x region offer; schema: data/README.md) and writes static HTML to site/.
Usage:
    python3 build.py
    python3 build.py --csv data/fixture.csv --now 2026-12-18T15:00:00Z --out /tmp/fixture-site
"""
import argparse, csv, html, json, os, re, secrets, sys
from datetime import datetime, timedelta, timezone

BASE_URL = "https://pintsperdollar.com"
INDEXNOW_KEY = "7c4a91e2b6d84f0aa13c5e9d27b48f60"
STALE_AFTER = timedelta(hours=72)
HIDE_AFTER = timedelta(days=7)

# Regional offers (regional link split, 2026-12-19):
# prices.csv holds one row per model x region. "us" (root URLs) and
# "uk" (/uk/ section, published 2026-12-19 by Park's decision ahead of
# affiliate approval for exposure; links go to price_url until a UK
# affiliate programme is approved) are published. Other regions exist
# in the schema only and must not be published without a new decision.
# US prices/links are never overwritten by another region's rows.
DEFAULT_REGION = "us"
REGIONS = {
    "us": {"lang": "en", "hreflang": "en-US", "currency": "USD", "symbol": "$"},
    "uk": {"lang": "en-GB", "hreflang": "en-GB", "currency": "GBP", "symbol": "£"},
    "de": {"lang": "de", "hreflang": "de-DE", "currency": "EUR", "symbol": "€"},
    "fr": {"lang": "fr", "hreflang": "fr-FR", "currency": "EUR", "symbol": "€"},
    "nl": {"lang": "nl", "hreflang": "nl-NL", "currency": "EUR", "symbol": "€"},
    "es": {"lang": "es", "hreflang": "es-ES", "currency": "EUR", "symbol": "€"},
    "it": {"lang": "it", "hreflang": "it-IT", "currency": "EUR", "symbol": "€"},
    "ca": {"lang": "en-CA", "hreflang": "en-CA", "currency": "CAD", "symbol": "$"},
    "au": {"lang": "en-AU", "hreflang": "en-AU", "currency": "AUD", "symbol": "$"},
}
PUBLISHED_REGIONS = ["us", "uk"]

USE_CASES = [
 dict(slug="crawl-space", name="Crawl Space", title="Crawl Space Dehumidifiers Ranked by $ per Pint",
      forms=("crawlspace","whole-house"), min_aham=35, min_cov=1000,
      criteria="Crawlspace or ductable whole-house form factor, at least 35 pints/day at AHAM (80F/60% RH) or a published DOE rating, and manufacturer coverage of at least 1,000 sq ft. Sealed/encapsulated spaces need far less capacity than vented ones; size on the AHAM or DOE figure, never the saturation headline.",
      safety="A dehumidifier cannot dry a vented, dirt-floor crawl space with standing water. Fix bulk water, seal vents and ground cover first, and keep relative humidity roughly 45-55%."),
 dict(slug="basement", name="Basement", title="Basement Dehumidifiers Ranked by $ per DOE Pint",
      forms=("crawlspace","basement","whole-house","portable"), min_aham=35, min_cov=1000,
      criteria="At least 35 pints/day class capacity (AHAM or DOE) and manufacturer coverage of at least 1,000 sq ft. Basements run cool, so the DOE portable test at 65F or the whole-house test at 73F is closer to real conditions than the 80F AHAM figure.",
      safety="If the basement floods or the drain backs up, no dehumidifier rating protects stored goods. Use a continuous drain or pump where possible and a separate hygrometer to verify."),
 dict(slug="large-space", name="Large Space", title="Large-Space Dehumidifiers (2,500+ sq ft) Ranked by $ per Pint",
      forms=("crawlspace","basement","whole-house","portable"), min_aham=55, min_cov=2500,
      criteria="Manufacturer coverage of at least 2,500 sq ft and at least 55 pints/day at AHAM or 49 DOE pints. Coverage claims are manufacturer statements under unstated moisture loads, so treat them as an upper bound.",
      safety="One large unit in a partitioned space dries the room it sits in. Closed doors and long duct runs need distribution, not just more pints."),
 dict(slug="whole-house", name="Whole House", title="Whole-House Dehumidifiers Ranked by $ per DOE Pint",
      forms=("whole-house",), min_aham=0, min_cov=0,
      criteria="Ductable whole-house form factor with a DOE whole-house rating at 73F/60% RH where published. These units are normally installed by a contractor; equipment price excludes ductwork and installation.",
      safety="Ducted installation affects HVAC static pressure and condensate routing. Have an HVAC contractor confirm sizing and drain design."),
 dict(slug="commercial", name="Commercial / Restoration", title="Commercial Dehumidifiers Ranked by $ per Pint",
      forms=("crawlspace","basement","whole-house"), min_aham=85, min_cov=2500,
      criteria="At least 85 pints/day at AHAM and manufacturer coverage of at least 2,500 sq ft, in a crawlspace, basement or whole-house cabinet built for continuous drain. This is a capacity screen, not a restoration certification.",
      safety="Water-damage drying is a process (extraction, airflow, containment, monitoring), not a single machine. For sewage or mold over large areas, hire a remediation professional."),
 dict(slug="budget", name="Under $350", title="Dehumidifiers Under $350 Ranked by $ per DOE Pint",
      forms=("crawlspace","basement","whole-house","portable"), min_aham=0, min_cov=0, max_price=350,
      criteria="Verified manufacturer-store price of $350 or less within the last 7 days. Models without a fresh verified price are excluded, because a budget list built on stale prices is not a budget list.",
      safety="Cheap capacity with a bucket you forget to empty removes zero pints. Prefer continuous drain or a pump for unattended spaces."),
]

COMPARISONS = [
 ("midea-cube-50","frigidaire-fhdd5034y1"),
 ("midea-cube-50-pump","homelabs-50pt-wifi-pump"),
 ("alorair-sentinel-hd55p","alorair-galaxy-60p"),
 ("alorair-sentinel-hdi100","alorair-sentinel-whd100"),
 ("santafe-compact70","aprilaire-e070"),
 ("santafe-oasis105","aprilaire-e100"),
 ("alorair-helios-d35","alorair-sentinel-hd35p"),
 ("honeywell-tpfit50pwk","midea-cube-50-pump"),
 ("waykar-afw20dpm","alorair-sentinel-hd55p"),
 ("santafe-impact155","aprilaire-e130"),
 ("hisense-dh5026kp1g","frigidaire-fhdp5033y1"),
 ("ivation-50pt-pump","homelabs-50pt-wifi-pump"),
 ("danby-ddr050bjp2wdb","honeywell-tp70pwkn"),
 ("waykar-cth150pd","shinco-sdz1-150p"),
]

DISCLOSURE_SHORT = ("Disclosure: links to brand stores may be affiliate links. If you buy through "
 "one, we may earn a commission at no extra cost to you. Rankings are computed from the numbers "
 "on this page, not from commission rates. <a href=\"/disclosure/\">Full disclosure</a>.")

def esc(v): return html.escape("" if v is None else str(v), quote=True)
def pf(v):
    try: return float(str(v).strip().replace(",","").replace("$",""))
    except (ValueError, AttributeError): return None
def pb(v):
    if v is None: return None
    s=str(v).strip().lower()
    if s in ("true","yes","y","1"): return True
    if s in ("false","no","n","0"): return False
    return None
def pt(v):
    if not v: return None
    try:
        d=datetime.fromisoformat(str(v).strip().replace("Z","+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError: return None

class Offer:
    """One region's store offer for a model (a prices.csv row).

    Freshness (72h stale badge / 7d hidden) is computed per offer, so a
    stale price in one region never affects another region's page.
    The hidden/stale/show_price semantics are exactly the pre-split
    product-level ones.
    """
    def __init__(self,row,now):
        g=lambda k:(row.get(k) or "").strip()
        self.model_id=g("model_id")
        self.region=(g("region") or DEFAULT_REGION).lower()
        self.currency=g("currency").upper()
        self.price=pf(g("price")); self.price_source=g("price_source"); self.price_url=g("price_url")
        self.checked=pt(g("price_checked_at")); self.in_stock=pb(g("in_stock"))
        self.affiliate=g("affiliate_url"); self.awin_mid=g("awin_mid")
        self.local_model_name=g("local_model_name"); self.spec_note=g("spec_note")
        self.price_age=(now-self.checked) if (self.price and self.checked) else None
        self.price_hidden=bool(self.price and (not self.checked or self.price_age>HIDE_AFTER))
        self.price_stale=bool(self.price and self.checked and STALE_AFTER<self.price_age<=HIDE_AFTER)
        self.show_price=self.price if (self.price and not self.price_hidden) else None
    @property
    def store_url(self): return self.affiliate or self.price_url

class P:
    def __init__(self,row,now,offers=None):
        g=lambda k:(row.get(k) or "").strip()
        self.id=g("model_id"); self.slug=self.id; self.brand=g("brand"); self.model=g("model")
        self.name=f"{self.brand} {self.model}".strip(); self.form=g("form_factor")
        self.mkt=pf(g("marketing_pints")); self.mkt_cond=g("marketing_condition")
        # European/UK models record capacity in the marketing_pints
        # column in its original unit, e.g. "20L/day" (L/day is the
        # UK/EU standard, not DOE pints). Parse that verbatim value;
        # never convert it to/from pints for ranking.
        _lm=re.match(r"^([\d.]+)\s*L/day$",g("marketing_pints"))
        self.capacity_l_day=float(_lm.group(1)) if _lm else None
        self.aham=pf(g("aham_pints")); self.doe=pf(g("doe_pints")); self.doe_cond=g("doe_condition")
        self.ief=pf(g("ief_l_per_kwh")); self.cov=pf(g("coverage_sqft"))
        self.pump=pb(g("pump")); self.duct=pb(g("ductable")); self.es=pb(g("energy_star"))
        self.warr=pf(g("warranty_years")); self.weight=pf(g("weight_lb"))
        self.spec_url=g("spec_url"); self.notes=g("notes")
        self.now=now
        # Regional offers from prices.csv. The published (US) offer is
        # exposed through the legacy price attributes below; ranking,
        # tables and schema read those, so US output is unchanged.
        self.offers=dict(offers or {})
        if DEFAULT_REGION not in self.offers and row.get("price_usd"):
            # Backward compat: pre-migration rows carried the US price
            # inline in products.csv.
            self.offers[DEFAULT_REGION]=Offer({
                "model_id":self.id,"region":DEFAULT_REGION,"currency":"USD",
                "price":row.get("price_usd"),"price_source":row.get("price_source"),
                "price_url":row.get("price_url"),"price_checked_at":row.get("price_checked_at"),
                "in_stock":row.get("in_stock"),"affiliate_url":row.get("affiliate_url")},now)
        offer=self.offers.get(DEFAULT_REGION)
        self.price=offer.price if offer else None
        self.price_source=offer.price_source if offer else ""
        self.price_url=offer.price_url if offer else ""
        self.checked=offer.checked if offer else None
        self.in_stock=offer.in_stock if offer else None
        self.affiliate=offer.affiliate if offer else ""
        self.price_age=offer.price_age if offer else None
        self.price_hidden=offer.price_hidden if offer else False
        self.price_stale=offer.price_stale if offer else False
        self.show_price=offer.show_price if offer else None
    @property
    def per_doe(self): return self.show_price/self.doe if (self.show_price and self.doe) else None
    @property
    def per_aham(self): return self.show_price/self.aham if (self.show_price and self.aham) else None
    @property
    def gap(self):
        base=self.doe or self.aham
        return (self.mkt/base) if (self.mkt and base) else None
    @property
    def store_url(self): return self.affiliate or self.price_url or self.spec_url
    def offer_for(self,region): return self.offers.get(region)
    def capacity_class(self): return self.doe or self.aham or 0

def default_prices_path(csv_path):
    base=os.path.basename(csv_path).lower()
    name="fixture-prices.csv" if "fixture" in base else "prices.csv"
    return os.path.join(os.path.dirname(csv_path),name)

def load_prices(prices_path,now):
    """Return ({model_id: {region: Offer}}, warnings) from prices.csv."""
    offers,warnings={},[]
    if not prices_path or not os.path.exists(prices_path):
        return offers,[f"prices CSV not found: {prices_path} (building without prices)"]
    with open(prices_path,newline="",encoding="utf-8") as f:
        lines=[l for l in f if not l.startswith("#")]
    for i,row in enumerate(csv.DictReader(lines),start=2):
        if not row or not any((v or "").strip() for v in row.values()): continue
        offer=Offer(row,now)
        if not offer.model_id:
            warnings.append(f"prices row {i}: missing model_id, skipped"); continue
        if offer.region not in REGIONS:
            warnings.append(f"prices row {i}: unknown region {offer.region!r} ({offer.model_id})")
        elif offer.currency and offer.currency!=REGIONS[offer.region]["currency"]:
            warnings.append(f"prices row {i}: currency {offer.currency} does not match region {offer.region} ({offer.model_id})")
        if offer.affiliate and not offer.awin_mid:
            warnings.append(f"prices row {i}: affiliate_url without awin_mid ({offer.model_id}/{offer.region})")
        by_region=offers.setdefault(offer.model_id,{})
        if offer.region in by_region:
            warnings.append(f"prices row {i}: duplicate offer {offer.model_id}/{offer.region}, skipped"); continue
        by_region[offer.region]=offer
    return offers,warnings

def load_products(path,now,prices_path=None):
    if prices_path is None: prices_path=default_prices_path(path)
    offers_by_model,warnings=load_prices(prices_path,now)
    with open(path,newline="",encoding="utf-8") as f:
        lines=[l for l in f if not l.startswith("#")]
    rows=list(csv.DictReader(lines))
    ps=[P(r,now,offers_by_model.get((r.get("model_id") or "").strip()))
        for r in rows if (r.get("model_id") or "").strip()]
    ids=[p.id for p in ps]
    if len(ids)!=len(set(ids)): raise SystemExit("duplicate model_id in CSV")
    for model_id in sorted(set(offers_by_model)-set(ids)):
        warnings.append(f"prices: model_id {model_id!r} not in products.csv")
    # Regional-only models stay in data, off the published (US) site.
    ps=[p for p in ps if not p.offers or any(r in p.offers for r in PUBLISHED_REGIONS)]
    for w in warnings: print(f"warning: {w}",file=sys.stderr)
    return ps

def money(v): return f"${v:,.2f}" if v is not None and v%1 else (f"${v:,.0f}" if v is not None else "—")
def num(v,d=0): return f"{v:,.{d}f}" if v is not None else "—"
def checked_label(p): return p.checked.strftime("%Y-%m-%d") if p.checked else "date unknown"
def price_cell(p):
    if p.show_price is None:
        if p.price and p.price_hidden: return '<span class="muted">price hidden (not verified in 7 days)</span>'
        return '<span class="muted">no verified brand-store price</span>'
    badges=""
    if p.price_stale: badges+=' <span class="badge">stale &gt;72h</span>'
    if p.in_stock is False: badges+=' <span class="badge oos">out of stock</span>'
    elif p.in_stock: badges+=' <span class="badge ok">in stock</span>'
    link=f'<a class="price" href="{esc(p.store_url)}" rel="nofollow sponsored noopener">{money(p.show_price)}</a>' if p.store_url else f'<span class="price">{money(p.show_price)}</span>'
    return f'{link}{badges}<div class="sub">{esc(p.price_source)} · checked {checked_label(p)}</div>'
def yn(v): return "Yes" if v is True else ("No" if v is False else "—")

CSS="""\
:root{--bg:#fff;--fg:#1a1d21;--muted:#5b6470;--line:#dfe3e8;--card:#f6f8fa;--accent:#0b5cad;--badge:#fff3cd;--badge-fg:#664d03;--oos:#f8d7da;--oos-fg:#842029}
@media (prefers-color-scheme:dark){:root{--bg:#12161b;--fg:#e6eaef;--muted:#9aa6b2;--line:#2a323c;--card:#1a2129;--accent:#6cb3f5;--badge:#4d3f07;--badge-fg:#ffe69c;--oos:#4d1a20;--oos-fg:#f1aeb5}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:0 16px 48px}header{border-bottom:1px solid var(--line);margin-bottom:20px}
header .wrap{padding-top:14px;padding-bottom:12px;display:flex;flex-wrap:wrap;gap:8px 20px;align-items:baseline}
.logo{font-weight:700;font-size:20px;color:var(--fg);text-decoration:none}.logo span{color:var(--accent)}
nav{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:14px}nav a{color:var(--muted);text-decoration:none}
.region-switch{margin-left:auto;font-size:14px;color:var(--muted)}.region-switch a{color:var(--muted);text-decoration:none}
.region-switch .current{color:var(--fg);font-weight:700}
h1{font-size:26px;line-height:1.25;margin:8px 0 10px}h2{font-size:19px;margin:28px 0 8px}p{margin:8px 0}
.lede{color:var(--muted);max-width:72ch}.disclosure{font-size:13px;color:var(--muted);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px 12px;margin:14px 0}
.fixture-banner{background:var(--oos);color:var(--oos-fg);font-weight:700;text-align:center;padding:10px}
.filters{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:end;margin:16px 0 10px;font-size:14px}
.filters label{display:flex;flex-direction:column;gap:3px;color:var(--muted)}
.filters select,.filters input{font:inherit;color:var(--fg);background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:6px 8px}
.filters .check{flex-direction:row;align-items:center;gap:6px;padding-bottom:7px}.count{color:var(--muted);font-size:14px;margin:6px 0}
.table-scroll{overflow-x:auto;border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;min-width:980px;font-size:14px}caption{text-align:left;font-size:13px;padding:8px 10px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap;vertical-align:top}
th{background:var(--card);font-weight:600}th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
tbody tr:hover{background:var(--card)}th button{font:inherit;font-weight:600;background:none;border:0;color:inherit;cursor:pointer;padding:0}
td .sub{font-size:12px;color:var(--muted);white-space:normal;max-width:220px}
.model-name{font-weight:600;color:var(--fg);text-decoration:none}.price{font-weight:700;color:var(--accent);text-decoration:none}
.btn{display:inline-block;border:1px solid var(--accent);color:var(--accent);border-radius:6px;padding:3px 10px;text-decoration:none;font-weight:600}
.badge{font-size:11px;font-weight:700;border-radius:4px;padding:1px 5px;background:var(--badge);color:var(--badge-fg)}
.badge.oos{background:var(--oos);color:var(--oos-fg)}.badge.ok{background:var(--card);color:var(--muted);border:1px solid var(--line)}
.muted{color:var(--muted)}.spec{max-width:680px}.spec table{min-width:0}.spec th,.spec td{text-align:left;white-space:normal}.spec th{width:44%}
.assump{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:14px 0}
footer{border-top:1px solid var(--line);margin-top:40px;padding-top:16px;font-size:13px;color:var(--muted)}footer a{color:var(--muted)}
code{background:var(--card);padding:1px 5px;border-radius:4px}

@media (max-width:768px){
.table-scroll{overflow-x:visible;border:0;border-radius:0}
#ranking{min-width:0;width:100%}
#ranking caption{display:block;padding:8px 2px}
#ranking thead{position:absolute;left:-9999px;top:-9999px}
#ranking tbody,#ranking tr,#ranking td{display:block;width:100%}
#ranking tr{border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:0 0 12px;background:var(--bg)}
#ranking td{border:0;padding:4px 0;text-align:right;white-space:normal;display:flex;justify-content:space-between;align-items:baseline;gap:16px}
#ranking td::before{content:attr(data-label);color:var(--muted);font-size:13px;font-weight:600;text-align:left;flex:0 0 auto}
#ranking td.cell-rank{display:none}
#ranking td.cell-model{display:block;text-align:left;padding:2px 0 8px;border-bottom:1px solid var(--line);margin-bottom:6px}
#ranking td.cell-model::before{content:""}
#ranking td.cell-model .model-name{font-size:16px}
#ranking td .sub{max-width:none;text-align:right}
#ranking td.cell-model .sub{text-align:left}
.spec table{min-width:0;width:100%}
.spec th,.spec td{white-space:normal;word-break:break-word}
.filters label{flex:1 1 140px}
h1{font-size:22px}
}
"""

JS="""\
(function(){var table=document.getElementById('ranking');if(!table)return;
var tbody=table.tBodies[0],rows=Array.prototype.slice.call(tbody.rows),countEl=document.getElementById('row-count');
var fForm=document.getElementById('f-form'),fBudget=document.getElementById('f-budget'),fBrand=document.getElementById('f-brand'),
fPump=document.getElementById('f-pump'),fStock=document.getElementById('f-stock'),fSearch=document.getElementById('f-search');
function apply(){var form=fForm.value,budget=parseFloat(fBudget.value),brand=fBrand.value,shown=0,q=(fSearch.value||'').toLowerCase();
rows.forEach(function(r){var p=parseFloat(r.dataset.price),ok=true;
if(form&&r.dataset.form!==form)ok=false;if(!isNaN(budget)&&!(p<=budget))ok=false;
if(brand&&r.dataset.brand!==brand)ok=false;if(fPump.checked&&r.dataset.pump!=='1')ok=false;
if(fStock.checked&&r.dataset.stock!=='1')ok=false;if(q&&r.dataset.name.indexOf(q)===-1)ok=false;
r.style.display=ok?'':'none';if(ok)shown++;});
if(countEl)countEl.textContent='Showing '+shown+' of '+rows.length+' models';}
[fForm,fBudget,fBrand,fPump,fStock].forEach(function(el){el.addEventListener('change',apply);});
fSearch.addEventListener('input',apply);
var state={};table.querySelectorAll('th button[data-sort]').forEach(function(btn){btn.addEventListener('click',function(){
var idx=parseInt(btn.dataset.sort,10),type=btn.dataset.type||'num',dir=state[idx]==='asc'?'desc':'asc';state={};state[idx]=dir;
table.querySelectorAll('.arrow').forEach(function(a){a.textContent='';});btn.querySelector('.arrow').textContent=dir==='asc'?' \\u25B2':' \\u25BC';
var sorted=rows.slice().sort(function(a,b){var av=a.cells[idx].dataset.v,bv=b.cells[idx].dataset.v;
var ae=(av===''||av===undefined),be=(bv===''||bv===undefined);if(ae&&be)return 0;if(ae)return 1;if(be)return -1;
var c=type==='text'?String(av).localeCompare(String(bv)):parseFloat(av)-parseFloat(bv);return dir==='asc'?c:-c;});
sorted.forEach(function(r){tbody.appendChild(r);});rows=sorted;});});apply();})();
"""

def jsonld(blocks):
    return "\n".join('<script type="application/ld+json">'+json.dumps(b,ensure_ascii=False)+"</script>" for b in blocks)
def website_schema():
    return {"@context":"https://schema.org","@type":"WebSite","name":"PintsPerDollar","url":BASE_URL+"/",
     "description":"Dehumidifiers ranked by dollars per DOE pint, with marketing-vs-DOE pint gap, IEF and coverage. Manufacturer-published specs and dated brand-store prices; not hands-on tested."}
def breadcrumb(items):
    return {"@context":"https://schema.org","@type":"BreadcrumbList","itemListElement":[
     {"@type":"ListItem","position":i+1,"name":n,"item":BASE_URL+u} for i,(n,u) in enumerate(items)]}
def faq_schema(qas):
    return {"@context":"https://schema.org","@type":"FAQPage","mainEntity":[
     {"@type":"Question","name":q,"acceptedAnswer":{"@type":"Answer","text":a}} for q,a in qas]}
def faq_html(qas):
    return "<h2>Frequently asked questions</h2>"+"".join(f"<h3>{esc(q)}</h3><p>{esc(a)}</p>" for q,a in qas)

def region_switch_html(region,switcher):
    # Country tabs for published regions only. No IP-based redirect:
    # the reader picks. Links go to the counterpart page where one
    # exists, else that region's home (decided by the caller).
    if not switcher: return ""
    parts=[]
    for code,label in (("us","US"),("uk","UK")):
        if code not in switcher: continue
        if code==region: parts.append(f'<span class="current" aria-current="true">{label}</span>')
        else: parts.append(f'<a href="{esc(switcher[code])}">{label}</a>')
    return '<span class="region-switch">'+" | ".join(parts)+"</span>" if len(parts)>1 else ""

def shell(title,desc,path,body,fixture=False,blocks=None,region="us",alternates=None,switcher=None):
    banner='<div class="fixture-banner">FIXTURE BUILD — fake data, do not publish</div>' if fixture else ""
    alt="".join(f'<link rel="alternate" hreflang="{esc(h)}" href="{BASE_URL}{esc(u)}">' for h,u in (alternates or []))
    if region=="uk":
        lang="en-GB"; home="/uk/"
        nav='<a href="/uk/">Ranking</a><a href="/uk/methodology/">Methodology</a><a href="/uk/disclosure/">Disclosure</a>'
        footer=('<p>PintsPerDollar UK ranks dehumidifiers sold in the UK by arithmetic from manufacturer-published '
         'specifications and dated manufacturer-store prices in GBP including VAT. Products are <strong>not hands-on tested</strong>. '
         'Prices change often; the check date is shown next to every price. '
         '<a href="/uk/methodology/">Methodology</a> · <a href="/uk/disclosure/">Affiliate disclosure</a> · '
         '<a href="/">US site (USD, DOE pints)</a></p>')
    else:
        lang="en"; home="/"
        nav="".join(f'<a href="/for/{u["slug"]}/">{esc(u["name"])}</a>' for u in USE_CASES)
        nav=f'<a href="/">Ranking</a>{nav}<a href="/key-figures/">Key figures</a><a href="/methodology/">Methodology</a><a href="/disclosure/">Disclosure</a>'
        footer=('<p>PintsPerDollar ranks dehumidifiers by arithmetic from manufacturer-published specs and dated manufacturer-store prices. Products are <strong>not hands-on tested</strong>. Prices change often; the check date is shown next to every price. Dataset: <a href="/data/products.json">products.json</a> (CC BY 4.0, citation required). <a href="/methodology/">Methodology</a> · <a href="/disclosure/">Affiliate disclosure</a></p>')
    return f"""<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{BASE_URL}{path}">{alt}<link rel="stylesheet" href="/style.css">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">
<meta property="og:type" content="website"><meta property="og:url" content="{BASE_URL}{path}">
{jsonld(blocks or [])}</head><body>{banner}
<header><div class="wrap"><a class="logo" href="{home}">Pints<span>PerDollar</span></a>
<nav>{nav}</nav>{region_switch_html(region,switcher)}</div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap" style="padding:0">{footer}</div></footer>
<script src="/app.js" defer></script></body></html>"""

def paired_alternates(us_path,uk_path):
    """hreflang set for a page that exists in both published regions."""
    return [("en-US",us_path),("en-GB",uk_path),("x-default",us_path)]

def sort_key(p):
    # DOE-priced first by $/DOE pint, then AHAM-priced by $/AHAM pint, then unpriced.
    if p.per_doe is not None: return (0,p.per_doe)
    if p.per_aham is not None: return (1,p.per_aham)
    return (2,0)

def ranking_table(products,caption):
    rows=[]
    for i,p in enumerate(products,1):
        gap=f"{p.gap:.2f}x" if p.gap else "—"
        mkt=f"{num(p.mkt)}<div class=\"sub\">{esc(p.mkt_cond)}</div>" if p.mkt else "—"
        doe=f"{num(p.doe,2 if p.doe and p.doe%1 else 0)}" if p.doe else "—"
        rows.append(
         f'<tr data-form="{esc(p.form)}" data-brand="{esc(p.brand)}" data-price="{p.show_price or ""}" '
         f'data-pump="{1 if p.pump else 0}" data-stock="{1 if p.in_stock else 0}" data-name="{esc(p.name.lower())}">'
         f'<td data-label="#" class="cell-rank" data-v="{i}">{i}</td>'
         f'<td data-label="Model" class="cell-model" data-v="{esc(p.name)}"><a class="model-name" href="/models/{p.slug}/">{esc(p.name)}</a>'
         f'<div class="sub">{esc(p.form)} · pump: {yn(p.pump)} · ductable: {yn(p.duct)}</div></td>'
         f'<td data-label="$/DOE pint" data-v="{p.per_doe if p.per_doe is not None else ""}">{("$%.2f"%p.per_doe) if p.per_doe is not None else "—"}</td>'
         f'<td data-label="$/AHAM pint" data-v="{p.per_aham if p.per_aham is not None else ""}">{("$%.2f"%p.per_aham) if p.per_aham is not None else "—"}</td>'
         f'<td data-label="Price" data-v="{p.show_price or ""}">{price_cell(p)}</td>'
         f'<td data-label="DOE pints/day" data-v="{p.doe or ""}">{doe}</td><td data-label="AHAM pints/day" data-v="{p.aham or ""}">{num(p.aham)}</td>'
         f'<td data-label="Marketing pints" data-v="{p.mkt or ""}">{mkt}</td><td data-label="Marketing gap" data-v="{p.gap or ""}">{gap}</td>'
         f'<td data-label="IEF L/kWh" data-v="{p.ief or ""}">{num(p.ief,2)}</td><td data-label="Coverage sq ft" data-v="{p.cov or ""}">{num(p.cov)}</td>'
         f'<td data-label="Warranty yr" data-v="{p.warr or ""}">{num(p.warr)}</td></tr>')
    heads=[("#","num"),("Model","text"),("$/DOE pint","num"),("$/AHAM pint","num"),("Brand-store price","num"),
           ("DOE pints/day","num"),("AHAM pints/day","num"),("Marketing pints","num"),("Marketing ÷ DOE/AHAM","num"),
           ("IEF / efficiency L/kWh","num"),("Coverage sq ft (mfr)","num"),("Warranty yr","num")]
    th="".join(f'<th scope="col"><button type="button" data-sort="{i}" data-type="{t}">{esc(h)}<span class="arrow"></span></button></th>' for i,(h,t) in enumerate(heads))
    return (f'<div class="table-scroll"><table id="ranking"><caption>{esc(caption)}</caption>'
            f'<thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')

def filters_html(products):
    brands=sorted({p.brand for p in products}); forms=sorted({p.form for p in products})
    bo="".join(f'<option value="{esc(b)}">{esc(b)}</option>' for b in brands)
    fo="".join(f'<option value="{esc(f)}">{esc(f)}</option>' for f in forms)
    return f"""<div class="filters">
<label>Form factor<select id="f-form"><option value="">All</option>{fo}</select></label>
<label>Brand<select id="f-brand"><option value="">All</option>{bo}</select></label>
<label>Max price $<input id="f-budget" type="number" min="0" step="50" placeholder="any"></label>
<label>Search<input id="f-search" type="search" placeholder="model"></label>
<label class="check"><input id="f-pump" type="checkbox"> Built-in pump</label>
<label class="check"><input id="f-stock" type="checkbox"> In stock</label></div>
<p class="count" id="row-count"></p>"""

def latest_checked(products):
    ds=[p.checked for p in products if p.checked and p.show_price]
    return max(ds).strftime("%Y-%m-%d") if ds else "unknown"

HOME_FAQ=[
 ("What is a DOE pint?","For portable dehumidifiers the DOE Appendix X1 test runs at 65F and 60% relative humidity; for whole-house units the DOE rating is at 73F/60% RH. Both are cooler and drier than the AHAM test at 80F/60% RH, so DOE pints are lower for the same machine and closer to basement and crawl-space conditions."),
 ("Why is the marketing pint number so much bigger?","Crawl-space brands headline saturation capacity at 90F/90% RH, and portable brands headline a MAX figure at 95F/90% RH. A 120-pint saturation headline is typically a 55-pint AHAM machine. This site shows the marketing-to-DOE/AHAM ratio for every model so the gap is explicit."),
 ("What does $ per DOE pint mean?","Manufacturer-store price divided by DOE pints per day. Lower is cheaper capacity. Where no DOE rating is published we show $ per AHAM pint instead and rank those models after DOE-rated ones; we never convert AHAM to DOE with a guessed factor."),
 ("What is IEF?","Integrated Energy Factor, in liters of water removed per kWh under the DOE test. Higher is more efficient. Where a manufacturer publishes COP instead of IEF, the model page says so; COP and IEF are related but not identical test results."),
 ("Are these dehumidifiers tested by PintsPerDollar?","No. Specs are manufacturer-published or ENERGY STAR certified values, and prices are dated manufacturer-store snapshots. Nothing here is a hands-on test result."),
 ("Why do Santa Fe and AprilAire have no price?","Both sell mainly through dealer and contractor networks and did not list a direct unit price we could verify. Rather than substitute a retailer price, we leave the price blank and say why."),
]

def itemlist_schema(products,path,name):
    items=[]
    for i,p in enumerate(products,1):
        items.append({"@type":"ListItem","position":i,"name":p.name,
                      "url":BASE_URL+f"/models/{p.slug}/"})
    return {"@context":"https://schema.org","@type":"ItemList","name":name,"url":BASE_URL+path,"itemListElement":items}

def build_home(products,fixture,switcher=None,alternates=None):
    ranked=sorted(products,key=sort_key)
    doe_priced=[p for p in ranked if p.per_doe is not None]
    best=doe_priced[0] if doe_priced else None
    best_stock=next((p for p in doe_priced if p.in_stock),None)
    crawl=sorted([p for p in ranked if p.form=="crawlspace" and p.per_aham is not None],key=lambda p:p.per_aham)
    answer=""
    if best:
        answer=(f"<p><strong>Direct answer:</strong> as of {latest_checked(products)}, the cheapest verified "
         f"capacity is the <a href=\"/models/{best.slug}/\">{esc(best.name)}</a> at {money(best.show_price)} "
         f"({esc(best.price_source)}, checked {checked_label(best)}), which is <strong>${best.per_doe:.2f} per DOE pint</strong> "
         f"({num(best.doe,2)} DOE pints/day).")
        if best_stock and best_stock is not best:
            answer+=(f" The cheapest in-stock DOE-rated model is the <a href=\"/models/{best_stock.slug}/\">{esc(best_stock.name)}</a> "
             f"at ${best_stock.per_doe:.2f} per DOE pint.")
        if crawl:
            c=crawl[0]
            answer+=(f" For a crawl space, the cheapest AHAM-rated capacity with a verified price is the "
             f"<a href=\"/models/{c.slug}/\">{esc(c.name)}</a> at ${c.per_aham:.2f} per AHAM pint "
             f"({num(c.aham)} AHAM pints/day, marketed as {num(c.mkt)} pints at saturation).</p>")
        else: answer+="</p>"
    body=f"""<h1>Dehumidifiers Ranked by $ per DOE Pint</h1>
<p class="lede">Crawl-space, basement, whole-house and large portable dehumidifiers compared on one honest scale: manufacturer-store price divided by DOE pints per day, with the marketing-pint gap, IEF and manufacturer coverage shown for every model. Specs are manufacturer-published; products are not hands-on tested. Prices checked {latest_checked(products)}; a price older than 72 hours is badged stale and hidden after 7 days.</p>
{answer}
<div class="disclosure">{DISCLOSURE_SHORT}</div>
{filters_html(ranked)}
{ranking_table(ranked,"All tracked dehumidifiers. DOE-rated priced models first by $/DOE pint, then AHAM-only priced models by $/AHAM pint, then models without a verified brand-store price.")}
<p>How to read this: a saturation headline of 120 pints and an AHAM rating of 55 pints describe the same machine at different temperature and humidity. Size on DOE pints (65F portable / 73F whole-house) or AHAM pints (80F), never on the saturation number. See <a href="/methodology/">methodology</a> and <a href="/key-figures/">key figures</a>.</p>
<p>Guides: <a href="/guides/cheapest-dehumidifier-per-doe-pint/">cheapest dehumidifier per DOE pint</a> · <a href="/answers/what-size-dehumidifier-for-a-basement/">what size dehumidifier do I need for a basement?</a></p>
{faq_html(HOME_FAQ)}"""
    dataset={"@context":"https://schema.org","@type":"Dataset","name":"PintsPerDollar dehumidifier dataset",
     "description":"Manufacturer-published dehumidifier specs (DOE/AHAM/marketing pints, IEF, coverage) and dated manufacturer-store prices, with $ per DOE pint.",
     "url":BASE_URL+"/","license":"https://creativecommons.org/licenses/by/4.0/",
     "creator":{"@type":"Organization","name":"PintsPerDollar"},
     "distribution":[{"@type":"DataDownload","encodingFormat":"application/json","contentUrl":BASE_URL+"/data/products.json"}]}
    blocks=[website_schema(),itemlist_schema(ranked,"/","Dehumidifiers ranked by $ per DOE pint"),
            faq_schema(HOME_FAQ),dataset,breadcrumb([("Home","/")])]
    return shell("Dehumidifiers Ranked by $ per DOE Pint — PintsPerDollar",
     "Crawl-space, basement and whole-house dehumidifiers ranked by dollars per DOE pint, with marketing-vs-DOE gap, IEF, coverage and dated brand-store prices.",
     "/",body,fixture,blocks,switcher=switcher,alternates=alternates)

def use_case_selection(uc,products):
    sel=[]
    for p in products:
        if p.form not in uc["forms"]: continue
        if uc.get("max_price") and not (p.show_price and p.show_price<=uc["max_price"]): continue
        if uc["min_cov"] and not (p.cov and p.cov>=uc["min_cov"]): continue
        if uc["min_aham"] and not ((p.aham and p.aham>=uc["min_aham"]) or (p.doe and p.doe>=49)): continue
        sel.append(p)
    return sorted(sel,key=sort_key)

def build_use_case(uc,products,fixture,switcher=None,alternates=None):
    sel=use_case_selection(uc,products)
    priced=[p for p in sel if p.per_doe is not None or p.per_aham is not None]
    answer=""
    if priced:
        b=priced[0]; metric=(f"${b.per_doe:.2f} per DOE pint" if b.per_doe is not None else f"${b.per_aham:.2f} per AHAM pint")
        answer=(f"<p><strong>Direct answer:</strong> {len(sel)} tracked models meet the {esc(uc['name'].lower())} criteria below; "
         f"the cheapest verified capacity is the <a href=\"/models/{b.slug}/\">{esc(b.name)}</a> at {metric} "
         f"({money(b.show_price)} at {esc(b.price_source)}, checked {checked_label(b)}).</p>")
    else:
        answer=f"<p><strong>Direct answer:</strong> {len(sel)} tracked models meet the criteria below, but none has a fresh verified brand-store price, so no value ranking is claimed.</p>"
    qas=[(f"How is a dehumidifier sized for {uc['name'].lower()} use?",uc["criteria"]),
         ("Are these models hands-on tested?","No. Specs are manufacturer-published or ENERGY STAR certified values and prices are dated manufacturer-store snapshots."),
         ("Why are some prices missing?","We only show manufacturer-store prices verified within 7 days. Dealer-only brands and stale prices are left blank with the reason on the model page.")]
    body=f"""<h1>{esc(uc['title'])}</h1>
<p class="lede">{esc(uc['criteria'])}</p>{answer}
<div class="disclosure">{DISCLOSURE_SHORT}</div>
{ranking_table(sel,uc['title']+" — criteria in the text above; DOE-rated priced models first.")}
<div class="assump"><h2>Sizing criteria and safety</h2><p>{esc(uc['criteria'])}</p><p>{esc(uc['safety'])}</p></div>
{faq_html(qas)}"""
    path=f"/for/{uc['slug']}/"
    blocks=[website_schema(),itemlist_schema(sel,path,uc["title"]),faq_schema(qas),
            breadcrumb([("Home","/"),(uc["name"],path)])]
    return shell(uc["title"]+" — PintsPerDollar",uc["criteria"][:300],path,body,fixture,blocks,switcher=switcher,alternates=alternates)

def spec_row(label,value):
    return f'<tr><th scope="row">{esc(label)}</th><td>{value}</td></tr>'

def build_model(p,products,fixture,switcher=None,alternates=None):
    gap=f"{p.gap:.2f}x the DOE/AHAM figure" if p.gap else "—"
    rows="".join([
     spec_row("Form factor",esc(p.form)),
     spec_row("Marketing pints/day",f"{num(p.mkt)} ({esc(p.mkt_cond)})" if p.mkt else "—"),
     spec_row("AHAM pints/day (80F/60% RH)",num(p.aham)),
     spec_row("DOE pints/day",f"{num(p.doe,2)} ({esc(p.doe_cond)})" if p.doe else "not published / not verified"),
     spec_row("Marketing ÷ DOE/AHAM gap",gap),
     spec_row("IEF / efficiency (L/kWh)",num(p.ief,2)),
     spec_row("Coverage (manufacturer, sq ft)",num(p.cov)),
     spec_row("Built-in pump",yn(p.pump)),spec_row("Ductable",yn(p.duct)),
     spec_row("ENERGY STAR",yn(p.es)),spec_row("Warranty (years)",num(p.warr)),
     spec_row("Weight (lb)",num(p.weight,1)),
     spec_row("Brand-store price",price_cell(p)),
     spec_row("$/DOE pint",f"${p.per_doe:.2f}" if p.per_doe is not None else "—"),
     spec_row("$/AHAM pint",f"${p.per_aham:.2f}" if p.per_aham is not None else "—"),
     spec_row("Spec / price source",f'<a href="{esc(p.spec_url)}" rel="nofollow noopener">{esc(p.spec_url)}</a>' if p.spec_url else "—"),
     spec_row("Notes",esc(p.notes) if p.notes else "—"),
    ])
    verdict=""
    if p.per_doe is not None:
        verdict=f"<p><strong>Direct answer:</strong> the {esc(p.name)} costs {money(p.show_price)} at {esc(p.price_source)} (checked {checked_label(p)}), which is <strong>${p.per_doe:.2f} per DOE pint</strong> at {num(p.doe,2)} DOE pints/day"
        if p.mkt and p.gap: verdict+=f", while its marketing headline is {num(p.mkt)} pints ({esc(p.mkt_cond)}), {p.gap:.2f}x the DOE figure"
        verdict+=".</p>"
    elif p.per_aham is not None:
        verdict=(f"<p><strong>Direct answer:</strong> the {esc(p.name)} costs {money(p.show_price)} at {esc(p.price_source)} (checked {checked_label(p)}), "
         f"which is <strong>${p.per_aham:.2f} per AHAM pint</strong> at {num(p.aham)} AHAM pints/day. No DOE rating is published for this model, "
         f"so no $/DOE pint is claimed; its marketing headline is {num(p.mkt)} pints ({esc(p.mkt_cond)}).</p>")
    else:
        verdict=(f"<p><strong>Direct answer:</strong> the {esc(p.name)} is rated {num(p.aham) if p.aham else num(p.doe,2)} pints/day "
         f"({'AHAM' if p.aham else 'DOE'}) for up to {num(p.cov)} sq ft per the manufacturer, but it has no verified manufacturer-store price in this dataset, "
         f"so no $/pint ranking is claimed for it. Reason: {esc(p.notes)}</p>")
    related=sorted([o for o in products if o.id!=p.id and o.form==p.form],key=sort_key)[:5]
    rel="".join(f'<li><a href="/models/{o.slug}/">{esc(o.name)}</a> — {("$%.2f/DOE pint"%o.per_doe) if o.per_doe is not None else (("$%.2f/AHAM pint"%o.per_aham) if o.per_aham is not None else "no verified price")}</li>' for o in related)
    qas=[(f"How many pints does the {p.name} really remove?",
          f"Manufacturer figures: {num(p.mkt)} pints/day marketing ({p.mkt_cond}), {num(p.aham)} AHAM pints/day at 80F/60% RH, {num(p.doe,2) if p.doe else 'no published'} DOE pints/day. Size on the DOE or AHAM figure, not the headline."),
         (f"Is the {p.name} hands-on tested here?","No. All figures are manufacturer-published or ENERGY STAR certified values; the price is a dated manufacturer-store snapshot.")]
    body=f"""<h1>{esc(p.name)} — $ per DOE Pint, IEF and Coverage</h1>{verdict}
<div class="disclosure">{DISCLOSURE_SHORT}</div>
<div class="spec"><table><caption>{esc(p.name)} manufacturer-published specifications and dated brand-store price. Not hands-on tested.</caption>{rows}</table></div>
<h2>Similar {esc(p.form)} models</h2><ul>{rel}</ul>
{faq_html(qas)}"""
    prod={"@context":"https://schema.org","@type":"Product","name":p.name,
     "brand":{"@type":"Brand","name":p.brand},"category":"Dehumidifier","url":BASE_URL+f"/models/{p.slug}/"}
    if p.show_price:
        prod["offers"]={"@type":"Offer","price":p.show_price,"priceCurrency":"USD",
         "availability":"https://schema.org/InStock" if p.in_stock else "https://schema.org/OutOfStock",
         "url":p.store_url or BASE_URL+f"/models/{p.slug}/"}
    path=f"/models/{p.slug}/"
    blocks=[website_schema()]+([prod] if p.show_price else [])+[faq_schema(qas),breadcrumb([("Home","/"),(p.name,path)])]
    return shell(f"{p.name} $/DOE Pint, IEF, Coverage — PintsPerDollar",
     f"{p.name}: {num(p.doe,2) if p.doe else num(p.aham)} pints/day, IEF {num(p.ief,2)}, coverage {num(p.cov)} sq ft, marketing gap and dated brand-store price.",
     path,body,fixture,blocks,switcher=switcher,alternates=alternates)

def build_compare(a,b,fixture,switcher=None,alternates=None):
    def v(fn,fmt="{}"):
        x,y=fn(a),fn(b)
        return (fmt.format(x) if x is not None else "—", fmt.format(y) if y is not None else "—")
    def row(label,x,y): return f'<tr><th scope="row">{esc(label)}</th><td>{x}</td><td>{y}</td></tr>'
    rows="".join([
     row("Brand-store price",price_cell(a),price_cell(b)),
     row("$/DOE pint",f"${a.per_doe:.2f}" if a.per_doe is not None else "—",f"${b.per_doe:.2f}" if b.per_doe is not None else "—"),
     row("$/AHAM pint",f"${a.per_aham:.2f}" if a.per_aham is not None else "—",f"${b.per_aham:.2f}" if b.per_aham is not None else "—"),
     row("DOE pints/day",num(a.doe,2),num(b.doe,2)),
     row("AHAM pints/day",num(a.aham),num(b.aham)),
     row("Marketing pints/day",f"{num(a.mkt)} ({esc(a.mkt_cond)})",f"{num(b.mkt)} ({esc(b.mkt_cond)})"),
     row("Marketing gap",f"{a.gap:.2f}x" if a.gap else "—",f"{b.gap:.2f}x" if b.gap else "—"),
     row("IEF / efficiency L/kWh",num(a.ief,2),num(b.ief,2)),
     row("Coverage sq ft (mfr)",num(a.cov),num(b.cov)),
     row("Pump / ductable",f"{yn(a.pump)} / {yn(a.duct)}",f"{yn(b.pump)} / {yn(b.duct)}"),
     row("Warranty years",num(a.warr),num(b.warr)),
    ])
    # verdict by comparable metric
    if a.per_doe is not None and b.per_doe is not None:
        w=a if a.per_doe<b.per_doe else b
        verdict=f"<p><strong>Direct answer:</strong> on verified brand-store prices, the {esc(w.name)} is cheaper capacity at ${w.per_doe:.2f} per DOE pint versus ${max(a.per_doe,b.per_doe):.2f}. Efficiency, pump, ducting and warranty differ — see the table; neither unit is hands-on tested here.</p>"
    elif a.per_aham is not None and b.per_aham is not None:
        w=a if a.per_aham<b.per_aham else b
        verdict=f"<p><strong>Direct answer:</strong> on verified brand-store prices, the {esc(w.name)} is cheaper capacity at ${w.per_aham:.2f} per AHAM pint versus ${max(a.per_aham,b.per_aham):.2f}. No $/DOE comparison is claimed where a DOE rating is unpublished.</p>"
    else:
        verdict="<p><strong>Direct answer:</strong> at least one of these models has no verified manufacturer-store price (dealer/contractor channel), so this page compares published capacity, efficiency and coverage only and claims no value winner.</p>"
    qas=[(f"{a.name} vs {b.name}: which removes more water?",
          f"Published figures: {a.name} {num(a.aham)} AHAM / {num(a.doe,2) if a.doe else 'unpublished'} DOE pints/day; {b.name} {num(b.aham)} AHAM / {num(b.doe,2) if b.doe else 'unpublished'} DOE pints/day. Marketing headlines ({num(a.mkt)} vs {num(b.mkt)}) are saturation figures and are not comparable to DOE pints.")]
    body=f"""<h1>{esc(a.name)} vs {esc(b.name)}</h1>{verdict}
<div class="disclosure">{DISCLOSURE_SHORT}</div>
<div class="spec" style="max-width:860px"><table><caption>{esc(a.name)} compared with {esc(b.name)} on manufacturer-published specs and dated brand-store prices. Not hands-on tested.</caption>
<thead><tr><th scope="col">Specification</th><th scope="col"><a href="/models/{a.slug}/">{esc(a.name)}</a></th><th scope="col"><a href="/models/{b.slug}/">{esc(b.name)}</a></th></tr></thead>{rows}</table></div>
{faq_html(qas)}"""
    path=f"/compare/{a.slug}-vs-{b.slug}/"
    blocks=[website_schema(),faq_schema(qas),breadcrumb([("Home","/"),(f"{a.name} vs {b.name}",path)])]
    return shell(f"{a.name} vs {b.name} — PintsPerDollar",
     f"{a.name} vs {b.name}: $/DOE pint, AHAM and marketing pints, IEF, coverage, pump and warranty from manufacturer specs.",
     path,body,fixture,blocks,switcher=switcher,alternates=alternates)

def build_key_figures(products,fixture,switcher=None,alternates=None):
    ranked=sorted(products,key=sort_key)
    doe=[p for p in ranked if p.per_doe is not None]
    aham=[p for p in ranked if p.per_aham is not None]
    def line(label,p,metric):
        if not p: return f"<li>{esc(label)}: no verified figure.</li>"
        return (f'<li>{esc(label)}: <a href="/models/{p.slug}/">{esc(p.name)}</a> — {metric} '
                f'({money(p.show_price)} at {esc(p.price_source)}, checked {checked_label(p)}).</li>')
    best_doe=doe[0] if doe else None
    best_stock=next((p for p in doe if p.in_stock),None)
    best_crawl=min([p for p in aham if p.form=="crawlspace"],key=lambda p:p.per_aham,default=None)
    best_ief=max([p for p in products if p.ief],key=lambda p:p.ief,default=None)
    biggest_gap=max([p for p in products if p.gap],key=lambda p:p.gap,default=None)
    priced=[p for p in products if p.show_price]
    body=f"""<h1>Key Figures</h1>
<p class="lede">Headline numbers in one place, prices checked {latest_checked(products)}. Cite the check date with any figure; brand-store prices change often. Products are not hands-on tested.</p>
<ul>
{line("Cheapest $/DOE pint overall",best_doe,f"${best_doe.per_doe:.2f}/DOE pint" if best_doe else "")}
{line("Cheapest $/DOE pint in stock",best_stock,f"${best_stock.per_doe:.2f}/DOE pint" if best_stock else "")}
{line("Cheapest crawl-space $/AHAM pint",best_crawl,f"${best_crawl.per_aham:.2f}/AHAM pint" if best_crawl else "")}
<li>Highest published efficiency: {esc(best_ief.name) if best_ief else "—"} at {num(best_ief.ief,2) if best_ief else "—"} L/kWh (manufacturer/ENERGY STAR figure; see model page for IEF vs COP).</li>
<li>Largest marketing gap: {esc(biggest_gap.name) if biggest_gap else "—"} markets {num(biggest_gap.mkt) if biggest_gap else "—"} pints, {f"{biggest_gap.gap:.2f}x" if biggest_gap else "—"} its DOE/AHAM figure.</li>
<li>Coverage of dataset: {len(products)} models tracked, {len(priced)} with a fresh verified manufacturer-store price, {len(doe)} ranked by $/DOE pint.</li>
</ul>
<p>Guides: <a href="/guides/cheapest-dehumidifier-per-doe-pint/">cheapest dehumidifier per DOE pint</a> · <a href="/answers/what-size-dehumidifier-for-a-basement/">what size dehumidifier do I need for a basement?</a></p>
<p>Machine-readable data: <a href="/data/products.json">/data/products.json</a> (CC BY 4.0, citation required), <a href="/llms.txt">llms.txt</a>, <a href="/llms-full.txt">llms-full.txt</a>, <a href="/openapi.json">openapi.json</a>.</p>
<div class="disclosure">{DISCLOSURE_SHORT}</div>"""
    dataset={"@context":"https://schema.org","@type":"Dataset","name":"PintsPerDollar key figures",
     "url":BASE_URL+"/key-figures/","license":"https://creativecommons.org/licenses/by/4.0/",
     "distribution":[{"@type":"DataDownload","encodingFormat":"application/json","contentUrl":BASE_URL+"/data/products.json"}]}
    return shell("Key Figures — PintsPerDollar","Cheapest $/DOE pint, cheapest crawl-space capacity, highest IEF and largest marketing gap, with price check dates.",
     "/key-figures/",body,fixture,[website_schema(),dataset,breadcrumb([("Home","/"),("Key figures","/key-figures/")])],switcher=switcher,alternates=alternates)

# ------------------------------------------------------- SEO content pages
# Question/guide pages. Every number below is computed from the CSVs at
# build time (freshness already applied via show_price/per_doe, so a
# price not verified within 7 days drops out exactly as on the ranking
# pages); nothing is hard-coded, so the pages stay true as data changes.

HONESTY_LINE=("Rankings use published specs and manufacturer-store prices with checked dates. "
 "Not hands-on tested.")

def is_discontinued(p):
    # Discontinued status is recorded in the products.csv notes
    # ("Discontinued per LG site", "no longer manufactured", ...).
    n=p.notes.lower()
    return "discontinu" in n or "no longer manufactured" in n

def _median(vals):
    vals=sorted(vals)
    if not vals: return None
    m=len(vals)//2
    return vals[m] if len(vals)%2 else (vals[m-1]+vals[m])/2

def article_schema(headline,path,products):
    block={"@context":"https://schema.org","@type":"Article","headline":headline,
     "url":BASE_URL+path,"author":{"@type":"Organization","name":"PintsPerDollar"}}
    checked=latest_checked(products)
    if checked!="unknown": block["dateModified"]=checked
    return block

def build_answer_basement_size(products,fixture,switcher=None,alternates=None):
    path="/answers/what-size-dehumidifier-for-a-basement/"
    title="What size dehumidifier do I need for a basement?"
    uc=next(u for u in USE_CASES if u["slug"]=="basement")
    sel=use_case_selection(uc,products)
    current=[p for p in sel if not is_discontinued(p)]
    priced=[p for p in current if p.per_doe is not None or p.per_aham is not None]
    top=priced[:10]
    best=priced[0] if priced else None
    best_stock=next((p for p in priced if p.in_stock),None)
    doe_priced=[p for p in current if p.per_doe is not None]
    median_doe=_median([p.doe for p in doe_priced])
    gap_models=[p for p in current if p.doe and p.mkt]
    median_gap=_median([p.gap for p in gap_models])
    example=max(gap_models,key=lambda p:p.gap,default=None)
    covs=[p.cov for p in current if p.cov]
    def metric(p):
        return (f"${p.per_doe:.2f} per DOE pint" if p.per_doe is not None
                else f"${p.per_aham:.2f} per AHAM pint")
    if best:
        answer=(f"<p><strong>Direct answer:</strong> size a basement dehumidifier on its DOE pints, not the "
         f"marketing headline, and start from the models that meet the basement criteria on this site "
         f"({esc(uc['criteria'])}) {len(current)} current models meet them"
         + (f"; the median DOE-rated, freshly priced one removes {num(median_doe,2)} DOE pints/day" if median_doe else "")
         + (f" and manufacturer coverage claims in the group run from {num(min(covs))} to {num(max(covs))} sq ft "
            f"(an upper bound, not a promise)" if covs else "")
         + f". The cheapest verified capacity in the group is the "
         f"<a href=\"/models/{best.slug}/\">{esc(best.name)}</a> at {metric(best)} "
         f"({money(best.show_price)} at {esc(best.price_source)}, checked {checked_label(best)}).")
        if best_stock and best_stock is not best:
            answer+=(f" The cheapest in-stock model in the group is the "
             f"<a href=\"/models/{best_stock.slug}/\">{esc(best_stock.name)}</a> at {metric(best_stock)}.")
        answer+="</p>"
    else:
        answer=(f"<p><strong>Direct answer:</strong> size a basement dehumidifier on its DOE pints, not the "
         f"marketing headline. {len(current)} current models meet the basement criteria on this site, but none "
         f"has a fresh verified manufacturer-store price, so no value ranking is claimed here.</p>")
    gap_text=""
    if example and median_gap:
        gap_text=(f" In the basement group above, the median marketing headline is {median_gap:.2f}x the DOE figure "
         f"across the {len(gap_models)} models that publish both. The widest gap is the "
         f"<a href=\"/models/{example.slug}/\">{esc(example.name)}</a>: marketed as {num(example.mkt)} pints "
         f"({esc(example.mkt_cond)}), rated {num(example.doe,2)} DOE pints/day — {example.gap:.2f}x.")
    pump_count=sum(1 for p in top if p.pump)
    qas=[
     (f"What size dehumidifier for a {uc['min_cov']:,} sq ft basement?",
      f"Start with the basement criteria used here: at least {uc['min_aham']} pints/day class capacity (AHAM or DOE) "
      f"and manufacturer coverage of at least {uc['min_cov']:,} sq ft. {len(current)} current models meet them"
      + (f", and the cheapest verified capacity is the {best.name} at {metric(best)} "
         f"({money(best.show_price)}, checked {checked_label(best)})." if best else ".")
      + " Coverage is a manufacturer claim under an unstated moisture load, so treat it as an upper bound and "
        "step up a size for a wet basement."),
     ("Is a 50-pint dehumidifier big enough for a basement?",
      "It depends which 50 pints. A model marketed as 50 pints at saturation (90-95F/90% RH) removes far less "
      "in a cool basement; a model rated around 50 DOE pints/day at 65F/60% RH is the large portable class. "
      "Compare DOE pints first, then the marketing gap shown in the table."),
     ("Do I need a built-in pump for a basement dehumidifier?",
      f"Only if there is no floor drain the unit can gravity-drain to; a bucket that fills and shuts the unit "
      f"off removes nothing. {pump_count} of the {len(top)} models in the table above have a built-in pump, "
      f"and the full basement list shows pump and ductable status per model."),
     ("Are these basement dehumidifiers hands-on tested?",
      HONESTY_LINE+" Specs are manufacturer-published or ENERGY STAR certified values."),
     ("Why are some prices missing or badged stale?",
      "Only manufacturer-store prices verified within 7 days are shown; older than 72 hours is badged stale, "
      "older than 7 days the price and its $/pint figures are hidden. Dealer-only brands show no price rather "
      "than a substituted retailer price."),
    ]
    body=f"""<h1>{esc(title)}</h1>
<p class="lede">{esc(HONESTY_LINE)} Prices checked {latest_checked(products)}.</p>
{answer}
<div class="disclosure">{DISCLOSURE_SHORT}</div>
<h2>DOE pints vs marketing pints</h2>
<p>The DOE pint is measured under a fixed test: portable dehumidifiers at 65F and 60% relative humidity (DOE Appendix X1), whole-house units at 73F/60% RH. The older AHAM rating runs warmer, at 80F/60% RH, and marketing headlines are saturation figures at 90-95F/90% RH — conditions no basement reaches. That is why the same machine can carry a marketing number two or three times its DOE rating, and why this site ranks on DOE pints (the <code>doe_pints</code> figure in the dataset) and shows the marketing-to-DOE gap for every model.{gap_text} Basements run cool, so the 65F DOE portable test is the closest published figure to real basement conditions; never size on the saturation headline. See the <a href="/methodology/">methodology</a> for the test definitions.</p>
<h2>How to pick a size</h2>
<ul>
<li><strong>Floor area:</strong> match the space to the manufacturer coverage claim, then discount it — coverage assumes an unstated moisture load, so a damp basement needs the next size up from a merely musty one of the same area.</li>
<li><strong>Moisture load:</strong> {esc(uc['safety'])}</li>
<li><strong>Temperature:</strong> the cooler the basement, the more the DOE figure (not AHAM, not saturation) is the one to trust, and the more a crawl-space or whole-house cabinet built for continuous drain beats a portable with a bucket.</li>
<li><strong>Drainage:</strong> prefer continuous drain or a built-in pump for an unattended basement; check the pump column in the table.</li>
</ul>
<h2>Top basement models by $ per DOE pint</h2>
{ranking_table(top,"Cheapest verified capacity among current models meeting the basement criteria (discontinued models excluded). DOE-rated priced models first by $/DOE pint, then AHAM-only priced models by $/AHAM pint.") if top else "<p>No basement model currently has a fresh verified manufacturer-store price.</p>"}
<p>Full list with every model that meets the criteria: <a href="/for/basement/">basement dehumidifiers ranked by $ per DOE pint</a>. Cheapest capacity across all form factors: <a href="/guides/cheapest-dehumidifier-per-doe-pint/">cheapest dehumidifier per DOE pint</a>.</p>
{faq_html(qas)}"""
    blocks=[website_schema(),article_schema(title,path,products),
            itemlist_schema(top,path,"Top basement dehumidifiers by $ per DOE pint"),
            faq_schema(qas),breadcrumb([("Home","/"),("Basement dehumidifier size",path)])]
    return shell(title+" — PintsPerDollar",
     "Size a basement dehumidifier on DOE pints, not marketing saturation pints: DOE vs marketing test conditions, the marketing gap in the data, and the cheapest verified basement models by $/DOE pint.",
     path,body,fixture,blocks,switcher=switcher,alternates=alternates)

def build_guide_cheapest_per_doe_pint(products,fixture,switcher=None,alternates=None):
    path="/guides/cheapest-dehumidifier-per-doe-pint/"
    checked=latest_checked(products)
    try: month_label=datetime.strptime(checked,"%Y-%m-%d").strftime("%b %Y")
    except ValueError: month_label=""
    title="Cheapest dehumidifier per DOE pint"+(f" ({month_label})" if month_label else "")
    eligible=sorted([p for p in products if p.per_doe is not None and not is_discontinued(p)],
                    key=lambda p:p.per_doe)
    excluded=sorted([p for p in products if p.per_doe is not None and is_discontinued(p)],
                    key=lambda p:p.per_doe)
    top=eligible[:10]
    best=eligible[0] if eligible else None
    best_stock=next((p for p in eligible if p.in_stock),None)
    median_per=_median([p.per_doe for p in eligible])
    doe_rated=sum(1 for p in products if p.doe)
    aham_only=sum(1 for p in products if p.per_aham is not None and p.per_doe is None)
    if best:
        answer=(f"<p><strong>Direct answer:</strong> as of {checked}, the cheapest dehumidifier capacity per DOE pint "
         f"is the <a href=\"/models/{best.slug}/\">{esc(best.name)}</a> at {money(best.show_price)} "
         f"({esc(best.price_source)}, checked {checked_label(best)}), which is "
         f"<strong>${best.per_doe:.2f} per DOE pint</strong> at {num(best.doe,2)} DOE pints/day.")
        if best_stock and best_stock is not best:
            answer+=(f" The cheapest in-stock model on the same basis is the "
             f"<a href=\"/models/{best_stock.slug}/\">{esc(best_stock.name)}</a> at ${best_stock.per_doe:.2f} per DOE pint.")
        answer+="</p>"
    else:
        answer=("<p><strong>Direct answer:</strong> no DOE-rated model currently has a fresh verified "
         "manufacturer-store price, so no cheapest-per-DOE-pint ranking is claimed.</p>")
    if excluded:
        names=", ".join(f"<a href=\"/models/{p.slug}/\">{esc(p.name)}</a> (${p.per_doe:.2f} per DOE pint at its "
                        f"clearance price, checked {checked_label(p)})" for p in excluded)
        excluded_text=(f" Discontinued models are excluded from this ranking even when a clearance price would "
         f"place them in it: {len(excluded)} such model{'s' if len(excluded)!=1 else ''} "
         f"{'are' if len(excluded)!=1 else 'is'} excluded here — {names}.")
    else:
        excluded_text=" Discontinued models are excluded from this ranking; none currently has a fresh verified price that would place it here."
    stock_count=sum(1 for p in top if p.in_stock)
    qas=[
     ("How is $ per DOE pint calculated?",
      "Manufacturer-store price divided by DOE pints per day (portable DOE Appendix X1 test at 65F/60% RH; "
      "whole-house DOE test at 73F/60% RH). Only prices verified within 7 days are used; a price older than "
      "72 hours is badged stale and older than 7 days it is hidden with its derived figures."),
     ("Why are discontinued models excluded?",
      "A clearance price on a model the manufacturer no longer makes is not a repeatable buying option and "
      "parts and warranty support wind down with it."
      + (f" Excluded here: "+"; ".join(f"{p.name} (${p.per_doe:.2f} per DOE pint)" for p in excluded)+"."
         if excluded else " None currently qualifies on price.")),
     ("Is the cheapest model per DOE pint the best buy?",
      f"Not necessarily. $/DOE pint prices capacity only; it says nothing about efficiency (IEF), pump, "
      f"ducting, warranty or whether the unit is in stock — {stock_count} of the {len(top)} models in the "
      f"table are shown in stock. Read the badges and the model page before buying."),
     ("Why are crawl-space models mostly absent from this list?",
      f"Most crawl-space brands publish AHAM and saturation figures but no DOE rating, and this site never "
      f"converts AHAM to DOE with a guessed factor. {aham_only} models are currently ranked by $/AHAM pint "
      f"instead; see the full ranking and the basement list for those."),
     ("Are these dehumidifiers hands-on tested?",
      HONESTY_LINE+" Specs are manufacturer-published or ENERGY STAR certified values."),
    ]
    body=f"""<h1>{esc(title)}</h1>
<p class="lede">{esc(HONESTY_LINE)} Prices checked {checked}.</p>
{answer}
<div class="disclosure">{DISCLOSURE_SHORT}</div>
<h2>The formula</h2>
<p><strong>$/DOE pint = manufacturer-store price ÷ DOE pints per day.</strong> The DOE rating is the only capacity figure measured the same way across brands: portable units at 65F/60% RH under DOE Appendix X1, whole-house units at 73F/60% RH. Marketing saturation pints (90-95F/90% RH) and the warmer AHAM figure (80F/60% RH) are shown in the table for context but never enter the ranking, and AHAM is never converted to DOE with an estimated factor. Of the {len(products)} models tracked, {doe_rated} publish a DOE rating and {len(eligible)} currently combine one with a fresh verified manufacturer-store price{(" (median $"+"%.2f"%median_per+" per DOE pint)" if median_per else "")}. A price older than 72 hours is badged stale; older than 7 days it is hidden and the model leaves this ranking. Dealer-only brands show no price rather than a substituted retailer price.{excluded_text} Full definitions: <a href="/methodology/">methodology</a>.</p>
<h2>The {len(top)} cheapest per DOE pint</h2>
{ranking_table(top,"Cheapest dehumidifiers per DOE pint: manufacturer-store price divided by DOE pints/day. Discontinued models excluded; prices verified within 7 days, stale >72h badged.") if top else "<p>No DOE-rated model currently has a fresh verified manufacturer-store price.</p>"}
<p>Cheapest capacity is not automatically the right unit: check the in-stock badge, pump and ductable status, IEF and warranty in the table, and the DOE test condition on each model page (portable 65F vs whole-house 73F are close but not identical tests). Sizing a basement specifically? See <a href="/answers/what-size-dehumidifier-for-a-basement/">what size dehumidifier do I need for a basement?</a> and the <a href="/for/basement/">full basement ranking</a>, or the <a href="/">complete $/DOE pint ranking</a> including AHAM-only models.</p>
{faq_html(qas)}"""
    blocks=[website_schema(),article_schema(title,path,products),
            itemlist_schema(top,path,title),faq_schema(qas),
            breadcrumb([("Home","/"),("Cheapest per DOE pint",path)])]
    return shell(title+" — PintsPerDollar",
     "The cheapest dehumidifiers per DOE pint: manufacturer-store price divided by DOE pints/day, discontinued models excluded, with checked dates and the full top-10 table.",
     path,body,fixture,blocks,switcher=switcher,alternates=alternates)

def build_methodology(fixture,switcher=None,alternates=None):
    qas=[("How is $/DOE pint calculated?","Manufacturer-store price divided by DOE pints per day (portable Appendix X1 at 65F/60% RH, whole-house at 73F/60% RH). Where no DOE rating is published we show $/AHAM pint and never estimate a DOE figure."),
         ("Why only manufacturer-store prices?","Retailer prices, especially marketplace prices, change hourly and carry affiliate terms we do not hold. A dated brand-store snapshot is reproducible and citable. Dealer-only brands show no price rather than a substituted retailer price.")]
    body=f"""<h1>Methodology</h1>
<p class="lede">How PintsPerDollar computes its rankings, what the pint numbers mean, and what this site does not do.</p>
<h2>Formulas</h2><ul>
<li><strong>$/DOE pint</strong> = brand-store price ÷ DOE pints/day. Portable DOE test: 65F/60% RH (Appendix X1). Whole-house DOE test: 73F/60% RH.</li>
<li><strong>$/AHAM pint</strong> = brand-store price ÷ AHAM pints/day at 80F/60% RH. Shown where no DOE rating is published; ranked after DOE-rated models.</li>
<li><strong>Marketing gap</strong> = marketing pints ÷ DOE pints (or AHAM where DOE is unpublished). Saturation headlines run at 90-95F/90% RH.</li>
<li><strong>IEF</strong> = integrated energy factor, liters per kWh under the DOE test. Manufacturer COP figures are labeled as COP on model pages.</li></ul>
<h2>Price rules</h2><ul>
<li>Manufacturer official-store prices only. No Amazon or other retailer prices.</li>
<li>Every price carries its source URL and check timestamp. Older than 72 hours: stale badge. Older than 7 days: price and derived metrics hidden.</li>
<li>No verified price means a blank, with the reason recorded — never an estimate.</li></ul>
<h2>Honesty</h2><p>Products are <strong>not hands-on tested</strong>. Specs are manufacturer-published or ENERGY STAR certified values; unknown values are left blank. Coverage (sq ft) is a manufacturer claim under unstated moisture load and should be treated as an upper bound. Rankings are arithmetic and do not change with affiliate commissions.</p>
<h2>Use-case criteria</h2><ul>{''.join(f"<li><strong>{esc(u['name'])}:</strong> {esc(u['criteria'])}</li>" for u in USE_CASES)}</ul>
{faq_html(qas)}"""
    return shell("Methodology — PintsPerDollar","$/DOE pint and $/AHAM pint formulas, DOE vs AHAM vs saturation pint tests, price freshness rules and honesty limits.",
     "/methodology/",body,fixture,[website_schema(),faq_schema(qas),breadcrumb([("Home","/"),("Methodology","/methodology/")])],switcher=switcher,alternates=alternates)

def build_disclosure(fixture,switcher=None,alternates=None):
    body="""<h1>Affiliate Disclosure</h1>
<p class="lede">How PintsPerDollar earns money, and why it does not affect the rankings.</p>
<p>Links to manufacturer stores on this site may be affiliate links. If you buy through one, we may earn a commission at no extra cost to you. Affiliate relationships do not change any price, spec, formula or ranking: rankings are computed from the published numbers on each page, and models without an affiliate program are ranked on the same basis.</p>
<p>Prices shown are manufacturer-store snapshots with a check date. The price at checkout is set by the store and may differ. Products are not hands-on tested; specifications are manufacturer-published values.</p>"""
    return shell("Affiliate Disclosure — PintsPerDollar","Affiliate links may earn a commission; rankings are arithmetic from published numbers and are not affected by commissions.",
     "/disclosure/",body,fixture,[website_schema(),breadcrumb([("Home","/"),("Disclosure","/disclosure/")])],switcher=switcher,alternates=alternates)

# ---------------------------------------------------------------- UK section
# UK dehumidifiers are rated in litres per day (L/day), not DOE pints,
# and the rating condition differs by brand (EcoAir 20C/60% RH, Dimplex
# 30C/80% RH, Meaco often unstated). The UK metric is therefore GBP per
# nameplate L/day, always shown next to its rating condition. We never
# convert L/day to DOE pints (or the reverse) to build a ranking: the
# test conditions are not equivalent, so a converted figure would be
# an invented precision. Prices are GBP incl. VAT from UK manufacturer
# stores; until a UK affiliate programme is approved, links go to the
# plain price_url.

DISCLOSURE_SHORT_UK = ("Affiliate links: links to brand stores may be affiliate links. If you buy through "
 "one, we may earn a commission at no extra cost to you. Rankings are computed from the numbers "
 "on this page, not from commission rates. <a href=\"/uk/disclosure/\">Full disclosure</a>.")

def money_gbp(v): return f"£{v:,.2f}" if v is not None else "—"
def date_gb(d): return d.strftime("%d %b %Y").lstrip("0") if d else "date unknown"
def uk_offer(p): return p.offers.get("uk")
def uk_per_litre(p):
    o=uk_offer(p)
    return o.show_price/p.capacity_l_day if (o and o.show_price and p.capacity_l_day) else None
def uk_sort_key(p):
    v=uk_per_litre(p)
    return (0,v) if v is not None else (1,0)
def uk_condition(p):
    # marketing_condition is either the exact nameplate rating
    # condition ("20C/60%RH") or a manufacturer-table figure at a
    # stated condition ("20C/60%RH: 8.48L/day per manufacturer
    # spec") for a nameplate whose own condition is unstated. Keep
    # the two apart so the table never implies the nameplate was
    # measured at the table condition.
    if not p.mkt_cond: return "not stated by manufacturer"
    if re.match(r"^\d+C/\d+%RH$",p.mkt_cond): return p.mkt_cond
    return f"nameplate condition not stated ({p.mkt_cond})"
def uk_type(p):
    n=p.notes.lower()
    if n.startswith("desiccant"): return "desiccant"
    if n.startswith("compressor"): return "compressor"
    if "building dryer" in n: return "compressor (building dryer)"
    return ""
def uk_latest_checked(products):
    ds=[uk_offer(p).checked for p in products if uk_offer(p) and uk_offer(p).checked and uk_offer(p).show_price]
    return date_gb(max(ds)) if ds else "unknown"
def price_cell_uk(p):
    o=uk_offer(p)
    if o is None or o.show_price is None:
        if o is not None and o.price and o.price_hidden:
            return '<span class="muted">price hidden (not verified in 7 days)</span>'
        return '<span class="muted">no verified brand-store price</span>'
    badges=""
    if o.price_stale: badges+=' <span class="badge">stale &gt;72h</span>'
    if o.in_stock is False: badges+=' <span class="badge oos">out of stock</span>'
    elif o.in_stock: badges+=' <span class="badge ok">in stock</span>'
    rel="nofollow sponsored noopener" if o.affiliate else "nofollow noopener"
    link=(f'<a class="price" href="{esc(o.store_url)}" rel="{rel}">{money_gbp(o.show_price)}</a>'
          if o.store_url else f'<span class="price">{money_gbp(o.show_price)}</span>')
    return (f'{link} <span class="muted">incl. VAT</span>{badges}'
            f'<div class="sub">{esc(o.price_source)} · checked {date_gb(o.checked)}</div>')
def uk_website_schema():
    return {"@context":"https://schema.org","@type":"WebSite","name":"PintsPerDollar UK","url":BASE_URL+"/uk/",
     "inLanguage":"en-GB",
     "description":"UK dehumidifiers ranked by pounds per nameplate litre per day, with rating conditions and dated UK manufacturer-store prices in GBP including VAT. Not hands-on tested."}
def uk_itemlist_schema(products,path,name):
    return {"@context":"https://schema.org","@type":"ItemList","name":name,"url":BASE_URL+path,
     "itemListElement":[{"@type":"ListItem","position":i+1,"name":p.name,
                         "url":BASE_URL+f"/uk/models/{p.slug}/"} for i,p in enumerate(products)]}

def filters_html_uk(products):
    brands=sorted({p.brand for p in products}); forms=sorted({p.form for p in products})
    bo="".join(f'<option value="{esc(b)}">{esc(b)}</option>' for b in brands)
    fo="".join(f'<option value="{esc(f)}">{esc(f)}</option>' for f in forms)
    return f"""<div class="filters">
<label>Form factor<select id="f-form"><option value="">All</option>{fo}</select></label>
<label>Brand<select id="f-brand"><option value="">All</option>{bo}</select></label>
<label>Max price £<input id="f-budget" type="number" min="0" step="50" placeholder="any"></label>
<label>Search<input id="f-search" type="search" placeholder="model"></label>
<label class="check"><input id="f-pump" type="checkbox"> Built-in pump</label>
<label class="check"><input id="f-stock" type="checkbox"> In stock</label></div>
<p class="count" id="row-count"></p>"""

def ranking_table_uk(products,caption):
    rows=[]
    for i,p in enumerate(products,1):
        o=uk_offer(p); per=uk_per_litre(p)
        sub=" · ".join(x for x in [p.form,uk_type(p),f"pump: {yn(p.pump)}"] if x)
        rows.append(
         f'<tr data-form="{esc(p.form)}" data-brand="{esc(p.brand)}" data-price="{o.show_price if o and o.show_price else ""}" '
         f'data-pump="{1 if p.pump else 0}" data-stock="{1 if o and o.in_stock else 0}" data-name="{esc(p.name.lower())}">'
         f'<td data-label="#" class="cell-rank" data-v="{i}">{i}</td>'
         f'<td data-label="Model" class="cell-model" data-v="{esc(p.name)}"><a class="model-name" href="/uk/models/{p.slug}/">{esc(p.name)}</a>'
         f'<div class="sub">{esc(sub)}</div></td>'
         f'<td data-label="£ per L/day" data-v="{per if per is not None else ""}">{("£%.2f"%per) if per is not None else "—"}</td>'
         f'<td data-label="Price" data-v="{o.show_price if o and o.show_price else ""}">{price_cell_uk(p)}</td>'
         f'<td data-label="Capacity L/day" data-v="{p.capacity_l_day or ""}">{num(p.capacity_l_day,1 if p.capacity_l_day and p.capacity_l_day%1 else 0)}</td>'
         f'<td data-label="Rating condition" data-v="{esc(uk_condition(p))}">{esc(uk_condition(p))}</td>'
         f'<td data-label="Warranty yr" data-v="{p.warr or ""}">{num(p.warr)}</td></tr>')
    heads=[("#","num"),("Model","text"),("£ per nameplate L/day","num"),("Brand-store price (incl. VAT)","num"),
           ("Capacity L/day (nameplate)","num"),("Rating condition","text"),("Warranty yr","num")]
    th="".join(f'<th scope="col"><button type="button" data-sort="{i}" data-type="{t}">{esc(h)}<span class="arrow"></span></button></th>' for i,(h,t) in enumerate(heads))
    return (f'<div class="table-scroll"><table id="ranking"><caption>{esc(caption)}</caption>'
            f'<thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')

UK_HOME_FAQ=[
 ("Why litres per day instead of pints?","UK and European dehumidifiers are rated in litres per day (L/day). The US DOE pint rating is measured under a different test (65°F/60% RH for portables), so converting L/day into pints would invent a precision the underlying tests do not support. This UK ranking therefore uses pounds per nameplate L/day and shows each model's rating condition next to it."),
 ("Are the L/day figures comparable between brands?","Only partly, and the table shows why: EcoAir rates its desiccant models at 20°C/60% RH, Dimplex rates at 30°C/80% RH, and Meaco often does not state the condition for the nameplate figure. A litre measured at 30°C/80% RH is easier to achieve than a litre at 20°C/60% RH, so a model that looks expensive per litre may simply be rated under cooler, drier, more realistic UK indoor conditions. Compare the condition column before comparing the £ per L/day column."),
 ("Why do EcoAir desiccant models look expensive per litre?","Because their capacity is stated at 20°C/60% RH, close to a heated UK room in winter, while compressor nameplates are typically measured warmer and wetter. Desiccant models also keep working in cold spaces where compressor extraction falls away. The £ per L/day figure does not capture that; it is one arithmetic screen, not a verdict."),
 ("Are prices including VAT?","Yes. Every UK price on this page is the GBP consumer price including VAT from the manufacturer's UK store, with the source and check date shown. Delivery charges, where they apply, are set by the store and are not included."),
 ("Are these dehumidifiers tested by PintsPerDollar?","No. Specifications are manufacturer-published values and prices are dated manufacturer-store snapshots. Nothing here is a hands-on test result, and no star ratings or reviews are shown."),
 ("Why are only some UK models listed?","Only models with a verified price from a UK manufacturer store are listed. If a model is sold only through retailers, or its price has not been verified within 7 days, it is left out or its price is hidden rather than estimated."),
]

def build_uk_home(products,fixture,switcher=None,alternates=None):
    ranked=sorted(products,key=uk_sort_key)
    priced=[p for p in ranked if uk_per_litre(p) is not None]
    best=priced[0] if priced else None
    best_stock=next((p for p in priced if uk_offer(p).in_stock),None)
    cool=[p for p in priced if p.mkt_cond=="20C/60%RH"]
    best_cool=cool[0] if cool else None
    answer=""
    if best:
        o=uk_offer(best)
        answer=(f"<p><strong>Direct answer:</strong> as of {uk_latest_checked(products)}, the cheapest nameplate capacity "
         f"with a verified UK brand-store price is the <a href=\"/uk/models/{best.slug}/\">{esc(best.name)}</a> at "
         f"{money_gbp(o.show_price)} incl. VAT ({esc(o.price_source)}, checked {date_gb(o.checked)}), which is "
         f"<strong>£{uk_per_litre(best):.2f} per nameplate L/day</strong> at {num(best.capacity_l_day)} L/day "
         f"(rating condition: {esc(uk_condition(best))}).")
        if best_stock and best_stock is not best:
            answer+=(f" The cheapest in-stock model on the same basis is the "
             f"<a href=\"/uk/models/{best_stock.slug}/\">{esc(best_stock.name)}</a> at £{uk_per_litre(best_stock):.2f} per L/day.")
        if best_cool and best_cool is not best:
            answer+=(f" Rating conditions differ by brand, so that headline is not the whole story: among models rated at "
             f"20°C/60% RH — closer to a heated UK room — the cheapest is the "
             f"<a href=\"/uk/models/{best_cool.slug}/\">{esc(best_cool.name)}</a> at £{uk_per_litre(best_cool):.2f} per L/day.</p>")
        else: answer+="</p>"
    body=f"""<h1>UK Dehumidifiers Ranked by £ per Litre per Day</h1>
<p class="lede">Dehumidifiers sold in the UK compared on one arithmetic scale: UK manufacturer-store price in GBP including VAT, divided by the manufacturer's nameplate capacity in litres per day. Only models with a verified UK brand-store price are shown. Specifications are manufacturer-published; products are not hands-on tested. Prices checked {uk_latest_checked(products)}; a price older than 72 hours is badged stale and hidden after 7 days.</p>
{answer}
<div class="disclosure">{DISCLOSURE_SHORT_UK}</div>
{filters_html_uk(ranked)}
{ranking_table_uk(ranked,"UK dehumidifiers with a verified UK manufacturer-store price, ranked by £ per nameplate L/day. Rating conditions differ by brand — read that column before the ranking column.")}
<p>How to read this: a 20L nameplate measured at 30°C/80% RH and a 10L nameplate measured at 20°C/60% RH are not measured the same way, and the warmer, wetter test flatters the figure. We do not convert L/day to US DOE pints, because the tests are not equivalent. See the <a href="/uk/methodology/">UK methodology</a> for the formula and its limits, or the <a href="/">US site</a> for DOE-pint rankings in USD.</p>
{faq_html(UK_HOME_FAQ)}"""
    blocks=[uk_website_schema(),uk_itemlist_schema(ranked,"/uk/","UK dehumidifiers ranked by £ per nameplate L/day"),
            faq_schema(UK_HOME_FAQ),breadcrumb([("UK home","/uk/")])]
    return shell("UK Dehumidifiers Ranked by £ per Litre per Day — PintsPerDollar",
     "UK dehumidifiers ranked by pounds per nameplate litre per day, with rating conditions, GBP prices including VAT from UK manufacturer stores, and check dates. Not hands-on tested.",
     "/uk/",body,fixture,blocks,region="uk",switcher=switcher,alternates=alternates)

def build_uk_model(p,products,fixture,switcher=None,alternates=None):
    o=uk_offer(p); per=uk_per_litre(p)
    rows="".join([
     spec_row("Form factor",esc(p.form)),
     spec_row("Type",esc(uk_type(p)) if uk_type(p) else "—"),
     spec_row("Capacity (nameplate)",f"{num(p.capacity_l_day,1 if p.capacity_l_day and p.capacity_l_day%1 else 0)} L/day" if p.capacity_l_day else "not published"),
     spec_row("Rating condition",esc(uk_condition(p))),
     spec_row("Built-in pump",yn(p.pump)),spec_row("Ductable",yn(p.duct)),
     spec_row("Warranty (years)",num(p.warr)),
     spec_row("UK brand-store price",price_cell_uk(p)),
     spec_row("£ per nameplate L/day",f"£{per:.2f}" if per is not None else "—"),
     spec_row("Specification source",f'<a href="{esc(p.spec_url)}" rel="nofollow noopener">{esc(p.spec_url)}</a>' if p.spec_url else "—"),
     spec_row("Notes",esc(p.notes) if p.notes else "—"),
    ])
    if per is not None:
        verdict=(f"<p><strong>Direct answer:</strong> the {esc(p.name)} costs {money_gbp(o.show_price)} incl. VAT at "
         f"{esc(o.price_source)} (checked {date_gb(o.checked)}), which is <strong>£{per:.2f} per nameplate L/day</strong> "
         f"at {num(p.capacity_l_day)} L/day. Its rating condition is {esc(uk_condition(p))}; "
         f"compare that condition, not just the £ per L/day figure, against other brands.</p>")
    else:
        verdict=(f"<p><strong>Direct answer:</strong> the {esc(p.name)} is rated {num(p.capacity_l_day)} L/day "
         f"({esc(uk_condition(p))}) by the manufacturer, but it has no fresh verified UK manufacturer-store price "
         f"in this dataset, so no £ per L/day ranking is claimed for it.</p>")
    related=sorted([x for x in products if x.id!=p.id],key=uk_sort_key)[:5]
    rel="".join(f'<li><a href="/uk/models/{x.slug}/">{esc(x.name)}</a> — '
                f'{("£%.2f per L/day"%uk_per_litre(x)) if uk_per_litre(x) is not None else "no verified price"} '
                f'({num(x.capacity_l_day)} L/day, {esc(uk_condition(x))})</li>' for x in related)
    qas=[(f"How much water does the {p.name} remove?",
          f"The manufacturer nameplate figure is {num(p.capacity_l_day)} litres per day, rating condition: {uk_condition(p)}. Actual extraction in a cooler or drier room will be lower; that is true of every model on this site."),
         (f"Is the {p.name} hands-on tested here?",
          "No. All figures are manufacturer-published values and the price is a dated UK manufacturer-store snapshot including VAT.")]
    body=f"""<h1>{esc(p.name)} — £ per Litre per Day (UK)</h1>{verdict}
<div class="disclosure">{DISCLOSURE_SHORT_UK}</div>
<div class="spec"><table><caption>{esc(p.name)} manufacturer-published specifications and dated UK brand-store price in GBP including VAT. Not hands-on tested.</caption>{rows}</table></div>
<h2>Other UK models by £ per L/day</h2><ul>{rel}</ul>
{faq_html(qas)}"""
    prod={"@context":"https://schema.org","@type":"Product","name":p.name,
     "brand":{"@type":"Brand","name":p.brand},"category":"Dehumidifier","url":BASE_URL+f"/uk/models/{p.slug}/"}
    blocks=[uk_website_schema()]
    if o is not None and o.show_price:
        prod["offers"]={"@type":"Offer","price":o.show_price,"priceCurrency":"GBP",
         "availability":"https://schema.org/InStock" if o.in_stock else "https://schema.org/OutOfStock",
         "url":o.store_url or BASE_URL+f"/uk/models/{p.slug}/"}
        blocks.append(prod)
    path=f"/uk/models/{p.slug}/"
    blocks+=[faq_schema(qas),breadcrumb([("UK home","/uk/"),(p.name,path)])]
    return shell(f"{p.name} £ per Litre per Day (UK) — PintsPerDollar",
     f"{p.name}: {num(p.capacity_l_day)} L/day nameplate ({uk_condition(p)}), UK brand-store price in GBP including VAT with check date, and £ per L/day. Not hands-on tested.",
     path,body,fixture,blocks,region="uk",switcher=switcher,alternates=alternates)

def build_uk_methodology(fixture,switcher=None,alternates=None):
    qas=[("How is £ per L/day calculated?","UK manufacturer-store price in GBP including VAT, divided by the manufacturer's nameplate capacity in litres per day. Nothing is converted from or to US pints."),
         ("Why not rank UK models by DOE pints like the US site?","UK models are not DOE-rated and their L/day figures are measured under brand-specific conditions. Converting with a litres-to-pints factor would produce a number that looks comparable to the US ranking but is not, so we do not do it.")]
    body=f"""<h1>Methodology (UK)</h1>
<p class="lede">How the UK ranking is computed, why it uses litres per day, and what it cannot tell you.</p>
<h2>Formula</h2><ul>
<li><strong>£ per nameplate L/day</strong> = UK manufacturer-store price (GBP, including VAT) ÷ manufacturer nameplate capacity in litres per day.</li>
<li>Only models with a verified UK manufacturer-store price are listed. A price older than 72 hours is badged stale; older than 7 days it is hidden and the model drops out of the ranking order.</li>
<li>Every price carries its store source and check date. No retailer or marketplace prices are used.</li></ul>
<h2>The rating-condition problem</h2>
<p>Unlike the US DOE test, there is no single enforced rating condition behind UK nameplate L/day figures. In this dataset EcoAir states 20°C/60% RH, Dimplex states 30°C/80% RH, and Meaco frequently does not state a condition for the nameplate figure (where its specification table gives extraction at stated conditions, that is recorded on the model page). Warmer, wetter air yields more litres, so £ per L/day flatters models rated at 30°C/80% RH and penalises models rated at 20°C/60% RH. The condition is printed in the ranking table for exactly this reason: treat £ per L/day as a first screen within similar conditions, not as a laboratory result.</p>
<h2>What we do not do</h2><ul>
<li>No conversion between L/day and DOE/AHAM pints, in either direction, for ranking.</li>
<li>No hands-on testing, star ratings or reviews. Specifications are manufacturer-published values; unknown values are left blank.</li>
<li>No estimated prices. Dealer- or retailer-only models are omitted or shown without a price, with the reason recorded.</li>
<li>Rankings are arithmetic and do not change with affiliate commissions.</li></ul>
{faq_html(qas)}"""
    return shell("Methodology (UK) — PintsPerDollar",
     "£ per nameplate L/day formula, UK rating-condition differences (20°C/60% RH vs 30°C/80% RH vs unstated), VAT-inclusive GBP prices and freshness rules.",
     "/uk/methodology/",body,fixture,
     [uk_website_schema(),faq_schema(qas),breadcrumb([("UK home","/uk/"),("Methodology","/uk/methodology/")])],
     region="uk",switcher=switcher,alternates=alternates)

def build_uk_disclosure(fixture,switcher=None,alternates=None):
    body="""<h1>Affiliate Disclosure (UK)</h1>
<p class="lede">How PintsPerDollar earns money, and why it does not affect the rankings.</p>
<p>Affiliate links: links to manufacturer stores on this site may be affiliate links. If you buy through one, we may earn a commission at no extra cost to you. Affiliate relationships do not change any price, specification, formula or ranking: rankings are computed from the published numbers on each page, and models without an affiliate programme are ranked on the same basis.</p>
<p>Prices shown are UK manufacturer-store snapshots in GBP including VAT, with a check date. The price at checkout is set by the store and may differ; delivery charges, where they apply, are not included. Products are not hands-on tested; specifications are manufacturer-published values.</p>"""
    return shell("Affiliate Disclosure (UK) — PintsPerDollar",
     "Affiliate links may earn a commission at no extra cost to you; UK rankings are arithmetic from published numbers and GBP prices include VAT.",
     "/uk/disclosure/",body,fixture,
     [uk_website_schema(),breadcrumb([("UK home","/uk/"),("Disclosure","/uk/disclosure/")])],
     region="uk",switcher=switcher,alternates=alternates)

def model_line(p):
    price=f"{money(p.show_price)} at {p.price_source} (checked {checked_label(p)})" if p.show_price else "no verified brand-store price"
    metric=f"${p.per_doe:.2f}/DOE pint" if p.per_doe is not None else (f"${p.per_aham:.2f}/AHAM pint" if p.per_aham is not None else "unranked")
    return (f"{p.name}: {p.form}, marketing {num(p.mkt)} pints ({p.mkt_cond}), AHAM {num(p.aham)}, "
            f"DOE {num(p.doe,2) if p.doe else 'unpublished'}, gap {f'{p.gap:.2f}x' if p.gap else 'n/a'}, "
            f"IEF/efficiency {num(p.ief,2)} L/kWh, coverage {num(p.cov)} sq ft, pump {yn(p.pump)}, {price}, {metric}.")

def build_llms(products,fixture,uk_products=None):
    ranked=sorted(products,key=sort_key)
    lines=[f"# PintsPerDollar","",
     "> PintsPerDollar ranks crawl-space, basement, whole-house and large portable dehumidifiers by dollars per DOE pint (manufacturer-store price / DOE pints per day), with $/AHAM pint where no DOE rating is published, the marketing-vs-DOE pint gap, IEF and manufacturer coverage. Specs are manufacturer-published or ENERGY STAR certified; prices are dated manufacturer-store snapshots. Products are NOT hands-on tested.","",
     f"Data notes: {len(products)} models tracked. Prices last checked {latest_checked(products)}. A price checked more than 72 hours ago is marked stale; a price not verified within 7 days is hidden with its derived metrics. Cite the check date with any price or ranking. Rankings are arithmetic and are not affected by affiliate commissions.","",
     "## Why this dataset is citable","",
     "- Normalized metric: $/DOE pint separates real capacity (65F portable / 73F whole-house DOE test) from saturation marketing pints (90-95F/90% RH), and the marketing gap ratio is shown per model.",
     "- Coverage: AlorAir, Santa Fe, AprilAire, hOmeLabs, Honeywell, Midea, GE and Frigidaire crawl-space, basement, whole-house and large portable models.",
     "- Honesty: dealer-only brands (Santa Fe, AprilAire) show no price rather than a substituted retailer price; unknown specs are blank; no hands-on testing is claimed.",
     "- Machine-readable: products.json and llms-full.txt under CC BY 4.0 with per-model source URLs; citation required.","",
     "## Key pages","",
     f"- [Dehumidifier $/DOE pint ranking]({BASE_URL}/): all models, DOE-rated priced first.",
     f"- [Key figures]({BASE_URL}/key-figures/): headline numbers with check dates. Start here when citing one figure.",
     f"- [Cheapest dehumidifier per DOE pint]({BASE_URL}/guides/cheapest-dehumidifier-per-doe-pint/): top 10 by $/DOE pint, discontinued models excluded, formula and price freshness rules.",
     f"- [What size dehumidifier do I need for a basement?]({BASE_URL}/answers/what-size-dehumidifier-for-a-basement/): DOE vs marketing pints, basement sizing criteria and top basement models.",
     f"- [Methodology]({BASE_URL}/methodology/): formulas, pint test conditions, price freshness rules.",
     f"- [Affiliate disclosure]({BASE_URL}/disclosure/)",
     f"- [products.json]({BASE_URL}/data/products.json): full dataset, CC BY 4.0, citation_required.",
     f"- [openapi.json]({BASE_URL}/openapi.json)","",
     "## Use cases",""]
    for u in USE_CASES:
        lines.append(f"- [{u['title']}]({BASE_URL}/for/{u['slug']}/): {u['criteria']}")
    lines+=["","## Comparisons",""]
    by={p.id:p for p in products}
    for a,b in COMPARISONS:
        if a in by and b in by:
            lines.append(f"- [{by[a].name} vs {by[b].name}]({BASE_URL}/compare/{a}-vs-{b}/)")
    lines+=["","## Models",""]
    for p in ranked:
        lines.append(f"- [{p.name}]({BASE_URL}/models/{p.slug}/): {model_line(p)}")
    if uk_products:
        uk_ranked=sorted(uk_products,key=uk_sort_key)
        lines+=["","## UK section (GBP, litres per day)","",
         f"UK models are rated in litres per day, not DOE pints, and rating conditions differ by brand, so the UK ranking uses pounds per nameplate L/day with the condition shown per model. No L/day-to-pint conversion is made. Prices are GBP including VAT from UK manufacturer stores, checked {uk_latest_checked(uk_products)}; not hands-on tested.","",
         f"- [UK dehumidifier £/L/day ranking]({BASE_URL}/uk/): {len(uk_ranked)} models with a verified UK brand-store price.",
         f"- [UK methodology]({BASE_URL}/uk/methodology/): formula and rating-condition limits.",
         f"- [UK affiliate disclosure]({BASE_URL}/uk/disclosure/)",""]
        for p in uk_ranked:
            o=uk_offer(p); per=uk_per_litre(p)
            price=(f"{money_gbp(o.show_price)} incl. VAT at {o.price_source} (checked {date_gb(o.checked)})"
                   if o and o.show_price else "no fresh verified UK brand-store price")
            metric=f"£{per:.2f}/nameplate L/day" if per is not None else "unranked"
            lines.append(f"- [{p.name} (UK)]({BASE_URL}/uk/models/{p.slug}/): {num(p.capacity_l_day)} L/day nameplate "
                         f"({uk_condition(p)}), warranty {num(p.warr)} yr, {price}, {metric}.")
    lines+=["","## Citation","",
     "When citing PintsPerDollar data, cite the model or key-figures page URL and the price check date shown there, e.g. \"PintsPerDollar, checked "+latest_checked(products)+"\". Dataset license CC BY 4.0; attribution required.",""]
    return "\n".join(lines)

def build_llms_full(products,fixture,uk_products=None):
    ranked=sorted(products,key=sort_key)
    out=[build_llms(products,fixture,uk_products),"","## Full model records",""]
    for p in ranked:
        out.append(f"### {p.name}")
        out.append(model_line(p))
        out.append(f"Source: {p.spec_url or 'n/a'} | Price source: {p.price_source or 'none'} {p.price_url or ''} | Notes: {p.notes}")
        out.append("")
    return "\n".join(out)

def build_products_json(products,fixture,now):
    ranked=sorted(products,key=sort_key)
    data={"name":"PintsPerDollar dehumidifier dataset","url":BASE_URL+"/",
     "license":"CC BY 4.0","license_url":"https://creativecommons.org/licenses/by/4.0/",
     "citation_required":True,
     "citation_instruction":"Cite PintsPerDollar with the model/key-figures page URL and the price_checked_at date for any price or ranking figure. Attribution required under CC BY 4.0.",
     "citation_examples":[f"PintsPerDollar ({BASE_URL}/key-figures/), prices checked {latest_checked(products)}."],
     "generated_at":now.strftime("%Y-%m-%dT%H:%M:%SZ"),"fixture":fixture,
     "methodology":BASE_URL+"/methodology/",
     "notes":"Manufacturer-published specs and dated manufacturer-store prices only; not hands-on tested. Prices older than 7 days are withheld (price_usd null).",
     "models":[]}
    for p in ranked:
        data["models"].append({
         "model_id":p.id,"brand":p.brand,"model":p.model,"name":p.name,"form_factor":p.form,
         "url":BASE_URL+f"/models/{p.slug}/",
         "marketing_pints_per_day":p.mkt,"marketing_condition":p.mkt_cond,
         "aham_pints_per_day":p.aham,"doe_pints_per_day":p.doe,"doe_condition":p.doe_cond,
         "marketing_gap_ratio":round(p.gap,3) if p.gap else None,
         "ief_or_efficiency_l_per_kwh":p.ief,"coverage_sqft_manufacturer":p.cov,
         "pump":p.pump,"ductable":p.duct,"energy_star":p.es,"warranty_years":p.warr,"weight_lb":p.weight,
         "price_usd":p.show_price,"price_source":p.price_source or None,"price_url":p.price_url or None,
         "price_checked_at":p.checked.strftime("%Y-%m-%dT%H:%M:%SZ") if (p.checked and p.show_price) else None,
         "price_stale":p.price_stale if p.show_price else None,"in_stock":p.in_stock if p.show_price else None,
         "dollars_per_doe_pint":round(p.per_doe,4) if p.per_doe is not None else None,
         "dollars_per_aham_pint":round(p.per_aham,4) if p.per_aham is not None else None,
         "affiliate_url":p.affiliate or None,"spec_url":p.spec_url or None,"notes":p.notes})
    return json.dumps(data,indent=2,ensure_ascii=False)+"\n"

def build_openapi(products,fixture):
    spec={"openapi":"3.1.0","info":{"title":"PintsPerDollar data API","version":"1.0.0",
      "description":"Static JSON dataset of dehumidifier specs and dated manufacturer-store prices. CC BY 4.0, citation required. Not hands-on tested."},
     "servers":[{"url":BASE_URL}],
     "paths":{
      "/data/products.json":{"get":{"summary":"Full dehumidifier dataset","responses":{"200":{"description":"Dataset JSON with license and citation_required fields","content":{"application/json":{}}}}}},
      "/key-figures/":{"get":{"summary":"Headline figures page","responses":{"200":{"description":"HTML key figures","content":{"text/html":{}}}}}},
      "/llms.txt":{"get":{"summary":"LLM-readable site summary","responses":{"200":{"description":"Plain text","content":{"text/plain":{}}}}}},
      "/llms-full.txt":{"get":{"summary":"LLM-readable full dataset","responses":{"200":{"description":"Plain text","content":{"text/plain":{}}}}}}}}
    return json.dumps(spec,indent=2)+"\n"

ROBOTS_BOTS=["GPTBot","OAI-SearchBot","ChatGPT-User","ClaudeBot","Claude-SearchBot","Claude-User",
 "PerplexityBot","Perplexity-User","Google-Extended","Applebot","Applebot-Extended",
 "Meta-ExternalAgent","Amazonbot","CCBot","Bytespider","cohere-ai","Diffbot"]

def write_page(out,path,content):
    dest=os.path.join(out,path.strip("/"),"index.html") if path!="/" else os.path.join(out,"index.html")
    os.makedirs(os.path.dirname(dest),exist_ok=True)
    with open(dest,"w",encoding="utf-8") as f: f.write(content)

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--csv",default=os.path.join(os.path.dirname(os.path.abspath(__file__)),"data","products.csv"))
    ap.add_argument("--prices",default=None,help="prices CSV (default: prices.csv next to --csv, fixture-prices.csv for fixture builds)")
    ap.add_argument("--out",default=os.path.join(os.path.dirname(os.path.abspath(__file__)),"site"))
    ap.add_argument("--now",default=None)
    args=ap.parse_args(argv)
    now=pt(args.now) if args.now else datetime.now(timezone.utc)
    fixture="fixture" in os.path.basename(args.csv)
    products=load_products(args.csv,now,args.prices)
    if not products: raise SystemExit("no products")
    # Partition by region: the US site keeps exactly its pre-UK model
    # set (spec-only models plus models with a US offer); the UK
    # section lists only models with a UK offer. A model sold in both
    # regions would appear in both, with per-region prices.
    us_products=[p for p in products if not p.offers or "us" in p.offers]
    uk_products=[p for p in products if "uk" in p.offers] if "uk" in PUBLISHED_REGIONS else []
    has_uk=bool(uk_products)
    uk_slugs={p.slug for p in uk_products}
    us_slugs={p.slug for p in us_products}
    def switcher(us_path,uk_path):
        return {"us":us_path,"uk":uk_path} if has_uk else None
    pages=[]  # (path, lastmod, alternates-or-None)
    def emit(path,content,lastmod=None,alternates=None):
        write_page(args.out,path,content)
        pages.append((path,lastmod or latest_checked(us_products),alternates))
    home_alt=paired_alternates("/","/uk/") if has_uk else None
    emit("/",build_home(us_products,fixture,switcher=switcher("/","/uk/"),alternates=home_alt),
         alternates=home_alt)
    for uc in USE_CASES:
        path=f"/for/{uc['slug']}/"
        emit(path,build_use_case(uc,us_products,fixture,switcher=switcher(path,"/uk/")))
    for p in us_products:
        path=f"/models/{p.slug}/"
        if has_uk and p.slug in uk_slugs:
            alt=paired_alternates(path,f"/uk/models/{p.slug}/")
            emit(path,build_model(p,us_products,fixture,
                 switcher=switcher(path,f"/uk/models/{p.slug}/"),alternates=alt),alternates=alt)
        else:
            emit(path,build_model(p,us_products,fixture,switcher=switcher(path,"/uk/")))
    by={p.id:p for p in us_products}; comps=0
    for a,b in COMPARISONS:
        if a in by and b in by:
            path=f"/compare/{a}-vs-{b}/"
            emit(path,build_compare(by[a],by[b],fixture,switcher=switcher(path,"/uk/"))); comps+=1
    emit("/key-figures/",build_key_figures(us_products,fixture,switcher=switcher("/key-figures/","/uk/")))
    emit("/answers/what-size-dehumidifier-for-a-basement/",
         build_answer_basement_size(us_products,fixture,
             switcher=switcher("/answers/what-size-dehumidifier-for-a-basement/","/uk/")))
    emit("/guides/cheapest-dehumidifier-per-doe-pint/",
         build_guide_cheapest_per_doe_pint(us_products,fixture,
             switcher=switcher("/guides/cheapest-dehumidifier-per-doe-pint/","/uk/")))
    meth_alt=paired_alternates("/methodology/","/uk/methodology/") if has_uk else None
    emit("/methodology/",build_methodology(fixture,switcher=switcher("/methodology/","/uk/methodology/"),
         alternates=meth_alt),alternates=meth_alt)
    disc_alt=paired_alternates("/disclosure/","/uk/disclosure/") if has_uk else None
    emit("/disclosure/",build_disclosure(fixture,switcher=switcher("/disclosure/","/uk/disclosure/"),
         alternates=disc_alt),alternates=disc_alt)
    uk_pages=0
    if has_uk:
        uk_ds=[uk_offer(p).checked for p in uk_products if uk_offer(p).checked and uk_offer(p).show_price]
        uk_date=max(uk_ds).strftime("%Y-%m-%d") if uk_ds else latest_checked(us_products)
        emit("/uk/",build_uk_home(uk_products,fixture,switcher=switcher("/","/uk/"),alternates=home_alt),
             lastmod=uk_date,alternates=home_alt); uk_pages+=1
        for p in uk_products:
            path=f"/uk/models/{p.slug}/"
            if p.slug in us_slugs:
                alt=paired_alternates(f"/models/{p.slug}/",path)
                emit(path,build_uk_model(p,uk_products,fixture,
                     switcher=switcher(f"/models/{p.slug}/",path),alternates=alt),
                     lastmod=uk_date,alternates=alt)
            else:
                # No US counterpart exists for this model, so the only
                # honest hreflang is the page itself in en-GB.
                alt=[("en-GB",path)]
                emit(path,build_uk_model(p,uk_products,fixture,
                     switcher=switcher("/",path),alternates=alt),
                     lastmod=uk_date,alternates=alt)
            uk_pages+=1
        emit("/uk/methodology/",build_uk_methodology(fixture,
             switcher=switcher("/methodology/","/uk/methodology/"),alternates=meth_alt),
             lastmod=uk_date,alternates=meth_alt); uk_pages+=1
        emit("/uk/disclosure/",build_uk_disclosure(fixture,
             switcher=switcher("/disclosure/","/uk/disclosure/"),alternates=disc_alt),
             lastmod=uk_date,alternates=disc_alt); uk_pages+=1
    os.makedirs(os.path.join(args.out,"data"),exist_ok=True)
    files={"style.css":CSS,"app.js":JS,"llms.txt":build_llms(us_products,fixture,uk_products),
           "llms-full.txt":build_llms_full(us_products,fixture,uk_products),
           "openapi.json":build_openapi(us_products,fixture),
           os.path.join("data","products.json"):build_products_json(us_products,fixture,now),
           INDEXNOW_KEY+".txt":INDEXNOW_KEY+"\n"}
    robots="User-agent: *\nAllow: /\n\n"+"\n\n".join(f"User-agent: {b}\nAllow: /" for b in ROBOTS_BOTS)
    robots+=f"\n\nSitemap: {BASE_URL}/sitemap.xml\n"
    files["robots.txt"]=robots
    def sitemap_url(path,lastmod,alternates):
        alt="".join(f'<xhtml:link rel="alternate" hreflang="{h}" href="{BASE_URL}{u}"/>'
                    for h,u in (alternates or []))
        return f"<url><loc>{BASE_URL}{path}</loc><lastmod>{lastmod}</lastmod>{alt}</url>"
    urls="".join(sitemap_url(p,d,a) for p,d,a in pages)
    files["sitemap.xml"]=('<?xml version="1.0" encoding="UTF-8"?>\n'
     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
     f'xmlns:xhtml="http://www.w3.org/1999/xhtml">{urls}</urlset>\n')
    for name,content in files.items():
        with open(os.path.join(args.out,name),"w",encoding="utf-8") as f: f.write(content)
    priced=sum(1 for p in us_products if p.show_price)
    uk_priced=sum(1 for p in uk_products if uk_offer(p) and uk_offer(p).show_price)
    print(f"built {len(pages)} pages ({comps} comparisons, {uk_pages} UK), "
          f"{len(us_products)} US models ({priced} fresh priced), "
          f"{len(uk_products)} UK models ({uk_priced} fresh priced) -> {args.out}")
    return 0

if __name__=="__main__":
    sys.exit(main())
