"""论文架构图：Ard 判定路径与方法路径。"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

plt.rcParams["font.family"] = "DejaVu Sans"

W, H = 6.6, 3.55
fig, ax = plt.subplots(figsize=(W, H))
ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")

EDGE = "#334155"; TXT = "#0f172a"
FILL = "#f1f5f9"; HL = "#dbeafe"; OK = "#dcfce7"; GAP = "#fee2e2"

def box(x, y, w, h, text, fill=FILL, fs=6.2, edge=EDGE, lw=0.8):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                 boxstyle="round,pad=0.010,rounding_size=0.025",
                 linewidth=lw, edgecolor=edge, facecolor=fill))
    ax.text(x + w/2, y + h/2, text, ha="center", va="center", fontsize=fs,
            color=TXT, linespacing=1.35)

def arr(p, q, rad=0.0, color=EDGE, ls="-"):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=7,
                 linewidth=0.75, color=color, linestyle=ls,
                 connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))

ax.text(0.04, 3.36, "(a) store and judgment", fontsize=7.2, fontweight="bold", color=EDGE)

# 第一行
box(0.04, 2.62, 0.90, 0.62, "observation\n$(z,\\,t,\\,u)$")
box(1.08, 2.70, 0.78, 0.46, "encode\nunits")
arr((0.94, 2.93), (1.08, 2.93))

ax.add_patch(FancyBboxPatch((2.00, 2.52), 1.30, 0.82,
             boxstyle="round,pad=0.012,rounding_size=0.03",
             linewidth=1.0, edgecolor="#1e40af", facecolor="#eff6ff"))
ax.text(2.65, 3.20, "Ard", ha="center", fontsize=7.8, fontweight="bold", color="#1e40af")
ax.text(2.65, 2.94, "S  F  M  P  H  T  R", ha="center", fontsize=6.6, color="#1e3a8a")
ax.text(2.65, 2.70, "records $(z,t,u)$", ha="center", fontsize=5.9, color="#1e3a8a")
arr((1.86, 2.93), (2.00, 2.93))

box(3.44, 2.66, 0.86, 0.54, "byte-exact\nsame zone", fill=HL)
arr((3.30, 2.93), (3.44, 2.93))

# 三个出口
x0 = 4.72
box(x0, 3.02, 1.80, 0.50, "matched (A or bare)\n$\\rightarrow$ add $A$ index", fill=OK, fs=6.0)
box(x0, 2.42, 1.80, 0.46, "matched (only $N$)\n$\\rightarrow$ add $N$ index", fill=FILL, fs=6.0)
box(x0, 1.62, 1.80, 0.56, "no match\n$\\rightarrow$ $N$ index + gap", fill=GAP, fs=6.0)
arr((4.30, 3.06), (x0, 3.27), rad=-0.05)
arr((4.30, 2.93), (x0, 2.65), rad=0.0)
arr((4.30, 2.80), (x0, 1.90), rad=0.05)

# 关闭与执行
box(x0, 0.86, 1.80, 0.50, "later match closes\n$\\rightarrow$ $N$+reason, $+2$", fill=OK, fs=6.0)
arr((x0+1.46, 1.62), (x0+1.46, 1.36), rad=0.0)
ax.text(x0+1.52, 1.46, "$-1$ on open", fontsize=5.5, color="#b91c1c",
        ha="left", va="center")

box(2.95, 0.86, 1.30, 0.50, "execute first,\njudge again", fs=6.0)
arr((x0, 1.11), (4.25, 1.11))
arr((2.95, 1.11), (0.49, 2.56), rad=0.30, color="#94a3b8", ls=(0, (3, 2)))
ax.text(1.36, 1.92, "next observation", fontsize=5.5, color="#64748b",
        ha="center", va="center", rotation=66)

ax.text(0.04, 0.62, "(b) methods from mappings", fontsize=7.2, fontweight="bold", color=EDGE)

box(0.04, 0.06, 1.02, 0.44, "$M$ mapping\nlink$_m$", fill=HL)
box(1.20, 0.06, 1.62, 0.44, "top sim / containment\norder by totals", fill=HL, fs=5.9)
arr((1.06, 0.28), (1.20, 0.28))
arr((2.90, 0.50), (3.55, 0.86), rad=-0.10)
ax.text(3.44, 0.60, "open gap", fontsize=5.5, color="#64748b", ha="left")

plt.tight_layout(pad=0.03)
fig.savefig("architecture.pdf")
fig.savefig("architecture.png", dpi=300)
print("ok")
