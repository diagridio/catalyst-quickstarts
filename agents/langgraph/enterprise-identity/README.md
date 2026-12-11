# LangGraph Quickstart - End-User Identity, End to End

This quickstart demonstrates a LangGraph agent running on **Diagrid** that knows *who is calling it* and calls its tools as that person. The caller presents a credential from an identity provider; Diagrid verifies it, hands the agent a verified user, and mints a fresh token for each tool call so the tool can see the caller too. The agent handles no password, API key or token of its own.

Two lines of application code do both. No graph node imports anything from Diagrid, and no node reads a header or a credential.

```python
app.add_middleware(OAuthMiddleware, config=OAuthConfig())   # who is calling
mcp_client = AsyncClient()                                  # carry them onward
```

## What This Quickstart Demonstrates

- **Verified inbound identity**: `OAuthMiddleware` verifies the `X-Diagrid-User-Token` header on every request and hands the handler a `VerifiedUser` via `verified_user(request)`, carrying `subject`, `tenant`, `scopes`, `claims` and `issuer_id`
- **Nothing to configure**: `OAuthConfig` discovers the issuer, audience and JWKS URI from Diagrid, so the app hardcodes no identity coordinates and no provider URLs
- **The caller reaches the tool too**: the agent's outbound call goes through Diagrid's MCP proxy, which mints a token naming both the user and the agent acting for them, so the CRM establishes who is asking rather than trusting the agent
- **Fail closed, before your code**: a missing credential is a `401` and an insufficient one is a `403`, decided in the middleware before the graph, the model, or any application code runs
- **A plain LangGraph graph**: a `StateGraph` with an `agent` node and a `tools` node, compiled and invoked directly, so you can see exactly where identity enters and how little of the graph knows about it
- **The verified subject, not the model's guess**: the canned model asks for `someone@example.com`, who is nobody. The `tools` node substitutes the verified subject over it, so the answer names the real caller
- **Direct LLM integration**: runs on a deterministic canned model by default, so no API key is needed; a real provider is opt-in via `langchain-openai`

## Current Scope

This quickstart covers both legs of the journey.

**Inbound** is the end user's verified identity arriving at the agent: Diagrid checks the caller's credential, exchanges it for a Diagrid-signed identity, and hands the agent a `VerifiedUser`.

**Outbound**, also called on-behalf-of, is the agent carrying that caller onward to a tool. When the agent calls the CRM through Diagrid's MCP proxy, Diagrid mints a *second* token, scoped to that one tool and naming two parties: the user it is for, and the agent acting for them. The CRM establishes who is asking for itself rather than taking the agent's word for it.

The difference matters. With inbound alone, the agent knows you are Alice and then calls every tool as one shared service account -- the CRM cannot tell Alice from Bob, so it cannot apply Alice's permissions. Outbound is what lets the downstream system enforce them.

## Prerequisites

