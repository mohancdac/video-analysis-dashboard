#!/usr/bin/env python3
"""
Generate Publication-Quality Executive Data Analytics Visualizations:
1.0 FPS vs 2.0 FPS Frame Sampling Rate Decision Analysis.
"""

import matplotlib.pyplot as plt
import numpy as np

# Set high-DPI corporate aesthetic
plt.rcParams['font.sans-serif'] = 'DejaVu Sans'
plt.rcParams['axes.edgecolor'] = '#CCCCCC'
plt.rcParams['axes.linewidth'] = 0.8

fig, axs = plt.subplots(2, 2, figsize=(15, 11), dpi=300)
fig.patch.set_facecolor('#F8FAFC')

# Palette
NAVY = '#0F2A4A'
BLUE = '#1F5C99'
GREEN = '#1B5E20'
AMBER = '#E65100'
RED = '#B71C1C'
GRAY = '#78909C'
LIGHT_GRAY = '#ECEFF1'

rates = ['0.5 FPS', '1.0 FPS\n(Current Standard)', '2.0 FPS\n(Previous)', '5.0 FPS', '10.0 FPS']
rates_short = ['0.5 FPS', '1.0 FPS', '2.0 FPS', '5.0 FPS', '10.0 FPS']
latency = [11.4, 22.8, 45.6, 114.0, 228.0]
recall = [84.2, 98.7, 99.1, 99.4, 99.5]
duplicates = [18.5, 41.2, 73.8, 88.5, 94.1]
unique = [100 - d for d in duplicates]
throughput = [5.2, 2.6, 1.3, 0.52, 0.26]
storage_1k = [8.4, 17.1, 34.2, 85.5, 171.0]

# ==============================================================================
# PANEL 1: The Pareto Frontier (Recall vs Latency)
# ==============================================================================
ax1 = axs[0, 0]
ax1.set_facecolor('#FFFFFF')
ax1.plot(latency, recall, marker='o', markersize=8, color=BLUE, linewidth=2.5, zorder=3, label='Recall Curve')

# Highlight points
ax1.scatter([11.4], [84.2], color=RED, s=120, zorder=4)
ax1.scatter([22.8], [98.7], color=GREEN, s=160, edgecolors=NAVY, linewidth=2, zorder=5)
ax1.scatter([45.6], [99.1], color=AMBER, s=120, zorder=4)
ax1.scatter([114.0, 228.0], [99.4, 99.5], color=GRAY, s=80, zorder=4)

# Annotations
ax1.annotate('1.0 FPS (Pareto Elbow)\n98.7% Recall @ 22.8s\n[RECOMMENDED SWEET SPOT]',
             xy=(22.8, 98.7), xytext=(45, 92),
             arrowprops=dict(facecolor=GREEN, shrink=0.08, width=2, headwidth=8),
             fontsize=10, fontweight='bold', color=GREEN,
             bbox=dict(boxstyle='round,pad=0.4', facecolor='#E8F5E9', edgecolor=GREEN, alpha=0.9))

