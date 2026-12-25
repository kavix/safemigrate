"""Export the SafeMigrate OpenAPI schema for UI and WebMCP clients."""

from __future__ import annotations

import json
from pathlib import Path

from carrer_agent.api.app import create_app


def main() -> None:
    schema = create_app(mount_a2a=False).openapi()
    target = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"
    target.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
