"""Container isolation and security-boundary smoke tests.

Run inside the workspace or sandbox-offline container via:
    make test-isolation

Skips gracefully when executed on a host OS unless
REQUIRE_CONTAINER_ISOLATION=1 is set. Set EXPECT_OFFLINE=1 to also assert
network isolation and full read-only repo mount (sandbox-offline profile).
"""

from __future__ import annotations

import os
import platform
import pwd
import subprocess
import unittest
import urllib.request
from pathlib import Path


def _in_container() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("REQUIRE_CONTAINER_ISOLATION") == "1"


def _mount_options(target: str) -> set[str]:
    """Return mount options for the most specific mountpoint covering target."""
    best_mount = ""
    best_opts: set[str] = set()
    for line in Path("/proc/mounts").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        mountpoint = parts[1].replace("\\040", " ")
        if target == mountpoint or target.startswith(mountpoint.rstrip("/") + "/"):
            if len(mountpoint) >= len(best_mount):
                best_mount = mountpoint
                best_opts = set(parts[3].split(","))
    return best_opts


@unittest.skipUnless(_in_container(), "Run inside container (or set REQUIRE_CONTAINER_ISOLATION=1)")
class ContainerIsolationTests(unittest.TestCase):
    def test_running_as_non_root_vscode(self) -> None:
        self.assertNotEqual(os.geteuid(), 0, "Container must not run as root")
        self.assertEqual(pwd.getpwuid(os.geteuid()).pw_name, "vscode")

    def test_linux_kernel_not_darwin(self) -> None:
        self.assertEqual(platform.system(), "Linux")

    def test_host_macos_paths_not_accessible(self) -> None:
        forbidden = [
            "/Users",
            "/System/Library",
            "/Applications",
            "/var/run/docker.sock",
            "/run/docker.sock",
        ]
        for path in forbidden:
            self.assertFalse(Path(path).exists(), f"Host path leaked into container: {path}")

    def test_home_is_isolated_container_home(self) -> None:
        home = Path(os.environ.get("HOME", ""))
        self.assertEqual(str(home), "/home/vscode")
        self.assertFalse((home / ".ssh").exists(), "Host ~/.ssh must not be present")
        self.assertFalse((home / ".colima").exists(), "Host ~/.colima must not be present")
        self.assertFalse((home / ".docker").exists(), "Host ~/.docker must not be present")

    def test_no_common_host_secret_env_vars(self) -> None:
        suspicious_prefixes = ("AWS_SECRET", "GITHUB_TOKEN", "OPENAI_API_KEY", "SSH_AUTH_SOCK")
        for key in os.environ:
            for prefix in suspicious_prefixes:
                self.assertFalse(
                    key.startswith(prefix),
                    f"Unexpected secret-like env var exposed in container: {key}",
                )

    def test_no_new_privileges_enforced(self) -> None:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
        self.assertIn("NoNewPrivs:\t1", status)

    def test_capabilities_dropped(self) -> None:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
        self.assertIn("CapEff:\t0000000000000000", status)

    def test_core_dumps_disabled(self) -> None:
        res = subprocess.run(["bash", "-c", "ulimit -c"], capture_output=True, text=True, check=True)
        self.assertEqual(res.stdout.strip(), "0")

    def test_workspace_mount_scoped(self) -> None:
        entries = {p.name for p in Path("/workspace").iterdir()}
        self.assertIn("compose.yaml", entries)
        self.assertIn("Dockerfile", entries)
        self.assertNotIn("Library", entries)
        self.assertNotIn("Desktop", entries)

    def test_host_execution_surfaces_read_only(self) -> None:
        protected = [
            "/workspace/Makefile",
            "/workspace/compose.yaml",
            "/workspace/.devcontainer",
            "/workspace/.vscode",
            "/workspace/.git/hooks",
            "/workspace/.git/config",
        ]
        for target in protected:
            opts = _mount_options(target)
            self.assertIn("ro", opts, f"Expected read-only mount for {target}, got options: {opts}")

    @unittest.skipUnless(os.environ.get("EXPECT_OFFLINE") == "1", "Set EXPECT_OFFLINE=1 for sandbox-offline checks")
    def test_offline_repo_mount_read_only(self) -> None:
        opts = _mount_options("/workspace")
        self.assertIn("ro", opts, f"Expected /workspace to be read-only in sandbox-offline, got: {opts}")

    @unittest.skipUnless(os.environ.get("EXPECT_OFFLINE") == "1", "Set EXPECT_OFFLINE=1 for sandbox-offline checks")
    def test_offline_outbound_network_blocked(self) -> None:
        with self.assertRaises(Exception):
            urllib.request.urlopen("https://example.com", timeout=3)


if __name__ == "__main__":
    unittest.main()
