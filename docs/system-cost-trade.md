# Whole-system planning cost comparison

The original price index optimizes seller baskets after a BOM has been selected; the assembly trade matrix deliberately excludes commercial costs. This new planning bridge accepts complete candidate cost and performance records before ranking. It is not an airworthiness, release, purchase or physical-validation gate.

Run `python -m physical_agent.hardware.procurement_cli trade contract.json`.

The input has `currency` (one currency), `units` (positive integer), `metric` (same higher-is-better SI metric for every candidate), `minimum_metric`, optional `maximum_first_build_minor`, nonempty `required_roles` and `required_checks`, and `candidates`. Each candidate has a unique id, cost_lines, checks and performance. Each cost line has id, role, scope (per_unit or shared), kind (estimated, quoted, owned, not_applicable or missing), total_minor and source. All amounts are extended line costs in integer currency minor units; include fabrication, shipping, tax, compliance, supporting equipment and consumables explicitly in required roles. A zero-cost owned or not_applicable line needs an explicit source and reason. Cost scopes must use the same inventory scenario. Each mandatory check needs a pass record and source; performance has metric, value, kind and source. These records are caller-supplied; this module does not authenticate them or run validators.

The output separates repeated cost from shared cost, multiplies only the former by requested units, refuses missing data and failed checks, then returns the nondominated candidate IDs and cheapest eligible candidate. It hashes the input and report and never authorizes purchasing. Missing cost cannot become zero. Estimated values remain estimates.

Example and known failures: tests/unit/test_system_trade.py. Current limitations: candidate generation and direct import of priced baskets / simulation artifacts are not yet wired into this command; the caller must supply cost and verifier records. Compare only candidates evaluated under the same conditions; no global search or complete automatic design optimization is claimed.
