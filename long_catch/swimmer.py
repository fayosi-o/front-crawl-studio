"""Procedural swimmer, water, and lane ropes built from basic NiceGUI scene primitives.

Coordinates: head towards +x, z up, right side towards -y, water surface at z=0.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from nicegui import ui

from long_catch.theme import PALETTE, Palette

SceneIds = dict[str, int | list[int]]  # object name -> scene id(s) the engine animates
SIDES = (('R', -1), ('L', 1))  # id suffix and y sign for each body side


@dataclass(frozen=True, slots=True)
class BodyDimensions:
    """Limb lengths and joint offsets in metres. The engine's IK reads the arm lengths."""

    upper_arm: float = 0.28
    forearm: float = 0.27
    thigh: float = 0.38
    shin: float = 0.36
    shoulder_y: float = 0.235
    hip_y: float = 0.09


BODY = BodyDimensions()


def limb_x(length: float, root_radius: float, tip_radius: float, color: str, direction: int = 1):
    """Tapered segment ending exactly at its joint pivots, along local +/-x."""
    return (
        ui.scene.cylinder(tip_radius, root_radius, length, 32)
        .material(color)
        .rotate(0, 0, -direction * math.pi / 2)
        .move(direction * length / 2, 0, 0)
    )


def ellipsoid(sx: float, sy: float, sz: float, color: str, opacity: float = 1.0):
    """Unit sphere scaled to the given semi-axes."""
    return ui.scene.sphere(1, 32, 20).material(color, opacity).scale(sx, sy, sz)


# ---- head geometry (chest frame, metres) ----------------------------------------------------
Vec = tuple[float, float, float]
# Trunk outline as (radius, position along the spine): a rounded waist end, the waist, the widest
# point across the chest and a rounded shoulder end. The build flattens it front to back.
TRUNK_PROFILE = (
    (0.0, -0.300),
    (0.060, -0.295),
    (0.100, -0.280),
    (0.122, -0.255),
    (0.130, -0.220),
    (0.142, -0.150),
    (0.160, -0.050),
    (0.180, 0.060),
    (0.196, 0.160),
    (0.200, 0.215),
    (0.190, 0.255),
    (0.160, 0.280),
    (0.100, 0.295),
    (0.0, 0.300),
)


# Trunks outline (radius, position along the spine, pelvis frame): rounded seat at the back, widest over the hips,
# narrowing to the waistband. Flattened front to back when built.
TRUNKS_PROFILE = (
    (0.0, -0.185),
    (0.085, -0.178),
    (0.130, -0.150),
    (0.158, -0.100),
    (0.168, -0.030),
    (0.160, 0.040),
    (0.146, 0.110),
    (0.139, 0.155),
    (0.139, 0.160),
)


# Hand-paddle outline in the hand's frame (x along the fingers, y across): a rounded rectangle
# (superellipse) about 19 cm by 12 cm, only a little larger than the hand.
def _superellipse(t: float, a: float, b: float) -> list[float]:
    c, s = math.cos(t), math.sin(t)
    return [a * math.copysign(abs(c) ** 0.5, c), b * math.copysign(abs(s) ** 0.5, s)]


PADDLE_OUTLINE = [_superellipse(2 * math.pi * i / 48, 0.108, 0.066) for i in range(48)]
NECK_X = 0.29  # base of the neck along the spine; the head turns and lifts about this point
HEAD_CENTRE: Vec = (0.50, 0.0, 0.015)
HEAD_AXES: Vec = (0.1375, 0.0935, 0.113)  # skull semi-axes: crown (+x), side (y), back of head (+z)
EYE_DIR: Vec = (0.04, 0.052, -0.097)  # right/left eye offset from the head centre (y sign flipped per side)


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scaled(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(a: Vec) -> Vec:
    return _scaled(a, 1 / math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2))


def head_surface(dx: float, dy: float, dz: float) -> tuple[Vec, Vec]:
    """Point on the skull in direction (dx, dy, dz) from its centre, and the outward normal there."""
    u = _unit((dx / HEAD_AXES[0], dy / HEAD_AXES[1], dz / HEAD_AXES[2]))
    point = _add(HEAD_CENTRE, (u[0] * HEAD_AXES[0], u[1] * HEAD_AXES[1], u[2] * HEAD_AXES[2]))
    normal = _unit((u[0] / HEAD_AXES[0], u[1] / HEAD_AXES[1], u[2] / HEAD_AXES[2]))
    return point, normal


def basis(x_axis: Vec, y_axis: Vec) -> list[list[float]]:
    """Rotation matrix (rows) whose columns turn local x, y, z onto the given orthonormal axes."""
    z_axis = _cross(x_axis, y_axis)
    return [[x_axis[i], y_axis[i], z_axis[i]] for i in range(3)]


