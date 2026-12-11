#!/usr/bin/env python3
"""Generate deterministic, colour-coded, watertight AP214 B-Rep STEP models for AIR_* footprints."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
OUT_PACK = ROOT / "models" / "air-vendor"

# Linear RGB 0..1 palette matching AIR-eda STEP AP214 styling
COL_EPOXY_DARK = (0.13, 0.13, 0.15)
COL_PIN1_MARK = (0.78, 0.78, 0.80)
COL_METAL_SILVER = (0.82, 0.84, 0.86)
COL_METAL_STEEL = (0.72, 0.75, 0.78)
COL_METAL_COPPER = (0.80, 0.68, 0.42)
COL_FERRITE = (0.22, 0.23, 0.26)
COL_SHUNT_ALLOY = (0.34, 0.36, 0.39)


def fmt_real(value: float) -> str:
    if abs(value) < 5e-10:
        value = 0.0
    text = f"{value:.9f}"
    while text.endswith("0"):
        text = text[:-1]
    return text


def fmt_str(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("'", "''")
    return f"'{escaped}'"


def fmt_bool(flag: bool) -> str:
    return ".T." if flag else ".F."


class StepWriter:
    """Minimal deterministic ISO 10303-21 AP214 B-Rep STEP writer (mm, +Z up)."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.next_id = 1
        self.styled: list[int] = []

        app = self.add("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
        self.add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{app})")
        self.product_context = self.add(f"PRODUCT_CONTEXT('',#{app},'mechanical')")
        self.definition_context = self.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#{app},'design')")
        mm = self.add("(LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.))")
        rad = self.add("(NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.))")
        sr = self.add("(NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT())")
        unc = self.add(
            f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),#{mm},'distance_accuracy_value','confusion accuracy')"
        )
        self.context = self.add(
            f"(GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{unc})) "
            f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{mm},#{rad},#{sr})) "
            f"REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY'))"
        )

    def add(self, entity: str) -> int:
        eid = self.next_id
        self.next_id += 1
        self.lines.append(f"#{eid}={entity};\n")
        return eid

    def point(self, p: tuple[float, float, float]) -> int:
        return self.add(f"CARTESIAN_POINT('',({fmt_real(p[0])},{fmt_real(p[1])},{fmt_real(p[2])}))")

    def direction(self, d: tuple[float, float, float]) -> int:
        return self.add(f"DIRECTION('',({fmt_real(d[0])},{fmt_real(d[1])},{fmt_real(d[2])}))")

    def axis(
        self,
        origin: tuple[float, float, float],
        z: tuple[float, float, float],
        x: tuple[float, float, float],
    ) -> int:
        p = self.point(origin)
        dz = self.direction(z)
        dx = self.direction(x)
        return self.add(f"AXIS2_PLACEMENT_3D('',#{p},#{dz},#{dx})")

    def vertex(self, p: tuple[float, float, float]) -> int:
        pt = self.point(p)
        return self.add(f"VERTEX_POINT('',#{pt})")

    def line(self, origin: tuple[float, float, float], vec: tuple[float, float, float]) -> int:
        length = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
        unit = (vec[0] / length, vec[1] / length, vec[2] / length)
        p = self.point(origin)
        d = self.direction(unit)
        v = self.add(f"VECTOR('',#{d},{fmt_real(length)})")
        return self.add(f"LINE('',#{p},#{v})")

    def edge(self, v_from: int, v_to: int, curve: int, sense: bool = True) -> int:
        return self.add(f"EDGE_CURVE('',#{v_from},#{v_to},#{curve},{fmt_bool(sense)})")

    def loop_of(self, edges: Iterable[tuple[int, bool]]) -> int:
        oriented = [f"#{self.add(f'ORIENTED_EDGE(\'\',*,*,#{eid},{fmt_bool(sense)})')}" for eid, sense in edges]
        return self.add(f"EDGE_LOOP('',({','.join(oriented)}))")

    def prism(self, name: str, pts_ccw: list[tuple[float, float]], z0: float, z1: float) -> int:
        """Extrude a CCW 2D polygon from z0 to z1 as a watertight MANIFOLD_SOLID_BREP."""
        assert len(pts_ccw) >= 3 and z1 > z0
        area = sum(
            pts_ccw[i][0] * pts_ccw[(i + 1) % len(pts_ccw)][1] - pts_ccw[(i + 1) % len(pts_ccw)][0] * pts_ccw[i][1]
            for i in range(len(pts_ccw))
        )
        if area < 0:
            pts_ccw = list(reversed(pts_ccw))

        n = len(pts_ccw)
        bv = [self.vertex((x, y, z0)) for x, y in pts_ccw]
        tv = [self.vertex((x, y, z1)) for x, y in pts_ccw]

        vertical = [
            self.edge(bv[i], tv[i], self.line((pts_ccw[i][0], pts_ccw[i][1], z0), (0.0, 0.0, z1 - z0)), True)
            for i in range(n)
        ]

        bottom_e: list[int] = []
        top_e: list[int] = []
        for i in range(n):
            j = (i + 1) % n
            ax, ay = pts_ccw[i]
            bx, by = pts_ccw[j]
            bottom_e.append(self.edge(bv[i], bv[j], self.line((ax, ay, z0), (bx - ax, by - ay, 0.0)), True))
            top_e.append(self.edge(tv[i], tv[j], self.line((ax, ay, z1), (bx - ax, by - ay, 0.0)), True))

        faces: list[int] = []
        for i in range(n):
            j = (i + 1) % n
            ax, ay = pts_ccw[i]
            bx, by = pts_ccw[j]
            dx, dy = bx - ax, by - ay
            length = math.hypot(dx, dy)
            ux, uy = dx / length, dy / length
            ax_id = self.axis((ax, ay, z0), (uy, -ux, 0.0), (ux, uy, 0.0))
            plane = self.add(f"PLANE('',#{ax_id})")
            lp = self.loop_of([(bottom_e[i], True), (vertical[j], True), (top_e[i], False), (vertical[i], False)])
            bound = self.add(f"FACE_OUTER_BOUND('',#{lp},.T.)")
            faces.append(self.add(f"ADVANCED_FACE('',(#{bound}),#{plane},.T.)"))

        top_loop = self.loop_of([(e, True) for e in top_e])
        top_bound = self.add(f"FACE_OUTER_BOUND('',#{top_loop},.T.)")
        top_plane = self.add(f"PLANE('',#{self.axis((0.0, 0.0, z1), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))})")
        faces.append(self.add(f"ADVANCED_FACE('',(#{top_bound}),#{top_plane},.T.)"))

        bot_loop = self.loop_of([(e, False) for e in reversed(bottom_e)])
        bot_bound = self.add(f"FACE_OUTER_BOUND('',#{bot_loop},.T.)")
        bot_plane = self.add(f"PLANE('',#{self.axis((0.0, 0.0, z0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))})")
        faces.append(self.add(f"ADVANCED_FACE('',(#{bot_bound}),#{bot_plane},.F.)"))

        shell = self.add(f"CLOSED_SHELL('',({','.join(f'#{f}' for f in faces)}))")
        return self.add(f"MANIFOLD_SOLID_BREP({fmt_str(name)},#{shell})")

    def box(self, name: str, x0: float, y0: float, x1: float, y1: float, z0: float, z1: float) -> int:
        return self.prism(name, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)

    def disc_prism(self, name: str, cx: float, cy: float, r: float, z0: float, z1: float, segs: int = 16) -> int:
        pts = [(cx + r * math.cos(2.0 * math.pi * k / segs), cy + r * math.sin(2.0 * math.pi * k / segs)) for k in range(segs)]
        return self.prism(name, pts, z0, z1)

    def colour(self, item: int, rgb: tuple[float, float, float]) -> None:
        c = self.add(f"COLOUR_RGB('',{fmt_real(rgb[0])},{fmt_real(rgb[1])},{fmt_real(rgb[2])})")
        fill = self.add(f"FILL_AREA_STYLE_COLOUR('',#{c})")
        area = self.add(f"FILL_AREA_STYLE('',(#{fill}))")
        surface = self.add(f"SURFACE_STYLE_FILL_AREA(#{area})")
        side = self.add(f"SURFACE_SIDE_STYLE('',(#{surface}))")
        usage = self.add(f"SURFACE_STYLE_USAGE(.BOTH.,#{side})")
        assignment = self.add(f"PRESENTATION_STYLE_ASSIGNMENT((#{usage}))")
        styled = self.add(f"STYLED_ITEM('color',(#{assignment}),#{item})")
        self.styled.append(styled)

    def solid_product(self, pid: str, name: str, solids: list[int]) -> None:
        product = self.add(f"PRODUCT({fmt_str(pid)},{fmt_str(name)},'',(#{self.product_context}))")
        self.add(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#{product}))")
        formation = self.add(f"PRODUCT_DEFINITION_FORMATION('','',#{product})")
        definition = self.add(f"PRODUCT_DEFINITION('design','',#{formation},#{self.definition_context})")
        shape = self.add(f"PRODUCT_DEFINITION_SHAPE('','',#{definition})")
        origin = self.axis((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        items = [f"#{s}" for s in solids] + [f"#{origin}"]
        rep = self.add(f"ADVANCED_BREP_SHAPE_REPRESENTATION({fmt_str(name)},({','.join(items)}),#{self.context})")
        self.add(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{rep})")

    def finish(self, file_name: str, description: str) -> str:
        if self.styled:
            self.add(
                f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({','.join(f'#{s}' for s in self.styled)}),#{self.context})"
            )
        return (
            "ISO-10303-21;\n"
            "HEADER;\n"
            f"FILE_DESCRIPTION(({fmt_str(description)}),'2;1');\n"
            f"FILE_NAME({fmt_str(file_name)},'2026-01-01T00:00:00',(''),(''),'AIR-eda','AIR-eda','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\n"
            "ENDSEC;\n"
            "DATA;\n"
            + "".join(self.lines)
            + "ENDSEC;\n"
            "END-ISO-10303-21;\n"
        )


def add_gull_lead_x(w: StepWriter, prefix: str, side_sign: float, body_edge: float, tip_x: float, cy: float, lw: float, z_top: float, z_foot: float) -> list[int]:
    """Create a horizontal gull-wing lead extending along +-X."""
    mid_x = body_edge + side_sign * 0.25
    x_body = sorted((body_edge, mid_x))
    x_foot = sorted((mid_x, tip_x))
    hw = lw / 2.0
    s1 = w.box(f"{prefix}_shoulder", x_body[0], cy - hw, x_body[1], cy + hw, z_top - 0.14, z_top)
    s2 = w.box(f"{prefix}_stem", mid_x - 0.07, cy - hw, mid_x + 0.07, cy + hw, z_foot, z_top)
    s3 = w.box(f"{prefix}_foot", x_foot[0], cy - hw, x_foot[1], cy + hw, 0.0, z_foot)
    for s in (s1, s2, s3):
        w.colour(s, COL_METAL_SILVER)
    return [s1, s2, s3]


def add_gull_lead_y(w: StepWriter, prefix: str, side_sign: float, body_edge: float, tip_y: float, cx: float, lw: float, z_top: float, z_foot: float) -> list[int]:
    """Create a horizontal gull-wing lead extending along +-Y."""
    mid_y = body_edge + side_sign * 0.25
    y_body = sorted((body_edge, mid_y))
    y_foot = sorted((mid_y, tip_y))
    hw = lw / 2.0
    s1 = w.box(f"{prefix}_shoulder", cx - hw, y_body[0], cx + hw, y_body[1], z_top - 0.14, z_top)
    s2 = w.box(f"{prefix}_stem", cx - hw, mid_y - 0.07, cx + hw, mid_y + 0.07, z_foot, z_top)
    s3 = w.box(f"{prefix}_foot", cx - hw, y_foot[0], cx + hw, y_foot[1], 0.0, z_foot)
    for s in (s1, s2, s3):
        w.colour(s, COL_METAL_SILVER)
    return [s1, s2, s3]


def gen_lqfp48() -> str:
    w = StepWriter()
    solids: list[int] = []
    # Chamfered-ish 7.0 x 7.0 mm epoxy body, z = 0.10..1.50
    body = w.box("lqfp48_body", -3.5, -3.5, 3.5, 3.5, 0.10, 1.50)
    w.colour(body, COL_EPOXY_DARK)
    solids.append(body)

    dot = w.disc_prism("pin1_mark", -2.65, 2.65, 0.35, 1.50, 1.53)
    w.colour(dot, COL_PIN1_MARK)
    solids.append(dot)

    pitch = 0.5
    for idx in range(12):
        offset = (idx - 5.5) * pitch
        # Left edge (-X): pins 1..12 top-to-bottom (+Y to -Y)
        solids.extend(add_gull_lead_x(w, f"L_{idx+1}", -1.0, -3.5, -4.5, -offset, 0.22, 0.65, 0.15))
        # Bottom edge (-Y): pins 13..24 left-to-right (-X to +X)
        solids.extend(add_gull_lead_y(w, f"B_{idx+13}", -1.0, -3.5, -4.5, offset, 0.22, 0.65, 0.15))
        # Right edge (+X): pins 25..36 bottom-to-top (-Y to +Y)
        solids.extend(add_gull_lead_x(w, f"R_{idx+25}", 1.0, 3.5, 4.5, offset, 0.22, 0.65, 0.15))
        # Top edge (+Y): pins 37..48 right-to-left (+X to -X)
        solids.extend(add_gull_lead_y(w, f"T_{idx+37}", 1.0, 3.5, 4.5, -offset, 0.22, 0.65, 0.15))

    w.solid_product("PLQP0048KB-B", "PLQP0048KB-B", solids)
    return w.finish("renesas-lqfp48-7x7.step", "AIR-eda PLQP0048KB-B LQFP-48 7x7mm")


def gen_msop8_powerpad() -> str:
    w = StepWriter()
    solids: list[int] = []
    # TI DGN0008G: 3.0 x 3.0 mm body, z = 0.10..1.05
    body = w.box("msop8_body", -1.5, -1.5, 1.5, 1.5, 0.10, 1.05)
    w.colour(body, COL_EPOXY_DARK)
    solids.append(body)

    dot = w.disc_prism("pin1_mark", -1.0, 1.0, 0.22, 1.05, 1.08)
    w.colour(dot, COL_PIN1_MARK)
    solids.append(dot)

    ep = w.box("thermal_pad", -0.9, -0.9, 0.9, 0.9, 0.0, 0.08)
    w.colour(ep, COL_METAL_STEEL)
    solids.append(ep)

    for i, cy in enumerate((0.975, 0.325, -0.325, -0.975)):
        solids.extend(add_gull_lead_x(w, f"L_{i+1}", -1.0, -1.5, -2.45, cy, 0.30, 0.50, 0.14))
        solids.extend(add_gull_lead_x(w, f"R_{8-i}", 1.0, 1.5, 2.45, cy, 0.30, 0.50, 0.14))

    w.solid_product("TI_DGN0008G_TLV767", "TI_DGN0008G_TLV767", solids)
    return w.finish("ti-dgn0008g-msop8.step", "AIR-eda TI DGN0008G MSOP-8 PowerPAD")


def gen_sot23_8(name: str, z_top: float) -> str:
    w = StepWriter()
    solids: list[int] = []
    # 1.6 x 2.9 mm body
    body = w.box(f"{name}_body", -0.80, -1.45, 0.80, 1.45, 0.08, z_top)
    w.colour(body, COL_EPOXY_DARK)
    solids.append(body)

    dot = w.disc_prism("pin1_mark", -0.45, 1.05, 0.18, z_top, z_top + 0.03)
    w.colour(dot, COL_PIN1_MARK)
    solids.append(dot)

    for i, cy in enumerate((0.975, 0.325, -0.325, -0.975)):
        solids.extend(add_gull_lead_x(w, f"L_{i+1}", -1.0, -0.80, -1.45, cy, 0.28, z_top * 0.48, 0.13))
        solids.extend(add_gull_lead_x(w, f"R_{8-i}", 1.0, 0.80, 1.45, cy, 0.28, z_top * 0.48, 0.13))

    w.solid_product(name, name, solids)
    return w.finish(f"{name.lower()}.step", f"AIR-eda {name}")


def gen_bourns_srp5030hmt() -> str:
    w = StepWriter()
    solids: list[int] = []
    # Shielded molded power inductor 5.6 x 5.2 x 2.8 mm
    body = w.box("inductor_core", -2.75, -2.60, 2.75, 2.60, 0.06, 2.80)
    w.colour(body, COL_FERRITE)
    solids.append(body)

    band = w.box("top_stripe", -2.20, -2.10, -1.75, 2.10, 2.80, 2.83)
    w.colour(band, COL_PIN1_MARK)
    solids.append(band)

    t1 = w.box("term_left", -2.95, -1.65, -2.45, 1.65, 0.0, 1.55)
    t2 = w.box("term_right", 2.45, -1.65, 2.95, 1.65, 0.0, 1.55)
    for t in (t1, t2):
        w.colour(t, COL_METAL_SILVER)
        solids.append(t)

    w.solid_product("L_Bourns_SRP5030HMT", "L_Bourns_SRP5030HMT", solids)
    return w.finish("bourns-srp5030hmt.step", "AIR-eda Bourns SRP5030HMT Shielded Inductor")


def gen_vishay_wslp1206() -> str:
    w = StepWriter()
    solids: list[int] = []
    # 3.2 x 1.6 x 0.64 mm metal strip shunt resistor
    alloy = w.box("shunt_element", -0.95, -0.80, 0.95, 0.80, 0.04, 0.58)
    w.colour(alloy, COL_SHUNT_ALLOY)
    solids.append(alloy)

    mark = w.box("top_stripe", -0.60, -0.50, 0.60, 0.50, 0.58, 0.61)
    w.colour(mark, COL_PIN1_MARK)
    solids.append(mark)

    t1 = w.box("term_left", -1.60, -0.82, -0.95, 0.82, 0.0, 0.64)
    t2 = w.box("term_right", 0.95, -0.82, 1.60, 0.82, 0.0, 0.64)
    for t in (t1, t2):
        w.colour(t, COL_METAL_SILVER)
        solids.append(t)

    w.solid_product("R_Vishay_WSLP1206", "R_Vishay_WSLP1206", solids)
    return w.finish("vishay-wslp1206.step", "AIR-eda Vishay WSLP1206 Shunt Resistor")


MODELS = [
    {
        "slug": "renesas-lqfp48-7x7",
        "footprints": ["AIR_Renesas:PLQP0048KB-B_Fig0009e_0.25x1.20mm"],
        "license": "CC0-1.0",
        "author": "AIR-eda",
        "source": "AIR-eda parametric B-Rep STEP (PLQP0048KB-B 7x7mm)",
        "step_fn": gen_lqfp48,
    },
    {
        "slug": "ti-dgn0008g-msop8",
        "footprints": ["AIR_Package:TI_DGN0008G_TLV767"],
        "license": "CC0-1.0",
        "author": "AIR-eda",
        "source": "AIR-eda parametric B-Rep STEP (TI DGN0008G MSOP-8 PowerPAD)",
        "step_fn": gen_msop8_powerpad,
    },
    {
        "slug": "ti-dcn0008a-sot23-8",
        "footprints": ["AIR_Package:TI_DCN0008A_SOT-23-8"],
        "license": "CC0-1.0",
        "author": "AIR-eda",
        "source": "AIR-eda parametric B-Rep STEP (TI DCN0008A SOT-23-8)",
        "step_fn": lambda: gen_sot23_8("TI_DCN0008A_SOT-23-8", 1.20),
    },
    {
        "slug": "ti-ddf0008a-sot23-thin-8",
        "footprints": ["AIR_Package:TI_DDF0008A_SOT-23-THIN-8"],
        "license": "CC0-1.0",
        "author": "AIR-eda",
        "source": "AIR-eda parametric B-Rep STEP (TI DDF0008A SOT-23-THIN-8)",
        "step_fn": lambda: gen_sot23_8("TI_DDF0008A_SOT-23-THIN-8", 0.95),
    },
    {
        "slug": "bourns-srp5030hmt",
        "footprints": ["AIR_Inductor:L_Bourns_SRP5030HMT_Recommended"],
        "license": "CC0-1.0",
        "author": "AIR-eda",
        "source": "AIR-eda parametric B-Rep STEP (Bourns SRP5030HMT 5.6x5.2x2.8mm)",
        "step_fn": gen_bourns_srp5030hmt,
    },
    {
        "slug": "vishay-wslp1206",
        "footprints": ["AIR_Resistor:R_Vishay_WSLP1206_0m002-0m0059"],
        "license": "CC0-1.0",
        "author": "AIR-eda",
        "source": "AIR-eda parametric B-Rep STEP (Vishay WSLP1206 3.2x1.6mm)",
        "step_fn": gen_vishay_wslp1206,
    },
]


def main() -> None:
    for entry in MODELS:
        d = OUT_PACK / entry["slug"]
        d.mkdir(parents=True, exist_ok=True)
        step_text = entry["step_fn"]()
        (d / "model.step").write_text(step_text, encoding="utf-8", newline="\n")
        meta = {
            "footprints": entry["footprints"],
            "license": entry["license"],
            "author": entry["author"],
            "source": entry["source"],
            "offset": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
            "rotate": [0.0, 0.0, 0.0],
        }
        (d / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"generated {d.relative_to(ROOT)} ({len(step_text)} bytes)")


if __name__ == "__main__":
    main()
