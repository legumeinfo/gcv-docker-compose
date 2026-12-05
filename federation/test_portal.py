"""Exercise the operator entry point with real Compose interpolation, without containers."""

from unittest.mock import patch
from urllib.error import HTTPError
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


class PortalConfigTest(unittest.TestCase):
    def test_production_groups_and_local_aliases(self):
        by_base = {
            "legfed_v1_0": {
                "arachis", "cicer", "glycine", "lis", "medicago",
                "phaseolus", "phaseolus_ucd", "vigna",
            },
            "Legume.fam3": {"lis_fam3", "glycine_fam3"},
            "LegSF.fam3": {"legsffam3"},
            "Arachis.pan3": {"arachis_pan3"},
            "Cicer.pan3": {"cicer_pan3"},
            "Glycine.pan5": {"glycine_pan5"},
            "Medicago.pan3": {"medicago_pan3"},
            "Phaseolus.pan3": {"phaseolus_pan3"},
            "Vigna.pan4": {"vigna_pan4"},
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
        self.assertEqual(json.loads(request.data), {"genes": [reference["gene"]]})
        with patch.object(portal, "urlopen", return_value=response("other")):
            with self.assertRaisesRegex(ValueError, "expected"):
                portal.verify_source("https://portal.example", source, reference)

    def test_overlapping_instances_and_failed_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (
                "gcvctl",
                ".env",
                "compose.yml",
                "compose.prod.yml",
                "compose.shared.yml",
            ):
                shutil.copy2(ROOT / name, root / name)
            for name in ("federation", "config", "instances", "proxy"):
                shutil.copytree(
                    ROOT / name,
                    root / name,
                    ignore=shutil.ignore_patterns("generated", "*.env", "__pycache__"),
                )
            for name in ("lis", "glycine", "arachis"):
                shutil.copy(
                    root / f"instances/{name}.env.sample",
                    root / f"instances/{name}.env",
                )
            env = dict(
                os.environ, DOCKER_SOCKET="/var/run/docker.sock", DOMAIN="localhost"
            )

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
            with (root / "instances/lis.env").open("a") as f:
                f.write("GCV_PUBLIC_API=/api/glycine\n")
            self.assertNotEqual(
                run("./gcvctl", "portal", "config", check=False).returncode, 0
            )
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


if __name__ == "__main__":
    unittest.main()
