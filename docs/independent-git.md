# Independent Git development
The authoritative repository can be an ordinary private bare Git repository.
Use scripts/verify-local.sh in a disposable checkout with uv and Python 3.12,
and the graphics dependencies from the existing CI workflow. Never install
test dependencies into the production environment or deploy untested commits.

## Eventual publication
Keep full original history in private backups. Never mirror all refs, tags or
objects to a public remote: the recovered tree includes private research.
Prepare a separately reviewed hardware-only snapshot or sanitized history.
Audit paths, content, history, credentials, licenses, documentation, examples,
assets and tests; exclude server configuration, untracked files and secrets.
Verify the sanitized checkout before publication. Once authorized access is
restored, reconcile with existing remote history and push only reviewed public
refs. Do not force-push or overwrite existing remote history by default.


## Platform compliance gate

Private Git and independent compute remain the default. Before a new external
integration, record the service, authorized purpose, relevant terms, usage
limits, and any required approval in the task documentation. If these are
unclear, do not run the integration. Never evade suspensions or usage limits.

`scripts/check-hosting-policy.sh` rejects GitHub Actions workflow files in a
checkout. Run it before tests and before preparing a public release; it is
a narrow preventive check, not proof of compliance with all service terms.
Keep GitHub Actions disabled when an authorized public mirror is established.
Do not restore archived workflows from Git history. Public export review must
also cover secrets, private research and licensing.
