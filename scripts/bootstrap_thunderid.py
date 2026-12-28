"""Register SafeMigrate resource servers, roles, and agents in local ThunderID."""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import secrets
import sys
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / ".env"
BOOTSTRAP_ENV = ROOT / ".thunderid" / "bootstrap.env"
CONSOLE_APP_ID = "01900000-0000-7000-8000-000000000060"
DEFAULT_OU_ID = "01900000-0000-7000-8000-000000000001"
TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"

RESOURCE_SERVERS = [
    {
        "name": "SafeMigrate API",
        "identifier": "http://localhost:8000",
        "description": "SafeMigrate FastAPI verification gateway",
        "permissions": {
            "verify": ["read", "write"],
            "agent": ["access"],
        },
    },
    {
        "name": "SafeMigrate Agency A2A",
        "identifier": "http://localhost:8001",
        "description": "Agency vacancy A2A oracle",
        "permissions": {"agency": ["verify"]},
    },
    {
        "name": "SafeMigrate Coordinator A2A",
        "identifier": "http://localhost:8002",
        "description": "SafeMigrate coordinator A2A server",
        "permissions": {"agent": ["access"]},
    },
    {
        "name": "SafeMigrate Flight A2A",
        "identifier": "http://localhost:8003",
        "description": "Flight-ticket verification A2A server",
        "permissions": {"flights": ["verify"]},
    },
]

ROLES = [
    {
        "name": "SafeMigrate Coordinator",
        "description": "Coordinator scopes for API, agency, and flight delegation",
        "grants": {
            "http://localhost:8000": ["verify:read", "verify:write", "agent:access"],
            "http://localhost:8001": ["agency:verify"],
            "http://localhost:8002": ["agent:access"],
            "http://localhost:8003": ["flights:verify"],
        },
        "agents": ["safemigrate_checker"],
    },
    {
        "name": "SafeMigrate Agency Verifier",
        "description": "Agency A2A verification scope",
        "grants": {"http://localhost:8001": ["agency:verify"]},
        "agents": ["agency_vacancy_agent"],
    },
    {
        "name": "SafeMigrate Flight Verifier",
        "description": "Flight A2A verification scope",
        "grants": {"http://localhost:8003": ["flights:verify"]},
        "agents": ["flight_ticket_agent"],
    },
    {
        "name": "SafeMigrate Telegram Client",
        "description": "Telegram bot access to the coordinator A2A server",
        "grants": {"http://localhost:8002": ["agent:access"]},
        "agents": ["safemigrate_telegram"],
    },
    {
        "name": "SafeMigrate API Verifier",
        "description": "Deterministic verification API scopes",
        "grants": {"http://localhost:8000": ["verify:read", "verify:write", "agent:access"]},
        "agents": ["safemigrate_api"],
    },
    {
        "name": "SafeMigrate Worker",
        "description": "Signed-in worker access to chat, checks, booking, and official facts",
        "grants": {"http://localhost:8000": ["verify:read", "agent:access"]},
        "agents": [],
    },
]

AGENTS = [
    {
        "name": "safemigrate_checker",
        "env_prefix": "SAFEMIGRATE_CHECKER",
        "function": "orchestrator",
        "grants": ["client_credentials", TOKEN_EXCHANGE],
    },
    {
        "name": "agency_vacancy_agent",
        "env_prefix": "AGENCY_VACANCY_AGENT",
        "function": "sub-agent",
        "grants": ["client_credentials", TOKEN_EXCHANGE],
    },
    {
        "name": "flight_ticket_agent",
        "env_prefix": "FLIGHT_TICKET_AGENT",
        "function": "sub-agent",
        "grants": ["client_credentials", TOKEN_EXCHANGE],
    },
    {
        "name": "safemigrate_telegram",
        "env_prefix": "SAFEMIGRATE_TELEGRAM",
        "function": "assistant",
        "grants": ["client_credentials"],
    },
    {
        "name": "safemigrate_api",
        "env_prefix": "SAFEMIGRATE_API",
        "function": "task-automation",
        "grants": ["client_credentials"],
    },
]


def _load_kv_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _admin_credentials() -> tuple[str, str]:
    file_vals = _load_kv_file(BOOTSTRAP_ENV)
    username = os.getenv("THUNDERID_ADMIN_USERNAME") or file_vals.get("THUNDERID_ADMIN_USERNAME") or "admin"
    password = os.getenv("THUNDERID_ADMIN_PASSWORD") or file_vals.get("THUNDERID_ADMIN_PASSWORD") or ""
    if not password:
        raise SystemExit(
            "ThunderID admin password is missing. Set THUNDERID_ADMIN_PASSWORD or .thunderid/bootstrap.env."
        )
    return username, password


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


