# Franklin Procurement

Franklin maintains its own local price index. No third-party aggregator or
checkout account is required. Current scope: explicit, authorized merchant page
lookups, normalized offer/feed imports, searchable price history and exact
basket optimization across reviewed offers. No automatic web-wide discovery,
public crawling service or hosted catalog is enabled.

## Workflow

Use the procurement request from the Studio shopping page or
`/api/sourcing` as `request.json`. A merchant, buyer or browsing agent can
supply a JSON array of offers conforming to `price_index.Offer`. Import with:

```bash
python -m physical_agent.hardware.procurement_cli import offers.json
python -m physical_agent.hardware.procurement_cli search "1504"
python -m physical_agent.hardware.procurement_cli history
python -m physical_agent.hardware.procurement_cli optimize request.json shipping.json --currency USD --destination US
```

The SQLite database defaults to `franklin-prices.sqlite3`; use `--db` before
the command to choose a different local database. Do not commit personal
delivery addresses, price history or merchant credentials.

For a direct HTTPS product page that the merchant permits you to query:

```bash
python -m physical_agent.hardware.procurement_cli fetch https://merchant.example/products/example --allowed-host merchant.example --merchant Example --destination US --merchant-permission
```

The local adapter checks robots directives, refuses redirects, and parses
schema.org Product/Offer JSON-LD. Missing or complex robots directives can
prevent a lookup; import a permitted merchant feed instead. Returned
observations are candidates, not automatically compatible BOM lines. Explicitly
review the variant, pack quantity and stock, then import the reviewed
observation with its BOM part_id and exact_match_reviewed set true.

`shipping.json` maps merchant names to confirmed flat shipping fees in
currency minor units. Unknown or non-flat shipping is excluded from the
optimizer, rather than guessed. The result is optimal for the enumerated,
fresh, reviewed offers using that shipping model, not necessarily the cheapest
offer on the internet. It cannot split a BOM line across multiple merchants;
tax, manufacturing and uncertain charges remain outside the known total.

A future hosted service can add merchant-authorized feeds and retailer APIs
through the same normalized Offer model, with per-merchant refresh policies.
Do not bypass access controls or robots rules. Use the shopping-agent handoff
for retailers without an authorized integration. Any final checkout requires
explicit user approval of the actual cart, shipping and total.

## Public shopping interface

The Studio shopping page reads no private price database by default. An operator
can review an explicit array of public-safe merchant observations, then project
it to a country-level public catalog:

    python -m physical_agent.hardware.public_price_catalog approved.json public-prices.json

Set FRANKLIN_PUBLIC_PRICE_CATALOG to that snapshot path in the Studio service
environment to enable read-only search on /shopping. Do not point the service at
a private price history or publish a private address, personalized pricing, signed
URL, credential, or unreviewed merchant data. Snapshot generation rejects URLs
with queries/fragments and non-country destinations, strips internal BOM IDs and
private notes, and retains observation times. No live merchant calls or purchases
are performed by the page. Keep real snapshots outside the source repository.

## Merchant feed discovery

Franklin can ingest authorized merchant CSV or TSV product feeds without an
aggregator. Use a merchant-supplied file with headers id, title, link, price,
pack_size and optional stock_packs, availability. Price must include currency
(e.g. 6.99 USD). Variant IDs and pack sizes must be explicit. If the merchant
uses a different format, normalize it locally according to its terms.

    python -m physical_agent.hardware.procurement_cli import-feed merchant.csv --merchant Example --allowed-host shop.example --destination US --observed-at 2026-12-12T15:00:00Z --merchant-permission
    python -m physical_agent.hardware.procurement_cli discover request.json

The observation timestamp must correspond to the actual feed retrieval.
Discovery ranks indexed SKU and name matches for each BOM line; it does not
approve substitutions, guarantee compatibility, invent stock counts or order
parts. Merchant feed agreements and access restrictions remain applicable.

### Delivery estimates and refresh

Pass `optimize request.json shipping.json --currency USD --destination US --terms terms.json --max-delivery-days 5`.
The terms file maps each merchant to an operator-confirmed quote for this destination and currency.
Example for a single merchant:

    {"Example":{"tax_bps":625,"shipping_taxable":false,"delivery_days":4,
                "discount_minor":500,"discount_threshold_minor":5000,
                "free_shipping_threshold_minor":6000}}

Discount applies once per merchant before the free shipping test. Tax rounds half up per
merchant. Quotes must cover the actual basket. Unknown terms exclude a seller when using
this option. Excludes fabrication, variable freight and tax exemptions. The optimizer
chooses one SKU per BOM ID. An explicit SKU must match exactly and still requires review.

Run `refresh sources.json` on an authorized schedule. Each entry in the JSON array must
supply merchant, allowed_host, destination, url, sku and permission (true only when
merchant permission exists). A missing or ambiguous variant fails that entry and the
command exits nonzero after processing remaining pages. History is retained. A newer
unreviewed observation prevents an older reviewed price from winning. Review updated
variants before regenerating a public snapshot. Never store credentials in this file.

On the existing private host, the units under scripts/procurement schedule the CLI daily.
The timer is inert without /etc/franklin-procurement/approved-pages.json. Install only
reviewed entries, keep the manifest operator-controlled, and confirm each source permits
daily checks. The service has no permission to modify the public site. Refreshes never
replace the approved public projection automatically.