1. [Diagrid CLI](https://docs.diagrid.io/references/catalyst/catalyst-cli-intro/) installed
2. [Python 3.11-3.13](https://www.python.org/downloads/)
3. [uv](https://docs.astral.sh/uv/getting-started/installation/) installed

No LLM API key, and no identity provider of your own: the last section runs the whole thing offline against a throwaway issuer.

## Setup

Navigate to the `enterprise-identity` directory and install the dependencies using `uv`:

```bash
cd agents/langgraph/enterprise-identity
uv sync
```

### Using a real LLM provider

To use a real model instead of the canned one, set `DIAGRID_QUICKSTART_MODEL` to `openai` and export your key. The example below uses OpenAI, but you can use any LLM provider supported by LangGraph.

**macOS/Linux (bash/zsh):**

```bash
export DIAGRID_QUICKSTART_MODEL="openai"
export OPENAI_API_KEY="your-key-here"
```

**Windows (PowerShell):**

```powershell
$env:DIAGRID_QUICKSTART_MODEL = "openai"
$env:OPENAI_API_KEY = "your-key-here"
```

The identity behavior is identical either way.

## Run with Diagrid

### 1. Login and Run

1. Login to Diagrid using the Diagrid CLI:

```bash
diagrid login
```

2. Create a new Diagrid project for the quickstart and use it as the default project for the current session:

```bash
diagrid project create enterprise-identity-quickstart --use --wait
```

3. Register the CRM and say who may use it:

```bash
diagrid appid create identity-agent --wait
diagrid apply -f resources/crm-mcp.yaml
for i in $(seq 1 60); do diagrid mcpserver access get crm-mcp > /dev/null && break; sleep 2; done
diagrid mcpserver access grant crm-mcp --caller identity-agent --allow-tools "*" --wait
diagrid mcpserver access user-identity require crm-mcp --wait
```

`diagrid apply` returns before the MCP server and its access policy exist. The `for` line checks for the policy every 2 seconds, for up to 2 minutes; until it exists, `access grant` fails with "MCP server crm-mcp not found". If it never appears, the error it printed tells you why, and the `access grant` after it fails the same way.

`crm-mcp.yaml` scopes the CRM to `identity-agent`, so that App ID is created first. The CRM needs no such step — registering the MCP server creates its App ID for you.

On-behalf-of needs two things.

The MCP server has to use the **SPIFFE JWT** auth profile. That is what makes it a server Diagrid will mint delegated tokens for — the other auth profiles carry an application credential with no user in it. Diagrid derives the token's audience from the server's own identity, so there is nothing environment-specific to fill in:

```yaml
auth:
  spiffe:
    jwt:
      header: Authorization
      headerValuePrefix: "Bearer "
```

And the access policy has to ask for a user. Registering the MCP server also creates its access policy, which refuses every caller until you grant one. You change that policy with `diagrid mcpserver access` commands; it cannot be applied as a file. In step 3, `access grant` lets `identity-agent` call every CRM tool.

`access user-identity require` is the switch. With it, Diagrid mints a token carrying the calling user before forwarding to the CRM, and refuses the call outright when there is no user to act for. Without it, the call reaches the CRM with no user attached.

4. Run the agent with Diagrid:

```bash
uv run diagrid dev run -f dev-enterprise-identity.yaml --approve --skip-managed-kv --skip-managed-pubsub --skip-managed-workflow
```

This agent uses no state, pub/sub or workflow, so the `--skip-*` flags keep `dev run` from provisioning them.

Wait until the output shows `Uvicorn running on http://0.0.0.0:8006`.

### 2. Ask the Agent Who You Are

From another terminal.

`diagrid call invoke` sends your Diagrid login with the request as the `X-Diagrid-User-Token` header, so that the agent can act on your behalf. That header is the whole subject of this quickstart:

```bash
diagrid call invoke get identity-agent.whoami --id identity-agent --verbose
```

`--verbose` prints the response body. It also echoes the request that was sent, so treat that output as you would treat the credential itself.

`GET /whoami` runs no model turn and no tool, which makes it the cheapest place to see identity on its own. It returns the four fields `main.py` chooses to expose from the `VerifiedUser`:

```text
subject     the token's `sub` claim: who the caller is
tenant      the token's `tid` claim: which tenant they belong to
issuer_id   the `iss` value on the verified token
scopes      the scopes the verified credential carried
```

The full decoded credential is available to the handler as `user.claims`, and `main.py` deliberately does not return it. Claim *names* are safe to echo; claim *values* are a real person's identity data.

> **On scopes.** `OAuthConfig()` here requires a *verified* caller and nothing more. You can also demand a scope -- `OAuthConfig(scopes={"reports.read"})` answers `403 {"error": "oauth.missing_scope"}` for any verified caller without it. The walkthrough does not, because scopes come from your identity provider and no Diagrid command can add them: a Diagrid login carries `openid profile email offline_access` and nothing else, so requiring one would answer 403 for everybody. [Run Offline Without a Diagrid Project](#run-offline-without-a-diagrid-project) demonstrates the 403 against an issuer that does mint the scope.

### 3. Run the Agent as Yourself

This is the call that exercises both legs: your identity reaches the agent, and the agent carries it onward to the CRM.

```bash
diagrid call invoke post identity-agent.agent/run --id identity-agent --verbose -d '{"task": "How is ACME doing?"}'
```

The payoff is inside the CRM's answer, not in a header echoed back:

```text
Account ACME-1: 3 open opportunities, $120k pipeline.
Served to user=...oidc-user/auth0-...  via agent=...ns/prj-.../identity-agent
```

Two identities in one call. `user` is you; `agent` is the thing that asked on your behalf. The CRM was never told who you are -- it read both identities off the token Diagrid minted for that call.

Note what `account_summary` in `tools.py` does *not* take: a subject argument. It cannot be told who is calling, so it cannot be lied to. That is the difference between this and `my_bookings`, whose caller is a string the agent fills in.

You can watch both hops in the terminal running `diagrid dev run`:

```text
== APP - identity-agent == INFO:root:[IDENTITY] verified caller subject=... issuer=...
== APP - crm-mcp        == INFO:root:account_summary(ACME-1) for user=... via agent=...
```

The agent and the CRM each establish the same caller.

### 4. See It Fail Closed

`diagrid dev run` connects Diagrid to `localhost:8006`, so you can also reach the app directly. Doing so bypasses Diagrid, which means the request arrives with no credential attached at all:

```bash
curl -i http://localhost:8006/whoami
```

```text
HTTP/1.1 401 Unauthorized
cache-control: no-store
content-type: application/json

{"error":"oauth.missing_token"}
```

An authorization verdict is not cached: the response carries `cache-control: no-store`.

Every route answers the same way. `require_auth` defaults to `True` and applies to the whole app, with no per-path exclusion:

```bash
curl -i -X POST http://localhost:8006/agent/run \
  -H "Content-Type: application/json" \
  -d '{"task": "What bookings do I have?"}'
```

An unauthenticated probe would always see the `401`, so this quickstart exposes no health endpoint and `dev-enterprise-identity.yaml` sets `enableAppHealthCheck: false`.

**VS Code REST Client (any OS):** Open [`test.http`](./test.http) and click *Send Request* above either of the two requests that send no credential. Requires the [REST Client](https://marketplace.visualstudio.com/items?itemName=humao.rest-client) extension. The other two requests need a credential: fill in `@token` with the one the offline issuer logs under `200`. These requests reach port 8006 directly, so a token from another issuer is refused `401 oauth.invalid_signature`.

To stop, press CTRL+C in the terminal running `diagrid dev run`.

## Run Offline Without a Diagrid Project

This mode is opt-in, and it is good for two things:

1. **Try the quickstart with no Diagrid project at all** -- no login, no project, no identity provider.
2. **See the `403`**, which the walkthrough above cannot show you. A `403` needs a credential that verifies but lacks a required scope. Here the issuer is yours, so it can mint one deliberately missing a scope. See [On scopes](#2-ask-the-agent-who-you-are) above.

Two limits worth knowing. It shows the **inbound** half only: with no Diagrid project there is no MCP server to reach, so the graph calls the in-process tool and the on-behalf-of leg does not appear. And it is never part of a deployment -- `.dockerignore` keeps `local_identity.py` out of the image, so setting the variable on a container fails to start rather than quietly turning authentication off.

### 1. Start the Local Issuer

Stop the `diagrid dev run` from the previous section first, since both bind port 8006.

```bash
DIAGRID_QUICKSTART_IDENTITY=local APP_PORT=8006 uv run python main.py
```

This generates a throwaway RSA-2048 key for RS256 signing, serves the public half as JWKS on a loopback port the OS picks, and logs three ready-to-paste credentials:

```text
WARNING:root:LOCAL IDENTITY MODE - throwaway keys, never a real deployment
INFO:root:JWKS served at http://127.0.0.1:62751/jwks.json
INFO:root:200 (verified, has agent.invoke):
INFO:root:  eyJhbGciOiJSUzI1NiIsImtpZCI6ImxvY2FsLXF1aWNrc3RhcnQta2V5...
INFO:root:403 (verifies, wrong scope) oauth.missing_scope:
INFO:root:  eyJhbGciOiJSUzI1NiIsImtpZCI6ImxvY2FsLXF1aWNrc3RhcnQta2V5...
INFO:root:401 (expired 5 minutes ago) oauth.expired:
INFO:root:  eyJhbGciOiJSUzI1NiIsImtpZCI6ImxvY2FsLXF1aWNrc3RhcnQta2V5...
INFO:     Uvicorn running on http://0.0.0.0:8006 (Press CTRL+C to quit)
```

The private key lives in this process's memory and the credentials are printed in plain text. Never use this mode in a deployment.

### 2. A Verified Caller (200)

From another terminal, using the credential logged under `200`:

```bash
export TOKEN="<the credential logged under 200>"
curl -i -H "X-Diagrid-User-Token: Bearer $TOKEN" http://localhost:8006/whoami
```

```json
{
  "subject": "alice@example.com",
  "tenant": "local-tenant",
  "issuer_id": "https://local-identity.invalid",
  "scopes": ["agent.invoke"]
}
```

Now run the agent as that caller:

```bash
curl -i -X POST -H "X-Diagrid-User-Token: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"task": "What bookings do I have?"}' \
  http://localhost:8006/agent/run
```

```json
{
  "user": {
    "subject": "alice@example.com",
    "tenant": "local-tenant",
    "issuer_id": "https://local-identity.invalid",
    "scopes": ["agent.invoke"]
  },
  "messages": [
    "What bookings do I have?",
    "Bookings for alice@example.com: Grand Ballroom on March 15th, 9AM-1PM; Rooftop Terrace on March 22nd, 6PM-11PM.",
    "You have two bookings: the Grand Ballroom on March 15th (9AM-1PM) and the Rooftop Terrace on March 22nd (6PM-11PM)."
  ]
}
```

Look at the second message. The tool was asked for `someone@example.com` and answered for `alice@example.com`, because `call_tools` overrode the model's argument with the verified subject. The identity is visible *inside the agent's own conversation*, which is the difference between propagating identity and echoing a header back.

### 3. A Credential Without the Scope (403)

The credential logged under `403` verifies perfectly. It is signed by the same issuer, it has not expired, and its subject is `bob@example.com`. It simply carries `reports.read` instead of `agent.invoke`:

```bash
export TOKEN="<the credential logged under 403>"
curl -i -H "X-Diagrid-User-Token: Bearer $TOKEN" http://localhost:8006/whoami
```

```text
HTTP/1.1 403 Forbidden

{"error":"oauth.missing_scope"}
```

`403`, not `401`, and the distinction is deliberate: authentication succeeded and authorization failed. The middleware knows exactly who `bob@example.com` is and is refusing him anyway.

### 4. An Expired Credential (401)

The credential logged under `401` is the `200` credential, five minutes stale. The verifier allows 120 seconds of clock skew, so anything younger than that still returns `200`:

```bash
export TOKEN="<the credential logged under 401>"
curl -i -H "X-Diagrid-User-Token: Bearer $TOKEN" http://localhost:8006/whoami
```

```text
HTTP/1.1 401 Unauthorized

{"error":"oauth.expired"}
```

## How It Works

The credential the app verifies is **not** the one the caller sent. Diagrid verifies the caller's identity-provider token and passes a Diagrid-signed identity to the app in `X-Diagrid-User-Token`. Your application never sees the original token and never talks to your identity provider.

That is what makes the app's configuration so small. `OAuthConfig()` names a policy and nothing else -- here, "a verified caller is required". The issuer, audience and JWKS URI are read from Diagrid at first use, so changing identity providers changes nothing in the app.

The middleware then does five things in order, and stops at the first failure:

1. No `X-Diagrid-User-Token` header, or an empty one: `401 oauth.missing_token`
2. The credential is not a well-formed JWT: `401 oauth.decode_error`
3. Signature or claims fail against the discovered JWKS: `401`, with a code naming the reason, such as `oauth.expired`
4. The verified scopes do not include every required scope: `403 oauth.missing_scope`
5. Otherwise it builds a `VerifiedUser` and attaches it to the request, where `verified_user(request)` reads it

Only after step 5 does any of this repository's code run. Both handlers in `main.py` call `verified_user(request)` and can treat the result as trustworthy, because an untrustworthy request never reached them.

Inside the graph, identity is deliberately ordinary. `POST /agent/run` passes the verified subject as `config={"configurable": {"user_subject": user.subject}}`, and the `tools` node reads it from there. Nothing about the graph is Diagrid-specific, which is the point: the same graph runs unchanged off Diagrid, just without a verified caller to run it for.

## Files

| File | Purpose |
|------|---------|
| `main.py` | The FastAPI app, the two-line middleware install, the LangGraph graph, `GET /whoami` and `POST /agent/run` |
| `tools.py` | Both tools: `my_bookings(subject)` runs in-process, `account_summary(account_id)` goes out through Diagrid's MCP proxy and carries the caller with it |
| `crm_server.py` | The stand-in CRM behind MCP. Its one tool reports the user and the agent it was called for |
| `resources/` | `crm-mcp.yaml` registers the CRM with the SPIFFE JWT auth profile. On-behalf-of also needs the access policy to require a user, which step 3 sets with `diagrid mcpserver access` |
| `fake_model.py` | The deterministic canned model, so the quickstart needs no API key |
| `local_identity.py` | The opt-in throwaway issuer used by the offline section and by `test_identity.py`. Never part of a deployment |
| `dev-enterprise-identity.yaml` | The `diagrid dev run` file: `identity-agent` on port 8006, `crm-mcp` on 8007 |
| `test_identity.py` | The offline tests: `401`, `403`, `200`, and the verified subject reaching the tool. `uv run --with pytest pytest` |
| `test.http` | The same four requests, for the VS Code REST Client. Its credential-bearing pair needs the offline issuer |
