"""Container isolation and host-escape bypass regression tests.

Run inside the workspace and sandbox-offline containers via:
    make test-isolation

Skips gracefully when executed on a host OS unless
REQUIRE_CONTAINER_ISOLATION=1 is set.
  - Set EXPECT_HOST_REPO_RO=1 (workspace) to verify /workspace has no writable
    host bind-mount and /host-repo blocks compose.override.yaml, GNUmakefile,
    .git rename, Dockerfile, and requirements.txt tampering.
  - Set EXPECT_OFFLINE=1 (sandbox-offline) to verify network isolation and the
    same read-only bypass protections directly on /workspace.
"""

from __future__ import annotations

import errno
import os
import platform
import pwd
import subprocess
import unittest
import urllib.request
from pathlib import Path


def _in_container() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("REQUIRE_CONTAINER_ISOLATION") == "1"


def _mount_entry(target: str) -> tuple[str, str, set[str]]:
    """Return (mountpoint, fstype, options) for the most specific mount covering target."""
    best_mount = ""
    best_fstype = ""
    best_opts: set[str] = set()
    for line in Path("/proc/mounts").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        mountpoint = parts[1].replace("\\040", " ")
        if target == mountpoint or target.startswith(mountpoint.rstrip("/") + "/"):
            if len(mountpoint) >= len(best_mount):
                best_mount = mountpoint
                best_fstype = parts[2]
                best_opts = set(parts[3].split(","))
    return best_mount, best_fstype, best_opts


def _assert_host_escape_bypasses_blocked(tc: unittest.TestCase, repo_root: Path) -> None:
    """Assert bypass attempts fail with EROFS without mutating any host file."""
    _, _, opts = _mount_entry(str(repo_root))
    tc.assertIn("ro", opts, f"Refusing write test: {repo_root} is not mounted read-only ({opts})")

    for rel in ("compose.override.yaml", "GNUmakefile", "Dockerfile", "requirements.txt"):
        target = repo_root / rel
        with tc.assertRaises(OSError, msg=f"Write unexpectedly succeeded for {target}") as ctx:
            with open(target, "a", encoding="utf-8"):
                pass
        tc.assertEqual(ctx.exception.errno, errno.EROFS, f"Expected EROFS for {target}, got {ctx.exception}")

    git_dir = repo_root / ".git"
    hijack = repo_root / ".git.hijack"
    with tc.assertRaises(OSError, msg=f"Rename unexpectedly succeeded for {git_dir}") as ctx:
        os.rename(git_dir, hijack)
    tc.assertEqual(ctx.exception.errno, errno.EROFS, f"Expected EROFS renaming {git_dir}, got {ctx.exception}")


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

    def test_workspace_contains_repo(self) -> None:
        entries = {p.name for p in Path("/workspace").iterdir()}
        self.assertIn("compose.yaml", entries)
        self.assertIn("Dockerfile", entries)
        self.assertNotIn("Library", entries)
        self.assertNotIn("Desktop", entries)

    @unittest.skipUnless(os.environ.get("EXPECT_HOST_REPO_RO") == "1", "Set EXPECT_HOST_REPO_RO=1 for workspace checks")
    def test_workspace_is_named_volume_not_host_virtiofs(self) -> None:
        mountpoint, fstype, _ = _mount_entry("/workspace")
        self.assertEqual(mountpoint, "/workspace")
        self.assertNotIn(fstype, ("virtiofs", "9p", "fuse.sshfs"), f"/workspace must not be a host share: {fstype}")

    @unittest.skipUnless(os.environ.get("EXPECT_HOST_REPO_RO") == "1", "Set EXPECT_HOST_REPO_RO=1 for workspace checks")
    def test_host_repo_blocks_all_escape_bypasses(self) -> None:
        _assert_host_escape_bypasses_blocked(self, Path("/host-repo"))

    @unittest.skipUnless(os.environ.get("EXPECT_OFFLINE") == "1", "Set EXPECT_OFFLINE=1 for sandbox-offline checks")
    def test_offline_repo_blocks_all_escape_bypasses(self) -> None:
        _assert_host_escape_bypasses_blocked(self, Path("/workspace"))

    @unittest.skipUnless(os.environ.get("EXPECT_OFFLINE") == "1", "Set EXPECT_OFFLINE=1 for sandbox-offline checks")
    def test_offline_outbound_network_blocked(self) -> None:
        with self.assertRaises(Exception):
            urllib.request.urlopen("https://example.com", timeout=3)


if __name__ == "__main__":
    unittest.main()
