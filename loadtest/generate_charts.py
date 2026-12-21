"""Generate presentation-ready load-testing & scaling proof charts (Group D).

Uses real benchmark results from `loadtest/results.json` when available,
and optionally generates a clearly-labeled illustrative AWS scaling chart template
so your slides are ready before live AWS screenshots replace it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt


def style_axes(ax, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_facecolor("#0f172a")
    ax.set_title(title, color="#f8fafc", fontsize=13, fontweight="bold", pad=12)
    ax.set_xlabel(xlabel, color="#cbd5e1", fontsize=10)
    ax.set_ylabel(ylabel, color="#cbd5e1", fontsize=10)
    ax.tick_params(colors="#cbd5e1", labelsize=9)
    ax.grid(True, color="#253356", linestyle="--", linewidth=0.6, alpha=0.8)
    for spine in ax.spines.values():
        spine.set_color("#334155")


def chart_throughput_latency(results: dict, out_file: Path, label: str) -> None:
    ramp = results["ramp_results"]
    users = [r["concurrency"] for r in ramp]
    rps = [r["rps"] for r in ramp]
    p50 = [r["p50_ms"] for r in ramp]
    p95 = [r["p95_ms"] for r in ramp]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8), facecolor="#0b1120")
    fig.suptitle(label, color="#f8fafc", fontsize=14, fontweight="bold", y=0.98)

    style_axes(ax1, "Throughput vs Concurrent Users", "Concurrent Users", "Requests / sec (RPS)")
    ax1.plot(users, rps, marker="o", linewidth=2.6, markersize=7, color="#38bdf8", label="Throughput (RPS)")
    ax1.fill_between(users, rps, color="#38bdf8", alpha=0.18)
    ax1.set_ylim(0, max(rps) * 1.2)
    for u, r in zip(users, rps):
        ax1.annotate(f"{r:.0f}", (u, r), textcoords="offset points", xytext=(0, 9), ha="center", color="#e0f2fe", fontsize=9)
    ax1.legend(facecolor="#131c31", edgecolor="#334155", labelcolor="#f8fafc", loc="lower right")

    style_axes(ax2, "Latency Percentiles vs Users", "Concurrent Users", "Latency (ms)")
    ax2.plot(users, p50, marker="o", linewidth=2.4, color="#22c55e", label="p50 (median)")
    ax2.plot(users, p95, marker="s", linewidth=2.4, color="#f59e0b", label="p95 (tail)")
    ax2.set_ylim(0, max(p95) * 1.2)
    ax2.legend(facecolor="#131c31", edgecolor="#334155", labelcolor="#f8fafc", loc="upper left")

    fig.tight_layout(rect=[0, 0, 1, 0.92], w_pad=3.0)
    fig.savefig(out_file, dpi=180, facecolor="#0b1120")
    plt.close(fig)


def chart_asg_scaling_timeline(out_file: Path, simulated: bool = True) -> None:
    """Illustrative timeline matching ASG target tracking (replace with CloudWatch export after live run)."""
    minutes = [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20]
    cpu = [18, 22, 68, 84, 76, 54, 48, 41, 24, 19, 17]
    instances = [2, 2, 2, 3, 4, 4, 4, 3, 2, 2, 2]

    fig, ax1 = plt.subplots(figsize=(11, 4.7), facecolor="#0b1120")
    sub = "Illustrative Target Model — replace with CloudWatch export after live AWS run" if simulated else "Measured AWS CloudWatch"
    style_axes(ax1, "EC2 Auto Scaling Group: CPU % vs Running Instances", "Elapsed Time (min)", "Avg ASG CPU Utilization (%)")
    fig.text(0.5, 0.015, sub, ha="center", color="#94a3b8", fontsize=8.5, style="italic")

    l1 = ax1.plot(minutes, cpu, marker="o", linewidth=2.6, color="#f59e0b", label="ASG Avg CPU (%)")
    l_thr = ax1.axhline(50, color="#ef4444", linestyle=":", linewidth=1.6, label="Target Tracking Threshold (50%)")
    ax1.set_ylim(0, 105)

    ax2 = ax1.twinx()
    ax2.set_ylabel("Running EC2 Instances", color="#38bdf8", fontsize=10)
    ax2.tick_params(colors="#38bdf8", labelsize=9)
    ax2.spines["right"].set_color("#38bdf8")
    ax2.set_ylim(0, 5.2)
    l2 = ax2.step(minutes, instances, where="post", linewidth=2.8, color="#38bdf8", label="EC2 Instances (min 2, max 4)")

    lines = l1 + [l_thr] + l2
    labels = [line.get_label() for line in lines]
    ax1.legend(lines, labels, loc="upper right", facecolor="#131c31", edgecolor="#334155", labelcolor="#f8fafc", fontsize=8.5)

    fig.tight_layout(rect=[0, 0.04, 1, 0.98])
    fig.savefig(out_file, dpi=180, facecolor="#0b1120")
    plt.close(fig)


def chart_sqs_lambda_scaling(out_file: Path, simulated: bool = True) -> None:
    """Illustrative SQS queue drain vs Lambda concurrent executions."""
    sec = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]
    queue = [0, 100, 86, 62, 34, 12, 2, 0, 0, 0, 0]
    conc = [0, 2, 12, 20, 18, 10, 3, 0, 0, 0, 0]

    fig, ax1 = plt.subplots(figsize=(11, 4.7), facecolor="#0b1120")
    sub = "Illustrative Target Model — replace with CloudWatch export after live AWS run" if simulated else "Measured AWS CloudWatch"
    style_axes(ax1, "Async Pipeline Scaling: SQS Queue Depth vs Lambda Concurrency", "Elapsed Time (sec)", "SQS Visible Messages")
    fig.text(0.5, 0.015, sub, ha="center", color="#94a3b8", fontsize=8.5, style="italic")

    b1 = ax1.bar(sec, queue, width=3.4, color="#6366f1", alpha=0.72, label="SQS Queue Depth (messages)")
    ax2 = ax1.twinx()
    ax2.set_ylabel("Lambda Concurrent Executions", color="#22c55e", fontsize=10)
    ax2.tick_params(colors="#22c55e", labelsize=9)
    ax2.spines["right"].set_color("#22c55e")
    ax2.set_ylim(0, 25)
    l2 = ax2.plot(sec, conc, marker="D", linewidth=2.6, color="#22c55e", label="Lambda Concurrency (cap=20)")

    handles = [b1] + l2
    labels = [h.get_label() for h in handles]
    ax1.legend(handles, labels, loc="upper right", facecolor="#131c31", edgecolor="#334155", labelcolor="#f8fafc", fontsize=8.5)

    fig.tight_layout(rect=[0, 0.04, 1, 0.98])
    fig.savefig(out_file, dpi=180, facecolor="#0b1120")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="loadtest/results.json")
    parser.add_argument("--outdir", default="loadtest/charts")
    parser.add_argument("--label", default="Local FastAPI Benchmark")
    args = parser.parse_args()

    out_dir = Path(args.outdir)
    out_dir.mkdir(parents=True, exist_ok=True)

    res_path = Path(args.results)
    if res_path.exists():
        results = json.loads(res_path.read_text(encoding="utf-8"))
        chart_throughput_latency(results, out_dir / "throughput_latency.png", args.label)
        print(f"Saved {out_dir / 'throughput_latency.png'}")

    chart_asg_scaling_timeline(out_dir / "asg_scaling_model.png", simulated=True)
    chart_sqs_lambda_scaling(out_dir / "sqs_lambda_scaling_model.png", simulated=True)
    print(f"Saved scaling model charts to {out_dir}")


if __name__ == "__main__":
    main()
