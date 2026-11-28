"""Quint spec checks: the safety invariants hold, the known races are still
reachable, and the firmware policies replay the spec's traces without
diverging. Skipped where quint or zig is missing (host-tests.yml installs
quint; .github/workflows/quint.yml installs both)."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MERGER = ROOT / "spec" / "bmcu_merger.qnt"
ZONE = ROOT / "spec" / "strand_zone.qnt"
sys.path.insert(0, str(ROOT / "ci"))

# Witnesses are expected to be violated. One that stops being violated means
# the model lost a behaviour the firmware still has.
WITNESSES = {
    MERGER: ("witnessNoCollision", "witnessNoParkedOrphan"),
    ZONE: ("witnessNeverSpurious", "witnessNoProofClear", "witnessNoDoubleDown"),
}


# The resolved path, not the bare name: on Windows npm installs quint.cmd,
# which which() finds through PATHEXT but CreateProcess will not start.
QUINT = shutil.which("quint")


def _quint(*args):
    return subprocess.run([QUINT, *args], cwd=ROOT, capture_output=True, text=True)


@unittest.skipIf(QUINT is None, "quint is not installed")
class QuintSpecTests(unittest.TestCase):
    def test_typechecks(self):
        for spec in (MERGER, ZONE):
            with self.subTest(spec=spec.name):
                result = _quint("typecheck", str(spec))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_safety_holds_in_simulation(self):
        for spec in (MERGER, ZONE):
            with self.subTest(spec=spec.name):
                result = _quint("run", str(spec), "--backend=typescript",
                                "--invariant=safety", "--max-samples=300",
                                "--max-steps=50", "--seed=7")
                self.assertEqual(result.returncode, 0,
                                 result.stdout[-3000:] + result.stderr)

    def test_scenarios_hold(self):
        # Fixed paths through the passage proof (`run ...Test` in the spec).
        result = _quint("test", str(ZONE), "--backend=typescript")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)

    def test_feed_weighted_safety(self):
        result = _quint("run", str(ZONE), "--backend=typescript", "--step=stepFeed",
                        "--invariant=safety", "--max-samples=300", "--max-steps=80",
                        "--seed=7")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)

    def test_known_behaviours_stay_reachable(self):
        for spec, names in WITNESSES.items():
            for witness in names:
                with self.subTest(spec=spec.name, witness=witness):
                    result = _quint("run", str(spec), "--backend=typescript",
                                    f"--invariant={witness}", "--max-samples=3000",
                                    "--max-steps=80", "--seed=7")
                    self.assertNotEqual(result.returncode, 0, f"{witness} was not reached")
                    self.assertIn("violation", result.stdout)

    @unittest.skipIf(shutil.which("zig") is None, "zig compiler is not installed")
    def test_firmware_policies_replay_spec_traces(self):
        import quint_replay
        self.assertEqual(quint_replay.main(["--traces", "200", "--steps", "80",
                                            "--seed", "11"]), 0)

    @unittest.skipIf(shutil.which("zig") is None, "zig compiler is not installed")
    def test_replay_catches_every_planted_bug(self):
        # The replay is only worth something if it fails on a wrong header:
        # each mutation in ci/zone_mutations.py breaks one rule.
        import zone_mutations
        results = zone_mutations.run(300, 80, "21")
        missed = [name for name, rc in results if rc != 1]
        self.assertEqual(missed, [], "the zone replay no longer reaches these rules")

if __name__ == "__main__":
    unittest.main()
