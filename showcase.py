"""Render the README figure to stdout from the built-in fictional example."""

from datetime import date
from xml.etree import ElementTree as ET

import evaluate as lab


def cost_rows():
    for bp in (0, 10, 25):
        # Replay each path from scratch. The default score validator is 10 bp only.
        accounts = lab.simulate(lab.BARS, bp=bp)[-1]["arms"]
        a, b = accounts["online"], accounts["fixed"]
        yield bp, a, b, a["nav"] - b["nav"]


def comparison():
    rows = lab.fixture()
    lab.score(rows)
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="1080",
                     height="680", viewBox="0 0 1080 680", role="img",
                     attrib={"aria-labelledby": "title desc"})
    ET.SubElement(svg, "title", id="title").text = "Online learner versus fixed allocation"
    ET.SubElement(svg, "desc", id="desc").text = (
        "Fictional cumulative returns, followed by the learner's dollar gap "
        "against the fixed allocation at three trading cost levels."
    )
    ink, subtle, teal, orange = "#102d44", "#475d71", "#006f68", "#ae4519"
    ET.SubElement(svg, "rect", width="1080", height="680", fill="#f7f9f9", rx="20")

    def label(x, y, s, size=18, color=ink, bold=False, anchor="start"):
        attrs = {"font-family": "DejaVu Sans, sans-serif", "font-size": str(size),
                 "font-weight": "bold" if bold else "normal", "text-anchor": anchor}
        ET.SubElement(svg, "text", attrs, x=str(x), y=str(y), fill=color).text = s

    def path(points, color, width=1, dash="none"):
        ET.SubElement(svg, "polyline", {
            "points": " ".join(f"{x:.2f},{y:.2f}" for x, y in points),
            "stroke": color, "stroke-width": str(width), "stroke-linejoin": "round",
            "stroke-dasharray": dash, "fill": "none",
        })

    label(44, 44, "PAPER LAB    /    FICTIONAL REPLAY", 17, teal, True)
    label(44, 92, "How the two rules diverged", 37, ink, True)
    label(44, 127, "Cumulative return after costs  ·  10 basis points per trade dollar", 20, subtle)
    label(1032, 44, f"{len(rows)} SESSIONS", 17, subtle, True, "end")

    def x(i):
        return 108 + 734 * i / (len(rows) - 1)

    def y(value):
        lab.check(-0.125 <= value <= 0.105, "resize chart for new fixture")
        return 293 - value * 1260

    for tick in (10, 5, 0, -5, -10):
        level = y(tick / 100)
        path([(108, level), (842, level)], "#98acba" if tick == 0 else "#d4dfe5")
        label(88, level + 6, f"{tick}%", 17, subtle, anchor="end")
    for i in (0, 7, 14, 21, len(rows) - 1):
        day = date.fromisoformat(rows[i]["day"])
        label(x(i), 478, f"{day.month:02}/{day.day:02}", 17, subtle, anchor="middle")
    for key, name, color, dash in (
        ("fixed", "Fixed ⅔", teal, "none"), ("online", "Learner", orange, "10 5")
    ):
        values = [r["arms"][key]["twr"] for r in rows]
        points = [(x(i), y(v)) for i, v in enumerate(values)]
        path(points, color, 4, dash)
        end_x, end_y = points[-1]
        ET.SubElement(svg, "circle", cx=str(end_x), cy=str(end_y), r="6", fill=color)
        label(868, end_y - 5, name, 19, color, True)
        label(868, end_y + 24, f"{values[-1]:+.2%}", 25, color, True)
    ET.SubElement(svg, "rect", x="22", y="505", width="1036", height="153",
                  rx="14", fill=ink)
    label(48, 545, "Learner minus fixed", 23, "#ffffff", True)
    label(48, 581, "Ending value gap as fees vary", 17, "#c9dce8")
    label(48, 613, "Same prices and deposits", 17, "#c9dce8")
    for i, (bp, _, _, gap) in enumerate(cost_rows()):
        center = 470 + 220 * i
        label(center, 558, f"{bp} bp", 20, "#c9dce8", True, "middle")
        sign = "−" if gap < 0 else "+"
        label(center, 611, f"{sign}${abs(gap):.2f}", 35, "#ffffff", True, "middle")
    ET.indent(svg)
    return ET.tostring(svg, encoding="unicode") + "\n"


if __name__ == "__main__":
    print(comparison(), end="")
