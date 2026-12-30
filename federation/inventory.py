"""Read the managed backend inventory and run Compose with its derived settings."""

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESERVED = {
    "all",
    "constructor",
    "prototype",
    "gcv-federation",
    "gcv-federation-portal",
    "gcv-proxy",
    "redis",
    "postgres",
}
# A GitHub release asset; GitHub records each asset's SHA-256.
RELEASE_ASSET = re.compile(
    r"https://github\.com/(?P<repo>[^/]+/[^/]+)"
    r"/releases/download/(?P<tag>[^/]+)/(?P<asset>[^/?#]+)"
)
# Compose commands that create containers, and so pass RDB_SHA256 to the fetch.
CREATING = {"up", "create", "run"}


def inventory_path():
    return ROOT / os.environ.get("GCV_INSTANCES_FILE", "instances.yaml")


def fields(value, allowed, location):
    if not isinstance(value, dict):
        raise ValueError(f"{location}: expected a mapping")
    for key in value:
        if key not in allowed:
            raise ValueError(f"{location}: unknown field {key!r}")
    return value


def instance_settings(name, settings):
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)
        or name in RESERVED
    ):
        raise ValueError(
            f"{name!r}: expected a unique, non-reserved lowercase hyphenated instance ID"
        )
    text_fields = {
        "name": "GCV_SOURCE_NAME",
        "familyBase": "GCV_FAMILY_BASE",
        "publicApi": "GCV_PUBLIC_API",
        "geneLinks": "GCV_GENE_LINKS",
        "regionLinks": "GCV_REGION_LINKS",
        "familyTreeLink": "GCV_FAMILY_TREE_LINK",
    }
    fields(settings, {*text_fields, "redis"}, name)
    env = {
        "COMPOSE_PROJECT_NAME": name,
        "COMPOSE_PROFILES": "services",
        "MICROSERVICES_PATH": f"/api/{name}",
        "REDIS_DATA_DIR": f"./data/{name}",
        "INITDB_DIR": f"./data/{name}/docker-entrypoint-initdb.d",
    }
    for field, variable in text_fields.items():
        if field in settings:
            value = settings[field]
            if not isinstance(value, str) or (
                not value.strip()
                and field not in {"geneLinks", "regionLinks", "familyTreeLink"}
            ):
                raise ValueError(f"{name}.{field}: expected a string")
            env[variable] = value
    redis = fields(
        settings.get("redis", {}),
        {"url", "sha256", "requireExisting", "startPeriod"},
        f"{name}.redis",
    )
    url = redis.get("url", "")
    sha = redis.get("sha256", "")
    existing = redis.get("requireExisting", False)
    if not isinstance(url, str) or (url and not re.fullmatch(r"https?://[^\s]+", url)):
        raise ValueError(f"{name}.redis.url: expected an HTTP(S) snapshot URL")
    if not isinstance(sha, str) or (
        sha and (not url or not re.fullmatch(r"[a-f0-9]{64}", sha))
    ):
        raise ValueError(
            f"{name}.redis.sha256: expected a snapshot URL and a lowercase SHA-256 digest"
        )
    if not isinstance(existing, bool) or (existing and url):
        raise ValueError(
            f"{name}.redis.requireExisting: use a boolean; choose either a local or a downloaded snapshot"
        )
    env.update(RDB_URL=url, RDB_SHA256=sha, RDB_REQUIRE_EXISTING=str(existing).lower())
    if existing:
        # An empty restored database must never run a previous dataset's loader scripts.
        env["INITDB_DIR"] = "./redis/snapshot-only"
    if "startPeriod" in redis:
        period = redis["startPeriod"]
        if not isinstance(period, str) or not re.fullmatch(
            r"(?:[0-9]+(?:\.[0-9]+)?(?:ns|us|µs|ms|s|m|h))+", period
        ):
            raise ValueError(
                f"{name}.redis.startPeriod: expected a duration such as 120s"
            )
        env["REDIS_START_PERIOD"] = period
    return env


