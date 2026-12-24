from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data_cleaned"
CHARTS_DIR = ROOT / "docs" / "charts"
REPORT_DIR = ROOT / "report"

COLORS = {
    "slate": "#1E293B",
    "muted": "#64748B",
    "teal": "#0F766E",
    "red": "#B91C1C",
    "amber": "#B45309",
    "blue": "#1D4ED8",
    "grid": "#E2E8F0",
    "bg_soft": "#F8FAFC",
}


def fmt_inr(val: float, decimals: int = 2) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}₹{abs(val):,.{decimals}f}"


def configure_matplotlib() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.edgecolor": "#CBD5E1",
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "grid.color": "#E2E8F0",
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })


def make_chart_waterfall(ue_seg: pd.DataFrame) -> Path:
    """Chart 1: Night vs Day per-order contribution margin bridge."""
    night = ue_seg[ue_seg["segment"].str.startswith("Night")].iloc[0]
    day = ue_seg[ue_seg["segment"].str.startswith("Day")].iloc[0]

    steps = [
        "Goods Margin\n(22% Net GMV)",
        "Delivery\nFee",
        "Net\nRevenue",
        "Rider\nCost",
        "Packaging\nCost",
        "Variable\nMargin",
        "Night Store\nCost",
        "Contribution\nMargin",
    ]
    n_vals = [
        night["goods_margin_per_order"],
        night["delivery_fee_per_order"],
        night["net_revenue_per_order"],
        night["rider_cost_per_order"],
        night["packaging_cost_per_order"],
        night["variable_margin_per_order"],
        night["night_store_cost_per_order"],
        night["contribution_margin_per_order"],
    ]
    d_vals = [
        day["goods_margin_per_order"],
        day["delivery_fee_per_order"],
        day["net_revenue_per_order"],
        day["rider_cost_per_order"],
        day["packaging_cost_per_order"],
        day["variable_margin_per_order"],
        0.0,
        day["contribution_margin_per_order"],
    ]

    x = np.arange(len(steps))
    w = 0.36
    fig, ax = plt.subplots(figsize=(9.5, 4.1))
    b1 = ax.bar(x - w / 2, n_vals, width=w, color=COLORS["red"], alpha=0.88, label="Night (00-04 IST)")
    b2 = ax.bar(x + w / 2, d_vals, width=w, color=COLORS["teal"], alpha=0.88, label="Day (04-23 IST)")
    ax.axhline(0, color=COLORS["slate"], linewidth=0.9)

    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            if abs(h) < 0.01:
                continue
            va = "bottom" if h >= 0 else "top"
            offset = 2.5 if h >= 0 else -3.0
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                h + offset,
                f"{'-₹' if h < 0 else '₹'}{abs(h):.0f}",
                ha="center",
                va=va,
                fontsize=7.5,
                color=COLORS["slate"],
            )

    ax.set_xticks(x)
    ax.set_xticklabels(steps, fontsize=8.5)
    ax.set_ylabel("INR per order", fontsize=9)
    ax.set_ylim(-92, 162)
    ax.legend(frameon=False, loc="upper right", fontsize=8.5)
    ax.set_title(
        f"Night orders earn {fmt_inr(night['variable_margin_per_order'])} variable margin "
        f"but lose {fmt_inr(night['contribution_margin_per_order'])}/order after store overhead",
        fontsize=10.5,
        fontweight="bold",
        color=COLORS["slate"],
        loc="left",
        pad=10,
    )
    fig.tight_layout()
    out = CHARTS_DIR / "chart_1_waterfall.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def make_chart_city_hour(ue_city: pd.DataFrame, ue_hb: pd.DataFrame) -> Path:
    """Chart 2: Night CM/order by city and by hour band (hourly fixed-cost basis)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.8))

    # Left: by City
    c_df = ue_city.sort_values("contribution_margin_per_order")
    c_colors = [COLORS["red"] if v < -20 else COLORS["amber"] for v in c_df["contribution_margin_per_order"]]
    bars1 = ax1.barh(c_df["city"], c_df["contribution_margin_per_order"], color=c_colors, height=0.55)
    ax1.axvline(0, color=COLORS["slate"], linewidth=0.9)
    ax1.set_xlim(-66, 6)
    ax1.set_xlabel("Contribution margin / night order (INR)", fontsize=8.5)
    ax1.set_title("Hyderabad & Gurugram drive the steepest losses", fontsize=9.0, fontweight="bold", loc="left", color=COLORS["slate"])
    for bar, (_, r) in zip(bars1, c_df.iterrows()):
        v = bar.get_width()
        label_txt = f"{fmt_inr(v)} ({r['orders_per_store_night']:.1f}/night)"
        if v < -30:
            ax1.text(v + 1.5, bar.get_y() + bar.get_height() / 2, label_txt, ha="left", va="center", fontsize=7.6, color="white", fontweight="bold")
        else:
            ax1.text(v - 1.5, bar.get_y() + bar.get_height() / 2, label_txt, ha="right", va="center", fontsize=7.6, color=COLORS["slate"])

    # Right: by Hour Band (hourly fixed cost Rs 575 / store-hour)
    h_df = ue_hb.sort_values("hour_band")
    h_colors = [COLORS["teal"] if v >= 0 else COLORS["red"] for v in h_df["cm_hourly_fixed_per_order"]]
    bars2 = ax2.bar(h_df["hour_band"], h_df["cm_hourly_fixed_per_order"], color=h_colors, width=0.55)
    ax2.axhline(0, color=COLORS["slate"], linewidth=0.9)
    ax2.set_ylim(-154, 26)
    ax2.set_ylabel("CM / order at ₹575/store-hour (INR)", fontsize=8.5)
    ax2.set_title("00-01 AM breaks even; 02-04 AM collapses", fontsize=9.0, fontweight="bold", loc="left", color=COLORS["slate"])
    for bar, (_, r) in zip(bars2, h_df.iterrows()):
        v = bar.get_height()
        va = "bottom" if v >= 0 else "top"
        off = 2.5 if v >= 0 else -3.5
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            v + off,
            f"{fmt_inr(v)}\n({r['share_of_night_orders_pct']:.1f}%)",
            ha="center",
            va=va,
            fontsize=7.5,
            color=COLORS["slate"],
        )

    fig.tight_layout(w_pad=2.5)
    out = CHARTS_DIR / "chart_2_city_hour_cm.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def make_chart_novelty(nov: pd.DataFrame, trend_tests: dict) -> Path:
    """Chart 3: Weekly free-delivery lift decay and variable margin erosion."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.7))

    w = nov["week_num"]
    ax1.plot(w, nov["orders_lift_pct"], marker="o", color=COLORS["teal"], linewidth=2.2, label="Night orders/user lift")
    ax1.plot(w, nov["conv_lift_pct"], marker="s", color=COLORS["blue"], linewidth=1.8, linestyle="--", label="Conversion lift")
    ax1.axhline(0, color=COLORS["muted"], linewidth=1.0, linestyle=":")
    for xi, yi in zip(w, nov["orders_lift_pct"]):
        lbl = "0.0%" if abs(yi) < 0.05 else f"{yi:+.1f}%"
        ax1.text(xi, yi + 1.4, lbl, ha="center", va="bottom", fontsize=7.5, color=COLORS["slate"])
    ax1.set_xticks(w)
    ax1.set_ylim(-9, 44)
    ax1.set_xlabel("Week", fontsize=8.5)
    ax1.set_ylabel("Lift vs Control (%)", fontsize=8.5)
    ax1.legend(frameon=False, loc="upper right", fontsize=8)
    slope_p = trend_tests["night_orders"]["p_value"]
    ax1.set_title(
        f"Order lift decayed from +36.6% (W9) to 0.0% (W16)\n(linear decay p = {slope_p:.1e})",
        fontsize=8.8,
        fontweight="bold",
        loc="left",
        color=COLORS["slate"],
    )

    bars = ax2.bar(w, nov["vm_diff_inr"], color=COLORS["red"], alpha=0.86, width=0.58)
    ax2.axhline(0, color=COLORS["slate"], linewidth=0.9)
    for bar in bars:
        v = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, v - 0.08, f"{fmt_inr(v)}", ha="center", va="top", fontsize=7.5, color=COLORS["slate"])
    ax2.set_xticks(w)
    ax2.set_ylim(-2.55, 0.25)
    ax2.set_xlabel("Week", fontsize=8.5)
    ax2.set_ylabel("Var. Margin / User Diff (INR)", fontsize=8.5)
    ax2.set_title(
        "Waiving ₹25 delivery fee destroyed margin\nevery week (-₹12.73/user cumulative)",
        fontsize=8.8,
        fontweight="bold",
        loc="left",
        color=COLORS["slate"],
    )

    fig.tight_layout(w_pad=3.0)
    out = CHARTS_DIR / "chart_3_novelty_decay.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