class ThunderIDAdmin:
    """Minimal ThunderID management client used by the bootstrap script."""

    def __init__(self, base_url: str, verify_ssl: bool) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(verify=verify_ssl, timeout=20.0, follow_redirects=False)
        self.token = ""

    def close(self) -> None:
        self.client.close()

    def authenticate(self, username: str, password: str) -> None:
        verifier = _b64url(secrets.token_bytes(32))
        challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
        authorize = self.client.get(
            f"{self.base_url}/oauth2/authorize",
            params={
                "response_type": "code",
                "client_id": "CONSOLE",
                "redirect_uri": f"{self.base_url}/console",
                "scope": "openid profile system",
                "resource": f"{self.base_url}/mcp",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": secrets.token_hex(8),
            },
        )
        location = authorize.headers.get("location") or ""
        execution_id = parse_qs(urlparse(location).query).get("executionId", [""])[0]
        if not execution_id:
            raise RuntimeError("ThunderID authorize did not return a login execution ID.")

        started = self.client.post(f"{self.base_url}/flow/execute", json={"executionId": execution_id})
        started.raise_for_status()
        challenge_token = started.json().get("challengeToken")
        finished = self.client.post(
            f"{self.base_url}/flow/execute",
            json={
                "executionId": execution_id,
                "challengeToken": challenge_token,
                "action": "action_001",
                "inputs": {"username": username, "password": password},
            },
        )
        finished.raise_for_status()
        assertion = finished.json().get("assertion")
        if not assertion:
            raise RuntimeError("ThunderID admin login did not return a system assertion.")
        self.token = assertion

    def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}) or {})
        headers["Authorization"] = f"Bearer {self.token}"
        response = self.client.request(method, f"{self.base_url}{path}", headers=headers, **kwargs)
        return response

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise RuntimeError(f"{method} {path} failed: {response.status_code} {response.text}")
        if not response.content:
            return {}
        return response.json()

    def list_all(self, path: str, key: str) -> list[dict[str, Any]]:
        payload = self.json("GET", path, params={"limit": 100})
        items = payload.get(key) or []
        return list(items)


def _find(items: list[dict[str, Any]], field: str, value: str) -> Optional[dict[str, Any]]:
    for item in items:
        if str(item.get(field, "")) == value:
            return item
    return None


def _ensure_resource_server(admin: ThunderIDAdmin, spec: dict[str, Any], ou_id: str) -> str:
    existing = _find(admin.list_all("/resource-servers", "resourceServers"), "identifier", spec["identifier"])
    if existing:
        rs_id = str(existing["id"])
    else:
        created = admin.json(
            "POST",
            "/resource-servers",
            json={
                "name": spec["name"],
                "description": spec["description"],
                "identifier": spec["identifier"],
                "ouId": ou_id,
                "delimiter": ":",
                "type": "API",
            },
        )
        rs_id = str(created["id"])

    resources = admin.list_all(f"/resource-servers/{rs_id}/resources", "resources")
    for handle, actions in spec["permissions"].items():
        resource = _find(resources, "handle", handle)
        if resource is None:
            resource = admin.json(
                "POST",
                f"/resource-servers/{rs_id}/resources",
                json={"name": handle.title(), "handle": handle},
            )
        resource_id = str(resource["id"])
        existing_actions = admin.list_all(
            f"/resource-servers/{rs_id}/resources/{resource_id}/actions",
            "actions",
        )
        for action in actions:
            if _find(existing_actions, "handle", action) is None:
                admin.json(
                    "POST",
                    f"/resource-servers/{rs_id}/resources/{resource_id}/actions",
                    json={"name": action.title(), "handle": action},
                )
    return rs_id


def _oauth_config(agent: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "oauth2",
        "config": {
            "grantTypes": agent["grants"],
            "tokenEndpointAuthMethod": "client_secret_basic",
        },
    }


def _extract_credentials(payload: dict[str, Any]) -> tuple[str, str]:
    inbound = payload.get("inboundAuthConfig") or []
    config = {}
    if inbound:
        config = inbound[0].get("config") or inbound[0]
    client_id = str(config.get("clientId") or payload.get("clientId") or "")
    client_secret = str(config.get("clientSecret") or payload.get("clientSecret") or "")
    return client_id, client_secret


def _ensure_agent(
    admin: ThunderIDAdmin,
    spec: dict[str, Any],
    ou_id: str,
    existing_env: dict[str, str],
) -> tuple[str, str, str]:
    existing = _find(admin.list_all("/agents", "agents"), "name", spec["name"])
    prefix = spec["env_prefix"]
    env_id = existing_env.get(f"THUNDERID_{prefix}_CLIENT_ID", "")
    env_secret = existing_env.get(f"THUNDERID_{prefix}_CLIENT_SECRET", "")

    if existing is None:
        created = admin.json(
            "POST",
            "/agents",
            json={
                "name": spec["name"],
                "type": "default",
                "ouId": ou_id,
                "attributes": {"function": spec["function"], "modelProvider": "gemini"},
                "inboundAuthConfig": [_oauth_config(spec)],
            },
        )
        client_id, client_secret = _extract_credentials(created)
        if not client_id or not client_secret:
            raise RuntimeError(f"ThunderID did not return credentials for {spec['name']}.")
        return str(created["id"]), client_id, client_secret

    agent_id = str(existing["id"])
    if env_id and env_secret:
        return agent_id, env_id, env_secret

    detail = admin.json("GET", f"/agents/{agent_id}")
    inbound = detail.get("inboundAuthConfig") or [_oauth_config(spec)]
    new_secret = secrets.token_urlsafe(32)
    if inbound and isinstance(inbound[0], dict):
        config = dict(inbound[0].get("config") or {})
        config["clientSecret"] = new_secret
        config["grantTypes"] = spec["grants"]
        config["tokenEndpointAuthMethod"] = "client_secret_basic"
        inbound = [{"type": "oauth2", "config": config}]
    updated = admin.json(
        "PUT",
        f"/agents/{agent_id}",
        json={"inboundAuthConfig": inbound},
    )
    client_id, client_secret = _extract_credentials(updated)
    client_id = client_id or env_id or str((detail.get("inboundAuthConfig") or [{}])[0].get("config", {}).get("clientId") or "")
    client_secret = client_secret or new_secret
    if not client_id or not client_secret:
        raise RuntimeError(f"Could not recover credentials for existing agent {spec['name']}.")
    return agent_id, client_id, client_secret