def release_digest(url):
    """The SHA-256 GitHub records for the release asset at url, from its releases API."""
    match = RELEASE_ASSET.fullmatch(url)
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "gcvctl",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    api = f"https://api.github.com/repos/{match['repo']}/releases/tags/{match['tag']}"
    request = urllib.request.Request(api, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        release = json.load(response)
    name = urllib.parse.unquote(match["asset"])
    for asset in release.get("assets", []):
        if asset.get("name") == name:
            digest = asset.get("digest") or ""
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
                raise ValueError("GitHub records no SHA-256 for it")
            return digest.removeprefix("sha256:")
    raise ValueError(f"release {urllib.parse.unquote(match['tag'])} has no asset {name}")


def recorded_digest(env):
    """The SHA-256 fetch-rdb.sh recorded for the database it fetched from RDB_URL, or ""."""
    data = ROOT / env["REDIS_DATA_DIR"]
    try:
        if (data / "dump.rdb.url").read_text().strip() != env["RDB_URL"]:
            return ""
        digest = (data / "dump.rdb.sha256").read_text().strip()
    except OSError:
        return ""
    return digest if re.fullmatch(r"[a-f0-9]{64}", digest) else ""


def snapshot_digest(name, env, args):
    """env with RDB_SHA256 filled in for a GitHub release asset given without one.

    Commands that create containers read the asset's current digest, so a replaced asset is
    fetched anew; the others, and those that can't reach GitHub, use the recorded one.
    """
    url = env["RDB_URL"]
    if env["RDB_SHA256"] or not RELEASE_ASSET.fullmatch(url):
        return env
    digest = recorded_digest(env)
    if CREATING.intersection(args):
        try:
            digest = release_digest(url)
        except (OSError, ValueError) as exc:
            kept = (
                "keeping the database fetched before"
                if digest
                else "fetching it unverified unless it's in place"
            )
            print(f"gcvctl: {name}: no digest for {url} ({exc}); {kept}", file=sys.stderr)
    return {**env, "RDB_SHA256": digest}


def load():
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("install PyYAML for Python 3 to read instances.yaml") from exc

    class UniqueKeysLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            result = super().construct_mapping(node, deep=deep)
            if len(result) != len(node.value):
                raise ValueError(
                    f"{self.name}:{node.start_mark.line + 1}: duplicate YAML key"
                )
            return result

    if not inventory_path().exists():
        raise ValueError(
            f"{inventory_path()} is missing; copy instances.legumeinfo.yaml to start one"
        )
    with inventory_path().open() as file:
        try:
            document = yaml.load(file, Loader=UniqueKeysLoader)
        except yaml.YAMLError as exc:
            raise ValueError(str(exc)) from exc
    fields(document, {"instances"}, str(inventory_path()))
    instances = document.get("instances")
    if not isinstance(instances, dict) or not instances:
        raise ValueError(f"{inventory_path()}: expected a nonempty instances mapping")
    return {
        name: instance_settings(name, settings) for name, settings in instances.items()
    }


def main():
    instances = load()
    command, *args = sys.argv[1:]
    if command == "ls" and not args:
        print("\n".join(instances))
    elif command == "compose" and len(args) >= 2:
        name, *args = args
        if name not in instances:
            raise ValueError(f"unknown instance {name!r} in {inventory_path()}")
        env = {**os.environ, **snapshot_digest(name, instances[name], args)}
        os.chdir(ROOT)
        os.execvpe(
            "docker",
            [
                "docker",
                "compose",
                "--project-name",
                name,
                "--env-file",
                ".env",
                "-f",
                "compose.yml",
                "-f",
                "compose.prod.yml",
                "-f",
                "compose.shared.yml",
                *args,
            ],
            env,
        )
    else:
        raise ValueError("usage: inventory.py ls | compose NAME ARGS...")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"gcvctl: {exc}")
