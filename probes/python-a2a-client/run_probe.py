# Copyright 2026 Ravi Kiran Kadaboina
# Licensed under the Apache License, Version 2.0.

"""Run the SDK-neutral client cases (../client-cases.json) against the
Python a2a-sdk client.

Each case's AgentCard goes to ``ClientFactory.create``; when a client is
created, it sends one message through an in-memory httpx transport that
records the request and answers like an agent would. Nothing leaves the
process. The result says which binding, URL and tenant the client used,
and whether that matches A2A 1.0 §8.3.2.

    python run_probe.py [--json OUT.json] [--markdown OUT.md]

Exit code: 0 when every case with a spec verdict matched, 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import json
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.types import AgentCard, Message, Part, Role, SendMessageRequest
from google.protobuf.json_format import ParseDict

CASES = Path(__file__).resolve().parents[1] / "client-cases.json"
SDK = "a2a-sdk (Python)"


def _card(case: dict[str, Any]) -> AgentCard:
    interfaces = []
    for entry in case["interfaces"]:
        interface = {"url": entry["url"], "protocolBinding": entry["binding"]}
        if "version" in entry:
            interface["protocolVersion"] = entry["version"]
        if "tenant" in entry:
            interface["tenant"] = entry["tenant"]
        interfaces.append(interface)
    card = {
        "name": f"client case {case['id']}",
        "description": case["title"],
        "version": "1.0.0",
        "supportedInterfaces": interfaces,
        "capabilities": {"streaming": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [{"id": "echo", "name": "Echo", "description": "Echo.", "tags": ["echo"]}],
    }
    return ParseDict(card, AgentCard(), ignore_unknown_fields=True)


_REPLY = {"messageId": "reply", "role": "ROLE_AGENT", "parts": [{"text": "ok"}]}


class Recorder:
    """An httpx transport that records each request and answers it."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        try:
            body = json.loads(request.content or b"{}")
        except json.JSONDecodeError:
            body = {}
        if isinstance(body, dict) and body.get("jsonrpc") == "2.0":
            reply = {"jsonrpc": "2.0", "id": body.get("id"), "result": {"message": _REPLY}}
        else:
            reply = {"message": _REPLY}
        return httpx.Response(200, json=reply, headers={"content-type": "application/json"})


def _observed(request: httpx.Request, interfaces: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        body = json.loads(request.content or b"{}")
    except json.JSONDecodeError:
        body = {}
    url = str(request.url)
    if isinstance(body, dict) and body.get("jsonrpc") == "2.0":
        binding = "JSONRPC"
        tenant = (body.get("params") or {}).get("tenant")
        base = url
    else:
        binding = "HTTP+JSON"
        tenant = body.get("tenant") if isinstance(body, dict) else None
        path = urlsplit(url).path
        base = url[: url.index("/message:")] if "/message:" in url else url
        # A tenant may travel as a path segment: {base}/{tenant}/message:send.
        for entry in interfaces:
            prefix = urlsplit(entry["url"]).path.rstrip("/")
            rest = path[len(prefix) :] if path.startswith(prefix) else ""
            parts = [p for p in rest.split("/") if p]
            if len(parts) == 2 and parts[1].startswith("message:"):
                if tenant is None or tenant == parts[0]:
                    tenant = parts[0]
                    base = url[: url.index("/" + parts[0] + "/message:")]
    return {
        "outcome": "created",
        "binding": binding,
        "url": base.rstrip("/"),
        "tenant": tenant or None,
        "a2aVersion": request.headers.get("A2A-Version"),
    }


async def run_case(case: dict[str, Any]) -> dict[str, Any]:
    recorder = Recorder()
    http = httpx.AsyncClient(transport=httpx.MockTransport(recorder.handle))
    config = ClientConfig(streaming=False, httpx_client=http)
    if case.get("clientBindings"):
        config.supported_protocol_bindings = list(case["clientBindings"])
    try:
        client = ClientFactory(config).create(_card(case))
    except Exception as exc:  # noqa: BLE001 - any refusal is the observation
        await http.aclose()
        return {"outcome": "refused", "error": f"{type(exc).__name__}: {exc}"}
    message = Message(
        message_id=uuid.uuid4().hex, role=Role.ROLE_USER, parts=[Part(text="client probe")]
    )
    try:
        async for _ in client.send_message(SendMessageRequest(message=message)):
            break
    except Exception as exc:  # noqa: BLE001
        if not recorder.requests:
            await http.aclose()
            return {"outcome": "error", "error": f"{type(exc).__name__}: {exc}"}
    await http.aclose()
    if not recorder.requests:
        return {"outcome": "error", "error": "the client sent no request"}
    return _observed(recorder.requests[0], case["interfaces"])


def verdict(case: dict[str, Any], observed: dict[str, Any]) -> tuple[str, list[str]]:
    """("match" | "differs" | "observed", differences)."""
    if case.get("observe"):
        return "observed", []
    expect = case["expect"]
    diffs = []
    for key, want in expect.items():
        got = observed.get(key)
        if key == "url" and isinstance(got, str):
            got = got.rstrip("/")
            want = want.rstrip("/")
        if got != want:
            diffs.append(f"{key}: expected {want!r}, got {got!r}")
    return ("match" if not diffs else "differs"), diffs


def _describe(observed: dict[str, Any]) -> str:
    if observed["outcome"] != "created":
        return f"{observed['outcome']} ({observed.get('error', '')})"
    tenant = f", tenant {observed['tenant']}" if observed.get("tenant") else ""
    return f"{observed['binding']} {observed['url']}{tenant}"


def markdown(results: list[dict[str, Any]], version: str) -> str:
    matched = sum(r["verdict"] == "match" for r in results)
    judged = sum(r["verdict"] != "observed" for r in results)
    lines = [
        f"### {SDK} {version}: {matched}/{judged} cases follow §8.3.2",
        "",
        "| Case | Rule | Title | Client did | Verdict |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        mark = {"match": "✅", "differs": "❌", "observed": "ℹ️"}[r["verdict"]]
        detail = "; ".join(r["differences"])
        did = _describe(r["observed"]).replace("|", "\\|")
        lines.append(f"| {r['id']} | {r['rule']} | {r['title']} | {did} | {mark} {detail} |")
    return "\n".join(lines) + "\n"


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path)
    parser.add_argument("--markdown", type=Path)
    args = parser.parse_args(argv)
    version = importlib.metadata.version("a2a-sdk")
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    results = []
    for case in cases:
        observed = await run_case(case)
        state, diffs = verdict(case, observed)
        results.append(
            {
                "id": case["id"],
                "rule": case["rule"],
                "title": case["title"],
                "observed": observed,
                "verdict": state,
                "differences": diffs,
            }
        )
    report = {"sdk": SDK, "version": version, "results": results}
    if args.json:
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    text = markdown(results, version)
    if args.markdown:
        args.markdown.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 1 if any(r["verdict"] == "differs" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
