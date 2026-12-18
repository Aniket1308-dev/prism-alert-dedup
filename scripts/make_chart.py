"""Draw docs/before_after.png from results/evaluation.json (needs matplotlib; dev only)."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

d = json.loads(Path("results/evaluation.json").read_text())
base, svc, easy = d["baseline"], d["service"], d["service_easy_only"]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1.25, 1]})

labels = ["Precision", "Recall", "Recall\n(excl. vague\nheadlines)"]
b_vals = [base["precision"]["mean"], base["recall"]["mean"], base["recall"]["mean"]]
s_vals = [svc["precision"]["mean"], svc["recall"]["mean"], easy["recall"]["mean"]]
x = range(len(labels))
w = 0.36
r1 = ax1.bar([i - w / 2 for i in x], b_vals, w, label="Identical-headline baseline", color="#B3B3B3")
r2 = ax1.bar([i + w / 2 for i in x], s_vals, w, label="This service", color="#534AB7")
for r in list(r1) + list(r2):
    ax1.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.015, f"{r.get_height():.2f}", ha="center", fontsize=9)
ax1.set_xticks(list(x), labels)
ax1.set_ylim(0, 1.3)
ax1.set_title("Matching quality (mean of 10 synthetic seeds)", fontsize=11)
ax1.legend(frameon=False, loc="upper center", ncol=2, fontsize=9)

names = ["Alerts in", "Baseline\nevents", "Service\nevents", "True\nevents"]
vals = [d["alerts"], base["predicted_events"]["mean"], svc["predicted_events"]["mean"], d["true_events"]]
colors = ["#D1D1D1", "#B3B3B3", "#534AB7", "#0F6E56"]
bars = ax2.bar(names, vals, color=colors)
for r in bars:
    ax2.text(r.get_x() + r.get_width() / 2, r.get_height() + 3, f"{r.get_height():.0f}", ha="center", fontsize=9)
ax2.set_title("Feed size: alerts vs events", fontsize=11)
ax2.set_ylim(0, max(vals) * 1.15)

for ax in (ax1, ax2):
    ax.spines[["top", "right"]].set_visible(False)
fig.text(0.5, 0.005, "Synthetic data written by the same author as the matcher: a logic check, not a measure of real-world accuracy.",
         ha="center", fontsize=8, color="#5E5E5E")
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig("docs/before_after.png", dpi=150)
print("saved docs/before_after.png")
