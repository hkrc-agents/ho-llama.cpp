import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class DiagnosticEvents(unittest.TestCase):
    def test_host_observer_json_and_monotonic_snapshots(self):
        source = Path(__file__).resolve().parents[1] / "tools/bench_diagnostics.cpp"
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            driver = root / "driver.cpp"
            driver.write_text(
                'extern "C" void harmony_bench_event(const char*,int,int,int);\n'
                'int main(){harmony_bench_event("sample_begin",512,0,0);'
                'harmony_bench_event("sample_end",512,0,0);}\n')
            exe = root / "observer"
            subprocess.run(["c++", "-std=c++17", str(source), str(driver), "-pthread", "-o", str(exe)],
                           check=True, capture_output=True)
            events = root / "events.jsonl"
            subprocess.run([str(exe)], check=True, env=dict(os.environ,HARMONY_BENCH_EVENTS=str(events)))
            rows = [json.loads(line) for line in events.read_text().splitlines()]
            self.assertEqual([r["phase"] for r in rows], ["sample_begin", "sample_end"])
            self.assertGreaterEqual(rows[1]["monotonic_ns"], rows[0]["monotonic_ns"])
            self.assertGreater(rows[0]["realtime_ns"], 0)
            self.assertTrue(rows[0]["proc_status"])
            for field in ("minor_faults", "major_faults", "user_us", "system_us"):
                self.assertGreaterEqual(rows[1][field], rows[0][field])


class DiagnosticAnalysis(unittest.TestCase):
    def test_missing_live_sampler_and_nonmonotonic_counters(self):
        path = Path(__file__).resolve().parents[1] / "tools/analyze_bench_diagnostics.py"
        spec = importlib.util.spec_from_file_location("bench_analysis", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            common = dict(prompt=512, generation=0, repetition=0, user_us=0, system_us=0,
                          minor_faults=10, major_faults=10, voluntary_switches=0,
                          involuntary_switches=0, proc_io="read_bytes: 0\nwrite_bytes: 0\n")
            begin = dict(common, phase="sample_begin", monotonic_ns=1000000000, realtime_ns=1000000000)
            end = dict(common, phase="sample_end", monotonic_ns=2000000000, realtime_ns=2000000000,
                       user_us=500000, major_faults=9)
            (root / "events.jsonl").write_text("\n".join(json.dumps(e) for e in (begin, end)))
            (root / "ui.jsonl").write_text("")
            (root / "Result.json").write_text(json.dumps([
                dict(n_prompt=512, n_gen=0, samples_ns=[1000000000])]))
            row = module.analyze(root)["samples"][0]
            self.assertIsNone(row["sampled_cpu_khz"])
            self.assertIsNone(row["major_faults"])
            self.assertEqual(row["invalid_counters"], ["major_faults"])
            self.assertEqual(row["cpu_core_equivalents"], 0.5)
            self.assertEqual(row["read_bytes"], 0)

            for event in (begin, end):
                event["proc_status"] = "Cpus_allowed_list:\t0-3\n"
                event["proc_cgroup"] = "3:cpuset:/nap-foreground\n"
            events_path = root / "events.jsonl"
            events_path.write_text("\n".join(json.dumps(e) for e in (begin, end)))
            command = [sys.executable, str(path), "--case", str(root),
                       "--out", str(root / "Analysis.json"), "--require-no-nap"]
            blocked = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(blocked.returncode, 1)
            report = json.loads((root / "Analysis.json").read_text())
            self.assertTrue(report["placement_check"]["observed_nap"])
            for event in (begin, end):
                event["proc_cgroup"] = "3:cpuset:/top-app\n"
            events_path.write_text("\n".join(json.dumps(e) for e in (begin, end)))
            accepted = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
