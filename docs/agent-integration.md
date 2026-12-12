# Agent integration (GitHub Actions)

This is a repository-native alternative to a direct MCP connection. It is intended
for public engineering drafts only. It does not require an AWS service, a new
API key or a public MCP endpoint.

## Execute a request

1. Create a branch named `franklin-agent/<request-id>` from the integration-enabled base.
2. Commit a JSON request at `agent-requests/request.json`. Each request is an
   ordered list of steps, replayed from a clean checkout using Franklin itself.
3. Inspect the Franklin agent request workflow under Actions. Download the
   `franklin-agent-results` artifact for the complete JSON report and any exports.
4. Revise the request and rerun it if checks fail.

The included smoke request checks the catalogue and opens and inspects an empty
draft. It does not operate any physical device. To build a design, use `parts`,
`open`, `add`, `part`, `mate`, `inspect` and `verify`, in that order as
appropriate. Parameters use the existing PhysIDE bridge contracts. The runner
automatically forwards the current session ID. `export` accepts a package_id,
version, title and description and invokes Franklin's native device-package
export and archive validator. The archive is a draft, not an HWR publication.

## Release boundary

The workflow has read-only repository permissions and no AWS or publication
credentials. Package integrity validation is not structural qualification or
physical testing. No draft may be represented as flight-ready or measured
on the strength of a successful CI run. Before a public release, reconcile
the deployed HWR index with the repository, review the package and licenses,
and publish via the PhysIDE HWR specification and its site checker. Keep
previous revisions and their immutable archive URLs.

## Direct MCP (optional)

The existing `scripts/franklin-chatgpt-mcp.py` is a private stdio server. It can
be connected through a supported MCP client, or through OpenAI's Secure MCP
Tunnel where account/workspace eligibility permits. Do not expose its write
tools on an unauthenticated public endpoint. See:
https://developers.openai.com/api/docs/guides/secure-mcp-tunnels
