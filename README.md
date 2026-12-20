# Independent acceptance for NebulaCore

The scheduled workflow inspects mergeable, non-draft pull requests into main every ten minutes. Owners can also run it from Actions on main. GitHub may delay or drop scheduled events. Check schedule health after periods of inactivity and re-enable the workflow if disabled.

The worker confirms both merge parents and extracts regular files into a temporary directory. It checks sequence order, plugin registry ordering and instance independence, native test compilation, CLI output and changed Markdown content. These are bounded smoke checks. They do not prove the entire engine works. Candidate programs run without networking in disposable containers. The worker has no signing credential.

A separate publisher job uses the main-only publisher environment. It checks installation scope, policy, revision, run identity, inventory and current merge state before posting the aggregate App check. Infrastructure errors defer publication. Inspect failed runs and dispatch again after repair. A failed acceptance case needs a corrected revision. Existing results for the same binding are reused.

The owner locks main against updates and deletion. For maintenance, suspend publishing, review policy changes, restore protection and validate on a disposable pull request before resuming enforcement. Never introduce candidate workflows or execute candidate code in the publisher.

Run the contract tests with `python3 -IB tests.py`.