def make_chart_forecast(fc_hist: pd.DataFrame, fc_pred: pd.DataFrame) -> Path:
    """Chart 4: W9-W16 actuals and W17-W20 night demand forecast with 80/95% PIs."""
    hist = fc_hist[fc_hist["scope"] == "Overall"].sort_values("week_num")
    sq = fc_pred[(fc_pred["scope"] == "Overall") & (fc_pred["scenario"] == "Status Quo (Damped Holt)")].sort_values("week_num")
    rm = fc_pred[(fc_pred["scope"] == "Overall") & (fc_pred["scenario"] != "Status Quo (Damped Holt)")].sort_values("week_num")

    fig, ax = plt.subplots(figsize=(9.5, 3.6))
    ax.plot(hist["week_num"], hist["orders"], marker="o", color=COLORS["slate"], linewidth=2.2, label="Actual night orders (W9-W16)")

    last_w = int(hist["week_num"].iloc[-1])
    last_y = float(hist["orders"].iloc[-1])
    xw = [last_w] + sq["week_num"].tolist()
    yw = [last_y] + sq["forecast_orders"].tolist()
    lo95 = [last_y] + sq["pi95_low"].tolist()
    hi95 = [last_y] + sq["pi95_high"].tolist()
    lo80 = [last_y] + sq["pi80_low"].tolist()
    hi80 = [last_y] + sq["pi80_high"].tolist()

    ax.fill_between(xw, lo95, hi95, color=COLORS["teal"], alpha=0.10, label="95% prediction interval")
    ax.fill_between(xw, lo80, hi80, color=COLORS["teal"], alpha=0.20, label="80% prediction interval")
    ax.plot(xw, yw, marker="o", color=COLORS["teal"], linewidth=2.2, label="Status Quo forecast (Damped Holt)")
    ax.plot(
        [last_w] + rm["week_num"].tolist(),
        [last_y] + rm["forecast_orders"].tolist(),
        marker="s",
        color=COLORS["amber"],
        linestyle="--",
        linewidth=1.8,
        label="Remove Free Delivery scenario",
    )

    for xi, yi in zip(hist["week_num"], hist["orders"]):
        ax.text(xi, yi + 28, f"{int(yi):,}", ha="center", va="bottom", fontsize=7.5, color=COLORS["slate"])
    for _, r in sq.iterrows():
        ax.text(r["week_num"], r["forecast_orders"] + 32, f"{r['forecast_orders']:,.0f}", ha="center", va="bottom", fontsize=7.5, color=COLORS["teal"], fontweight="bold")

    ax.axvline(16.5, color=COLORS["muted"], linestyle=":", linewidth=1.0)
    ax.set_xticks(list(range(9, 21)))
    ax.set_ylim(3150, 4150)
    ax.set_xlabel("Week", fontsize=8.5)
    ax.set_ylabel("Weekly night orders", fontsize=8.5)
    ax.legend(frameon=False, loc="upper right", ncol=2, fontsize=8)
    ax.set_title(
        "Night demand stabilizes near ~3,540 orders/week; ending free delivery saves ~₹44.4k/week",
        fontsize=9.2,
        fontweight="bold",
        loc="left",
        color=COLORS["slate"],
    )
    fig.tight_layout()
    out = CHARTS_DIR / "chart_4_forecast.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    return out


class MemoTrackerDoc(BaseDocTemplate):
    """Track which page the post-memo PageBreak lands on to enforce a strict 1-page CFO memo."""

    def __init__(self, filename, **kwargs):
        super().__init__(filename, **kwargs)
        self.memo_end_page = None

    def handle_flowable(self, flowables):
        if flowables and getattr(flowables[0], "_is_memo_break", False):
            self.memo_end_page = self.page
        super().handle_flowable(flowables)


