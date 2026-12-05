"""Build the portal's runtime config from the backend inventory."""

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from urllib.error import URLError

if __package__:
    from . import inventory
else:
    import inventory

ROOT = Path(__file__).resolve().parents[1]
DATASETS = json.loads((ROOT / "federation/datasets.json").read_text())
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
        "gcv-federation-portal",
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
    }
    dataset = env.get("GCV_DATASET") or source_id
    entry = DATASETS.get(dataset.replace("_", "-"), {})
    if env.get("GCV_DATASET") and not entry:
        raise ValueError(f"{source_id}: unknown GCV_DATASET {dataset!r}")
    server["familyBase"] = (
        env.get("GCV_FAMILY_BASE") or entry.get("familyBase") or f"source:{source_id}"
    )
    for key, variable in {
        "geneLinks": "GCV_GENE_LINKS",
        "regionLinks": "GCV_REGION_LINKS",
        "familyTreeLink": "GCV_FAMILY_TREE_LINK",
    }.items():
        override = env.get(variable)
        if override:
            server[key] = {"type": "GET", "url": override}
        elif override is None and key in template:
            server[key] = template[key]
    for key, (method, suffix) in ENDPOINTS.items():
        server[key] = {"type": method, "url": base + suffix}
    return server


def configure(base, sources, portal_domain):
    config = copy.deepcopy(base)
    servers = []
    lis = None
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
        if (env.get("GCV_DATASET") or source_id) == "lis":
            lis = source_id
    if not servers:
        raise ValueError(
            "configure at least one backend in instances.yaml"
        )
    config["servers"] = servers
    # The bundled example links use the LIS matrix key and pin comparisons to LIS.
    if "examples" in config.get("dashboard", {}):
        examples = config["dashboard"]["examples"]

        def lis_link(example):
            example = example.replace("gene;lis=", f"gene;{lis}=")
            return re.sub(r"([?&]sources=)lis(?=[&'\"#]|$)", rf"\g<1>{lis}", example)

        config["dashboard"]["examples"] = [
            lis_link(example) if lis else example
            for example in examples
            if lis or "gene;lis=" not in example
        ]
    return config


def verify_source(origin, server, entry):
    request = Request(
        urljoin(origin, server["genes"]["url"]),
        data=json.dumps({"genes": [entry["gene"]]}).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "GCV-Portal-Verify",
        },
    )
    with urlopen(request, timeout=20) as response:
        genes = json.load(response)["genes"]
    if not any(
        g["name"] == entry["gene"] and g["family"] == entry["family"] for g in genes
    ):
        raise ValueError(f"expected {entry['gene']} in {entry['family']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--verify", metavar="ORIGIN")
    action.add_argument(
        "--output", type=Path, default=ROOT / "federation/generated/config.json"
    )
    args = parser.parse_args()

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
    if inventory.use_inventory():
        sources = [
            (name, {**env, "DOMAIN": domain}) for name, env in inventory.load().items()
        ]
    else:
        sources = [
            (p.stem, environment(p, p.stem))
            for p in sorted((ROOT / "instances").glob("*.env"))
        ]
    config = configure(
        json.loads((ROOT / "config/config.json").read_text()), sources, domain
    )
    if args.verify:
        failures = []
        settings = dict(sources)
        for server in config["servers"]:
            source = server["id"]
            dataset = settings[source].get("GCV_DATASET") or source
            entry = DATASETS.get(dataset.replace("_", "-"))
            if entry is None:
                failures.append(f"{source}: no reference gene configured")
                continue
            try:
                verify_source(args.verify, server, entry)
                print(f"{source}: verified")
            except (URLError, TimeoutError, KeyError, ValueError) as error:
                failures.append(f"{source}: {error}")
        if failures:
            raise ValueError("\n".join(failures))
        return
    directory = args.output.parent
    directory.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as f:
        try:
            json.dump(config, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fchmod(f.fileno(), 0o644)
            os.replace(f.name, args.output)
        finally:
            Path(f.name).unlink(missing_ok=True)
    print("Portal datasets: " + ", ".join(s["name"] for s in config["servers"]))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"gcvctl: {exc}")
