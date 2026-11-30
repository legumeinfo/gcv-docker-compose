"""Exercise the operator entry point with real Compose interpolation, without containers."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PortalConfigTest(unittest.TestCase):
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
                "Host(`localhost`)",
            )
            with (root / "instances/lis.env").open("a") as f:
                f.write("GCV_PUBLIC_API=/api/glycine\n")
            self.assertNotEqual(
                run("./gcvctl", "portal", "config", check=False).returncode, 0
            )
            self.assertEqual(original, generated.read_bytes())


if __name__ == "__main__":
    unittest.main()