def make_table(data: list[list], col_widths: list[float], font_reg: str, font_bold: str, align_right_cols: set[int] | None = None, pad_v: float = 3.5) -> Table:
    align_right_cols = align_right_cols or set()
    hdr_left = ParagraphStyle("th_l", fontName=font_bold, fontSize=7.8, leading=9.8, textColor=colors.white, alignment=0)
    hdr_right = ParagraphStyle("th_r", fontName=font_bold, fontSize=7.8, leading=9.8, textColor=colors.white, alignment=2)
    cell_left = ParagraphStyle("td_l", fontName=font_reg, fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=0)
    cell_right = ParagraphStyle("td_r", fontName=font_reg, fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)

    wrapped = []
    for r_idx, row in enumerate(data):
        w_row = []
        for c_idx, val in enumerate(row):
            if isinstance(val, Paragraph):
                w_row.append(val)
            else:
                st = (hdr_right if c_idx in align_right_cols else hdr_left) if r_idx == 0 else (cell_right if c_idx in align_right_cols else cell_left)
                txt = str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                w_row.append(Paragraph(txt, st))
        wrapped.append(w_row)

    t = Table(wrapped, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    t.setStyle(TableStyle(style))
    return t


def build_pdf(
    audit: dict,
    s2: dict,
    s3: dict,
    s4: dict,
    ue_seg: pd.DataFrame,
    ue_city: pd.DataFrame,
    ue_hb: pd.DataFrame,
    chart_paths: dict[str, Path],
) -> tuple[Path, int, int]:
    """Compile PDF report with Page 1 strictly locked to the 1-page CFO Memo."""
    ttf_dir = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont("DV", str(ttf_dir / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DVB", str(ttf_dir / "DejaVuSans-Bold.ttf")))

    styles = {
        "title": ParagraphStyle("title", fontName="DVB", fontSize=14.5, leading=18, textColor=colors.HexColor("#0F172A")),
        "subtitle": ParagraphStyle("subtitle", fontName="DV", fontSize=9.0, leading=12.5, textColor=colors.HexColor("#475569")),
        "h1": ParagraphStyle("h1", fontName="DVB", fontSize=12.0, leading=15, textColor=colors.HexColor("#0F172A"), spaceBefore=4, spaceAfter=4),
        "h2": ParagraphStyle("h2", fontName="DVB", fontSize=9.5, leading=13, textColor=colors.HexColor("#0F766E"), spaceBefore=5, spaceAfter=2),
        "body": ParagraphStyle("body", fontName="DV", fontSize=8.7, leading=12.2, textColor=colors.HexColor("#1E293B"), alignment=TA_LEFT, spaceAfter=3.5),
        "memo_body": ParagraphStyle("memo_body", fontName="DV", fontSize=8.6, leading=12.0, textColor=colors.HexColor("#1E293B"), spaceAfter=4),
        "callout": ParagraphStyle("callout", fontName="DVB", fontSize=9.2, leading=13.0, textColor=colors.HexColor("#0F172A")),
        "small": ParagraphStyle("small", fontName="DV", fontSize=7.8, leading=10.5, textColor=colors.HexColor("#475569")),
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out_pdf = REPORT_DIR / "Zippto_Night_Owl_Report.pdf"

    page_w, page_h = A4
    margin_x = 16 * mm
    margin_y = 14 * mm
    usable_w = page_w - 2 * margin_x

    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("DV", 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(margin_x, 8 * mm, "Zippto Night Owl Analysis | Round 2 Build")
        canvas.drawRightString(page_w - margin_x, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = MemoTrackerDoc(
        str(out_pdf),
        pagesize=A4,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_y,
        bottomMargin=margin_y,
    )
    frame = Frame(margin_x, margin_y, usable_w, page_h - 2 * margin_y, id="main", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)
    doc.addPageTemplates([PageTemplate(id="base", frames=[frame], onPage=draw_footer)])

    # Extract verified metrics for crisp prose
    q1 = s2["Q1"][0]["delivered_orders"]
    q2 = {r["city"]: r["net_gmv"] for r in s2["Q2"]}
    q3 = s2["Q3"][0]
    q4 = {r["segment"]: r for r in s2["Q4"]}
    q5 = {r["segment"]: r for r in s2["Q5"]}
    q6 = {r["segment"]: r for r in s2["Q6"]}
    q7 = {r["city"]: r for r in s2["Q7"]}
    q8 = s2["Q8"][0]
    q9 = {r["segment"]: r for r in s2["Q9"]}
    q10 = s2["Q10"][0]
    q11 = s2["Q11"][0]
    q12 = {r["experiment_group"]: r for r in s2["Q12"]}

    night_seg = ue_seg[ue_seg["segment"].str.startswith("Night")].iloc[0]
    day_seg = ue_seg[ue_seg["segment"].str.startswith("Day")].iloc[0]
    eff_map = {r["metric"]: r for r in s3["effects"]}
    nov_w9 = s3["weekly_novelty"][0]
    nov_w16 = s3["weekly_novelty"][-1]
    fc_notes = s4["forecast_notes"]
    fc_sq = [r for r in s4["forecast_overall"] if r["scenario"] == "Status Quo (Damped Holt)"]
    fc_tot = sum(r["forecast_orders"] for r in fc_sq)

    story = []

    # ==================== PAGE 1: STRICTLY 1-PAGE CFO MEMO (M6) ====================
    story.append(Paragraph("MEMORANDUM: ZIPPTO NIGHT OWL (00:00–04:00 IST)", styles["title"]))
    story.append(Spacer(1, 2 * mm))
    memo_hdr = Table(
        [
            [Paragraph("<b>TO:</b> Chief Financial Officer, Zippto", styles["small"]), Paragraph("<b>DATE:</b> 24 December 2026", styles["small"])],
            [Paragraph("<b>FROM:</b> Analytics & Strategy", styles["small"]), Paragraph("<b>SCOPE:</b> 8-Week Launch (28 Sep – 22 Nov 2026)", styles["small"])],
            [Paragraph("<b>SUBJECT:</b> Night delivery is losing ₹715k in 8 weeks — end free delivery and cut 02:00–04:00 AM hours", styles["small"]), ""],
        ],
        colWidths=[usable_w * 0.56, usable_w * 0.44],
    )
    memo_hdr.setStyle(TableStyle([
        ("SPAN", (0, 2), (1, 2)),
        ("LINEBELOW", (0, 2), (1, 2), 1.0, colors.HexColor("#0F766E")),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(memo_hdr)
    story.append(Spacer(1, 3 * mm))

    decision_box = Table(
        [[Paragraph(
            "<b>DECISION: MODIFY, DO NOT EXPAND OR FULLY SHUT DOWN.</b><br/>"
            "(1) End the ₹25 free night-delivery subsidy immediately across all cities (+₹44.4k/week fee savings). "
            "(2) Trim operating hours from 00:00–04:00 IST to <b>00:00–02:00 IST</b> (eliminating 02:00–04:00, which loses -₹128/order in 03–04) "
            "and exit night operations in <b>Hyderabad (-₹54.67/order)</b> and <b>Gurugram (-₹53.49/order)</b> unless store fixed cost falls below ₹1,100/night. "
            "Keep 00:00–02:00 IST in Bengaluru and Mumbai, where volume supports near-breakeven.",
            styles["memo_body"],
        )]],
        colWidths=[usable_w],
    )
    decision_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F0FDFA")),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#0F766E")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(decision_box)
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Three Pieces of Evidence", styles["h2"]))
    story.append(Paragraph(
        f"<b>1. Variable margin is positive (+₹45.87/order), but store overhead drives a -₹714,893 night loss.</b> "
        f"Across 29,343 night orders (16.89% of post-launch volume), gross AOV is ₹475.08 (vs. ₹575.30 day) and net revenue is ₹110.87. "
        f"After ₹58.00 rider payout and ₹7.00 packaging, night orders clear +₹45.87 in variable margin. "
        f"However, 896 store-nights (16 stores × 56 nights × ₹2,300) cost ₹2,060,800 (₹70.23/order), leaving full CM at <b>-₹24.36/order</b> (vs. +₹94.88 day). "
        f"Losses concentrate in Hyderabad (-₹54.67/order) and Gurugram (-₹53.49/order), while Bengaluru (-₹4.69) and Mumbai (-₹12.34) carry 2× higher density. "
        f"On an hourly fixed-cost basis (₹575/store-hour), 00:00–01:00 IST (41.9% of night orders) earns <b>+₹3.97/order</b>, whereas 03:00–04:00 IST (10.1%) loses <b>-₹128.06/order</b>.",
        styles["memo_body"],
    ))
    story.append(Paragraph(
        f"<b>2. Free night delivery failed its ROI hurdle (-₹12.73/user) and its volume lift decayed to zero by Week 16.</b> "
        f"In a clean 42,000-user experiment (SRM p = {s3['srm']['p_value']:.2f}), waiving the ₹25 delivery fee raised night orders/user by "
        f"+14.85% (0.7467 vs. 0.6501, p = 1.66e-10) with unchanged AOV (+₹0.99, p = 0.71). "
        f"Because variable margin fell 41.8% (₹59.13 → ₹34.43/order), breaking even required a <b>+{s3['breakeven_order_lift_pct']:.1f}%</b> lift. "
        f"Instead, treatment destroyed <b>-₹12.73/assigned user</b> (-₹261,130 total, p = 7.31e-54). Worse, order lift fell from "
        f"<b>+{nov_w9['orders_lift_pct']:.1f}% in Week 9</b> to <b>{nov_w16['orders_lift_pct']:+.2f}% in Week 16</b> (p = 0.994; decay p = 5.37e-14).",
        styles["memo_body"],
    ))
    story.append(Paragraph(
        f"<b>3. Night service creates habit without cannibalizing day orders, but daytime halo does not cover night losses.</b> "
        f"Night repeat rate is 85.72% (7,687 of 8,968 buyers) with 80.31% on-time delivery (vs. 66.58% day). "
        f"Randomized DiD shows zero day-order cannibalization (+0.039 day orders/user, p = 0.13; +₹38.53 day GMV/user, p = 0.018), "
        f"yet total day+night variable margin remains <b>-₹7.75/user</b> (p = 0.014). Demand for W17–W20 plateaus at ~3,540 orders/week; "
        f"removing free delivery preserves ~3,520 orders/week while saving ~₹44.4k/week in waived fees.",
        styles["memo_body"],
    ))

    story.append(Paragraph("Key Risks & Immediate Actions", styles["h2"]))
    risk_rows = [
        ["Risk / Assumption", "Mitigation & 30-Day Action"],
        ["Fixed cost stickiness: cutting 02-04 AM only saves ₹1,150/store-night if dark-store rent & night staff shifts flex proportionally.", "Confirm shift scheduling & utility flex with Ops before cutting 02:00–04:00; if ₹2,300/night is indivisible, pause Hyderabad & Gurugram night stores entirely (eliminates -₹557k net night loss and ₹1.03M store overhead)."],
        ["Paid-fee backlash: charging ₹25 to prior free-delivery users could trigger short-term churn beyond W16 convergence.", "Monitor Week 17–18 cohort retention; test a ₹15 fee or ₹499+ minimum basket threshold in Bengaluru/Mumbai instead of blanket ₹0 delivery."],
        ["Higher night refund rate (2.72% GMV vs. 1.81% day) erodes margin even with fast 80.31% delivery.", "Audit cold-chain / picking accuracy on night shifts; cutting night refunds to day's 1.81% adds ~₹1/order and protects repeat trust."],
    ]
    story.append(make_table(risk_rows, [usable_w * 0.44, usable_w * 0.56], "DV", "DVB", pad_v=3.5))

    mb = PageBreak()
    mb._is_memo_break = True
    story.append(mb)

    # ==================== PAGE 2: M1 DATA QUALITY ====================
    story.append(Paragraph("M1: Data Quality & Reconciliation Audit", styles["h1"]))
    story.append(Paragraph(
        f"Raw dataset/orders.csv contains {audit['raw_orders_rows']:,} rows over 16 weeks (3 Aug – 23 Nov 2026 IST). "
        "Before computing any business metric, all timestamps were converted to naive Asia/Kolkata, city spellings were standardized, "
        "duplicates were removed at the order_id level, and test/cancelled rows were separated.",
        styles["body"],
    ))
    dup = audit["deduplication"]
    m1_tbl = [
        ["Pipeline Stage", "Rows Removed", "Remaining", "Rule & Verification"],
        ["Raw orders.csv", "—", f"{audit['raw_orders_rows']:,}", f"{audit['raw_utc_rows_legacy_pos']:,} UTC (legacy_pos) + {audit['raw_ist_rows_app']:,} IST (app)"],
        ["Exact duplicate rows", f"-{dup['exact_duplicate_rows']:,}", f"{audit['raw_orders_rows'] - dup['exact_duplicate_rows']:,}", "Identical across all 15 raw columns"],
        ["Cross-system / spelling order_id dups", f"-{dup['non_exact_duplicate_order_id_rows']:,}", f"{dup['rows_after_dedup']:,}", "1,547 app+legacy_pos, 892 app+app, 130 legacy+legacy; 0 business diffs"],
        ["Test orders (is_test = True)", f"-{audit['test_rows_removed_after_dedup']:,}", f"{audit['non_test_dedup_rows']:,}", "870 DELIVERED + 30 CANCELLED (all lacked customers.csv match)"],
        ["Separate REFUNDED rows (-R)", f"-{audit['refunds_clean_rows']:,}", f"{audit['non_test_dedup_rows'] - audit['refunds_clean_rows']:,}", "All 10,005 map 1-to-1 to cleaned DELIVERED orders via base_order_id"],
        ["Exclude CANCELLED orders", f"-{audit['non_test_status_counts']['CANCELLED']:,}", f"{audit['orders_clean_rows']:,}", "3,724 pre-launch; 4,937 post-launch (3,684 day, 1,253 night)"],
        ["Final orders_clean (DELIVERED)", "—", f"{audit['orders_clean_rows']:,}", f"{audit['raw_orders_rows'] - audit['orders_clean_rows']:,} pre-launch? No: 143,255 pre + {audit['post_launch_delivered_orders']:,} post-launch"],
    ]
    # Fix exact pre-launch note cleanly
    m1_tbl[-1][3] = f"143,255 pre-launch (W1-W8) + {audit['post_launch_delivered_orders']:,} post-launch (W9-W16)"
    story.append(make_table(m1_tbl, [usable_w * 0.30, usable_w * 0.14, usable_w * 0.13, usable_w * 0.43], "DV", "DVB", {1, 2}))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Critical Cleaning Findings", styles["h2"]))
    findings = [
        f"<b>Mixed UTC/IST timestamps (Q11):</b> {audit['raw_utc_rows_legacy_pos']:,} raw rows in legacy_pos carried UTC 'Z' timestamps. Converting to IST before tagging hour prevented misclassifying late-evening IST orders and confirmed 0 night orders occurred pre-launch or at 04:00:00.",
        f"<b>Duplicate order_id trap (Q10):</b> Exact row deduplication catches only {dup['exact_duplicate_rows']:,} rows; {dup['non_exact_duplicate_order_id_rows']:,} additional pairs had identical order_ids and business values across app (IST) and legacy_pos (UTC) or messy city casing. Total removed: {dup['total_duplicate_order_id_rows_removed']:,} ({int(q10['non_refund_order_dups']):,} order + {int(q10['refund_row_dups']):,} -R refund duplicates).",
        f"<b>City normalization:</b> Standardized {audit['city_variant_rows_fixed']:,} rows across 13 raw variants including trailing spaces ('bengaluru ', 'hyderabad ', 'Bangalore', 'BLR', 'Bombay', 'Gurgaon', 'Hyd'). Verified 0 mismatches against stores, riders, and customers tables.",
        f"<b>Refund timestamp attribution & 56-night boundary:</b> All {audit['refund_timestamp_audit']['refund_rows_total']:,} refund rows carry timestamps hours after delivery; {audit['refund_timestamp_audit']['refund_night_flag_differs_from_parent']:,} flip between day and night, {audit['refund_timestamp_audit']['refund_launch_flag_differs_from_parent']} pre-launch orders carry post-launch refund timestamps, and all {audit['refund_timestamp_audit']['refund_rows_on_2026_11_23']} rows on 2026-11-23 are refunds from 2026-11-22 orders. Attaching refunds to parent orders fixes timing and confirms exactly {audit['post_launch_nights']} post-launch nights (896 store-nights).",
    ]
    for f_txt in findings:
        story.append(Paragraph(f"- {f_txt}", styles["body"]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Cleaned Dimension & Calendar Coverage", styles["h2"]))
    dim_tbl = [
        ["Output Table (data_cleaned/)", "Rows", "Key Invariants Verified"],
        ["orders_clean.parquet", f"{audit['orders_clean_rows']:,}", f"100% DELIVERED, IST range {audit['ist_min_delivered']} to {audit['ist_max_delivered']}"],
        ["refunds_clean.parquet", f"{audit['refunds_clean_rows']:,}", "0 unmatched, 0 duplicate refunds per order, 66 full / 9,939 partial refunds"],
        ["customers_clean.parquet", f"{audit['customers_rows']:,}", "Joined 1-to-1 with experiment_assignment.csv (21,098 free_delivery / 20,902 control)"],
        ["stores_clean.parquet & riders_clean.parquet", f"{audit['stores_rows']} / {audit['riders_rows']}", f"{audit['night_enabled_stores']} night-enabled stores (4 per city); 0 city mismatches across tables"],
        ["store_nights_calendar.parquet", f"{audit['total_store_nights']:,}", f"{audit['night_enabled_stores']} stores × {audit['post_launch_nights']} post-launch nights ({audit['zero_order_store_nights']} zero-order store-nights)"],
    ]
    story.append(make_table(dim_tbl, [usable_w * 0.34, usable_w * 0.12, usable_w * 0.54], "DV", "DVB", {1}, pad_v=3.2))
    story.append(PageBreak())

    # ==================== PAGE 3: M2 UNIT ECONOMICS ====================
    story.append(Paragraph("M2: Unit Economics Waterfall (Post-Launch, Weeks 9–16)", styles["h1"]))
    story.append(Paragraph(
        "Formula per cost_sheet.json: Net Revenue = 22% × (Net GMV − Discount) + Delivery Fee, where Net GMV = GMV + Refund GMV. "
        "Variable Margin subtracts hourly rider payout (₹58 night / ₹34–42 day) and ₹7 packaging. Night store overhead "
        "(896 store-nights × ₹2,300 = ₹2,060,800) turns positive night variable margin (+₹45.87) into -₹24.36/order full CM.",
        styles["body"],
    ))
    story.append(Image(str(chart_paths["waterfall"]), width=usable_w, height=usable_w * (4.1 / 9.5)))
    story.append(Spacer(1, 2.5 * mm))
    story.append(Image(str(chart_paths["city_hour"]), width=usable_w, height=usable_w * (3.8 / 9.5)))
    story.append(Spacer(1, 2.5 * mm))

    city_tbl = [["City (Night)", "Orders", "Orders / Store-Night", "Var. Margin / Ord", "Store Cost / Ord", "Full CM / Ord", "Total Night CM"]]
    for _, r in ue_city.iterrows():
        city_tbl.append([
            r["city"],
            f"{int(r['orders']):,}",
            f"{r['orders_per_store_night']:.2f}",
            fmt_inr(r["variable_margin_per_order"]),
            fmt_inr(r["night_store_cost_per_order"]),
            fmt_inr(r["contribution_margin_per_order"]),
            fmt_inr(r["total_contribution_inr"], 0),
        ])
    city_tbl.append([
        Paragraph("<b>All Night (Total)</b>", ParagraphStyle("tot_l", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=0)),
        Paragraph(f"<b>{int(night_seg['orders']):,}</b>", ParagraphStyle("tot_r", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)),
        Paragraph(f"<b>{night_seg['orders'] / audit['total_store_nights']:.2f}</b>", ParagraphStyle("tot_r", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)),
        Paragraph(f"<b>{fmt_inr(night_seg['variable_margin_per_order'])}</b>", ParagraphStyle("tot_r", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)),
        Paragraph(f"<b>{fmt_inr(night_seg['night_store_cost_per_order'])}</b>", ParagraphStyle("tot_r", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)),
        Paragraph(f"<b>{fmt_inr(night_seg['contribution_margin_per_order'])}</b>", ParagraphStyle("tot_r", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)),
        Paragraph(f"<b>{fmt_inr(night_seg['total_contribution_inr'], 0)}</b>", ParagraphStyle("tot_r", fontName="DVB", fontSize=7.7, leading=9.8, textColor=colors.HexColor("#1E293B"), alignment=2)),
    ])
    story.append(make_table(city_tbl, [usable_w * 0.16, usable_w * 0.10, usable_w * 0.16, usable_w * 0.14, usable_w * 0.14, usable_w * 0.14, usable_w * 0.16], "DV", "DVB", {1, 2, 3, 4, 5, 6}, pad_v=3))
    story.append(PageBreak())

    # ==================== PAGE 4: M3 THE 12 QUESTIONS ====================
    story.append(Paragraph("M3: Answers to the 12 Business Questions", styles["h1"]))
    story.append(Paragraph(
        "All queries executed in DuckDB (sql/12_questions.sql) and verified independently in pandas (0 discrepancies). "
        "Business metrics (Q1–Q9, Q12) use cleaned delivered orders; Q10–Q11 audit raw dataset/orders.csv.",
        styles["body"],
    ))
    q_tbl = [
        ["#", "Business Question", "Verified Answer", "SQL Source"],
        ["Q1", "Delivered orders after cleaning (all 16 weeks)", f"{q1:,}", "12_questions.sql -- Q1"],
        ["Q2", "Net GMV (GMV - refunds) by city since launch, ranked", f"1. Bengaluru ₹{q2['Bengaluru']:,.2f}; 2. Mumbai ₹{q2['Mumbai']:,.2f}; 3. Gurugram ₹{q2['Gurugram']:,.2f}; 4. Hyderabad ₹{q2['Hyderabad']:,.2f}", "12_questions.sql -- Q2"],
        ["Q3", "Share of post-launch orders placed at night (%)", f"{q3['night_share_pct']:.2f}% ({int(q3['night_orders']):,} / {int(q3['total_post_launch_orders']):,})", "12_questions.sql -- Q3"],
        ["Q4", "Average order value (GMV) since launch", f"Night: {fmt_inr(q4['Night']['aov_gmv'])}; Day: {fmt_inr(q4['Day']['aov_gmv'])}", "12_questions.sql -- Q4"],
        ["Q5", "On-time % (delivered <= promised minutes)", f"Night: {q5['Night']['on_time_pct']:.2f}%; Day: {q5['Day']['on_time_pct']:.2f}%", "12_questions.sql -- Q5"],
        ["Q6", "Contribution margin / order since launch (incl. 896 store-nights)", f"Night: {fmt_inr(q6['Night']['contribution_margin_per_order'])} (var. {fmt_inr(q6['Night']['variable_margin_per_order'])}); Day: {fmt_inr(q6['Day']['contribution_margin_per_order'])}", "12_questions.sql -- Q6"],
        ["Q7", "City with most negative CM per night order", f"Hyderabad ({fmt_inr(q7['Hyderabad']['contribution_margin_per_order'])}/order; Gurugram {fmt_inr(q7['Gurugram']['contribution_margin_per_order'])})", "12_questions.sql -- Q7"],
        ["Q8", "Night repeat rate (2+ night orders since launch)", f"{q8['night_repeat_rate_pct']:.2f}% ({int(q8['repeat_night_customers']):,} / {int(q8['night_customers']):,} buyers)", "12_questions.sql -- Q8"],
        ["Q9", "Refund rate (refunded GMV as % of GMV)", f"Night: {q9['Night']['refund_rate_gmv_pct']:.2f}%; Day: {q9['Day']['refund_rate_gmv_pct']:.2f}%", "12_questions.sql -- Q9"],
        ["Q10", "Duplicate order rows removed", f"{int(q10['duplicate_order_rows_removed']):,} ({int(q10['non_refund_order_dups']):,} order + {int(q10['refund_row_dups']):,} refund dups)", "12_questions.sql -- Q10"],
        ["Q11", "Raw rows with timestamps stamped in UTC", f"{int(q11['raw_utc_rows']):,} (source_system = 'legacy_pos')", "12_questions.sql -- Q11"],
        ["Q12", "Night orders per assigned user & experiment lift", f"Free: {q12['free_delivery']['night_orders_per_user']:.4f}; Ctrl: {q12['control']['night_orders_per_user']:.4f}; Lift: +{q12['free_delivery']['lift_vs_control_pct']:.2f}%", "12_questions.sql -- Q12"],
    ]
    story.append(make_table(q_tbl, [usable_w * 0.05, usable_w * 0.32, usable_w * 0.41, usable_w * 0.22], "DV", "DVB", pad_v=4.5))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(
        "Note on refund basis sensitivity (Q6 & Q7): Under gross-GMV net revenue (excluding refunds), night CM is -₹21.52 and day CM is +₹97.17. "
        "Under 100% retail refund write-off, night CM is -₹34.44 and day CM is +₹86.76. Hyderabad remains the most negative city under all conventions.",
        styles["small"],
    ))
    story.append(PageBreak())

    # ==================== PAGE 5: M4 EXPERIMENT READOUT ====================
    story.append(Paragraph("M4: Free-Delivery Experiment Readout & Novelty Check", styles["h1"]))
    story.append(Paragraph(
        f"Randomization check: 21,098 free_delivery (50.23%) vs. 20,902 control (49.77%), SRM χ² = {s3['srm']['chi2_stat']:.4f} (p = {s3['srm']['p_value']:.4f}). "
        f"Pre-launch Weeks 1–8 are balanced on city mix (p = {s3['city_balance_p_value']:.2f}), day orders/user (p = 0.83), GMV/user (p = 0.53), and AOV (p = 0.14). "
        "A 2.95-day tenure difference (p = 0.0088) has negligible impact (covariate-adjusted lift +0.0968 vs. +0.0966 orders/user).",
        styles["body"],
    ))

    exp_tbl = [["Metric (Weeks 9–16, Night)", "Free Del.", "Control", "Diff", "Lift %", "95% CI", "p-value"]]
    for r in s3["effects"]:
        is_pct = r["unit"] == "proportion"
        scale = 100.0 if is_pct else 1.0
        sfx = "%" if is_pct else ""
        fmt_v = (lambda x: f"{x*scale:.2f}{sfx}") if is_pct else (lambda x: f"{x:.4f}" if "orders/" in r["unit"] else fmt_inr(x))
        ci_txt = f"[{fmt_v(r['ci_low'])}, {fmt_v(r['ci_high'])}]"
        lift_str = "—" if r["ctrl_mean"] < 0 else f"{r['lift_pct']:+.2f}%"
        p_val = float(r["p_value"])
        p_str = "<1e-100" if p_val < 1e-100 else (f"{p_val:.2e}" if p_val < 0.001 else f"{p_val:.4f}")
        exp_tbl.append([
            r["metric"],
            fmt_v(r["treat_mean"]),
            fmt_v(r["ctrl_mean"]),
            fmt_v(r["diff"]),
            lift_str,
            ci_txt,
            p_str,
        ])
    story.append(make_table(exp_tbl, [usable_w * 0.30, usable_w * 0.10, usable_w * 0.10, usable_w * 0.10, usable_w * 0.09, usable_w * 0.21, usable_w * 0.10], "DV", "DVB", {1, 2, 3, 4, 6}, pad_v=3.5))
    story.append(Spacer(1, 3 * mm))
    story.append(Image(str(chart_paths["novelty"]), width=usable_w, height=usable_w * (3.7 / 9.5)))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        f"Break-even economics: Waiving ₹25 cut variable margin/order from ₹59.13 to ₹34.43, requiring +{s3['breakeven_order_lift_pct']:.2f}% order lift to break even. "
        f"Actual lift (+14.85%) decayed monotonically to -0.03% by Week 16 (interaction slope -0.00337 orders/user/week, p = 5.37e-14), yielding a net loss of -₹12.73/user (-₹261,130 total).",
        styles["body"],
    ))
    story.append(PageBreak())

    # ==================== PAGE 6: BONUS HALO & FORECAST ====================
    story.append(Paragraph("Bonus: Day-Order Halo Check & 4-Week Demand Forecast", styles["h1"]))
    story.append(Paragraph(
        "Halo vs. Cannibalization: Randomized evaluation shows free night delivery did not cannibalize daytime demand. "
        "Difference-in-Differences (W9–W16 vs. W1–W8, customer-clustered SEs) shows +0.039 day orders/user (p = 0.125) and +₹38.53 day GMV/user (p = 0.018), "
        "yet total combined day+night variable margin remains -₹7.75/user (p = 0.014). An observational DiD conditioning on post-launch night buyers leans negative "
        "(-0.053 orders/user, p = 0.089) due to selection bias.",
        styles["body"],
    ))
    halo_tbl = [["Comparison", "Outcome", "Estimate / Diff", "95% CI", "p-value"]]
    for r in s4["halo_cannibalization"]["experimental_post_day"]:
        is_ord = "orders" in r["metric"]
        ci_lo = f"{r['ci_low']:+.3f}" if is_ord else fmt_inr(r["ci_low"])
        ci_hi = f"{r['ci_high']:+.3f}" if is_ord else fmt_inr(r["ci_high"])
        halo_tbl.append([
            "Randomized Post (W9-W16)",
            r["metric"],
            f"{r['diff']:+.4f}" if is_ord else fmt_inr(r["diff"]),
            f"[{ci_lo}, {ci_hi}]",
            f"{r['p_value']:.4f}",
        ])
    edid_ord = s4["halo_cannibalization"]["experimental_did"]["day_orders_per_user"]
    edid_gmv = s4["halo_cannibalization"]["experimental_did"]["day_gmv_per_user"]
    edid_vm = s4["halo_cannibalization"]["experimental_did"]["day_vm_per_user"]
    odid = s4["halo_cannibalization"]["observational_did"]["day_orders_per_user"]
    halo_tbl.append(["Randomized DiD (W9-16 vs W1-8)", "Day orders per user", f"{edid_ord['did_estimate']:+.4f}", f"[{edid_ord['ci_low']:+.3f}, {edid_ord['ci_high']:+.3f}]", f"{edid_ord['p_value']:.4f}"])
    halo_tbl.append(["Randomized DiD (W9-16 vs W1-8)", "Day GMV per user (INR)", fmt_inr(edid_gmv["did_estimate"]), f"[{fmt_inr(edid_gmv['ci_low'])}, {fmt_inr(edid_gmv['ci_high'])}]", f"{edid_gmv['p_value']:.4f}"])
    halo_tbl.append(["Randomized DiD (W9-16 vs W1-8)", "Day variable margin per user (INR)", fmt_inr(edid_vm["did_estimate"]), f"[{fmt_inr(edid_vm['ci_low'])}, {fmt_inr(edid_vm['ci_high'])}]", f"{edid_vm['p_value']:.4f}"])
    halo_tbl.append(["Observational DiD (Biased)", "Day orders per user (Night vs Day-only)", f"{odid['did_estimate']:+.4f}", f"[{odid['ci_low']:+.3f}, {odid['ci_high']:+.3f}]", f"{odid['p_value']:.4f}"])
    story.append(make_table(halo_tbl, [usable_w * 0.27, usable_w * 0.32, usable_w * 0.13, usable_w * 0.18, usable_w * 0.10], "DV", "DVB", {2, 4}, pad_v=2.6))
    story.append(Spacer(1, 2.0 * mm))
    story.append(Image(str(chart_paths["forecast"]), width=usable_w, height=usable_w * (3.3 / 9.5)))
    story.append(Spacer(1, 2 * mm))

    fc_tbl = [["Week", "Dates", "Status Quo Forecast", "80% PI", "95% PI", "Remove Free Delivery"]]
    fc_rm = [r for r in s4["forecast_overall"] if r["scenario"] != "Status Quo (Damped Holt)"]
    for rs, rr in zip(fc_sq, fc_rm):
        fc_tbl.append([
            f"W{rs['week_num']}",
            f"{rs['week_start']} to {rs['week_end']}",
            f"{rs['forecast_orders']:,.0f}",
            f"[{rs['pi80_low']:,.0f}, {rs['pi80_high']:,.0f}]",
            f"[{rs['pi95_low']:,.0f}, {rs['pi95_high']:,.0f}]",
            f"{rr['forecast_orders']:,.0f}",
        ])
    fc_tbl.append(["4-Wk Total", "2026-11-23 to 2026-12-20", f"{fc_tot:,.0f}", "—", "—", f"{sum(r['forecast_orders'] for r in fc_rm):,.0f}"])
    story.append(make_table(fc_tbl, [usable_w * 0.10, usable_w * 0.24, usable_w * 0.17, usable_w * 0.16, usable_w * 0.16, usable_w * 0.17], "DV", "DVB", {2, 5}, pad_v=3))
    story.append(PageBreak())

    # ==================== PAGE 7: M7 AI JUDGMENT ====================
    story.append(Paragraph("M7: AI Usage, Verification, and Judgment Log", styles["h1"]))
    story.append(Paragraph(
        "Summary of where AI assisted the workflow, how every quantitative claim was cross-checked independently, "
        "and specific errors/traps caught before finalizing results (full record in docs/M7_AI_LOG.md).",
        styles["body"],
    ))
    m7_tbl = [
        ["Stage", "Verification Check", "Specific Mistake / Trap Caught & Fixed"],
        ["Stage 0–1", "Compared exact row duplicates vs. order_id key duplicates and printed non-exact pairs side-by-side.", "Exact drop_duplicates() catches only 1,133 rows and misses 2,569 cross-system / spelling duplicates (3,702 total). Confirmed 0 business-field mismatches after IST and city normalization."],
        ["Stage 1", "Linked all 10,005 -R refund rows to parent DELIVERED orders via base_order_id and compared timestamps.", "Refund rows carry refund-event timestamps hours after delivery: 4,303 flip between day and night, 33 pre-launch orders appear post-launch, and all 36 rows on 2026-11-23 belong to 2026-11-22 orders (56 nights, not 57)."],
        ["Stage 2", "Cross-checked DuckDB SQL vs. pandas across 3 refund bases and compared pro-rata vs. hourly store-cost splits.", "Pro-rata store-night allocation (~₹70/order) masks the 03–04 AM collapse. Equal hourly allocation (₹575/store-hour) reveals 00–01 is +₹3.97/order while 03–04 loses -₹128.06/order."],
        ["Stage 3", "Compared naive order-level t-tests vs. customer-clustered OLS SEs and added tenure/city covariate controls.", "Naive order-level SEs ignore 85.7% repeat buyers and overstate precision (full CM p = 6.7e-290 vs. clustered 1.2e-203). Adjusted OLS confirmed the 2.95-day tenure skew changes lift by only 0.0002 orders/user."],
        ["Stage 4", "Compared randomized DiD vs. observational night-buyer DiD; tested Holt simulate() index handling.", "Observational DiD leans negative (-0.053 orders/user, p = 0.089) due to selection bias, whereas randomized DiD proves zero cannibalization. Fixed Holt simulate() ValueError by enforcing DatetimeIndex(freq='D')."],
        ["Stage 5–6", "Verified Streamlit AppTest across filter states, live Plotly rendering, and all 7 rendered PDF pages.", "Caught Plotly parsing '00-01'..'03-04' as dates (fixed with category axis), masked negative-base lift %, wrapped ReportLab table cells in Paragraph flowables, and enforced strict 1-page CFO memo bound."],
    ]
    story.append(make_table(m7_tbl, [usable_w * 0.11, usable_w * 0.35, usable_w * 0.54], "DV", "DVB", pad_v=5))

    doc.build(story)

    # Verify page count and strict 1-page CFO memo bound
    if doc.memo_end_page != 1:
        raise RuntimeError(f"CFO Memo overflowed! Expected PageBreak on page 1, landed on page {doc.memo_end_page}.")
    return out_pdf, doc.page, doc.memo_end_page


def main() -> None:
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    configure_matplotlib()

    audit = json.loads((DATA_DIR / "audit_summary.json").read_text(encoding="utf-8"))
    s2 = json.loads((DATA_DIR / "stage2_summary.json").read_text(encoding="utf-8"))
    s3 = json.loads((DATA_DIR / "stage3_summary.json").read_text(encoding="utf-8"))
    s4 = json.loads((DATA_DIR / "stage4_summary.json").read_text(encoding="utf-8"))

    ue_seg = pd.read_parquet(DATA_DIR / "ue_segment.parquet")
    ue_city = pd.read_parquet(DATA_DIR / "ue_city.parquet")
    ue_hb = pd.read_parquet(DATA_DIR / "ue_hour_band.parquet")
    nov = pd.read_parquet(DATA_DIR / "exp_weekly_novelty.parquet")
    fc_hist = pd.read_parquet(DATA_DIR / "bonus_night_history.parquet")
    fc_pred = pd.read_parquet(DATA_DIR / "bonus_night_forecast.parquet")

    chart_paths = {
        "waterfall": make_chart_waterfall(ue_seg),
        "city_hour": make_chart_city_hour(ue_city, ue_hb),
        "novelty": make_chart_novelty(nov, s3["novelty_trend_tests"]),
        "forecast": make_chart_forecast(fc_hist, fc_pred),
    }

    pdf_path, total_pages, memo_page = build_pdf(audit, s2, s3, s4, ue_seg, ue_city, ue_hb, chart_paths)
    print(f"Generated {pdf_path.name}: {total_pages} pages total; CFO Memo ends cleanly on page {memo_page}.")
    for k, p in chart_paths.items():
        print(f"  chart[{k}]: {p.relative_to(ROOT)} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
