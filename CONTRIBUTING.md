# Contributing

Thanks for helping grow the list! Adding a catalog is one entry in [`ai-catalog.json`](ai-catalog.json) and one pull request.

## Listing requirements

Your catalog must:

1. Be publicly reachable over `https://` without authentication (ideally at `https://<your-domain>/.well-known/ai-catalog.json`).
2. Pass `ai-catalog validate` from the [ai-catalog CLI](https://github.com/Agent-Card/ai-catalog-cli) with no errors.
3. Contain at least one entry.
4. Be served as JSON, preferably with `Content-Type: application/ai-catalog+json` (`application/json` is accepted).
5. Not already be listed, either directly or as a nested catalog of a listed catalog.

Catalogs that stop meeting these requirements may be removed. A scheduled workflow re-validates every listed catalog weekly.

## Add your catalog

The easiest way is to [open an **Add a catalog** issue](https://github.com/Agent-Card/awesome-ai-catalogs/issues/new?template=add-catalog.yml) with your catalog's URL and a one-line description. A workflow validates the catalog and either opens a pull request for you or comments with the errors to fix. Edit the issue to retry. The pull request is rebuilt from `main` whenever another catalog is merged, so it never has merge conflicts.

### Or edit `ai-catalog.json` yourself

1. Fork this repository.
2. Add a nested catalog entry to `entries` in `ai-catalog.json`, in alphabetical order by `displayName`:

   ```json
   {
     "identifier": "https://agent-card.github.io/awesome-ai-catalogs/catalogs/acme-tools",
     "displayName": "Acme Tools",
     "type": "application/ai-catalog+json",
     "description": "MCP servers and agent skills for the Acme developer platform.",
     "url": "https://acme.example/.well-known/ai-catalog.json",
     "tags": ["mcp", "skills", "developer-tools"]
   }
   ```

3. Run `python scripts/catalogs.py format` (or match the existing two-space formatting by hand).
4. Open a pull request. Don't edit the list in `README.md`; it's regenerated automatically after merge.

The **Lint AI Catalogs** check validates `ai-catalog.json`, then fetches each entry you added or changed and validates it with the `ai-catalog` CLI. Results appear as annotations on the changed lines and in the job summary. Fix any reported errors and push again.

### Entry fields

| Field | Required | Notes |
|---|---|---|
| `identifier` | yes | `https://agent-card.github.io/awesome-ai-catalogs/catalogs/<slug>`, where `<slug>` is lowercase and hyphenated. If you publish the catalog, you may instead use a `urn:air:<your-domain>:catalog:<name>` identifier whose domain matches `url`. |
| `displayName` | yes | Name of the catalog or its publisher. Maximum 80 characters. |
| `type` | yes | Always `application/ai-catalog+json`. |
| `description` | yes | One line describing what the catalog offers. Maximum 300 characters. |
| `url` | yes | `https://` URL of the catalog document. |
| `tags` | no | Up to 8 lowercase, kebab-case keywords, such as `mcp`, `a2a`, or `skills`. |
| `publisher` | no | `{ "identifier": "...", "displayName": "..." }` describing the catalog publisher. |

Identifiers must stay stable once published, so don't change an existing entry's `identifier`.

## Run the checks locally

You need Python 3.10 or later and the [`ai-catalog` CLI](https://github.com/Agent-Card/ai-catalog-cli/releases) on your `PATH` (or set `AI_CATALOG_BIN`).

```sh
# Validate your own catalog directly
ai-catalog validate path/to/ai-catalog.json

# Sort entries and apply canonical formatting
python scripts/catalogs.py format

# Lint ai-catalog.json and validate only your entry (identifier or slug)
python scripts/catalogs.py check --remote acme-tools

# Lint ai-catalog.json and validate every listed catalog
python scripts/catalogs.py check

# Build the site into _site/
python scripts/catalogs.py build
```

## Reading the site checks

The site shows the time each catalog was last checked (UTC) and the version
reported by the validator used for that build. Filter by result or
open **Details** for a short diagnostic. A warning means the file passed with
advisories. An error means the file failed a catalog check with the validator
used by that build. **Could not check** covers retrieval failures and validator
timeouts. A build with `--no-fetch` shows **Not checked** without a timestamp.

The results cover the listed catalog documents only. They do not establish that
individual agents or services respond. The **Publish site** workflow refreshes
the results on pushes to main, on the weekly schedule and via **Run workflow**.
The build can publish findings even when the separate health job fails.

Run the offline site tests with `python -m unittest discover -s scripts`.

### Optional A2A observations

The experimental `a2a catalog check` command can supply a separate JSON report.
The standard Pages build still works without it. To preview both locally with a
compatible CLI build, run

```sh
a2a catalog check --catalog https://agent-card.github.io/awesome-ai-catalogs/ai-catalog.json --probe -o json --timeout 5m > /tmp/awesome-a2a-report.json
python scripts/catalogs.py build --a2a-report /tmp/awesome-a2a-report.json
```

Only the first command contacts agent interfaces. The site matches the exact URL
of each listed catalog and its immediate nested catalog links. Deeper or unmatched
sources are omitted and reported in the build log. Search for `a2a` to see these
listings or use **A2A only**. Select the A2A tag to expand the per-entry
observations, or download the displayed results from `a2a-results.json`.
Each result shows the report's own time. Without a report, the original tags
remain visible with no indication of availability.

Green requires a confirmed protocol response for every reported entry in the
listing. Red requires that every reported entry had a valid card and all its
interface attempts were unreachable. Mixed results and invalid cards need
review. Restricted or inconclusive results are unconfirmed. A protocol
response does not imply that a real task will succeed.

## Maintainers

- PRs that only change `ai-catalog.json` and pass **Lint AI Catalogs** are ready to review for fit and description quality.
- Submission PRs (branches named `catalog-submission/issue-<n>`) are created by the **Catalog submissions** workflow, which has already validated the catalog. With only `GITHUB_TOKEN`, GitHub doesn't run other workflows on bot-created PRs. To also run **Lint AI Catalogs** on them, add a `CATALOG_SUBMISSION_TOKEN` secret (a GitHub App or fine-grained token with contents, pull requests, and issues write access).
- To rerun a submission, use **Run workflow** on **Catalog submissions** with the issue number, or leave it empty to rebuild every open submission PR.
- After merge, **Publish site** deploys GitHub Pages and commits the regenerated README list.
- To bump the CLI version, update `version` and `sha256` defaults in `.github/actions/setup-ai-catalog/action.yml`.
