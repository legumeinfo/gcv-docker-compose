"""Build the portal's runtime config from the instance env files resolved by Compose."""

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ENDPOINTS = {
    "genes": ("POST", "/genes"),
    "chromosome": ("GRPC", "/chromosome/grpc-web"),
    "microSearch": ("GRPC", "/micro-synteny-search/grpc-web"),
    "blocks": ("GRPC", "/macro-synteny-blocks/grpc-web"),
    "search": ("GRPC", "/search/grpc-web"),
    "region": ("GRPC", "/chromosome-region/grpc-web"),
}


def source_config(source_id, env, portal_domain, template):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", source_id) or source_id in {
        "constructor",
        "prototype",
        "all",
        "gcv-federation",
        "gcv-proxy",
    }:
        raise ValueError(f"{source_id}: use a unique URL-friendly instance name")
    base = env.get("GCV_PUBLIC_API") or env.get("MICROSERVICES_PATH", "")
    url = urlsplit(base)
    if url.scheme or url.netloc:
        if (
            url.scheme not in {"https", "http"}
            or not url.hostname
            or url.username
            or url.password
        ):
            raise ValueError(f"{source_id}: invalid public API URL")
    elif (
        not base.startswith("/")
        or base.startswith("//")
        or (not env.get("GCV_PUBLIC_API") and env.get("DOMAIN") != portal_domain)
    ):
        raise ValueError(
            f"{source_id}: set GCV_PUBLIC_API to its browser-visible API URL "
            f"or use a unique API path on {portal_domain}"
        )
    if (
        url.query
        or url.fragment
        or base.endswith("/")
        or any(c.isspace() for c in base)
    ):
        raise ValueError(
            f"{source_id}: expected an API base without a query, fragment or trailing slash"
        )
    server = {
        "id": source_id,
        "name": env.get("GCV_SOURCE_NAME") or source_id,
        "organisms": [
            s.strip() for s in env.get("GCV_ORGANISMS", "").split(",") if s.strip()
        ],
    }
    for key in ("geneLinks", "regionLinks", "familyTreeLink"):
        if key in template:
            server[key] = template[key]
    for key, (method, suffix) in ENDPOINTS.items():
        server[key] = {"type": method, "url": base + suffix}
    return server


def configure(base, sources, portal_domain):
    config = copy.deepcopy(base)
    servers = []
    endpoints = set()
    for source_id, env in sources:
        profiles = env.get("COMPOSE_PROFILES", "").split(",")
        if not {"all", "services"}.intersection(profiles):
            continue
        server = source_config(source_id, env, portal_domain, base["servers"][0])
        endpoint = server["search"]["url"]
        if endpoint in endpoints:
            raise ValueError(f"{source_id}: another source already uses {endpoint}")
        endpoints.add(endpoint)
        servers.append(server)
    if not servers:
        raise ValueError(
            "configure at least one services or all profile in instances/*.env"
        )
    config["servers"] = servers
    config["dashboard"]["examples"] = []
    config["miscellaneous"]["searchHelpText"] = (
        "Search all datasets by gene or genomic region. "
        "Enter a configured organism name to select the datasets that cover it."
    )
    return config


def main():
    # Let Compose resolve quoting, interpolation and shell overrides exactly as on startup.
    def environment(env_file, project):
        output = subprocess.check_output(
            [
                "docker",
                "compose",
                "-p",
                project,
                "--env-file",
                str(env_file),
                "-f",
                "federation/compose.yml",
                "config",
                "--environment",
            ],
            cwd=ROOT,
            text=True,
        )
        return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)

    domain = environment(".env", "gcv-federation").get("DOMAIN", "localhost")
    sources = [
        (p.stem, environment(p, p.stem))
        for p in sorted((ROOT / "instances").glob("*.env"))
    ]
    config = configure(
        json.loads((ROOT / "config/config.json").read_text()), sources, domain
    )
    directory = ROOT / "federation/generated"
    directory.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as f:
        try:
            json.dump(config, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fchmod(f.fileno(), 0o644)
            os.replace(f.name, directory / "config.json")
        finally:
            Path(f.name).unlink(missing_ok=True)
    print("Portal datasets: " + ", ".join(s["name"] for s in config["servers"]))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"gcvctl: {exc}")