def _ensure_role(
    admin: ThunderIDAdmin,
    spec: dict[str, Any],
    ou_id: str,
    rs_ids: dict[str, str],
    agent_ids: dict[str, str],
) -> None:
    existing = _find(admin.list_all("/roles", "roles"), "name", spec["name"])
    permissions = [
        {"resourceServerId": rs_ids[identifier], "permissions": scopes}
        for identifier, scopes in spec["grants"].items()
    ]
    if existing is None:
        created = admin.json(
            "POST",
            "/roles",
            json={
                "name": spec["name"],
                "description": spec["description"],
                "ouId": ou_id,
                "permissions": permissions,
            },
        )
        role_id = str(created["id"])
    else:
        role_id = str(existing["id"])

    assignments = [{"id": agent_ids[name], "type": "agent"} for name in spec["agents"] if name in agent_ids]
    if not assignments:
        return
    response = admin.request(
        "POST",
        f"/roles/{role_id}/assignments/add",
        json={"assignments": assignments},
    )
    if response.status_code not in (200, 201, 204, 409):
        raise RuntimeError(
            f"Failed to assign role {spec['name']}: {response.status_code} {response.text}"
        )


def _upsert_env(path: Path, updates: dict[str, str]) -> None:
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen: set[str] = set()
    new_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        new_lines.append(line)
    missing = [key for key in updates if key not in seen]
    if missing:
        if new_lines and new_lines[-1] != "":
            new_lines.append("")
        new_lines.append("# ThunderID agent credentials issued by scripts/bootstrap_thunderid.py")
        for key in missing:
            new_lines.append(f"{key}={updates[key]}")
    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap SafeMigrate ThunderID clients and scopes.")
    parser.add_argument("--base-url", default=os.getenv("THUNDERID_BASE_URL", "https://localhost:8090"))
    parser.add_argument(
        "--verify-ssl",
        action="store_true",
        default=os.getenv("THUNDERID_VERIFY_SSL", "false").strip().lower() in ("1", "true", "yes"),
    )
    args = parser.parse_args()

    username, password = _admin_credentials()
    admin = ThunderIDAdmin(args.base_url, verify_ssl=args.verify_ssl)
    try:
        admin.authenticate(username, password)
        ou_payload = admin.json("GET", "/organization-units")
        ou_id = DEFAULT_OU_ID
        units = ou_payload.get("organizationUnits") or []
        if units:
            ou_id = str(units[0]["id"])

        rs_ids = {
            spec["identifier"]: _ensure_resource_server(admin, spec, ou_id) for spec in RESOURCE_SERVERS
        }

        existing_env = _load_kv_file(ENV_PATH)
        agent_ids: dict[str, str] = {}
        env_updates = {
            "THUNDERID_ENABLED": "true",
            "THUNDERID_BASE_URL": args.base_url.rstrip("/"),
            "THUNDERID_VERIFY_SSL": "true" if args.verify_ssl else "false",
            "THUNDERID_API_AUDIENCE": "http://localhost:8000",
            "THUNDERID_AGENCY_AUDIENCE": "http://localhost:8001",
            "THUNDERID_COORDINATOR_AUDIENCE": "http://localhost:8002",
            "THUNDERID_FLIGHT_AUDIENCE": "http://localhost:8003",
        }
        for spec in AGENTS:
            agent_id, client_id, client_secret = _ensure_agent(admin, spec, ou_id, existing_env)
            agent_ids[spec["name"]] = agent_id
            env_updates[f"THUNDERID_{spec['env_prefix']}_CLIENT_ID"] = client_id
            env_updates[f"THUNDERID_{spec['env_prefix']}_CLIENT_SECRET"] = client_secret

        for spec in ROLES:
            _ensure_role(admin, spec, ou_id, rs_ids, agent_ids)

        if not ENV_PATH.exists() and (ROOT / ".env.example").exists():
            ENV_PATH.write_text((ROOT / ".env.example").read_text(encoding="utf-8"), encoding="utf-8")
        _upsert_env(ENV_PATH, env_updates)
        print("ThunderID bootstrap complete. Client credentials were written to .env.")
        print("Registered agents:", ", ".join(agent_ids))
    finally:
        admin.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        print(f"ThunderID bootstrap failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
