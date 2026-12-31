"""Exercise the operator entry point with real Compose interpolation, without containers."""

from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

if __package__:
    from . import configure as portal
else:
    import configure as portal

ROOT = Path(__file__).resolve().parents[1]


def copy_checkout(root):
    """Copy what gcvctl and Compose read into root, with the committed defaults as its
    .env rather than the deployment's own."""
    for name in ("gcvctl", "compose.yml", "compose.prod.yml", "compose.shared.yml"):
        shutil.copy2(ROOT / name, root / name)
    shutil.copy2(ROOT / ".env.example", root / ".env")
    for name in ("federation", "config", "proxy"):
        shutil.copytree(
            ROOT / name,
            root / name,
            ignore=shutil.ignore_patterns("generated", "*.env", "__pycache__"),
        )


class PortalConfigTest(unittest.TestCase):
    def test_inventory_drives_compose_and_frontend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "checkout"
            root.mkdir()
            copy_checkout(root)
            path = Path(tmp) / "inventory.yaml"
            rendered = Path(tmp) / "config.json"
            digest = "a" * 64
            url = "https://datasets.example/glycine_fam3.rdb"
            path.write_text(
                "instances:\n"
                "  lis-fam3:\n    name: LIS fam3\n    redis: {requireExisting: true}\n"
                f"  glycine-fam3:\n    redis: {{url: {url}, sha256: {digest}}}\n"
            )
            env = dict(
                os.environ,
                GCV_INSTANCES_FILE=str(path),
                DOMAIN="portal.example",
                DOCKER_SOCKET="/var/run/docker.sock",
                REDIS_DATA_DIR="./wrong",
                MICROSERVICES_PATH="/wrong",
                RDB_URL="https://wrong.example/other.rdb",
            )

            def run(*args, check=True):
                return subprocess.run(
                    args, cwd=root, env=env, text=True, capture_output=True, check=check
                )

            self.assertEqual(
                run("./gcvctl", "ls").stdout.splitlines(), ["lis-fam3", "glycine-fam3"]
            )
            run("./gcvctl", "portal", "config", str(rendered))
            servers = json.loads(rendered.read_text())["servers"]
            self.assertEqual([s["id"] for s in servers], ["lis-fam3", "glycine-fam3"])
            for server in servers:
                name = server["id"]
                self.assertEqual(server["familyBase"], "Legume.fam3")
                self.assertEqual(server["genes"]["url"], f"/api/{name}/genes")
                config = json.loads(
                    run(
                        "./gcvctl", "compose", name, "config", "--format", "json"
                    ).stdout
                )
                self.assertEqual(config["name"], name)
                services = config["services"]
                self.assertNotIn("gcv", services)
                self.assertIn("macro_synteny_paf", services)
                self.assertEqual(
                    services["genes"]["labels"]["traefik.http.routers.genes.rule"],
                    f"Host(`portal.example`) && Path(`/api/{name}/genes`)",
                )
                for service in ("redis", "redis_data"):
                    mount = next(
                        v
                        for v in services[service]["volumes"]
                        if v["target"] == "/data"
                    )
                    self.assertEqual(Path(mount["source"]), root / "data" / name)
                loader_config = json.loads(
                    run(
                        "./gcvctl",
                        "compose",
                        name,
                        "--profile",
                        "redis_loader",
                        "config",
                        "--format",
                        "json",
                    ).stdout
                )
                loader = loader_config["services"]["redis_loader"]
                scripts = next(
                    v
                    for v in loader["volumes"]
                    if v["target"] == "/docker-entrypoint-initdb.d"
                )
                expected_dir = root / (
                    "redis/snapshot-only"
                    if name == "lis-fam3"
                    else f"data/{name}/docker-entrypoint-initdb.d"
                )
                self.assertEqual(Path(scripts["source"]), expected_dir)
                snapshot = services["redis_data"]["environment"]
                expected = (
                    (url, digest, "false")
                    if name == "glycine-fam3"
                    else ("", "", "true")
                )
                self.assertEqual(
                    tuple(
                        snapshot[k]
                        for k in ("RDB_URL", "RDB_SHA256", "RDB_REQUIRE_EXISTING")
                    ),
                    expected,
                )
            original = rendered.read_bytes()
            for invalid in (
                "  lis_fam3: {}",
                "  lis--fam3: {}",
                "  gcv-proxy: {}",
                "  lis: {}\n  lis: {}",
                "  lis: {name: LIS, name: wrong}",
                "  lis: {redis: {directory: ../other}}",
                "  lis: {redis: {requireExisting: 'false'}}",
                "  lis: {redis: {requireExisting: true, url: " + url + "}}",
                "  lis: {redis: {sha256: abc}}",
            ):
                with self.subTest(invalid=invalid):
                    path.write_text("instances:\n" + invalid + "\n")
                    failed = run(
                        "./gcvctl", "portal", "config", str(rendered), check=False
                    )
                    self.assertNotEqual(failed.returncode, 0)
                    self.assertTrue(failed.stderr.startswith("gcvctl:"), failed.stderr)
                    self.assertEqual(rendered.read_bytes(), original)

    def test_lis_inventory_follows_each_built_sources_release(self):
        path = ROOT / "instances.legumeinfo.yaml"
        with patch.dict(os.environ, GCV_INSTANCES_FILE=str(path)):
            settings = portal.inventory.load()
        self.assertEqual(set(settings), set(portal.DATASETS))
        releases = {
            "arachis",
            "cicer",
            "glycine",
            "glycine-fam3",
            "lis",
            "medicago",
            "phaseolus",
        }
        for name, env in settings.items():
            with self.subTest(dataset=name):
                if name in releases:
                    asset = portal.inventory.RELEASE_ASSET.fullmatch(env["RDB_URL"])
                    self.assertIsNotNone(asset, env["RDB_URL"])
                    self.assertEqual(
                        (asset["tag"], asset["asset"]), (f"gcv-{name}", f"{name}.rdb")
                    )
                    self.assertEqual(env["RDB_SHA256"], "")
                else:
                    self.assertEqual(env["RDB_URL"], "")
                    self.assertEqual(env["RDB_REQUIRE_EXISTING"], "true")
                    self.assertEqual(env["INITDB_DIR"], "./redis/snapshot-only")

    def test_production_groups_and_local_aliases(self):
        by_base = {
            "legfed_v1_0": {
                "arachis",
                "cicer",
                "glycine",
                "lis",
                "medicago",
                "phaseolus",
                "vigna",
            },
            "Legume.fam3": {"lis-fam3", "glycine-fam3"},
            "LegSF.fam3": {"legsffam3"},
            "Arachis.pan3": {"arachis-pan3"},
            "Cicer.pan3": {"cicer-pan3"},
            "Glycine.pan5": {"glycine-pan5"},
            "Medicago.pan3": {"medicago-pan3"},
            "Phaseolus.pan3": {"phaseolus-pan3"},
            "Vigna.pan4": {"vigna-pan4"},
        }
        expected = {name: base for base, names in by_base.items() for name in names}
        ids = set(expected)
        self.assertEqual(ids, set(portal.DATASETS))
        base = json.loads((ROOT / "config/config.json").read_text())

        def instance(name, dataset=None):
            env = dict(
                COMPOSE_PROFILES="services",
                DOMAIN="localhost",
                MICROSERVICES_PATH=f"/api/{name}",
            )
            if dataset:
                env["GCV_DATASET"] = dataset
            return name, env

        config = portal.configure(
            base, [instance(id) for id in sorted(ids)], "localhost"
        )
        for server in config["servers"]:
            self.assertEqual(server["genes"]["url"], f"/api/{server['id']}/genes")
        groups = {s["id"]: s["familyBase"] for s in config["servers"]}
        self.assertEqual(groups, expected)
        for name, family_base in expected.items():
            with self.subTest(dataset=name):
                self.assertTrue(portal.DATASETS[name]["family"].startswith(family_base + "."))
        custom = instance("custom")
        custom[1]["GCV_FAMILY_TREE_LINK"] = ""
        aliased = portal.configure(
            base, [instance("local-lis", "lis"), custom], "localhost"
        )
        self.assertEqual(
            [s["familyBase"] for s in aliased["servers"]],
            [groups["lis"], "source:custom"],
        )
        self.assertNotIn("familyTreeLink", aliased["servers"][1])
        for example in aliased["dashboard"]["examples"]:
            self.assertIn("gene;local-lis=", example)
            self.assertIn("sources=local-lis", example)
        self.assertEqual(
            portal.configure(base, [custom], "localhost")["dashboard"]["examples"], []
        )
        with self.assertRaisesRegex(ValueError, "unknown GCV_DATASET"):
            portal.configure(base, [instance("local-lis", "typo")], "localhost")

    def test_probe_checks_the_requested_gene_and_family(self):
        source = {"id": "local-lis", "genes": {"url": "/api/local-lis/genes"}}
        reference = portal.DATASETS["lis"]

        def response(family):
            return BytesIO(
                json.dumps(
                    {"genes": [{"name": reference["gene"], "family": family}]}
                ).encode()
            )

        with patch.object(
            portal, "urlopen", return_value=response(reference["family"])
        ) as fetch:
            portal.verify_source("https://portal.example", source, reference)
        request = fetch.call_args.args[0]
        self.assertEqual(request.full_url, "https://portal.example/api/local-lis/genes")
        self.assertEqual(request.get_header("User-agent"), "GCV-Portal-Verify")
        self.assertEqual(json.loads(request.data), {"genes": [reference["gene"]]})
        with patch.object(portal, "urlopen", return_value=response("other")):
            with self.assertRaisesRegex(ValueError, "expected"):
                portal.verify_source("https://portal.example", source, reference)

    def test_overlapping_instances_and_failed_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copy_checkout(root)
            inventory = (
                "instances:\n"
                "  arachis: {name: Arachis collection}\n"
                "  glycine: {name: Glycine collection}\n"
                "  lis: {name: Legume Information System%s}\n"
            )
            (root / "instances.yaml").write_text(inventory % "")
            env = dict(
                os.environ, DOCKER_SOCKET="/var/run/docker.sock", DOMAIN="localhost"
            )

            env.pop("GCV_INSTANCES_FILE", None)

            def run(*args, check=True):
                return subprocess.run(
                    args, cwd=root, env=env, text=True, capture_output=True, check=check
                )

            run("./gcvctl", "portal", "config")
            generated = root / "federation/generated/config.json"
            original = generated.read_bytes()
            config = json.loads(original)
            base = json.loads((root / "config/config.json").read_text())
            self.assertEqual(
                config["miscellaneous"]["searchHelpText"],
                base["miscellaneous"]["searchHelpText"],
            )
            servers = config["servers"]
            self.assertEqual(
                [s["id"] for s in servers],
                ["arachis", "glycine", "lis"],
            )
            for server in servers:
                name = server["id"]
                self.assertEqual(
                    server["search"]["url"], f"/api/{name}/search/grpc-web"
                )
                self.assertEqual(server["genes"]["url"], f"/api/{name}/genes")
                services = run(
                    "./gcvctl", "compose", name, "config", "--services"
                ).stdout.splitlines()
                self.assertIn("redis", services)
                self.assertNotIn("gcv", services)
            portal = json.loads(
                run(
                    "docker",
                    "compose",
                    "--env-file",
                    ".env",
                    "-f",
                    "federation/compose.yml",
                    "config",
                    "--format",
                    "json",
                ).stdout
            )
            self.assertEqual(list(portal["services"]), ["portal"])
            self.assertEqual(
                portal["services"]["portal"]["labels"][
                    "traefik.http.routers.gcv-federation-portal.rule"
                ],
                "Host(`localhost`) && !Path(`/api`) && !PathPrefix(`/api/`)",
            )
            (root / "instances.yaml").write_text(inventory % ", publicApi: /api/glycine")
            failed = run("./gcvctl", "portal", "config", check=False)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("another source already uses /api/glycine/", failed.stderr)
            self.assertEqual(original, generated.read_bytes())

    @unittest.skipUnless(os.environ.get("GCV_PORTAL_ORIGIN"), "requires a running portal")
    def test_unclaimed_api_paths_return_404(self):
        origin = os.environ["GCV_PORTAL_ORIGIN"].rstrip("/")
        # gcv-proxy is reserved and cannot be a source ID.
        for path, data in [("/api", None), ("/api/", None), ("/api/gcv-proxy/genes", b"{}")]:
            with self.subTest(path=path):
                request = Request(origin + path, data=data, headers={"Content-Type": "application/json"})
                with self.assertRaises(HTTPError) as error:
                    with urlopen(request, timeout=10):
                        pass
                with error.exception as response:
                    self.assertEqual(response.code, 404)
        with urlopen(origin + "/docs", timeout=10) as response:
            self.assertEqual(response.headers.get_content_type(), "text/html")


