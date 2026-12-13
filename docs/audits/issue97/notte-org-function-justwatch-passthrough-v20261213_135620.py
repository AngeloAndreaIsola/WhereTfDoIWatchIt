"""JustWatch GraphQL passthrough (organization re-creation of legacy 09303f5b).

Faithful minimal equivalent of the legacy Personal function
`09303f5b-32b0-4fc3-8ae9-332838cbc53b` (v20261201_085723). It opens a browser
session, navigates to the JustWatch GraphQL endpoint, issues a same-origin
`fetch` POST with the caller's `query`/`variables`, and returns the raw
`{status, body, headers}` without parsing or transformation.

No LLM calls, no retry loop, no embedded credentials.
"""

import json

from notte_sdk import NotteClient

GRAPHQL_URL = "https://apis.justwatch.com/graphql"


def run(query: str = "", variables: dict | None = None):
    """Passthrough a GraphQL query to JustWatch and return the raw response.

    Args:
        query: The GraphQL query string to send.
        variables: Optional GraphQL variables object.

    Returns:
        dict with `status` (int), `body` (str, raw response text) and
        `headers` (dict of response headers).
    """
    payload = {"query": query, "variables": variables if variables is not None else {}}
    body_literal = json.dumps(json.dumps(payload))
    url_literal = json.dumps(GRAPHQL_URL)

    script = (
        "(async () => {\n"
        f"  const res = await fetch({url_literal}, {{\n"
        "    method: 'POST',\n"
        "    headers: { 'content-type': 'application/json' },\n"
        f"    body: {body_literal},\n"
        "  });\n"
        "  const body = await res.text();\n"
        "  const headers = {};\n"
        "  res.headers.forEach((value, key) => { headers[key] = value; });\n"
        "  return JSON.stringify({ status: res.status, body: body, headers: headers });\n"
        "})()"
    )

    client = NotteClient()
    with client.Session(proxies=True, solve_captchas=True) as session:
        session.execute(type="goto", url=GRAPHQL_URL)
        raw = session.evaluate_js(script)

    return json.loads(raw)
