# Changelog — Public Surface

All notable changes to the **public contracts and reference clients** are
documented here. This changelog tracks the *public-surface* version
([`VERSION`](VERSION)), which is decoupled from the commercial product version.

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning follows [Semantic Versioning](https://semver.org/) as scoped in
[`spec/versioning-policy.md`](spec/versioning-policy.md).

---

## [Unreleased]

### Added

- **`mcp/` — `confida-integra-mcp` 0.1.0 (alpha).** A local MCP server (stdio)
  over the northbound API, so an AI assistant can query the register. Six
  read-only tools: `register_overview`, `find_systems`, `get_system`,
  `list_integrations`, `get_integration` and `dependencies`. Every result
  carries its data source and flags demo data; results are bounded; owner
  e-mail addresses and data owners are withheld unless switched on; field
  values are sanitised and described to the model as data, not instructions.
  Works with any Integra 0.9.5 or later: against API 1.0, search and
  dependency traversal run in the adapter; against API 1.1 the server does
  both, and systems without integrations are found too. Requires Python 3.10.
- **Northbound API 1.1 in `spec/openapi.yaml`:** the `q` search parameter on
  `/integrations` and dotted names in `fields` (`extra.criticality`). Additive.
- **Python SDK, for API 1.1:** the `q` filter; `systems(q=, include_standalone=)`
  and `System.standalone`; `dependencies(name, direction=, depth=, env=,
  status=, fields=)` with the `Dependencies` and `DependencyLevel` models.
- **Python SDK:** `systems()` and `system(name)`, with a `System` model;
  `integrations_page()`, returning a `Page` with the API's totals; the
  `missing` filter; a `user_agent` option, so a consumer is named in
  Integra's API audit log; `RateLimitError.retry_after`; `verify` accepts an
  `ssl.SSLContext` for an internal certificate authority.

- **`spec/fingerprint.md`** — the integration-id algorithm, published as
  fingerprint version 1: the seven inputs and their order, canonicalisation
  (the exact whitespace set and the Unicode lowercase mapping), separator,
  hash and truncation, and how each source — OpenShift, Kubernetes, Proxmox —
  derives the seven inputs from its metadata. Lets a tool outside Integra
  compute ids that match the ones Integra observes.
- **`spec/fingerprint-vectors.json`** — test vectors for the above, both for
  the hash alone and from source objects through to the id. Generated from the
  product's collector code and checked against it in every build.

### Changed

- **Python SDK needs Python 3.10** (was 3.9, which is past its end of life and
  no longer provided by the CI runners). Tested on 3.10 and 3.13.

### Fixed

- SDK: the `missing` filter was silently dropped instead of sent; the README
  called the `system` filter a substring match, but the API matches the exact
  name, case-insensitively.
- `spec/openapi.yaml` described the `system` filter as a substring match too;
  it is an exact, case-insensitive name match.
- `spec/integration-node.schema.json` described `id` as a fingerprint of five
  attributes; it is seven — the namespace locator and `org` were missing.
  `kubernetes` added to the `source` examples.

## [0.1.0] — 2026-06-09

Initial public surface, published alongside the product's northbound API.

### Added

- **Metadata conventions** — `spec/metadata-conventions.md` (umbrella),
  `spec/ocp-label-convention.md` (OpenShift) and
  `spec/proxmox-metadata-convention.md` (Proxmox `confida` notes block + tags).
- **`spec/integration-node.schema.json`** — JSON Schema (Draft 2020-12) for an
  integration record.
- **`spec/openapi.yaml`** — OpenAPI 3.1 for the northbound API, covering
  `GET /api/v1/integrations`, `/integrations/{id}`, `/stats`, `/meta`.
- **`examples/curl/`** — curl cookbook (auth, filters incl. `source=proxmox`,
  pagination, `ETag`/`If-None-Match` conditional requests).
- **`sdk/python/`** — `confida-integra-client`, a sync + async client with
  `ETag`-aware caching, covering integrations / stats / meta.
- **Examples** — `python-cmdb-sync`, `openshift-deployment`, `proxmox-guest`.
- **`charts/confida-integra/`** — Helm chart **skeleton** (clearly marked;
  production-ready once full Kubernetes manifests ship).
- Standard repo files: `README.md`, `LICENSE` (Apache-2.0), `NOTICE`,
  `SECURITY.md`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`.

### Not yet included

- **`/systems` endpoints** — present on the product but intentionally not part
  of this public contract yet; will be added as an additive MINOR once the
  system data model is finalised for external consumers.
- TypeScript SDK; production-ready Helm chart.

> **PyPI publication pending.** `github.com/ConfidaSolutions/confida-integra`
> is the canonical repository. The package `confida-integra-client` is not on
> PyPI yet; this entry is updated when `0.1.0` is uploaded.