class ReleaseDigestTest(unittest.TestCase):
    """A GitHub release asset without sha256 follows the digest GitHub records for it."""

    URL = "https://github.com/owner/repo/releases/download/gcv-phaseolus/phaseolus.rdb"
    API = "https://api.github.com/repos/owner/repo/releases/tags/gcv-phaseolus"

    def setUp(self):
        self.requests = []
        self.release = {
            "assets": [
                {"name": "other.rdb", "digest": "sha256:" + "a" * 64},
                {"name": "phaseolus.rdb", "digest": "sha256:" + "b" * 64},
            ]
        }
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for patcher in (
            patch.object(portal.inventory, "ROOT", self.root),
            patch.object(
                portal.inventory.urllib.request, "urlopen", side_effect=self.urlopen
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def urlopen(self, request, timeout):
        self.requests.append(request)
        if isinstance(self.release, Exception):
            raise self.release
        return BytesIO(json.dumps(self.release).encode())

    def env(self, **redis):
        return portal.inventory.instance_settings("phaseolus", {"redis": redis})

    def digest(self, env, *args):
        return portal.inventory.snapshot_digest("phaseolus", env, list(args))[
            "RDB_SHA256"
        ]

    def record(self, url, digest):
        data = self.root / "data" / "phaseolus"
        data.mkdir(parents=True, exist_ok=True)
        (data / "dump.rdb.url").write_text(url + "\n")
        (data / "dump.rdb.sha256").write_text(digest + "\n")

    def test_starting_reads_the_assets_digest(self):
        with patch.dict(os.environ, GITHUB_TOKEN="token"):
            self.assertEqual(self.digest(self.env(url=self.URL), "up", "-d"), "b" * 64)
        (request,) = self.requests
        self.assertEqual(request.full_url, self.API)
        self.assertEqual(request.get_header("Authorization"), "Bearer token")

    def test_other_commands_use_the_recorded_digest_without_asking(self):
        self.assertEqual(self.digest(self.env(url=self.URL), "down"), "")
        self.record(self.URL, "c" * 64)
        self.assertEqual(self.digest(self.env(url=self.URL), "ps"), "c" * 64)
        self.assertEqual(self.requests, [])

    def test_a_pinned_digest_or_another_host_is_left_alone(self):
        self.assertEqual(
            self.digest(self.env(url=self.URL, sha256="d" * 64), "up"), "d" * 64
        )
        other = "https://datasets.example/releases/download/x/phaseolus.rdb"
        self.assertEqual(self.digest(self.env(url=other), "up"), "")
        self.assertEqual(self.requests, [])

    def test_without_github_the_recorded_database_is_kept(self):
        self.record(self.URL, "c" * 64)
        for failure in (
            URLError("unreachable"),
            HTTPError(self.API, 404, "Not Found", {}, None),
            {"assets": [{"name": "other.rdb", "digest": "sha256:" + "a" * 64}]},
            {"assets": [{"name": "phaseolus.rdb", "digest": None}]},
        ):
            with self.subTest(failure=failure):
                self.release = failure
                with patch("sys.stderr") as stderr:
                    self.assertEqual(self.digest(self.env(url=self.URL), "up"), "c" * 64)
                self.assertIn("keeping the database fetched before", str(stderr.mock_calls))

    def test_a_digest_recorded_for_another_url_is_ignored(self):
        self.record(self.URL.replace("gcv-phaseolus", "gcv-old"), "c" * 64)
        self.release = URLError("unreachable")
        with patch("sys.stderr"):
            self.assertEqual(self.digest(self.env(url=self.URL), "up"), "")



class WebhookListenerTest(unittest.TestCase):
    """The webhook listener's wiring, with a docker that records its call instead."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        shutil.copy2(ROOT / "gcvctl", self.root / "gcvctl")
        shutil.copy2(ROOT / ".env.example", self.root / ".env")
        for name in ("proxy", "webhook"):
            shutil.copytree(ROOT / name, self.root / name)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        docker = bin_dir / "docker"
        docker.write_text('#!/bin/sh\nprintf "%s\\n" "GCV_HOME=$GCV_HOME" "$@" > "$CALL"\n')
        docker.chmod(0o755)
        self.env = dict(
            os.environ,
            PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            CALL=str(self.root / "call"),
        )

    def add_secret(self):
        (self.root / "secrets").mkdir()
        (self.root / "secrets/github_webhook_secret").write_text("not-a-secret\n")

    def start_proxy(self):
        subprocess.run(
            ["./gcvctl", "proxy"], cwd=self.root, env=self.env, check=True, text=True
        )
        return (self.root / "call").read_text().splitlines()

    def test_the_proxy_starts_the_listener_only_where_its_secret_is(self):
        call = self.start_proxy()
        self.assertNotIn("proxy/webhook.yml", call)
        # So a listener started before the secret was removed stops.
        self.assertIn("--remove-orphans", call)
        self.add_secret()
        call = self.start_proxy()
        self.assertIn("proxy/webhook.yml", call)
        self.assertEqual(call[0], f"GCV_HOME={self.root}")

    def test_the_listener_sees_the_checkout_and_socket_at_their_host_paths(self):
        self.add_secret()
        env = dict(os.environ, GCV_HOME=str(self.root), DOCKER_SOCKET="/run/docker.sock")
        output = subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                "gcv-proxy",
                "--env-file",
                ".env",
                "-f",
                "proxy/compose.yml",
                "-f",
                "proxy/webhook.yml",
                "config",
                "--format",
                "json",
            ],
            cwd=self.root,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        config = json.loads(output)
        self.assertEqual(sorted(config["services"]), ["proxy", "webhook"])
        webhook = config["services"]["webhook"]
        mounts = {(v["source"], v["target"]) for v in webhook["volumes"]}
        self.assertIn((str(self.root), str(self.root)), mounts)
        self.assertIn(("/run/docker.sock", "/var/run/docker.sock"), mounts)
        self.assertEqual(webhook["environment"]["DOCKER_SOCKET"], "/run/docker.sock")
        self.assertEqual(
            config["secrets"]["github_webhook_secret"]["file"],
            str(self.root / "secrets/github_webhook_secret"),
        )
        self.assertEqual(
            webhook["labels"]["traefik.http.routers.gcv-webhook.rule"],
            "Host(`localhost`) && Path(`/hooks/gcv-databases`)",
        )


if __name__ == "__main__":
    unittest.main()
