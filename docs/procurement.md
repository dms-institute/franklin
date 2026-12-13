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
