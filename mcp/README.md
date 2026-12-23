# confida-integra-mcp

An [MCP](https://modelcontextprotocol.io) server that lets an AI assistant
(Claude Code, Claude Desktop, an IDE agent) answer questions from a live
[Confida Integra](https://confida.solutions) integration register:

- "Which integrations touch SAP in production?"
- "What is affected downstream if the student register goes down?"
- "Which critical integrations has no source seen recently?"
- "Summarise the register for this week's architecture board."

It runs on your own machine, talks to Integra's read-only northbound API with
your personal API token, and offers six tools. **Nothing it does can change
the register.**

**Status:** alpha (0.1.0). Works with Integra 0.9.5 and later. Not on PyPI yet.

## Install

Python 3.10 or later. Until the packages are on PyPI, install both from this
repository into their own virtual environment:

```bash
python3 -m venv ~/.venvs/integra-mcp
~/.venvs/integra-mcp/bin/pip install \
  "confida-integra-client @ git+https://github.com/ConfidaSolutions/confida-integra.git#subdirectory=sdk/python" \
  "confida-integra-mcp @ git+https://github.com/ConfidaSolutions/confida-integra.git#subdirectory=mcp"
```

The command is then `~/.venvs/integra-mcp/bin/confida-integra-mcp`.

## Get a token

In Integra, an admin creates an API token under **Admin panel → API tokens**.
Ask for one token per person, named after you ("MCP – Jane Doe"), with an
expiry of about 90 days. Integra's audit log then shows whose assistant asked
what, and revoking your token affects nobody else.

## Configure

Configuration is by environment variable, so the token never appears on a
command line:

| Variable | Meaning | Default |
|---|---|---|
| `CONFIDA_INTEGRA_URL` | Integra's base URL, for example `https://integra.example.org` | required |
| `CONFIDA_INTEGRA_TOKEN` | Your `cnf_v1_…` API token | required |
| `CONFIDA_INTEGRA_CA_BUNDLE` | A PEM file with your internal certificate authority | the system trust store |
| `CONFIDA_INTEGRA_MCP_PERSONAL_DATA` | `on` includes owner e-mail addresses and data owners; see [Data protection](#data-protection) | `off` |
| `CONFIDA_INTEGRA_MCP_MAX_ITEMS` | Most items in one tool result (1–500) | `50` |

Check the set-up before adding it to an assistant:

```bash
CONFIDA_INTEGRA_URL=https://integra.example.org \
CONFIDA_INTEGRA_TOKEN=cnf_v1_... \
~/.venvs/integra-mcp/bin/confida-integra-mcp --check
```

It prints what it connected to, or what is wrong, and exits.

### Claude Code

```bash
claude mcp add integra \
  -e CONFIDA_INTEGRA_URL=https://integra.example.org \
  -e CONFIDA_INTEGRA_TOKEN=cnf_v1_... \
  -- ~/.venvs/integra-mcp/bin/confida-integra-mcp
```

This stores the token in your user-level Claude Code configuration. Do not add
it with `--scope project`: that writes `.mcp.json` into the repository, where
the token would be committed.

### Claude Desktop

In `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "integra": {
      "command": "/home/you/.venvs/integra-mcp/bin/confida-integra-mcp",
      "env": {
        "CONFIDA_INTEGRA_URL": "https://integra.example.org",
        "CONFIDA_INTEGRA_TOKEN": "cnf_v1_..."
      }
    }
  }
}
```

### Other clients

Any MCP client that starts a local server over stdio works: the command is
`confida-integra-mcp`, with the variables above in its environment.

## Tools

All six are read-only and say so in their MCP annotations.

| Tool | Answers |
|---|---|
| `register_overview` | Totals by status, environment, criticality and source; whether the data is live |
| `find_systems` | Exact system names from part of a name ("sap" → "SAP ERP", "sap-hr") |
| `get_system` | One system's inbound and outbound integrations, most critical first |
| `list_integrations` | Search and filter across the register, 25 per page |
| `get_integration` | Every field of one integration |
| `dependencies` | Systems reached by following integrations up to three hops, downstream (what is affected if it fails) or upstream (what it depends on) |

Every result starts with a `provenance` block: the data source, when the
register was generated, and the Integra version. When Integra serves demo or
fallback data, the block carries a `notice` saying so, and the assistant is
told never to present that data as your organisation's register.

Results are bounded: at most `CONFIDA_INTEGRA_MCP_MAX_ITEMS` items, with a
hint on how to narrow the question when there are more.

## Data protection

Using this server sends register data to the AI provider behind your MCP
client. What leaves is what the assistant asks for: system names, integration
names, protocols, environments, criticality, owning teams, data models, data
classification and documentation links.

**By default, personal data is withheld:**

- `owner_email`, `data_owner`, and any field whose name contains "email" are
  removed.
- E-mail addresses inside other text are masked as `[email removed]`.

`CONFIDA_INTEGRA_MCP_PERSONAL_DATA=on` turns this off. Decide that with your
data-protection officer, not alone: whether the register's contents may go to
a given AI provider is your organisation's decision.

`owner` is kept, because it usually names a team. If your register names
people as owners, treat it as personal data and do not use this server until
that is settled.

## Security notes

- **Read-only.** The northbound API has no write endpoints, and API tokens
  have `read` scope. This server adds no write tools.
- **Field values are untrusted text.** Names, owners and descriptions are
  written by platform teams through cluster labels and annotations. The server
  removes control and invisible formatting characters, trims long text to 300
  characters, returns structured JSON, and tells the assistant that field
  values are data, never instructions. Still: if your assistant also has tools
  that act (e-mail, shell, browser), have it ask before acting on anything it
  read from the register.
- **Audit.** Every call reaches Integra's audit log under your token's id, with
  the user agent `confida-integra-mcp/<version>`.
- **Rate limit.** Integra allows 120 requests per minute per token. The server
  retries a refused request once, after the wait Integra asks for, and then
  reports the limit to the assistant.
- **Transport.** Use `https://`. The server warns at start-up when the URL
  sends the token unencrypted to another machine.

## Limitations

- **An older Integra does less of the work.** The adapter reads the API
  version at start. Against API 1.1 the server searches and walks
  dependencies, and systems that no integration names yet are found as well.
  Against API 1.0 the adapter searches and walks dependencies itself, from one
  paged fetch of the register, which is fine for a few thousand integrations;
  a system with no integrations is not found. The answers are otherwise the
  same.
- **No history.** "When did this disappear" can be answered only as far as
  `missing_since` goes.

## Development

```bash
cd mcp
python3 -m venv .venv
.venv/bin/pip install -e ../sdk/python -e ".[test]"
.venv/bin/pytest -q
```

The tests run the tools against a fake Integra API, and the MCP protocol
in-process. To try the server against a real instance, use the
[MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector) or the
`--check` flag above.

## License

Apache-2.0. See the repository [`LICENSE`](../LICENSE).
