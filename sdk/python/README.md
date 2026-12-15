# confida-integra-client

Python client for the [Confida Integra](https://confida.solutions) northbound
API — a read-only, paged, ETag-cached interface to a live register of OpenShift
and Proxmox integrations.

## Install

**Not on PyPI yet.** Until `0.1.0` is published, install from this repository:

```bash
pip install "git+https://github.com/ConfidaSolutions/confida-integra.git#subdirectory=sdk/python"
```

Once published, this becomes:

```bash
pip install confida-integra-client
```

## Quickstart (sync)

```python
from confida_integra import Client

with Client("https://your-host", token="cnf_v1_<id><secret>") as c:
    print(c.meta().product_version)

    for i in c.integrations(env="production", source="proxmox"):
        print(i.id, i.source_system, "->", i.destination_system, f"[{i.status}]")

    s = c.stats()
    print(s.total_integrations, "integrations across", s.total_systems, "systems")
```

## Quickstart (async)

```python
import asyncio
from confida_integra import AsyncClient

async def main():
    async with AsyncClient("https://your-host", token="cnf_v1_...") as c:
        async for i in c.integrations(criticality=["high", "critical"]):
            print(i.id, i.criticality)

asyncio.run(main())
```

## Filtering

`integrations()` accepts the northbound filters and auto-paginates:

```python
c.integrations(
    env=["production", "qa"],     # repeatable; "prod" short form also accepted
    status="active",
    criticality=["high", "critical"],
    source="proxmox",
    system="crm",                 # exact name (case-insensitive) on source or destination
    team="integration",           # exact match on owner
    missing=True,                 # only integrations no source currently observes
    updated_since=datetime(2026, 6, 1, tzinfo=timezone.utc),  # or an RFC3339 str
    fields=["id", "source_system", "destination_system", "status"],
    per_page=200,
)
```

`integrations_page()` takes the same filters and returns one `Page` with the
totals the API reported (`items`, `page`, `per_page`, `total_items`,
`total_pages`), for callers that show a page at a time:

```python
p = c.integrations_page(page=1, per_page=25, criticality="critical")
print(p.total_items, "critical integrations;", len(p.items), "on this page")
```

## Systems

```python
for s in c.systems():                 # every system named by an integration
    print(s.name, s.inbound_count, s.outbound_count)

s = c.system("SAP ERP")               # case-insensitive; NotFoundError if unknown
print(s.environments, s.inbound_ids, s.outbound_ids)
```

Systems are derived from integration endpoints, so a system with no
integrations does not appear. A name containing `/` cannot be fetched with
`system()`; find it in `systems()` instead.

## Connection options

```python
import ssl

Client(
    "https://integra.example.org",
    token="cnf_v1_...",
    verify=ssl.create_default_context(cafile="/etc/ssl/internal-ca.pem"),  # internal CA
    timeout=30.0,
    user_agent="cmdb-sync/2.1",       # shows up in Integra's API audit log
)
```

## Models

`Integration`, `System`, `Stats` and `Meta` are forward-compatible: documented fields are
typed attributes, and the full payload is always available via `.raw` (and
`integration["any_field"]`), so new API fields never break your code.

## Errors

```python
from confida_integra import AuthError, NotFoundError, RateLimitError, APIError

try:
    c.integration("does-not-exist")
except NotFoundError:
    ...
except RateLimitError as e:
    ...   # back off for e.retry_after seconds (None if the server gave none)
except AuthError:
    ...   # bad/expired token
```

## Caching

The client transparently sends `If-None-Match` with the last `ETag` it saw for
an identical request and returns the cached payload on a `304`. Repeated polling
of unchanged data is cheap.

## License

Apache-2.0. See the repository `LICENSE`.
