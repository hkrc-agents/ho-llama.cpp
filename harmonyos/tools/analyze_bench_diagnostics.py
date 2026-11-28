"""Align benchmark samples with process counters and host device observations."""
import argparse
import json
from pathlib import Path
import re
import statistics


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def io_counter(text, name):
    for line in text.splitlines():
        if line.startswith(name + ":"):
            return int(line.split()[1])
    return None


def analyze(folder):
    events = read_lines(folder / "events.jsonl")
    system_path = folder / "system.jsonl"
    system = read_lines(system_path) if system_path.exists() else []
    starts = {}
    rows = []
    for event in events:
        key = event["prompt"], event["generation"], event["repetition"]
        if event["phase"] == "sample_begin":
            if key in starts:
                raise ValueError("duplicate sample boundary")
            starts[key] = event
        if event["phase"] != "sample_end":
            continue
        begin = starts.pop(key)
        wall = (event["monotonic_ns"] - begin["monotonic_ns"]) / 1e9
        user = (event["user_us"] - begin["user_us"]) / 1e6
        kernel = (event["system_us"] - begin["system_us"]) / 1e6
        row = dict(prompt=key[0], generation=key[1], repetition=key[2],
                   elapsed_s=wall, user_s=user, system_s=kernel,
                   cpu_core_equivalents=(user+kernel)/wall)
        row["placement"] = []
        for boundary in (begin, event):
            status = boundary.get("proc_status", "")
            allowed = next((line.split(":", 1)[1].strip() for line in status.splitlines()
                            if line.startswith("Cpus_allowed_list:")), None)
            group = next((line.split(":", 2)[2] for line in boundary.get("proc_cgroup", "").splitlines()
                          if ":cpuset:" in line), None)
            row["placement"].append(dict(allowed_cpus=allowed, cpuset=group))
        for name in ("minor_faults", "major_faults", "voluntary_switches", "involuntary_switches"):
            delta = event[name] - begin[name]
            row[name] = delta if delta >= 0 else None
            if delta < 0:
                row.setdefault("invalid_counters", []).append(name)
        for counter in ("read_bytes", "write_bytes"):
            first, last = (io_counter(e["proc_io"], counter) for e in (begin, event))
            row[counter] = None if first is None or last is None else last-first if last >= first else None
        observations = [r for r in system if r["host_begin_ns"] <= event["realtime_ns"]
                        and r["host_end_ns"] >= begin["realtime_ns"]]
        frequencies = []
        for record in observations:
            if record["kind"] == "freq":
                frequencies.extend(int(m[1]) for m in re.finditer(
                    r"cpuinfo_cur_freq\s+(\d+)", record["text"]))
        row["sampled_cpu_khz"] = dict(min=min(frequencies), max=max(frequencies),
            median=statistics.median(frequencies)) if frequencies else None
        rows.append(row)
    if starts or not rows:
        raise ValueError("incomplete benchmark sample intervals")
    official = json.loads((folder / "Result.json").read_text())
    summary = []
    for result in official:
        matched = [r for r in rows if r["prompt"] == result["n_prompt"]
                   and r["generation"] == result["n_gen"]]
        if len(matched) != len(result["samples_ns"]):
            raise ValueError("counter samples differ from benchmark records")
        rates = [(result["n_prompt"] + result["n_gen"]) * 1e9 / ns
                 for ns in result["samples_ns"]]
        mean = statistics.mean(rates)
        deviation = statistics.stdev(rates) if len(rates) > 1 else None
        groups = sorted({str(p["cpuset"]) for row in matched for p in row["placement"]})
        masks = sorted({str(p["allowed_cpus"]) for row in matched for p in row["placement"]})
        summary.append(dict(prompt=result["n_prompt"], generation=result["n_gen"],
                            samples=len(rates), mean_token_s=mean,
                            sd_token_s=deviation, cv_percent=100 * deviation / mean
                            if deviation is not None else None,
                            min_token_s=min(rates), max_token_s=max(rates),
                            cpusets=groups, allowed_cpu_lists=masks))
        for row, elapsed in zip(matched, result["samples_ns"], strict=True):
            if abs(row["elapsed_s"] - elapsed/1e9) > max(.05, elapsed/1e9*.01):
                raise ValueError("diagnostic and official clocks disagree")
    groups = {p["cpuset"] for row in rows for p in row["placement"]}
    placement = dict(observed_nap=any(g and g.startswith("/nap-") for g in groups),
                     all_boundaries_observed=all(p["cpuset"] and p["allowed_cpus"]
                                                 for row in rows for p in row["placement"]))
    return dict(samples=rows, summary=summary, placement_check=placement, lifecycle=read_lines(folder / "ui.jsonl"),
                scope="process CPU counters; sampled driver-reported CPU clocks; DDR clock unobserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--require-no-nap", action="store_true",
                        help="Fail if sample boundaries show Nap or missing placement data")
    args = parser.parse_args()
    result = analyze(args.case)
    args.out.write_text(json.dumps(result, indent=2))
    if args.require_no_nap:
        check = result["placement_check"]
        if check["observed_nap"] or not check["all_boundaries_observed"]:
            parser.exit(1, "Benchmark placement is throttled or unobserved; see report\n")