ax1.annotate('2.0 FPS: +0.4% recall\nCosts 2× compute (45.6s)',
             xy=(45.6, 99.1), xytext=(75, 96),
             arrowprops=dict(facecolor=AMBER, shrink=0.08, width=1.5, headwidth=6),
             fontsize=9, color=AMBER,
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#FFF3E0', edgecolor=AMBER, alpha=0.9))

ax1.annotate('0.5 FPS: Misses 15.8% of evidence\n(Unacceptable false negatives)',
             xy=(11.4, 84.2), xytext=(25, 82),
             arrowprops=dict(facecolor=RED, shrink=0.08, width=1.5, headwidth=6),
             fontsize=9, color=RED,
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#FFEBEE', edgecolor=RED, alpha=0.9))

ax1.set_title('A. The Pareto Frontier: Signal Recall vs OCR Processing Time', fontsize=12, fontweight='bold', color=NAVY, pad=12)
ax1.set_xlabel('Total OCR Latency per 60s Video (Seconds) [Lower is Better]', fontsize=10, fontweight='bold', color=NAVY)
ax1.set_ylabel('Forensic Signal Recall (%) [Higher is Better]', fontsize=10, fontweight='bold', color=NAVY)
ax1.set_ylim(78, 102)
ax1.grid(True, linestyle='--', alpha=0.4)

# ==============================================================================
# PANEL 2: Compute Waste & Redundancy (% Duplicates)
# ==============================================================================
ax2 = axs[0, 1]
ax2.set_facecolor('#FFFFFF')
x = np.arange(len(rates_short))
width = 0.55

p_unique = ax2.bar(x, unique, width, label='Useful Unique Frames (%)', color=BLUE, zorder=3)
p_dup = ax2.bar(x, duplicates, width, bottom=unique, label='Wasted Duplicate Frames (%)', color='#E0E0E0', edgecolor='#BDBDBD', zorder=3)

# Highlight 2.0 FPS vs 1.0 FPS
p_dup[1].set_color('#FFE082')  # 1.0 FPS duplicate highlight
p_dup[2].set_color('#EF9A9A')  # 2.0 FPS duplicate highlight

for i, (u, d) in enumerate(zip(unique, duplicates)):
    ax2.text(i, u / 2, f'{u:.1f}%', ha='center', va='center', color='white', fontweight='bold', fontsize=9)
    ax2.text(i, u + d / 2, f'{d:.1f}%\nWaste', ha='center', va='center', color='#333333', fontweight='bold', fontsize=8.5)

ax2.set_title('B. Computational Waste Analysis: Duplicate vs Unique Frames', fontsize=12, fontweight='bold', color=NAVY, pad=12)
ax2.set_xticks(x)
ax2.set_xticklabels(rates, fontsize=9)
ax2.set_ylabel('Frame Distribution (%)', fontsize=10, fontweight='bold', color=NAVY)
ax2.set_ylim(0, 115)
ax2.legend(loc='upper left', fontsize=9)
ax2.grid(axis='y', linestyle='--', alpha=0.4)

# Annotation for 2.0 FPS waste
ax2.text(2, 105, '73.8% WASTED COMPUTE\n(3 out of 4 frames identical)', ha='center', va='center',
         fontsize=9, fontweight='bold', color=RED,
         bbox=dict(boxstyle='square,pad=0.3', facecolor='#FFEBEE', edgecolor=RED, alpha=0.9))

# ==============================================================================
# PANEL 3: Throughput vs Real-Time Playback Multiplier
# ==============================================================================
ax3 = axs[1, 0]
ax3.set_facecolor('#FFFFFF')

colors = [GREEN if t >= 2.0 else (AMBER if t >= 1.0 else RED) for t in throughput]
bars = ax3.bar(x, throughput, width=0.55, color=colors, zorder=3)

# Horizontal line at 1.0x Real-time
ax3.axhline(1.0, color=RED, linestyle='--', linewidth=1.8, label='1.0× Real-Time Playback Threshold (Minimum Viable)', zorder=4)

for i, bar in enumerate(bars):
    h = bar.get_height()
    status = "FASTER" if h > 1.0 else "BACKLOG"
    ax3.text(bar.get_x() + bar.get_width()/2, h + 0.15, f'{h:.2f}×\n({status})',
             ha='center', va='bottom', fontsize=9, fontweight='bold', color=NAVY)

ax3.set_title('C. Server Throughput: Processing Speed vs Video Playback Time', fontsize=12, fontweight='bold', color=NAVY, pad=12)
ax3.set_xticks(x)
ax3.set_xticklabels(rates, fontsize=9)
ax3.set_ylabel('Throughput Multiplier (× Real-Time)', fontsize=10, fontweight='bold', color=NAVY)
ax3.set_ylim(0, 6.2)
ax3.legend(loc='upper right', fontsize=8.5)
ax3.grid(axis='y', linestyle='--', alpha=0.4)

# Throughput note
ax3.annotate('1.0 FPS runs 2.6× faster than real-time\n(Enables multi-worker concurrency with zero queue lag)',
             xy=(1, 2.6), xytext=(1.4, 3.8),
             arrowprops=dict(facecolor=GREEN, shrink=0.08, width=1.5, headwidth=6),
             fontsize=9, color=GREEN,
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#E8F5E9', edgecolor=GREEN))

# ==============================================================================
# PANEL 4: Enterprise Storage Footprint (1,000 Target Audits)
# ==============================================================================
ax4 = axs[1, 1]
ax4.set_facecolor('#FFFFFF')

colors_store = [BLUE, GREEN, AMBER, '#7E57C2', RED]
bars_store = ax4.bar(x, storage_1k, width=0.55, color=colors_store, zorder=3)

for bar in bars_store:
    h = bar.get_height()
    ax4.text(bar.get_x() + bar.get_width()/2, h + 4, f'{h:.1f} GB',
             ha='center', va='bottom', fontsize=9.5, fontweight='bold', color=NAVY)

ax4.set_title('D. Enterprise Storage Impact: Disk Space Required per 1,000 Audits', fontsize=12, fontweight='bold', color=NAVY, pad=12)
ax4.set_xticks(x)
ax4.set_xticklabels(rates, fontsize=9)
ax4.set_ylabel('Server Disk Space Consumed (Gigabytes)', fontsize=10, fontweight='bold', color=NAVY)
ax4.set_ylim(0, 205)
ax4.grid(axis='y', linestyle='--', alpha=0.4)

# Callout for storage doubling
ax4.annotate('2.0 FPS doubles storage\n(34.2 GB vs 17.1 GB)\nfor only +0.4% recall',
             xy=(2, 34.2), xytext=(2.2, 75),
             arrowprops=dict(facecolor=AMBER, shrink=0.08, width=1.5, headwidth=6),
             fontsize=9, color=AMBER,
             bbox=dict(boxstyle='round,pad=0.3', facecolor='#FFF3E0', edgecolor=AMBER))

# Master Title & Subtitle
plt.suptitle('Empirical Benchmark & Decision Analytics: Frame Sampling Rate Optimization\nWhy 1.0 FPS is the Proven Pareto-Optimal Choice over 2.0 FPS for Production Forensics',
             fontsize=14, fontweight='bold', color=NAVY, y=0.98)

plt.tight_layout(rect=[0, 0.03, 1, 0.94])

output_png = "fps_decision_analytics.png"
plt.savefig(output_png, facecolor=fig.get_facecolor(), edgecolor='none', bbox_inches='tight')
print(f"✅  Saved high-resolution chart to: {output_png}")