class SwimmerBuilder:
    """Builds the scene inside an active ``ui.scene`` context and records animated object ids."""

    def __init__(self, body: BodyDimensions = BODY, palette: Palette = PALETTE) -> None:
        self.body = body
        self.colors = palette
        self.ids: SceneIds = {}

    def build(self) -> SceneIds:
        """Create the water, swimmer, and lane ropes; return the ids the engine needs.

        The chest and pelvis are separate groups so the engine can roll them
        independently (flat hips, snaking, sinking legs).
        """
        self._water()
        with ui.scene.group().move(0, 0, -0.06):
            with self._register('chest', ui.scene.group()):
                self._torso()
                # Pivots at the base of the neck: about the spine (x) to breathe, about y to lift.
                with self._register('head', ui.scene.group().move(NECK_X, 0, 0)):
                    with ui.scene.group().move(-NECK_X, 0, 0):
                        self._head()
                for side, sign in SIDES:
                    self._arm(side, sign)
            with self._register('pelvis', ui.scene.group().move(-0.36, 0, 0)):
                self._pelvis()
                for side, sign in SIDES:
                    self._leg(side, sign)
        self._lane_ropes()
        self._chain()
        self._forces()
        return self.ids

    def _chain(self) -> None:
        """Cross-body link bands (shoulder to opposite hip) and the kick pulse that runs up each one."""
        for side, _ in SIDES:
            band = ui.scene.cylinder(0.022, 0.022, 1, 12).material(self.colors.patch, 0.0)
            self._register('chain' + side, band).visible(False)
            pulse = ui.scene.sphere(0.045, 16, 12).material(self.colors.patch, 0.0)
            self._register('chainPulse' + side, pulse).visible(False)

    def _forces(self) -> None:
        """Force arrows: what each hand pushes the body with, and the drag on the body (shaft and head each)."""
        for name in ('forceR', 'forceL', 'forceDrag'):
            shaft = ui.scene.cylinder(0.012, 0.012, 1, 10).material(self.colors.hold, 0.0)
            self._register(name, shaft).visible(False)
            head = ui.scene.cylinder(0.0, 0.035, 0.1, 12).material(self.colors.hold, 0.0)
            self._register(name + 'Head', head).visible(False)

    def _register(self, name: str, obj):
        """Record ``obj``'s id under ``name`` for the engine and return it for chaining."""
        self.ids[name] = obj.id
        return obj

    def _water(self) -> None:
        """Double-sided surface plane at z = 0; the engine adds waves and the pool floor."""
        self._register('water', ui.scene.plane(10, 4).material(self.colors.water, 0.16, 'both').move(-0.5, 0, 0.0))

    def _torso(self) -> None:
        """Smooth tapered trunk, chest and waist volumes, volumes."""
        skin = self.colors.skin
        # One closed, rounded surface from the waist (-x) to the shoulders (+x), so no flat ends show.
        trunk = ui.scene.lathe([[r, h - 0.025] for r, h in TRUNK_PROFILE], 48).material(skin, 1.0, 'both')
        trunk.rotate(0, 0, -math.pi / 2).scale(0.9, 1, 0.62)
        ui.scene.sphere(1, 32, 20).material(skin).scale(0.09, 0.18, 0.115).move(0.20, 0, 0)
        ui.scene.sphere(1, 32, 20).material(skin).scale(0.21, 0.125, 0.09).move(-0.27, 0, 0)

    def _head(self) -> None:
        """Neck, head, jaw, swim cap, and goggles; the face points down (-z).

        The skull and cap are built on a unit sphere inside one scaled group,
        so the cap dome hugs the head exactly. The goggles are placed in the
        chest frame, aimed along the skull's surface normal, so the lenses
        are not stretched by that scale.
        """
        c = self.colors
        with ui.scene.group().move(NECK_X, 0, 0):
            limb_x(0.11, 0.052, 0.045, c.skin)
        centre, axes = HEAD_CENTRE, HEAD_AXES
        # Chin: in swim pose "down and forward" maps to -x and -z.
        ellipsoid(0.07, 0.068, 0.05, c.skin).move(centre[0] - 0.035, 0, centre[2] - 0.065)
        with ui.scene.group().move(*centre).scale(*axes):
            ui.scene.sphere(1, 32, 20).material(c.skin)
            # Cap dome: axis tilted 30 deg from straight up towards the crown, covering ears and nape.
            with ui.scene.group().rotate(0, math.radians(30), 0):
                with ui.scene.group().rotate(math.pi / 2, 0, 0):
                    edge = math.radians(100)
                    profile = [
                        [1.05 * math.sin(t), 1.05 * math.cos(t)] for t in (edge * (1 - i / 14) for i in range(15))
                    ]
                    ui.scene.lathe(profile, 40).material(c.cap, 1.0, 'both')
                    rim = ui.scene.torus(1.05 * math.sin(edge), 0.035, 10, 64).material(c.cap)
                    rim.rotate(math.pi / 2, 0, 0).move(0, 1.05 * math.cos(edge), 0)
            self._goggle_strap()
        eyes = []
        for sign in (-1, 1):
            point, normal = head_surface(EYE_DIR[0], sign * EYE_DIR[1], EYE_DIR[2])
            eyes.append((point, normal))
            across = _unit(_sub((0.0, 1.0, 0.0), _scaled(normal, normal[1])))
            with ui.scene.group().move(*point).rotate_R(basis(across, normal)):
                ui.scene.cylinder(0.025, 0.028, 0.016, 24).material(c.rubber).scale(1.3, 1, 1).move(0, 0.004, 0)
                ui.scene.torus(0.026, 0.0045, 8, 32).material(c.rubber).rotate(math.pi / 2, 0, 0).scale(1.3, 1, 1).move(
                    0, 0.012, 0
                )
                ellipsoid(0.031, 0.008, 0.023, c.lens).move(0, 0.012, 0)
        # Nose bridge between the two eye cups, standing just off the face.
        (p_r, n_r), (p_l, _) = eyes
        gap = p_l[1] - p_r[1] - 2 * 0.03
        mid = _add(_scaled(_add(p_r, p_l), 0.5), _scaled(n_r, 0.012))
        ui.scene.cylinder(0.0035, 0.0035, gap, 8).material(c.rubber).move(mid[0], 0, mid[2])

    def _goggle_strap(self) -> None:
        """Strap arc (unit-head space) from one goggle's outer edge round the back of the cap to the other."""
        u_eye = _unit((EYE_DIR[0] / HEAD_AXES[0], EYE_DIR[1] / HEAD_AXES[1], EYE_DIR[2] / HEAD_AXES[2]))
        u_back = _unit((-0.3, 0.0, 0.95))
        # Plane through both eyes and the back of the head; symmetric, so its normal lies in x-z.
        dx, dz = u_eye[0] - u_back[0], u_eye[2] - u_back[2]
        normal = _unit((-dz, 0.0, dx))
        if normal[0] < 0:
            normal = _scaled(normal, -1)
        offset = sum(a * n for a, n in zip(u_back, normal, strict=True))
        x0 = _unit(_sub(u_back, _scaled(normal, offset)))
        y0 = _cross(normal, x0)
        v = _sub(u_eye, _scaled(normal, offset))
        half = abs(
            math.atan2(sum(a * b for a, b in zip(v, y0, strict=True)), sum(a * b for a, b in zip(v, x0, strict=True)))
        )
        half -= 0.32  # stop at the goggle's outer edge, not its centre
        start = _add(_scaled(x0, math.cos(-half)), _scaled(y0, math.sin(-half)))
        radius = 1.075 * math.sqrt(max(0.0, 1 - offset**2))
        strap = ui.scene.torus(radius, 0.04, 8, 64, 2 * half).material(self.colors.rubber)
        strap.rotate_R(basis(start, _cross(normal, start))).move(*_scaled(normal, 1.075 * offset))

    def _arm(self, side: str, sign: int) -> None:
        """Nested shoulder -> elbow -> wrist groups so the engine can pose each joint.

        In each joint frame +x runs down the bone and +z is the elbow-point (back of the arm) side,
        so the olecranon and triceps sit on +z and the palm faces -z.
        """
        skin, b = self.colors.skin, self.body
        with self._register('sh' + side, ui.scene.group().move(0.27, sign * b.shoulder_y, 0)):
            ui.scene.sphere(0.065, 32, 20).material(skin)
            ellipsoid(0.085, 0.07, 0.072, skin).move(0.03, 0, 0.004)  # deltoid cap
            limb_x(b.upper_arm, 0.058, 0.041, skin)
            ellipsoid(0.10, 0.05, 0.056, skin).move(0.14, 0, 0.006)  # biceps and triceps
            with self._register('el' + side, ui.scene.group().move(b.upper_arm, 0, 0)):
                ui.scene.sphere(0.042, 28, 18).material(skin)
                ui.scene.sphere(0.028, 24, 16).material(skin).move(-0.006, 0, 0.026)  # olecranon (elbow point)
                self._register('fa' + side, limb_x(b.forearm, 0.042, 0.028, skin))
                ellipsoid(0.09, 0.041, 0.04, skin).move(0.075, 0, 0)  # forearm muscle bulk
                with self._register('wr' + side, ui.scene.group().move(b.forearm, 0, 0)):
                    ui.scene.sphere(0.029, 24, 16).material(skin)
                    self._register('ha' + side, ellipsoid(0.08, 0.046, 0.018, skin)).move(0.065, 0, 0)
                    # Thumbs sit on the inner edge of each palm.
                    thumb = ui.scene.sphere(0.028, 24, 16).material(skin)
                    self._register('thumb' + side, thumb).scale(1.1, 0.6, 0.65).move(0.026, -sign * 0.045, -0.005)
                    self._paddle(side)

    def _paddle(self, side: str) -> None:
        """A hand paddle under the palm (-z) with a strap over the fingers; hidden until switched on.

        A rounded plate a little longer and wider than the hand, so it reads as equipment, not a fin.
        """
        with self._register('pad' + side, ui.scene.group().move(0.072, 0, -0.027)).visible(False):
            ui.scene.extrusion(PADDLE_OUTLINE, 0.005).material(self.colors.paddle, 0.85)
            strap = ui.scene.torus(0.05, 0.004, 8, 40).material(self.colors.rubber)
            strap.scale(0.5, 1, 1).rotate(0, math.pi / 2, 0).move(0.035, 0, 0.022)

    def _pelvis(self) -> None:
        """Trunks: a lathed shell from the waistband over the seat, a skin abdomen carrying the back's bend."""
        suit, skin = self.colors.suit, self.colors.skin
        # Skin underneath, reaching forward into the chest frame so a curled back keeps one continuous belly.
        ellipsoid(0.16, 0.115, 0.075, skin).move(0.075, 0, 0)
        shell = ui.scene.lathe([[r, h] for r, h in TRUNKS_PROFILE], 40).material(suit, 1.0, 'both')
        shell.rotate(0, 0, -math.pi / 2).scale(1, 1, 0.74)
        band = ui.scene.torus(0.139, 0.011, 10, 40).material(self.colors.text)
        band.rotate(0, math.pi / 2, 0).scale(0.74, 1, 1).move(0.155, 0, 0)

    def _leg(self, side: str, sign: int) -> None:
        """Nested hip -> knee -> ankle groups, pointing back (-x) from the pelvis."""
        skin, b = self.colors.skin, self.body
        with self._register('leg' + side, ui.scene.group().move(-0.08, sign * b.hip_y, 0)):
            ui.scene.sphere(0.073, 32, 20).material(self.colors.suit)
            limb_x(b.thigh, 0.072, 0.045, skin, direction=-1)
            # Jammer-style trunks: the suit runs a third of the way down each thigh, a hair wider than the skin.
            limb_x(0.15, 0.079, 0.066, self.colors.suit, direction=-1)
            hem = ui.scene.torus(0.067, 0.006, 8, 32).material(self.colors.text)
            hem.rotate(0, math.pi / 2, 0).move(-0.15, 0, 0)
            with self._register('knee' + side, ui.scene.group().move(-b.thigh, 0, 0)):
                ui.scene.sphere(0.046, 28, 18).material(skin)
                limb_x(b.shin, 0.046, 0.026, skin, direction=-1)
                ellipsoid(0.13, 0.043, 0.044, skin).move(-0.13, 0, 0)
                with self._register('ankle' + side, ui.scene.group().move(-b.shin, 0, 0)):
                    ui.scene.sphere(0.028, 24, 16).material(skin)
                    # Foot: heel behind the ankle, a long arch, and a toe pad that tapers off the end.
                    ellipsoid(0.04, 0.034, 0.033, skin).move(0.0, 0, 0.008)
                    ellipsoid(0.085, 0.04, 0.024, skin).move(-0.065, 0, -0.004)
                    ellipsoid(0.05, 0.042, 0.014, skin).move(-0.15, 0, -0.012)

    def _lane_ropes(self) -> None:
        """Two lane lines: a thin rope through alternating barrel floats; the engine scrolls the floats."""
        # The near (right, -y) rope sits lower so it frames rather than hides the swimmer.
        buoys = []
        for y, z in ((1.2, 0.02), (-1.2, -0.01)):
            ui.scene.cylinder(0.005, 0.005, 12).material(self.colors.rubber).rotate(0, 0, math.pi / 2).move(-0.5, y, z)
            for i in range(18):
                color = self.colors.hold if i % 2 else self.colors.text
                barrel = ui.scene.cylinder(0.032, 0.032, 0.13, 24).material(color, 1.0)
                buoys.append(barrel.rotate(0, 0, math.pi / 2).move(-4.25 + i * 0.5, y, z).id)
        self.ids['buoys'] = buoys
