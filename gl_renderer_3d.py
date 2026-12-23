# -*- coding: utf-8 -*-
"""
gl_renderer_3d.py — Bộ dựng hình 3D phần cứng OpenGL thuần Python cho PyGCS UAV Studio.
Gồm:
- HangarGLWidget: Bàn xoay 3D lắp ráp UAV động theo Khung/Motor/Cánh/Pin/Payload.
- FlightGLWidget: Thế giới bay 3D (núi đá đa giác, cây thông, NFZ, cháy rừng, lều y tế,
  5 góc cam Chase/Orbit/FPV/Belly/Tower, Trauma ShakeRig, HUD QPainter & 2 cần RC ảo).
"""

from flight_metrics import energy_label
import ctypes
import math
import os
import random
import numpy as np
from trees import (
    ARM_LENGTHS, LIGHTHOUSE_POS, RADIO_TOWER_POS, SOLAR_ARRAYS,
    TURBINE_PTS, UAV_SCALE, URBAN_BUILDINGS, VOLCANO_SPECS, surface_height_at,
)
from landscape import FRAGMENT, forest, landscape_texture
from catalog import ENV_PRESETS, LIVERIES, MAPS, WEATHER_PRESETS
from ui_theme import (
    THEME,
    chamfer_path,
    draw_corner_brackets,
    draw_hud_panel,
    draw_segmented_bar,
    draw_signal_bars,
    draw_vector_icon,
)

from PyQt6.QtCore import QTimer, Qt, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QMatrix4x4,
    QVector3D,
)
from PyQt6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLShader,
    QOpenGLShaderProgram,
)
from PyQt6.QtOpenGLWidgets import QOpenGLWidget
from PyQt6.QtWidgets import QGridLayout, QWidget

# ---------------------------------------------------------------------------
# Ràng buộc OpenGL32 tối thiểu qua ctypes (khai báo argtypes tường minh)
# ---------------------------------------------------------------------------
if os.name == "nt":
    _gl = ctypes.windll.opengl32
    _gl.glClearColor.argtypes = [ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_float]
    _gl.glClear.argtypes = [ctypes.c_uint]
    _gl.glEnable.argtypes = [ctypes.c_uint]
    _gl.glDisable.argtypes = [ctypes.c_uint]
    _gl.glBlendFunc.argtypes = [ctypes.c_uint, ctypes.c_uint]
    _gl.glColorMask.argtypes = [ctypes.c_ubyte] * 4
    _gl.glDepthMask.argtypes = [ctypes.c_ubyte]
    _gl.glDepthFunc.argtypes = [ctypes.c_uint]
    _gl.glDrawArrays.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    _gl.glViewport.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    _gl.glGetIntegerv.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    _gl.glFlush.argtypes = []
    _gl.glGenTextures.argtypes = [ctypes.c_int, ctypes.c_void_p]
    _gl.glBindTexture.argtypes = [ctypes.c_uint, ctypes.c_uint]
    _gl.glTexParameteri.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
    _gl.glTexImage2D.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    _gl.glTexSubImage2D.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
    _gl.glPixelStorei.argtypes = [ctypes.c_uint, ctypes.c_int]
    _gl.glDeleteTextures.argtypes = [ctypes.c_int, ctypes.c_void_p]
else:
    class _QtGLFallback:
        """Portable PyQt6 QOpenGLFunctions adapter for Linux/macOS (normalizes bool masks & ctypes args)."""

        def _fn(self):
            ctx = QOpenGLContext.currentContext()
            return ctx.functions() if ctx is not None else None

        def glColorMask(self, r, g, b, a):
            fn = self._fn()
            if fn is not None:
                fn.glColorMask(bool(r), bool(g), bool(b), bool(a))

        def glDepthMask(self, flag):
            fn = self._fn()
            if fn is not None:
                fn.glDepthMask(bool(flag))

        def __getattr__(self, name):
            fn = self._fn()
            if fn is None:
                return lambda *a, **kw: None
            return getattr(fn, name)

    _gl = _QtGLFallback()

GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100
GL_DEPTH_TEST = 0x0B71
GL_BLEND = 0x0BE2
GL_CULL_FACE = 0x0B44
GL_SRC_ALPHA = 0x0302
GL_ONE_MINUS_SRC_ALPHA = 0x0303
GL_TRIANGLES = 0x0004
GL_LINE_STRIP = 0x0003

VERT_SRC = """
#version 120
attribute vec3 a_pos;
attribute vec3 a_norm;
uniform mat4 u_mvp;
uniform mat4 u_model;
uniform vec3 u_breeze;
uniform vec3 u_sunDir;
uniform int u_surface;
varying vec3 v_worldPos, v_local;
varying vec3 v_worldNorm;
void main() {
    vec4 wp = u_model * vec4(a_pos, 1.0);
    if (u_surface==4) {
        float sway = smoothstep(2.,15.,wp.y) * (.65+.35*sin(u_breeze.z*1.8+wp.x*.14+wp.z*.11));
        wp.xz += u_breeze.xy*sway;
    }
    v_worldPos = wp.xyz;
    v_local = a_pos;
    mat3 axes = mat3(u_model);
    vec3 sq = vec3(dot(axes[0],axes[0]),dot(axes[1],axes[1]),dot(axes[2],axes[2]));
    v_worldNorm = normalize(axes * (a_norm/max(sq,vec3(.0000001))));
    if (u_surface==11) {
        // Shadow vertices carry disk coordinates and tree height in a_norm.
        float reach = a_norm.y * (.5+.48*a_norm.x);
        wp.xz -= u_sunDir.xz * reach;
        v_worldPos = wp.xyz;
        v_local = a_norm;
    }
    gl_Position = u_mvp * wp;
}
"""

def _tri_norm(p0, p1, p2):
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    nx = ay * bz - az * by
    ny = az * bx - ax * bz
    nz = ax * by - ay * bx
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return (nx / ln, ny / ln, nz / ln)


def _push_tri(out, p0, p1, p2, n=None):
    if n is None:
        n = _tri_norm(p0, p1, p2)
    out.extend(p0)
    out.extend(n)
    out.extend(p1)
    out.extend(n)
    out.extend(p2)
    out.extend(n)


def _push_quad(out, p0, p1, p2, p3):
    n = _tri_norm(p0, p1, p2)
    _push_tri(out, p0, p1, p2, n)
    _push_tri(out, p0, p2, p3, n)


def _make_box_verts():
    h = 0.5
    out = []
    faces = [
        ((-h, -h, h), (h, -h, h), (h, h, h), (-h, h, h)),       # +Z
        ((h, -h, -h), (-h, -h, -h), (-h, h, -h), (h, h, -h)),   # -Z
        ((h, -h, h), (h, -h, -h), (h, h, -h), (h, h, h)),       # +X
        ((-h, -h, -h), (-h, -h, h), (-h, h, h), (-h, h, -h)),   # -X
        ((-h, h, h), (h, h, h), (h, h, -h), (-h, h, -h)),       # +Y
        ((-h, -h, -h), (h, -h, -h), (h, -h, h), (-h, -h, h)),   # -Y
    ]
    for q in faces:
        _push_quad(out, *q)
    return np.array(out, dtype=np.float32)


def _make_open_cylinder_verts(segs=32):
    """Side wall cylinder only (no bottom/top caps) to eliminate triangle-fan spokes in NFZ curtains."""
    out = []
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        p00, p10, p11, p01 = (c0, -0.5, s0), (c1, -0.5, s1), (c1, 0.5, s1), (c0, 0.5, s0)
        _push_tri(out, p00, p10, p11, (c0, 0.0, s0))
        _push_tri(out, p00, p11, p01, (c0, 0.0, s0))
    return np.array(out, dtype=np.float32)


def _make_cylinder_verts(segs=20):
    out = []
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        c0, s0 = math.cos(a0), math.sin(a0)
        c1, s1 = math.cos(a1), math.sin(a1)
        p00 = (c0, -0.5, s0)
        p10 = (c1, -0.5, s1)
        p11 = (c1, 0.5, s1)
        p01 = (c0, 0.5, s0)
        _push_tri(out, p00, p10, p11, (c0, 0.0, s0))
        _push_tri(out, p00, p11, p01, (c0, 0.0, s0))
        _push_tri(out, (0.0, 0.5, 0.0), p11, p01, (0.0, 1.0, 0.0))
        _push_tri(out, (0.0, -0.5, 0.0), p00, p10, (0.0, -1.0, 0.0))
    return np.array(out, dtype=np.float32)


def _make_cone_verts(segs=18):
    out = []
    apex = (0.0, 1.0, 0.0)
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        b0 = (math.cos(a0), 0.0, math.sin(a0))
        b1 = (math.cos(a1), 0.0, math.sin(a1))
        _push_tri(out, b1, b0, apex)
        _push_tri(out, (0.0, 0.0, 0.0), b0, b1, (0.0, -1.0, 0.0))
    return np.array(out, dtype=np.float32)


def _make_sphere_verts(stacks=10, slices=16):
    out = []
    for i in range(stacks):
        p0 = math.pi * i / stacks - math.pi / 2.0
        p1 = math.pi * (i + 1) / stacks - math.pi / 2.0
        for j in range(slices):
            t0 = 2.0 * math.pi * j / slices
            t1 = 2.0 * math.pi * (j + 1) / slices
            v00 = (math.cos(p0) * math.cos(t0), math.sin(p0), math.cos(p0) * math.sin(t0))
            v10 = (math.cos(p0) * math.cos(t1), math.sin(p0), math.cos(p0) * math.sin(t1))
            v11 = (math.cos(p1) * math.cos(t1), math.sin(p1), math.cos(p1) * math.sin(t1))
            v01 = (math.cos(p1) * math.cos(t0), math.sin(p1), math.cos(p1) * math.sin(t0))
            for point in (v00, v10, v11, v00, v11, v01):
                out.extend(point)
                out.extend(point)
    return np.array(out, dtype=np.float32)


def _make_flame_verts():
    # A curved, narrowing tip above the broad luminous base.
    data = _make_sphere_verts(9, 10).reshape(-1, 6)
    y = data[:, 1]
    data[:, 0] *= .87 - .52 * y
    data[:, 2] *= .87 - .52 * y
    data[:, 0] += .23 * np.sin(4*y)
    return data.ravel()


def _make_mountain_verts(segs=36, rings=11):
    """Tạo khối núi đa giác sắc cạnh với sườn đá gồ ghề tự nhiên."""
    out = []
    rng = random.Random(42)
    grid = []
    for r_idx in range(rings):
        frac = r_idx / (rings - 1)  # 0=chân núi, 1=đỉnh
        radius = (1.0 - frac * 0.88)
        row = []
        for s_idx in range(segs):
            ang = 2.0 * math.pi * s_idx / segs + (r_idx * 0.045)
            jitter = 1.0 + (rng.uniform(-0.065, 0.075) if 0 < r_idx < rings - 1 else rng.uniform(-0.08, 0.08))
            rad = radius * jitter
            h = (frac ** .85) * (1.0 + rng.uniform(-0.05, 0.06))
            row.append((rad * math.cos(ang), h, rad * math.sin(ang)))
        grid.append(row)
    apex = (0.04, 1.02, -0.03)
    for r_idx in range(rings - 1):
        for s_idx in range(segs):
            ns = (s_idx + 1) % segs
            _push_tri(out, grid[r_idx][ns], grid[r_idx][s_idx], grid[r_idx + 1][s_idx])
            _push_tri(out, grid[r_idx][ns], grid[r_idx + 1][s_idx], grid[r_idx + 1][ns])
    top = grid[-1]
    for s_idx in range(segs):
        ns = (s_idx + 1) % segs
        _push_tri(out, top[ns], top[s_idx], apex)
    return np.array(out, dtype=np.float32)


def _make_mesa_verts(segs=23):
    """Eroded sandstone with shared irregular ledges and outward normals."""
    out = []
    prev = None
    for y, radius in ((0,1),(.21,.79),(.27,.66),(.46,.62),(.50,.51),(.88,.46),(.94,.48),(1,.42)):
        rim = []
        for i in range(segs):
            a = math.tau*i/segs
            r = radius*(1+.125*math.sin(5*a)+.08*math.cos(8*a+y)+.04*math.sin(13*a))
            rim.append((math.cos(a)*r+y*.09, y*(.96+.04*math.sin(3*a)), math.sin(a)*r*.86))
        if prev:
            for i in range(segs):
                _push_quad(out,prev[i-1],rim[i-1],rim[i],prev[i])
        prev = rim
    for i in range(segs):
        _push_tri(out,(.09,.98,0),rim[i],rim[i-1])
    return np.array(out,dtype=np.float32)


def _make_ring_verts(segs=28, tube_segs=8, tube_r=0.075):
    """Tạo vòng hào quang 3D nằm trên mặt phẳng XY, bán kính 1.0."""
    out = []
    for i in range(segs):
        u0 = math.tau * i / segs
        u1 = math.tau * (i + 1) / segs
        cu0, su0 = math.cos(u0), math.sin(u0)
        cu1, su1 = math.cos(u1), math.sin(u1)
        for j in range(tube_segs):
            v0 = math.tau * j / tube_segs
            v1 = math.tau * (j + 1) / tube_segs
            cv0, sv0 = math.cos(v0), math.sin(v0)
            cv1, sv1 = math.cos(v1), math.sin(v1)
            r00 = 1.0 + tube_r * cv0
            r01 = 1.0 + tube_r * cv1
            p00 = (r00 * cu0, r00 * su0, tube_r * sv0)
            p10 = (r00 * cu1, r00 * su1, tube_r * sv0)
            p11 = (r01 * cu1, r01 * su1, tube_r * sv1)
            p01 = (r01 * cu0, r01 * su0, tube_r * sv1)
            _push_quad(out, p00, p10, p11, p01)
    return np.array(out, dtype=np.float32)


class GLMeshLibrary:
    """Quản lý shader & bộ VBO tái sử dụng cho cả Hangar 3D và Flight 3D."""

    def __init__(self):
        self.prog = None
        self.vbos = {}
        self.counts = {}
        self.scene_id = None
        self.track_key = None
        self.line_vbo = None
        self._rain_vbo = None
        self._rain_cap = 0
        self._bound_ctx = None

    def init_gl(self):
        if self.vbos or self.line_vbo is not None:
            self.cleanup()
        self.prog = QOpenGLShaderProgram()
        ctx=QOpenGLContext.currentContext()
        self.instanced=None
        self._using_instances=False
        self.instance_calls=0
        vertex=VERT_SRC
        if ctx.hasExtension(b"GL_ARB_draw_instanced"):
            from gpu_timing import proc
            try:
                self.instanced=proc(ctx,"glDrawArraysInstancedARB",ctypes.c_uint,*([ctypes.c_int]*3))
                self.matrices=proc(ctx,"glUniformMatrix4fv",ctypes.c_int,ctypes.c_int,ctypes.c_ubyte,ctypes.c_void_p)
            except RuntimeError:
                self.instanced=None
            if self.instanced:
                vertex=vertex.replace("#version 120","#version 120\n#extension GL_ARB_draw_instanced : require\nuniform mat4 hills[32]; uniform bool useHills;")
                vertex=vertex.replace("vec4 wp = u_model", "mat4 model = useHills ? hills[gl_InstanceIDARB] : u_model; vec4 wp = model").replace("mat3(u_model)","mat3(model)").replace("v_local = a_pos;", "v_local = (useHills && (u_surface==3 || u_surface==9 || u_surface==16)) ? wp.xyz : a_pos;")
        if not self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, vertex):
            self.instanced=None
            self.prog=QOpenGLShaderProgram()
            self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex,VERT_SRC)
        self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENT)
        self.prog.bindAttributeLocation("a_pos", 0)
        self.prog.bindAttributeLocation("a_norm", 1)
        if not self.prog.link():
            raise RuntimeError("Shader link failed: " + self.prog.log())

        self.breeze_loc=self.prog.uniformLocation("u_breeze")
        self.loc = {name: self.prog.uniformLocation("u_"+name) for name in
                    ('alpha', 'ambientHigh', 'ambientLow', 'camPos', 'color', 'emissive', 'floorA', 'floorB', 'fogColor', 'fogEnd', 'fogStart', 'hasRoad', 'mapMode', 'model', 'mvp', 'noise', 'shininess', 'skyZenith', 'sunColor', 'sunDir', 'surface', 'time')}
        if self.instanced:
            self.hills=self.prog.uniformLocation("hills[0]")
            self.use_hills=self.prog.uniformLocation("useHills")
        self.vbos.clear()
        self.tree_tiles = {}
        self._visible_ranges={}
        from gpu_timing import proc
        try:
            self.multi_draw=proc(ctx,"glMultiDrawArrays",ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int)
        except RuntimeError:
            self.multi_draw=None
        self._static_lines = {}
        self.scene_id = None
        self.track_key = None
        generators = {
            "box": _make_box_verts,
            "cyl": _make_cylinder_verts,
            "open_cyl": _make_open_cylinder_verts,
            "cone": _make_cone_verts,
            "sphere": _make_sphere_verts,
            "droplet": lambda: _make_sphere_verts(4, 6),
            "flame": _make_flame_verts,
            "mountain": _make_mountain_verts,
            "mesa": _make_mesa_verts,
            "ring": _make_ring_verts,
        }
        # One immutable buffer for all primitives, including rotor and particle meshes.
        self.first_vertex = {}
        parts = []
        offset = 0
        for name, fn in generators.items():
            data = fn()
            self.first_vertex[name] = offset
            self.counts[name] = data.size // 6
            offset += self.counts[name]
            parts.append(data)
        self.upload("primitives", np.concatenate(parts))
        self.noise = landscape_texture()

        # Reusable pre-allocated dynamic line buffer (no per-frame GPU allocate!)
        self.line_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self.line_vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw)
        self.line_vbo.create()
        self._trail_points = None
        self._trail_buffer = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._trail_buffer.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw)
        self._trail_buffer.create()
        self._line_cap = 2048
        self.line_vbo.bind()
        self.line_vbo.allocate(self._line_cap * 24)
        self.line_vbo.release()
        self._static_lines = {}
        self._rain_vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
        self._rain_vbo.setUsagePattern(QOpenGLBuffer.UsagePattern.DynamicDraw)
        self._rain_vbo.create()
        self._rain_cap = 2048
        self._rain_vbo.bind()
        self._rain_vbo.allocate(self._rain_cap * 24)
        self._rain_vbo.release()
        ctx = QOpenGLContext.currentContext()
        if ctx is not None and ctx is not self._bound_ctx:
            self._bound_ctx = ctx
            ctx.aboutToBeDestroyed.connect(self.cleanup)

    def draw_dynamic_triangles(self, verts_f32: np.ndarray, color, emissive=(0.0, 0.0, 0.0), alpha=1.0, shininess=16.0, surface=0):
        """Render a batched world-space triangle array (Nx6 float32: pos+norm) in 1 single GPU draw call."""
        n_verts = verts_f32.size // 6
        if n_verts <= 0 or self._rain_vbo is None:
            return
        self.bound_mesh = None
        self.last_params = None
        self._single_model()
        self._rain_vbo.bind()
        nbytes = verts_f32.nbytes
        if n_verts > self._rain_cap:
            self._rain_cap = n_verts
            self._rain_vbo.allocate(verts_f32.tobytes(), nbytes)
        else:
            self._rain_vbo.write(0, verts_f32.tobytes(), nbytes)
        self.prog.setAttributeBuffer(0, 0x1406, 0, 3, 24)
        self.prog.setAttributeBuffer(1, 0x1406, 12, 3, 24)
        self.prog.setUniformValue(self.loc["surface"], surface)
        self.prog.setUniformValue(self.loc["model"], QMatrix4x4())
        self.prog.setUniformValue(self.loc["mvp"], self.vp)
        self.prog.setUniformValue(self.loc["color"], *color)
        self.prog.setUniformValue(self.loc["emissive"], *emissive)
        self.prog.setUniformValue(self.loc["alpha"], float(alpha))
        self.prog.setUniformValue(self.loc["shininess"], float(shininess))
        _gl.glDrawArrays(GL_TRIANGLES, 0, n_verts)
        self._rain_vbo.release()

    def cleanup(self):
        for vbo in self.vbos.values():
            try:
                vbo.destroy()
            except Exception:
                pass
        self.vbos.clear()
        for vbo, _ in self._static_lines.values():
            try:
                vbo.destroy()
            except Exception:
                pass
        self._static_lines.clear()
        if getattr(self, "_trail_buffer", None) is not None:
            try:
                self._trail_buffer.destroy()
            except Exception:
                pass
            self._trail_buffer = self._trail_points = None
        if self.line_vbo is not None:
            try:
                self.line_vbo.destroy()
            except Exception:
                pass
            self.line_vbo = None
        if getattr(self, "_rain_vbo", None) is not None:
            try:
                self._rain_vbo.destroy()
            except Exception:
                pass
            self._rain_vbo = None
            self._rain_cap = 0
        if getattr(self, "noise", None) is not None:
            try:
                self.noise.destroy()
            except Exception:
                pass
            self.noise = None
        self._bound_ctx = None

    def begin_frame(self, proj, view, cam_pos, sun_dir, fog_color, fog_start, fog_end, env=None, map_cfg=None):
        self.vp = proj * view
        self.bound_mesh = None
        self.last_params = None
        # Homogeneous clip planes for conservative world-space box tests.
        m = np.asarray(self.vp.copyDataTo()).reshape(4,4)
        self.planes = np.vstack((m[3]+m[:3], m[3]-m[:3]))
        self.abs_planes = np.abs(self.planes[:,:3])
        self.clip_bounds = [(a,b,c,d,abs(a),abs(b),abs(c)) for a,b,c,d in self.planes.tolist()]
        self.cam_pos = cam_pos
        env = env or ENV_PRESETS[0]
        mc = map_cfg or MAPS["canyon"]
        map_mode = {
            "canyon": 0.0, "pine_valley": 1.0, "burn_forest": 2.0,
            "coast_wind": 3.0, "urban_grid": 4.0, "solar_farm": 5.0,
        }.get(mc.get("id", "canyon"), 0.0)
        tint = {"night":.06,"sunset":.19}.get(env.get("id"),.34)
        fog_blended = _mix_rgb((fog_color.x(), fog_color.y(), fog_color.z()), mc.get("fog_tint", (fog_color.x(), fog_color.y(), fog_color.z())), tint)
        zen_blended = _mix_rgb(env["sky_zenith"], mc.get("sky_tint", env["sky_zenith"]), tint*.68)
        self.prog.bind()
        self.prog.setUniformValue(self.loc["mvp"], self.vp)
        self.noise.bind(0)
        self.prog.setUniformValue(self.loc["noise"], 0)
        self.prog.setUniformValue(self.loc["camPos"], cam_pos)
        self.prog.setUniformValue(self.loc["sunDir"], sun_dir)
        self.prog.setUniformValue(self.loc["fogColor"], QVector3D(*fog_blended))
        self.prog.setUniformValue(self.loc["skyZenith"], QVector3D(*zen_blended))
        self.prog.setUniformValue(self.loc["sunColor"], QVector3D(*env["sun_color"]))
        self.prog.setUniformValue(self.loc["ambientLow"], QVector3D(*env["ambient_low"]))
        self.prog.setUniformValue(self.loc["ambientHigh"], QVector3D(*env["ambient_high"]))
        self.prog.setUniformValue(self.loc["floorA"], QVector3D(*mc["floor_a"]))
        self.prog.setUniformValue(self.loc["floorB"], QVector3D(*mc["floor_b"]))
        self.prog.setUniformValue(self.loc["hasRoad"], 0.0)
        self.prog.setUniformValue(self.loc["mapMode"], float(map_mode))
        self.prog.setUniformValue(self.loc["fogStart"], float(fog_start))
        self.prog.setUniformValue(self.loc["fogEnd"], float(fog_end))
        self.prog.enableAttributeArray(0)
        self.prog.enableAttributeArray(1)

    def _single_model(self):
        if self._using_instances:
            self.prog.setUniformValue(self.use_hills, 0)
            self._using_instances = False

    def end_frame(self):
        self._single_model()
        self.prog.disableAttributeArray(0)
        self.prog.disableAttributeArray(1)
        if self.bound_mesh:
            self.vbos[self.bound_mesh].release()
        self.noise.release()
        self.prog.release()

    def draw(
        self,
        mesh_name,
        model_mat,
        color,
        emissive=(0.0, 0.0, 0.0),
        alpha=1.0,
        shininess=24.0,
        surface=0, instances=None,
    ):
        if mesh_name not in self.first_vertex and self.counts.get(mesh_name, 0) <= 0:
            return
        buffer = "primitives" if mesh_name in self.first_vertex else mesh_name
        if buffer != self.bound_mesh:
            self.vbos[buffer].bind()
            self.prog.setAttributeBuffer(0, 0x1406, 0, 3, 24)
            self.prog.setAttributeBuffer(1, 0x1406, 12, 3, 24)
            self.bound_mesh = buffer
        set_value = self.prog.setUniformValue
        # The instanced shader takes its entire model matrix from hills[].
        # Upload the ordinary matrix only when the shader actually reads it.
        if instances is None:
            self._single_model()
            set_value(self.loc["model"], model_mat)

        # Skip unchanged material parameters. Copy mutable colour inputs before
        # caching and use Qt's three-component overload without temporary vectors.
        material = (surface, tuple(color), tuple(emissive), float(alpha), float(shininess))
        old = self.last_params
        if material != old:
            if old is None or old[0] != surface:
                set_value(self.loc["surface"], surface)
            if old is None or old[1] != material[1]:
                set_value(self.loc["color"], *material[1])
            if old is None or old[2] != material[2]:
                set_value(self.loc["emissive"], *material[2])
            if old is None or old[3] != material[3]:
                set_value(self.loc["alpha"], material[3])
            if old is None or old[4] != material[4]:
                set_value(self.loc["shininess"], material[4])
            self.last_params = material
        if instances is not None:
            self.matrices(self.hills,len(instances),1,instances.ctypes.data)
            if not self._using_instances:
                set_value(self.use_hills,1)
                self._using_instances = True
            self.instanced(GL_TRIANGLES,self.first_vertex[mesh_name],self.counts[mesh_name],len(instances))
            self.instance_calls+=1
        elif mesh_name in self.tree_tiles:
            centres, extents, offsets = self.tree_tiles[mesh_name]
            visible = self.visible_boxes(centres, extents)
            # Static tile offsets stay valid until this mesh is rebuilt.
            cached=self._visible_ranges.get(mesh_name)
            key=visible.tobytes()
            if cached is None or cached[0] is not offsets or cached[1]!=key:
                edges=np.flatnonzero(np.diff(visible, prepend=False, append=False))
                starts=np.ascontiguousarray(offsets[edges[::2]],dtype=np.int32)
                counts=np.ascontiguousarray(offsets[edges[1::2]]-starts,dtype=np.int32)
                self._visible_ranges[mesh_name]=(offsets,key,starts,counts)
            else:
                starts,counts=cached[2:]
            if self.multi_draw and len(starts)>1:
                self.multi_draw(GL_TRIANGLES,starts.ctypes.data,counts.ctypes.data,len(starts))
            else:
                for first,count in zip(starts,counts):
                    _gl.glDrawArrays(GL_TRIANGLES,int(first),int(count))
        else:
            _gl.glDrawArrays(GL_TRIANGLES, self.first_vertex.get(mesh_name, 0), self.counts[mesh_name])

    def in_view(self,x,y,z,rx,ry,rz):
        """Reject only if an entire group lies outside one clip plane."""
        for a,b,c,d,ax,ay,az in self.clip_bounds:
            if a*x+b*y+c*z+d+ax*rx+ay*ry+az*rz < -.02:
                return False
        return True

    def visible_boxes(self, centres, extents):
        distance = centres @ self.planes[:,:3].T + self.planes[:,3]
        return np.all(distance + extents @ self.abs_planes.T >= -0.02, axis=1)

    def upload_forest(self, name, data):
        if data.size == 0:
            self.counts[name] = 0
            self.tree_tiles.pop(name, None)
            return
        # Sort whole triangles in spatial tiles without changing their vertices.
        tri = data.reshape(-1, 3, 6)
        keys = np.floor(tri[:, 0, 0] / 80) * 100 + np.floor(tri[:, 0, 2] / 80)
        order = np.argsort(keys, kind="stable")
        tri = tri[order]
        starts = np.r_[0, np.flatnonzero(np.diff(keys[order])) + 1]
        pts = tri[:, :, :3].reshape(-1, 3)
        low = np.minimum.reduceat(pts, starts * 3, axis=0)
        high = np.maximum.reduceat(pts, starts * 3, axis=0)
        self.tree_tiles[name] = ((low + high) * .5, (high - low) * .5, np.r_[starts, len(tri)] * 3)
        self.upload(name, tri.ravel())

    def upload(self, name, arr):
        if name not in self.vbos:
            self.vbos[name] = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            self.vbos[name].create()
        vbo = self.vbos[name]
        vbo.bind()
        vbo.allocate(arr.tobytes(), arr.nbytes)
        vbo.release()
        self.counts[name] = arr.size // 6

    def prepare_forest(self, mission, world):
        scene_key = (mission, world.get("map_id", "pine_valley"))
        if self.scene_id == scene_key:
            return
        for name, data in forest(world, _make_cylinder_verts(5), _make_cone_verts(6), _make_sphere_verts(4, 6)):
            self.upload_forest(name, data)
        self.scene_id = scene_key

    def prepare_race_track(self, mission, world):
        """Bake smooth closed Catmull-Rom Drone GP racing circuit into 6 static VBOs."""
        targets = world.get("targets", [])
        if not any(t.get("action") == "VƯỢT CỔNG" for t in targets):
            return False
        hx, hz = world["home"]
        pts = [(float(hx), float(hz))] + [(float(t["x"]), float(t["y"])) for t in targets]
        key = (mission, world.get("map_id", "canyon"), len(pts))
        if self.track_key == key and "race_deck" in self.vbos:
            return True

        n_pts = len(pts)
        segs_per_leg = 14
        samples = []

        def _cr(a, b, c, d, t):
            t2, t3 = t * t, t * t * t
            return 0.5 * ((2.0 * b) + (-a + c) * t + (2.0 * a - 5.0 * b + 4.0 * c - d) * t2 + (-a + 3.0 * b - 3.0 * c + d) * t3)

        for idx_s in range(n_pts):
            p0, p1 = pts[(idx_s - 1) % n_pts], pts[idx_s]
            p2, p3 = pts[(idx_s + 1) % n_pts], pts[(idx_s + 2) % n_pts]
            for step_i in range(segs_per_leg):
                u = step_i / float(segs_per_leg)
                samples.append((_cr(p0[0], p1[0], p2[0], p3[0], u), _cr(p0[1], p1[1], p2[1], p3[1], u)))

        deck_v, curb_a_v, curb_b_v, stripe_v, post_v, lamp_v = [], [], [], [], [], []
        half_w = 5.4
        curb_w = 0.95
        y_top, y_base = 0.24, -0.04
        y_curb, y_str = 0.28, 0.275
        n_samp = len(samples)

        def _left_norm(i):
            p_prev = samples[(i - 1) % n_samp]
            p_next = samples[(i + 1) % n_samp]
            tx, tz = p_next[0] - p_prev[0], p_next[1] - p_prev[1]
            ln = math.hypot(tx, tz) or 1.0
            return (-tz / ln, tx / ln)

        norms = [_left_norm(i) for i in range(n_samp)]
        box_m = _make_box_verts().reshape(-1, 6)
        sph_m = _make_sphere_verts(4, 6).reshape(-1, 6)

        def _append_prim(out, prim, cx, cy, cz, sx, sy, sz):
            d = prim.copy()
            d[:, 0] = d[:, 0] * sx + cx
            d[:, 1] = d[:, 1] * sy + cy
            d[:, 2] = d[:, 2] * sz + cz
            out.extend(d.ravel())

        for i in range(n_samp):
            j = (i + 1) % n_samp
            x0, z0 = samples[i]
            x1, z1 = samples[j]
            nx0, nz0 = norms[i]
            nx1, nz1 = norms[j]

            # Matte carbon asphalt ribbon (top + dark bevel side skirts so never looks floating)
            l0, r0 = (x0 + nx0 * half_w, y_top, z0 + nz0 * half_w), (x0 - nx0 * half_w, y_top, z0 - nz0 * half_w)
            l1, r1 = (x1 + nx1 * half_w, y_top, z1 + nz1 * half_w), (x1 - nx1 * half_w, y_top, z1 - nz1 * half_w)
            lb0, rb0 = (l0[0], y_base, l0[2]), (r0[0], y_base, r0[2])
            lb1, rb1 = (l1[0], y_base, l1[2]), (r1[0], y_base, r1[2])
            _push_quad(deck_v, l0, l1, r1, r0)
            _push_quad(deck_v, lb0, lb1, l1, l0)
            _push_quad(deck_v, r0, r1, rb1, rb0)

            # Alternating crisp red/white racing curbs ONLY along outer left & right edges
            cv = curb_a_v if (i % 2 == 0) else curb_b_v
            for sgn in (-1.0, 1.0):
                in_off, out_off = half_w - 0.08, half_w + curb_w
                a0 = (x0 + nx0 * in_off * sgn, y_curb, z0 + nz0 * in_off * sgn)
                b0 = (x0 + nx0 * out_off * sgn, y_curb - 0.02, z0 + nz0 * out_off * sgn)
                a1 = (x1 + nx1 * in_off * sgn, y_curb, z1 + nz1 * in_off * sgn)
                b1 = (x1 + nx1 * out_off * sgn, y_curb - 0.02, z1 + nz1 * out_off * sgn)
                bb0, bb1 = (b0[0], y_base, b0[2]), (b1[0], y_base, b1[2])
                if sgn > 0:
                    _push_quad(cv, b0, b1, a1, a0)
                    _push_quad(cv, bb0, bb1, b1, b0)
                else:
                    _push_quad(cv, a0, a1, b1, b0)
                    _push_quad(cv, b0, b1, bb1, bb0)

            # Center dashed racing line (every 2nd segment, short gap)
            if i % 2 == 0:
                sw = 0.22
                sl0, sr0 = (x0 + nx0 * sw, y_str, z0 + nz0 * sw), (x0 - nx0 * sw, y_str, z0 - nz0 * sw)
                sl1, sr1 = (x1 + nx1 * sw, y_str, z1 + nz1 * sw), (x1 - nx1 * sw, y_str, z1 - nz1 * sw)
                _push_quad(stripe_v, sl0, sl1, sr1, sr0)

            # Trackside LED guide pylons baked directly into static VBOs
            if i % 5 == 0:
                p_off = half_w + curb_w + 1.15
                for sgn in (-1.0, 1.0):
                    px_p, pz_p = x0 + nx0 * p_off * sgn, z0 + nz0 * p_off * sgn
                    _append_prim(post_v, box_m, px_p, 1.85, pz_p, 0.34, 3.7, 0.34)
                    _append_prim(lamp_v, sph_m, px_p, 3.88, pz_p, 0.28, 0.28, 0.28)

        for nm, lst in (
            ("race_deck", deck_v),
            ("race_curb_a", curb_a_v),
            ("race_curb_b", curb_b_v),
            ("race_stripe", stripe_v),
            ("race_posts", post_v),
            ("race_lamps", lamp_v),
        ):
            self.upload(nm, np.asarray(lst, dtype=np.float32))
        self.track_key = key
        return True

    def draw_trail(self, trail, show_route, edge_color):
        # The simulation appends an immutable sample only after moving 2.5 m.
        # One bounded buffer keeps the route and both wing streaks resident.
        if self._trail_points != trail:
            sub_t = trail[-14:]
            left_pts, right_pts = [], []
            for idx_t, pt in enumerate(sub_t):
                nxt_t = sub_t[min(len(sub_t) - 1, idx_t + 1)]
                prv_t = sub_t[max(0, idx_t - 1)]
                tx_d = nxt_t[0] - prv_t[0]
                tz_d = nxt_t[1] - prv_t[1]
                t_ln = math.hypot(tx_d, tz_d) or 1.0
                nx_w, nz_w = -tz_d / t_ln * 1.15, tx_d / t_ln * 1.15
                yy_w = max(0.35, pt[2])
                left_pts.append((pt[0] - nx_w, yy_w, pt[1] - nz_w))
                right_pts.append((pt[0] + nx_w, yy_w, pt[1] + nz_w))
            route = [(x, max(.35, z), y) for x, y, z in trail]
            vertices = route + left_pts + right_pts
            arr = np.zeros((len(vertices), 6), dtype=np.float32)
            arr[:, :3] = vertices
            arr[:, 4] = 1.
            self._trail_buffer.bind()
            self._trail_buffer.allocate(arr.tobytes(), arr.nbytes)
            self._trail_points = list(trail)
        else:
            self._trail_buffer.bind()
        self.bound_mesh = self.last_params = None
        self.prog.setAttributeBuffer(0, 0x1406, 0, 3, 24)
        self.prog.setAttributeBuffer(1, 0x1406, 12, 3, 24)
        uniform = self.prog.setUniformValue
        self._single_model()
        uniform(self.loc["surface"], 0)
        uniform(self.loc["model"], QMatrix4x4())
        uniform(self.loc["alpha"], .9)
        uniform(self.loc["shininess"], 2.)
        n = len(trail)
        count = min(n, 14)
        if show_route:
            uniform(self.loc["color"], .28, .86, .80)
            uniform(self.loc["emissive"], .28*.85, .86*.85, .80*.85)
            _gl.glDrawArrays(GL_LINE_STRIP, 0, n)
        r, g, b = edge_color
        uniform(self.loc["color"], r, g, b)
        uniform(self.loc["emissive"], r*.85, g*.85, b*.85)
        _gl.glDrawArrays(GL_LINE_STRIP, n, count)
        _gl.glDrawArrays(GL_LINE_STRIP, n + count, count)
        self._trail_buffer.release()

    def draw_polyline(self, pts_xyz, color, alpha=0.9):
        n = len(pts_xyz)
        if n < 2:
            return
        if n > self._line_cap:
            self._line_cap = n * 2
            self.line_vbo.bind()
            self.line_vbo.allocate(self._line_cap * 24)
            self.line_vbo.release()
        self.bound_mesh = None
        self.last_params = None
        self._single_model()
        self.prog.setUniformValue(self.loc["surface"], 0)
        arr = np.zeros((n, 6), dtype=np.float32)
        arr[:, :3] = pts_xyz
        arr[:, 4] = 1.0
        ident = QMatrix4x4()
        self.line_vbo.bind()
        self.line_vbo.write(0, arr.tobytes(), arr.nbytes)
        self.prog.setAttributeBuffer(0, 0x1406, 0, 3, 24)
        self.prog.setAttributeBuffer(1, 0x1406, 12, 3, 24)
        self.prog.setUniformValue(self.loc["model"], ident)
        self.prog.setUniformValue(self.loc["mvp"], self.vp)
        self.prog.setUniformValue(self.loc["color"], QVector3D(*color))
        self.prog.setUniformValue(self.loc["emissive"], QVector3D(color[0] * 0.85, color[1] * 0.85, color[2] * 0.85))
        self.prog.setUniformValue(self.loc["alpha"], float(alpha))
        self.prog.setUniformValue(self.loc["shininess"], 2.0)
        _gl.glDrawArrays(GL_LINE_STRIP, 0, n)
        self.line_vbo.release()

    def draw_cached_polyline(self, cache_key, pts_xyz, color, alpha=0.9):
        """Cache static polylines (geofence, NFZ circles) in GPU VBO once instead of re-uploading per frame."""
        entry = self._static_lines.get(cache_key)
        if entry is None:
            n = len(pts_xyz)
            if n < 2:
                return
            arr = np.zeros((n, 6), dtype=np.float32)
            arr[:, :3] = pts_xyz
            arr[:, 4] = 1.0
            vbo = QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer)
            vbo.create()
            vbo.bind()
            vbo.allocate(arr.tobytes(), arr.nbytes)
            vbo.release()
            entry = (vbo, n)
            self._static_lines[cache_key] = entry
        vbo, n = entry
        self.bound_mesh = None
        self.last_params = None
        self._single_model()
        self.prog.setUniformValue(self.loc["surface"], 0)
        ident = QMatrix4x4()
        vbo.bind()
        self.prog.setAttributeBuffer(0, 0x1406, 0, 3, 24)
        self.prog.setAttributeBuffer(1, 0x1406, 12, 3, 24)
        self.prog.setUniformValue(self.loc["model"], ident)
        self.prog.setUniformValue(self.loc["mvp"], self.vp)
        self.prog.setUniformValue(self.loc["color"], QVector3D(*color))
        self.prog.setUniformValue(self.loc["emissive"], QVector3D(color[0] * 0.85, color[1] * 0.85, color[2] * 0.85))
        self.prog.setUniformValue(self.loc["alpha"], float(alpha))
        self.prog.setUniformValue(self.loc["shininess"], 2.0)
        _gl.glDrawArrays(GL_LINE_STRIP, 0, n)
        vbo.release()


def _mat(pos=(0.0, 0.0, 0.0), rot_yxz=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)):
    m = QMatrix4x4()
    m.translate(*pos)
    ry, rx, rz = rot_yxz
    if ry:
        m.rotate(ry, 0.0, 1.0, 0.0)
    if rx:
        m.rotate(rx, 1.0, 0.0, 0.0)
    if rz:
        m.rotate(rz, 0.0, 0.0, 1.0)
    m.scale(*scale)
    return m


def _mix_rgb(a, b, t):
    k = max(0.0, min(1.0, float(t)))
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def _grab_blurred_pixmap(gl_widget) -> QPixmap:
    """Chụp khung hình OpenGL 3D hiện tại rồi làm mờ dịu bằng hạ/tăng độ phân giải 2 lượt."""
    try:
        img = gl_widget.grabFramebuffer()
        if img.isNull():
            return QPixmap()
        w, h = img.width(), img.height()
        small = img.scaled(max(12, w // 14), max(8, h // 14),
                           Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        mid = small.scaled(max(32, w // 4), max(20, h // 4),
                           Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        blurred = mid.scaled(w, h,
                             Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        blurred.setDevicePixelRatio(1.0)
        return QPixmap.fromImage(blurred)
    except Exception:
        return QPixmap()


from functools import lru_cache

@lru_cache(maxsize=128)
def _zone_rings(x,y,radius):
    upper=tuple((x+math.cos(k*math.tau/48)*radius,18.,y+math.sin(k*math.tau/48)*radius)
                for k in range(49))
    return upper,tuple((px,.45,pz) for px,_,pz in upper)


# Immutable transforms at fixed locations, shared by successive frames.
_fixed_transform = lru_cache(maxsize=256)(_mat)

def _draw_brightness_veil(p: QPainter, w: int, h: int, brightness_pct: int):
    diff = int(brightness_pct) - 100
    if diff < -1:
        p.fillRect(0, 0, w, h, QColor(8, 10, 18, min(135, int(-diff * 3.1))))
    elif diff > 1:
        p.fillRect(0, 0, w, h, QColor(255, 250, 238, min(72, int(diff * 1.9))))


@lru_cache(maxsize=8)
def _rain_seeds(n_drops: int):
    idx = np.arange(n_drops, dtype=np.float32)
    rx = ((np.sin(idx * 12.9898 + 0.5) * 43758.5453) % 1.0) - 0.5
    rz = ((np.sin(idx * 78.233 + 3.1) * 24634.6345) % 1.0) - 0.5
    ry = (np.sin(idx * 39.425 + 1.7) * 19531.1234) % 1.0
    lvar = 0.72 + (idx % 4.0) * 0.18
    return idx, rx, rz, ry, lvar


def _draw_weather_vfx_pass2(lib, cam_pos, wp, anim_time, tornado_xy=None, local_scale=1.0, n_drops=112, rain_center=None):
    """Vẽ mưa chéo 3D (1 single batched GPU draw call) và phễu lốc xoáy 3D trong Pass 2 (alpha-safe)."""
    if wp.get("rain", False) and n_drops > 0:
        if rain_center is not None:
            cx, cy, cz = rain_center
        else:
            cx, cy, cz = cam_pos.x(), cam_pos.y(), cam_pos.z()
        span = 62.0 * local_scale if local_scale > 0.5 else 6.8
        h_span = 38.0 * local_scale if local_scale > 0.5 else 4.2
        drop_w = 0.048 * local_scale if local_scale > 0.5 else 0.006
        drop_h = 2.1 * local_scale if local_scale > 0.5 else 0.24
        fall_spd = 28.0 * local_scale if local_scale > 0.5 else 3.8
        col_r = (0.78, 0.90, 1.0)
        r_alpha = 0.34 if local_scale > 0.5 else 0.22

        idx, rx_n, rz_n, ry_n, lvar = _rain_seeds(int(n_drops))
        y_drop = (cy + h_span * 0.5) - ((ry_n * h_span + anim_time * fall_spd) % h_span)
        slant = (anim_time * fall_spd * 0.25 + idx * 0.37) % (span * 0.35)
        px = cx + rx_n * span - slant * 0.16
        pz = cz + rz_n * span
        if local_scale > 0.5:
            mask = y_drop >= 0.8
            px, y_drop, pz, lvar = px[mask], y_drop[mask], pz[mask], lvar[mask]
        m = px.size
        if m > 0:
            hh = 0.5 * drop_h * lvar
            # Slanted -14 deg ribbon pair (crossed X + Z quads -> visible from every yaw angle, 12 verts/drop)
            dx_tilt = hh * 0.2493
            verts = np.empty((m, 12, 6), dtype=np.float32)
            # Quad 1 (XY plane facing Z)
            x0, y0 = px - dx_tilt, y_drop + hh
            x1, y1 = px + dx_tilt, y_drop - hh
            hw = drop_w
            # Tri 1 & Tri 2 (normal 0,0,1)
            verts[:, 0, 0], verts[:, 0, 1], verts[:, 0, 2] = x0 - hw, y0, pz
            verts[:, 1, 0], verts[:, 1, 1], verts[:, 1, 2] = x0 + hw, y0, pz
            verts[:, 2, 0], verts[:, 2, 1], verts[:, 2, 2] = x1 + hw, y1, pz
            verts[:, 3, 0], verts[:, 3, 1], verts[:, 3, 2] = x0 - hw, y0, pz
            verts[:, 4, 0], verts[:, 4, 1], verts[:, 4, 2] = x1 + hw, y1, pz
            verts[:, 5, 0], verts[:, 5, 1], verts[:, 5, 2] = x1 - hw, y1, pz
            verts[:, 0:6, 3] = 0.0
            verts[:, 0:6, 4] = 0.0
            verts[:, 0:6, 5] = 1.0
            # Quad 2 (YZ plane facing X)
            verts[:, 6, 0], verts[:, 6, 1], verts[:, 6, 2] = x0, y0, pz - hw
            verts[:, 7, 0], verts[:, 7, 1], verts[:, 7, 2] = x0, y0, pz + hw
            verts[:, 8, 0], verts[:, 8, 1], verts[:, 8, 2] = x1, y1, pz + hw
            verts[:, 9, 0], verts[:, 9, 1], verts[:, 9, 2] = x0, y0, pz - hw
            verts[:, 10, 0], verts[:, 10, 1], verts[:, 10, 2] = x1, y1, pz + hw
            verts[:, 11, 0], verts[:, 11, 1], verts[:, 11, 2] = x1, y1, pz - hw
            verts[:, 6:12, 3] = 1.0
            verts[:, 6:12, 4] = 0.0
            verts[:, 6:12, 5] = 0.0
            lib.draw_dynamic_triangles(verts.ravel(), col_r, emissive=(0.20, 0.30, 0.45), alpha=r_alpha)

    if wp.get("tornado", False) and tornado_xy is not None:
        tx, tz = float(tornado_xy[0]), float(tornado_xy[1])
        tiers = 22 if local_scale > 0.5 else 10
        base_y = 0.5 if local_scale > 0.5 else -10.5
        max_h = 78.0 if local_scale > 0.5 else 15.0
        r_base = 3.2 if local_scale > 0.5 else 0.9
        r_top = 24.0 if local_scale > 0.5 else 4.8
        # Lõi phễu mây xoáy hình nón ngược mềm mại
        core_h = max_h * 0.92
        lib.draw("cone", _mat((tx, base_y + core_h, tz), rot_yxz=(anim_time * 90.0, 180.0, 0.0),
                              scale=(r_top * 0.82, core_h, r_top * 0.82)),
                 (0.30, 0.36, 0.48), emissive=(0.08, 0.12, 0.18), alpha=0.22)
        for ti in range(tiers):
            frac = ti / float(max(1, tiers - 1))
            y_t = base_y + frac * max_h
            rad = r_base + (r_top - r_base) * (frac ** 1.28)
            wob = math.sin(anim_time * 2.2 + frac * 4.8) * (2.6 * local_scale) * frac
            wob_z = math.cos(anim_time * 1.9 + frac * 3.9) * (2.2 * local_scale) * frac
            tilt_x = 90.0 + math.sin(anim_time * 1.8 + frac * 3.0) * 5.0
            rot_y = anim_time * (240.0 - frac * 110.0) + ti * 22.0
            c_v = _mix_rgb((0.46, 0.56, 0.68), (0.72, 0.80, 0.90), frac)
            lib.draw("ring", _mat((tx + wob, y_t, tz + wob_z), rot_yxz=(rot_y, tilt_x, 0.0),
                                  scale=(rad, rad, rad * 0.55)),
                     c_v, emissive=(0.14, 0.22, 0.30), alpha=0.44 - 0.15 * frac, surface=10)
        # Các mảnh lá/bụi cuốn quanh chân phễu
        debris_n = 12 if local_scale > 0.5 else 5
        for di in range(debris_n):
            ang = anim_time * 3.8 + di * (math.tau / debris_n)
            dr = (r_base * 1.6) + (di % 4) * (2.6 * local_scale)
            dy = base_y + 1.5 + ((anim_time * 8.5 * local_scale + di * 2.7) % (max_h * 0.48))
            ds = (0.85 if local_scale > 0.5 else 0.18)
            lib.draw("box", _mat((tx + math.cos(ang) * dr, dy, tz + math.sin(ang) * dr),
                                 rot_yxz=(ang * 90.0, ang * 50.0, 0.0), scale=(ds, ds * 0.4, ds)),
                     (0.32, 0.36, 0.44), alpha=0.58)


# ---------------------------------------------------------------------------
# Dựng mô hình UAV 3D hoàn chỉnh dùng chung cho Hangar & Thế giới bay
# ---------------------------------------------------------------------------
def draw_uav_3d(
    lib,
    base_mat,
    model_cfg,
    prop_angle_deg=0.0,
    throttle=0.0,
    motor_failed=False,
    in_nfz=False,
    anim_time=0.0,
    alpha_pass=False,
    speed_mps=0.0,
    low_detail=False,
):
    """Vẽ UAV & Drone (Multirotor, FPV Racer, Cinewhoop Ducted, VTOL Fixed-Wing) theo livery & linh kiện."""
    n_motors = int(model_cfg.get("num_motors", 4))
    style = str(model_cfg.get("frame_style", "multirotor"))
    livery = LIVERIES.get(model_cfg.get("livery", "Stealth Carbon"), LIVERIES["Stealth Carbon"])
    c_prim, c_acc, c_led = livery["primary"], livery["accent"], livery["led"]
    max_prop = float(model_cfg.get("max_prop_in", 11.0))
    prop_diam = float(model_cfg.get("prop_diam_in", 9.4))
    motor_id = str(model_cfg.get("motor_id", "2212"))
    cells = int(model_cfg.get("battery_cells", 4))
    bat_id = str(model_cfg.get("battery_id", "4s_4500"))
    ptype = str(model_cfg.get("payload_type", "camera"))
    cargo_dropped = bool(model_cfg.get("cargo_dropped", False))
    spray_ratio = float(model_cfg.get("spray_ratio", 1.0))
    can_fly = bool(model_cfg.get("can_fly", True))
    overlap = prop_diam > max_prop + 0.05

    base_arm = ARM_LENGTHS.get(n_motors, 1.1)
    arm_len = 0.52 if style == "fpv" else (0.44 if style == "cinewhoop" else (1.05 if style == "vtol" else base_arm))
    arm_thick = 0.048 if style in ("fpv", "cinewhoop") else {4: 0.065, 6: 0.078, 8: 0.092}.get(n_motors, 0.07)
    prop_r = (prop_diam / 10.0) * 0.54 if style in ("fpv", "cinewhoop") else min(0.76, (prop_diam / 10.0) * 0.52)
    m_scale = 0.085 if style in ("fpv", "cinewhoop") else (0.11 if "2212" in motor_id else (0.145 if "3508" in motor_id else 0.18))

    def child(pos=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)):
        if model_cfg.get("exploded"):
            x,y,z = pos
            y += .68 if y >= .175 else (.32 if y >= .085 else (-.46 if y < -.03 else 0))
            pos = (x,y,z)
        return base_mat * _fixed_transform(pos, rot, scale)

    if not alpha_pass:
        # 1. Thân giữa + Vỏ khí động học bo tròn trên lưng + Kiểu dáng đặc trưng
        body_w = 0.34 if style in ("fpv", "cinewhoop") else (0.44 if style == "vtol" else 0.52 + (0.18 if n_motors >= 6 else 0.0))
        body_l = 0.56 if style in ("fpv", "cinewhoop") else (1.42 if style == "vtol" else 0.68 + (0.20 if n_motors >= 6 else 0.0))
        lib.draw("box", child((0, 0.04, 0), scale=(body_w, 0.11, body_l)), c_prim, shininess=52)
        lib.draw("box", child((0, 0.105, 0), scale=(body_w * 0.82, 0.055, body_l * 0.78)), c_acc, shininess=64)
        lib.draw("sphere", child((0, 0.125, -body_l * 0.04), scale=(body_w * 0.42, 0.075, body_l * 0.38)), c_prim, shininess=68)

        # Mũi nhận diện hướng bay (-Z) với biểu cảm LED thân thiện (Mắt Cười / Kính Phi Công / Ngôi Sao / Kỹ Sư)
        face = str(model_cfg.get("face_style", "Mắt Cười"))
        lib.draw("box", child((0, 0.08, -body_l * 0.44), scale=(body_w * 0.64, 0.10, 0.16)),
                 c_acc, emissive=(c_acc[0] * 0.22, c_acc[1] * 0.22, c_acc[2] * 0.22))
        if face == "Kính Phi Công":
            lib.draw("box", child((0, 0.09, -body_l * 0.52), scale=(body_w * 0.56, 0.048, 0.032)),
                     (0.48, 0.95, 0.88), emissive=(0.24, 0.72, 0.66))
        elif face == "Ngôi Sao":
            for sx in (-1, 1):
                lib.draw("sphere", child((sx * body_w * 0.19, 0.088, -body_l * 0.525), scale=(0.046, 0.046, 0.025)),
                         (1.0, 0.90, 0.35), emissive=(0.85, 0.70, 0.15))
        elif face == "Kỹ Sư":
            lib.draw("cyl", child((-body_w * 0.16, 0.09, -body_l * 0.525), (0, 90, 0), scale=(0.045, 0.03, 0.045)),
                     (0.48, 0.95, 0.88), emissive=(0.25, 0.75, 0.70))
            lib.draw("sphere", child((body_w * 0.18, 0.088, -body_l * 0.525), scale=(0.032, 0.032, 0.022)),
                     (0.99, 0.72, 0.24), emissive=(0.8, 0.5, 0.1))
        else:
            for sx in (-1, 1):
                lib.draw("sphere", child((sx * body_w * 0.18, 0.094, -body_l * 0.525), scale=(0.040, 0.052, 0.025)),
                         (0.99, 0.96, 0.89), emissive=(0.55, 0.90, 0.82))
            lib.draw("box", child((0, 0.056, -body_l * 0.525), scale=(body_w * 0.22, 0.016, 0.02)),
                     (0.48, 0.95, 0.88), emissive=(0.30, 0.80, 0.72))
        tail_col = (0.98, 0.38, 0.42) if in_nfz else c_led
        lib.draw("box", child((0, 0.08, body_l * 0.50), scale=(body_w * 0.58, 0.045, 0.06)),
                 tail_col, emissive=(tail_col[0] * 0.7, tail_col[1] * 0.7, tail_col[2] * 0.7))

        if style == "fpv":
            # GoPro tilted pod + stubby VTX antenna
            lib.draw("box", child((0, 0.17, -0.18), rot=(0, 24, 0), scale=(0.15, 0.11, 0.12)), (0.08, 0.10, 0.14), shininess=72)
            lib.draw("cyl", child((0, 0.20, 0.24), rot=(0, -25, 0), scale=(0.016, 0.18, 0.016)), c_acc)
        elif style == "vtol":
            # Fixed-wing swept main wings + winglet + twin tail booms + V-tail + rear pusher prop
            lib.draw("box", child((0, 0.06, -0.05), scale=(2.85, 0.045, 0.42)), c_prim, shininess=48)
            lib.draw("box", child((0, 0.068, -0.05), scale=(2.88, 0.02, 0.12)), c_acc, shininess=64)
            for sx in (-1, 1):
                lib.draw("box", child((sx * 1.43, 0.16, 0.02), rot=(0, 0, sx * -12), scale=(0.03, 0.22, 0.26)), c_acc)
                lib.draw("cyl", child((sx * 0.68, 0.05, 0.05), (0, 90, 0), scale=(0.035, 1.38, 0.035)), (0.20, 0.24, 0.30))
                lib.draw("box", child((sx * 0.56, 0.18, 0.70), (0, 0, sx * 35), scale=(0.03, 0.34, 0.22)), c_acc)
            lib.draw("box", child((0, 0.28, 0.70), scale=(0.34, 0.03, 0.18)), c_prim)
            # Rear pusher motor & spinning propeller (active when cruising forward >2.5 m/s or hangar spin test)
            lib.draw("cyl", child((0, 0.07, 0.74), (0, 90, 0), scale=(0.09, 0.12, 0.09)), (0.30, 0.35, 0.42), shininess=72)
            vtol_pushing = bool(model_cfg.get("vtol_cruise", False)) or (speed_mps > 2.5)
            push_spin = (prop_angle_deg * (1.4 if model_cfg.get("vtol_cruise") else 0.9)) if (throttle > 0.02 and vtol_pushing) else 25.0
            lib.draw("sphere", child((0, 0.07, 0.82), rot=(0, 0, push_spin), scale=(0.36, 0.055, 0.014)), c_acc, shininess=48)
        else:
            # Ăng-ten GPS trên nóc cho UAV công nghiệp / Cinewhoop
            lib.draw("cyl", child((0.10, 0.22, 0.10), scale=(0.02, 0.20, 0.02)), (0.45, 0.52, 0.62))
            lib.draw("cyl", child((0.10, 0.32, 0.10), scale=(0.10, 0.035, 0.10)), (0.14, 0.18, 0.25), shininess=64)

        # 2. Càng đáp + Đệm cao su chống trượt (nhỏ gọn cho FPV/Cine, chắc chắn cho UAV)
        skid_x = body_w * 0.60
        skid_y = -0.18 if style in ("fpv", "cinewhoop") else -0.34
        strut_h = 0.20 if style in ("fpv", "cinewhoop") else 0.38
        for sx in (-skid_x, skid_x):
            lib.draw("cyl", child((sx, skid_y, 0), (0, 90, 0), scale=(0.024, body_l * 0.95, 0.024)), (0.20, 0.24, 0.30))
            for tz_f in (-body_l * 0.46, body_l * 0.46):
                lib.draw("sphere", child((sx, skid_y, tz_f), scale=(0.034, 0.030, 0.042)), (0.10, 0.12, 0.16))
            lib.draw("box", child((sx * 0.74, skid_y * 0.5, -0.14), (0, 0, 22 if sx > 0 else -22), scale=(0.03, strut_h, 0.03)), (0.16, 0.20, 0.26))
            lib.draw("box", child((sx * 0.74, skid_y * 0.5, 0.14), (0, 0, 22 if sx > 0 else -22), scale=(0.03, strut_h, 0.03)), (0.16, 0.20, 0.26))

        # 3. Pin LiPo trên lưng + dây nguồn XT60
        bat_w = 0.18 if style in ("fpv", "cinewhoop") else 0.24 + (0.06 if cells >= 6 else 0.0)
        bat_l = 0.30 if style in ("fpv", "cinewhoop") else 0.44 + (0.14 if "12000" in bat_id else (0.06 if "6000" in bat_id else 0.0))
        bat_h = 0.09 if style in ("fpv", "cinewhoop") else 0.12 + (0.05 if cells >= 6 else 0.0)
        bat_col = (0.15, 0.55, 0.92) if cells >= 6 else (0.28, 0.44, 0.78)
        lib.draw("box", child((0, 0.15 + bat_h * 0.5, 0.02), scale=(bat_w, bat_h, bat_l)), bat_col, shininess=48, surface=15)
        lib.draw("box", child((0, 0.15 + bat_h * 0.5, 0.02), scale=(bat_w * 1.03, bat_h * 0.35, 0.07)), c_acc)
        if not low_detail:
            # Yellow XT60 connector plug at rear of LiPo pack + braided power lead
            lib.draw("box", child((0.05, 0.165, bat_l * 0.54 + 0.03), scale=(0.042, 0.032, 0.048)), (0.98, 0.80, 0.12), shininess=38)
            lib.draw("cyl", child((0.05, 0.14, bat_l * 0.58), rot=(0, 35, 0), scale=(0.012, 0.08, 0.012)), (0.76, 0.14, 0.14))
        for side in (-1, 1):
            lib.draw("box", child((0, 0.155 + bat_h * 0.5, 0.02 + side * bat_l * 0.3),
                     scale=(bat_w + 0.014, bat_h + 0.012, 0.038)), (0.065, 0.073, 0.089))

        # 4. Payload dưới bụng
        if ptype in ("camera", "cinema_cam", "fpv_cam"):
            lens_col = c_acc if ptype != "camera" else (0.15, 0.85, 0.98)
            lib.draw("cyl", child((0, -0.07, -0.18), scale=(0.07, 0.07, 0.07)), (0.18, 0.22, 0.28))
            lib.draw("sphere", child((0, -0.14, -0.20), scale=(0.10, 0.095, 0.11)), (0.14, 0.17, 0.22), shininess=70)
            lib.draw("cyl", child((0, -0.14, -0.30), (0, 90, 0), scale=(0.06, 0.055, 0.06)),
                     lens_col, emissive=(lens_col[0] * 0.45, lens_col[1] * 0.45, lens_col[2] * 0.45), shininess=90)
            if not low_detail:
                lib.draw("cyl",child((0,-.14,-.332),(0,90,0),scale=(.053,.014,.053)),(.028,.042,.07),shininess=86)
                lib.draw("sphere",child((0,-.14,-.342),scale=(.041,.041,.012)),(.016,.066,.115),shininess=120)
                lib.draw("sphere",child((.012,-.126,-.354),scale=(.008,.008,.003)),(.62,.93,1.),emissive=(.3,.45,.51))
        elif ptype == "cargo":
            if not cargo_dropped:
                lib.draw("box", child((0, -0.22, 0), scale=(0.36, 0.24, 0.40)), (0.92, 0.94, 0.96), shininess=18)
                lib.draw("box", child((0, -0.22, -0.205), scale=(0.16, 0.045, 0.015)), (0.92, 0.16, 0.18))
                lib.draw("box", child((0, -0.22, -0.205), scale=(0.045, 0.16, 0.015)), (0.92, 0.16, 0.18))
            else:
                lib.draw("box", child((0, -0.06, 0), scale=(0.24, 0.04, 0.28)), (0.28, 0.32, 0.38))
        elif ptype == "sprayer":
            lib.draw("cyl", child((0, -0.22, 0), (0, 0, 90), scale=(0.15, 0.54, 0.15)), (0.72, 0.82, 0.90), shininess=40)
            if spray_ratio > 0.02:
                fill_h = 0.50 * max(0.08, spray_ratio)
                lib.draw("cyl", child((0, -0.22, 0), (0, 0, 90), scale=(0.132, fill_h, 0.132)),
                         (0.12, 0.72, 0.98), emissive=(0.04, 0.20, 0.35))
            lib.draw("cyl", child((0, -0.38, 0), (0, 90, 0), scale=(0.025, 0.86, 0.025)), (0.28, 0.34, 0.40))
            for nx in (-0.36, -0.14, 0.14, 0.36):
                lib.draw("cone", child((nx, -0.44, 0), (0, 180, 0), scale=(0.035, 0.06, 0.035)), (0.88, 0.68, 0.22))

        # 5. Tay đòn carbon + Motor + ESC + Cánh quạt (hoặc 4 rotor VTOL trên 2 boom)
        if style == "vtol":
            rotor_pts = [(sx * 0.68, sz * 0.60, 45.0) for sx in (-1, 1) for sz in (-1, 1)]
        else:
            offset_deg = 45.0 if n_motors == 4 else (30.0 if n_motors == 6 else 22.5)
            rotor_pts = []
            for i in range(n_motors):
                ang_deg = offset_deg + i * (360.0 / n_motors)
                rad = math.radians(ang_deg)
                rotor_pts.append((math.sin(rad) * arm_len, -math.cos(rad) * arm_len, ang_deg))

        # Draw CoG axes triad in Hangar when engineering vectors overlay is active (hidden while exploded)
        if model_cfg.get("show_vectors") and not model_cfg.get("exploded"):
            for ax_pos, ax_rot, ax_col in (
                ((0.36, 0.05, 0.0), (0, 0, -90), (0.98, 0.32, 0.32)),  # +X Red
                ((0.0, 0.41, 0.0), (0, 0, 0), (0.32, 0.96, 0.48)),     # +Y Up Green
                ((0.0, 0.05, -0.36), (0, -90, 0), (0.32, 0.68, 1.0)),  # -Z Forward Blue
            ):
                lib.draw("cyl", child(ax_pos, rot=ax_rot, scale=(0.015, 0.68, 0.015)),
                         ax_col, emissive=(ax_col[0] * 0.5, ax_col[1] * 0.5, ax_col[2] * 0.5))
            lib.draw("sphere", child((0.0, 0.05, 0.0), scale=(0.068, 0.068, 0.068)),
                     (0.99, 0.84, 0.22), emissive=(0.8, 0.6, 0.1))
        # Cache opaque rotor assemblies in local space. Moving propellers and
        # thrust vectors keep their independent per-frame transformations.
        bolts=model_cfg.get("exploded") or base_mat.column(3).length()<4
        batch=lib.instanced and not model_cfg.get("show_vectors") and not model_cfg.get("exploded")
        key=(style,n_motors,m_scale,arm_len,arm_thick,tuple(c_prim),tuple(c_acc),tuple(c_led),
             bool(bolts),bool(motor_failed),low_detail)
        if not batch or getattr(lib,"rotor_key",None)!=key:
            if batch:
                groups={}
                def draw_part(mesh,matrix,color,emissive=(0,0,0),alpha=1.,shininess=24.,surface=0):
                    material=(mesh,tuple(color),tuple(emissive),alpha,shininess,surface)
                    groups.setdefault(material,[]).append(matrix.copyDataTo())
                def local_part(pos,rot=(0.,0.,0.),scale=(1.,1.,1.)):
                    return _fixed_transform(pos,rot,scale)
            else:
                draw_part,local_part=lib.draw,child
            for i, (mx, mz, ang_deg) in enumerate(rotor_pts):
                failed_m = motor_failed and (i == 0)
                if style != "vtol":
                    draw_part("box", local_part((mx * 0.5, 0.04, mz * 0.5), rot=(-ang_deg, 0, 0),
                                          scale=(arm_thick, arm_thick * 0.72, arm_len)), c_prim, shininess=42)
                    if not low_detail:
                        draw_part("box", local_part((mx * 0.55, 0.07, mz * 0.55), rot=(-ang_deg, 0, 0),
                                              scale=(0.08, 0.035, 0.14)), (0.18, 0.24, 0.34))
                        draw_part("box", local_part((mx * 0.62, 0.072, mz * 0.62), (-ang_deg, 0, 0),
                                              (0.018, 0.014, arm_len * 0.58)), c_acc)
                if bolts:
                    for bolt in range(4):
                        theta = bolt * math.pi/2
                        draw_part("cyl",local_part((mx+.72*m_scale*math.cos(theta),.153,mz+.72*m_scale*math.sin(theta)),
                                 scale=(.009,.014,.009)),(.68,.73,.79),shininess=78)
                front_arm = mz < 0
                # Aviation nav LEDs (port=red, starboard=green) for realistic orientation
                port_side = mx < -0.02
                nav_col = (1.0, 0.18, 0.18) if failed_m else ((0.98, 0.22, 0.22) if port_side else (0.18, 0.98, 0.42))
                if not front_arm:
                    nav_col = (1.0, 0.2, 0.2) if failed_m else c_led
                draw_part("sphere", local_part((mx * 0.92, -0.02, mz * 0.92), scale=(0.042, 0.032, 0.042)),
                         nav_col, emissive=(nav_col[0] * 0.85, nav_col[1] * 0.85, nav_col[2] * 0.85))

                m_col = (0.72, 0.20, 0.18) if failed_m else (0.28, 0.34, 0.42)
                draw_part("cyl", local_part((mx, 0.09, mz), scale=(m_scale, 0.11, m_scale)), m_col, shininess=84, surface=15)
                if not low_detail:
                    # Cooling stator ring + upper aluminum prop spinner nut
                    draw_part("cyl", local_part((mx, 0.075, mz), scale=(m_scale * 1.08, 0.022, m_scale * 1.08)), (0.18, 0.22, 0.28), shininess=72, surface=15)
                    draw_part("cone", local_part((mx, 0.185, mz), scale=(m_scale * 0.34, 0.055, m_scale * 0.34)), (0.86, 0.90, 0.94), shininess=96, surface=15)
                    draw_part("cyl", local_part((mx, 0.105, mz), scale=(m_scale * 1.02, 0.032, m_scale * 1.02)), c_acc, shininess=58)
                # Optional Hangar engineering overlays: thrust vector (auto-hidden when exploded so layers stay clean)
                if model_cfg.get("show_vectors") and not model_cfg.get("exploded") and not failed_m:
                    v_scale = 0.52 if style in ("fpv", "cinewhoop") else 0.85
                    v_h = (0.28 + 0.42 * max(0.25, throttle)) * v_scale
                    vec_col = (0.28, 0.96, 0.72) if i % 2 == 0 else (0.38, 0.76, 1.0)
                    draw_part("cyl", local_part((mx, 0.20 + v_h * 0.5, mz), scale=(0.015, v_h, 0.015)),
                             vec_col, emissive=(vec_col[0] * 0.55, vec_col[1] * 0.55, vec_col[2] * 0.55))
                    draw_part("cone", local_part((mx, 0.20 + v_h + 0.035, mz), scale=(0.044, 0.082, 0.044)),
                             vec_col, emissive=(vec_col[0] * 0.65, vec_col[1] * 0.65, vec_col[2] * 0.65))
    

            if batch:
                lib.rotor_groups=[]
                transforms=[]
                for material,matrices in groups.items():
                    for start in range(0,len(matrices),32):
                        chunk=matrices[start:start+32]
                        index=len(transforms)
                        transforms.extend(chunk)
                        lib.rotor_groups.append((material,slice(index,len(transforms))))
                lib.rotor_local=np.asarray(transforms,dtype=np.float32).reshape(-1,4,4)
                lib.rotor_key=key
        if batch:
            world=np.asarray(base_mat.copyDataTo(),dtype=np.float32).reshape(4,4) @ lib.rotor_local
            for (mesh,color,emissive,alpha,shine,surface),span in lib.rotor_groups:
                lib.draw(mesh,base_mat,color,emissive,alpha,shine,surface,instances=world[span])
        for i,(mx,mz,_) in enumerate(rotor_pts):
            failed_m=motor_failed and i==0
            spin_dir = 1.0 if i % 2 == 0 else -1.0
            spin = 0.0 if failed_m else (prop_angle_deg * spin_dir + i * 37.0)
            p_col = (0.95, 0.24, 0.22) if (overlap or failed_m) else (c_acc if style == "fpv" else (0.14, 0.17, 0.22))
            lib.draw("sphere", child((mx, 0.175, mz), rot=(spin, 9.0 * spin_dir, 0), scale=(prop_r, 0.011, 0.062)),
                     p_col, emissive=(0.25, 0.02, 0.02) if overlap else (0, 0, 0), shininess=44)
    else:
        # Pass trong suốt: Đĩa cánh quạt (mờ dần ở VTOL khi bay hành trình nhanh), Cinewhoop ducts, khói hỏng
        if style == "vtol":
            rotor_pts = [(sx * 0.68, sz * 0.60) for sx in (-1, 1) for sz in (-1, 1)]
        else:
            offset_deg = 45.0 if n_motors == 4 else (30.0 if n_motors == 6 else 22.5)
            rotor_pts = [
                (math.sin(math.radians(offset_deg + i * (360.0 / n_motors))) * arm_len,
                 -math.cos(math.radians(offset_deg + i * (360.0 / n_motors))) * arm_len)
                for i in range(n_motors)
            ]
        vtol_fade = max(0.32, 1.0 - max(0.0, speed_mps - 10.0) * 0.06) if style == "vtol" else 1.0
        for i, (mx, mz) in enumerate(rotor_pts):
            failed_m = motor_failed and (i == 0)
            if style == "cinewhoop":
                lib.draw("cyl", child((mx, 0.15, mz), scale=(prop_r * 1.18, 0.11, prop_r * 1.18)), c_acc, alpha=0.38)
            if throttle > 0.05 and not failed_m:
                d_col = (0.98, 0.28, 0.25) if overlap else (c_acc if can_fly else (0.95, 0.65, 0.2))
                lib.draw("cyl", child((mx, 0.178, mz), scale=(prop_r * 0.98, 0.008, prop_r * 0.98)),
                         d_col, emissive=(d_col[0] * 0.28, d_col[1] * 0.28, d_col[2] * 0.28),
                         alpha=min(0.18, 0.04 + throttle * 0.13) * vtol_fade)
            if overlap:
                lib.draw("cyl", child((mx, 0.182, mz), scale=(prop_r * 1.04, 0.012, prop_r * 1.04)),
                         (1.0, 0.18, 0.22), emissive=(0.55, 0.05, 0.05), alpha=0.22)
            if failed_m:
                for pt_i in range(4):
                    ph = ((anim_time * 1.4 + pt_i * 0.25) % 1.0)
                    lib.draw("sphere", child((mx + math.sin(anim_time * 4 + pt_i) * 0.08, 0.22 + ph * 0.95, mz),
                                             scale=(0.14 + ph * 0.18,) * 3),
                             (0.28, 0.30, 0.34), alpha=0.45 * (1.0 - ph))


# ---------------------------------------------------------------------------
# Widget 1: Hangar 3D Lắp Ráp UAV (Tab 1) — Tách GL canvas & HUD overlay
# ---------------------------------------------------------------------------
class _HangarCanvasGL(QOpenGLWidget):
    """Canvas OpenGL 3D thuần cho bàn xoay Hangar UAV."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.lib = GLMeshLibrary()
        self._gl_ready = False
        self._dragging = False
        self._last_pos = QPointF()

    def initializeGL(self):
        self.lib.init_gl()
        ctx = self.context() if hasattr(self, "context") else None
        if ctx is not None and ctx is not getattr(self, "_scene_ctx", None):
            self._scene_ctx = ctx
            ctx.aboutToBeDestroyed.connect(self.cleanup_gl)
        self._gl_ready = True

    def cleanup_gl(self):
        ctx = self.context() if hasattr(self, "context") else None
        if self._gl_ready and ctx is not None and ctx.isValid():
            try:
                self.makeCurrent()
                self.lib.cleanup()
                self._gl_ready = False
                self.doneCurrent()
            except Exception:
                self._gl_ready = False
        else:
            self._gl_ready = False

    def resizeGL(self, w, h):
        ratio = self.devicePixelRatioF()
        _gl.glViewport(0, 0, max(1, round(w*ratio)), max(1, round(h*ratio)))

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._last_pos = ev.position()

    def mouseMoveEvent(self, ev):
        if self._dragging:
            d = ev.position() - self._last_pos
            self._last_pos = ev.position()
            self.owner.yaw = (self.owner.yaw + d.x() * 0.6) % 360.0
            self.owner.pitch = max(5.0, min(60.0, self.owner.pitch + d.y() * 0.45))
            self.update()

    def mouseReleaseEvent(self, ev):
        self._dragging = False

    def wheelEvent(self, ev):
        delta = ev.angleDelta().y() / 120.0
        self.owner.dist = max(2.2, min(6.8, self.owner.dist - delta * 0.25))
        self.update()

    def paintGL(self):
        if not self._gl_ready:
            return
        w, h = max(1, self.width()), max(1, self.height())
        o = self.owner
        env_h = ENV_PRESETS[o.env_idx % len(ENV_PRESETS)]
        is_night = env_h["id"] == "night"
        _gl.glEnable(GL_DEPTH_TEST)
        _gl.glDisable(GL_BLEND)
        _gl.glDepthMask(1)
        sz = env_h["sky_zenith"]
        _gl.glClearColor(sz[0], sz[1], sz[2], 1.0)
        _gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        proj = QMatrix4x4()
        proj.perspective(44.0, w / float(h), 0.1, 160.0)
        yr, pr = math.radians(o.yaw), math.radians(o.pitch)
        distance = o.dist
        if o.model_cfg.get("frame_style") in ("fpv","cinewhoop") and not getattr(o,"exploded",False):
            distance = max(2.2,distance*.69)
        cam_pos = QVector3D(
            distance * math.cos(pr) * math.sin(yr),
            distance * math.sin(pr) + 0.15,
            distance * math.cos(pr) * math.cos(yr),
        )
        view = QMatrix4x4()
        view.lookAt(cam_pos, QVector3D(0.0, 0.02, 0.0), QVector3D(0.0, 1.0, 0.0))

        sd = env_h["sun_dir"]
        wp = WEATHER_PRESETS.get(o.weather_id, WEATHER_PRESETS["clear"])
        fc_base = env_h["fog_color"]
        fc = _mix_rgb(fc_base, (0.20, 0.25, 0.34), 0.58 if wp["rain"] else 0.0)
        fog_end = 110.0 * wp["fog_scale"]
        self.lib.begin_frame(
            proj, view, cam_pos, QVector3D(sd[0], sd[1], sd[2]), QVector3D(fc[0], fc[1], fc[2]),
            14.0 if wp["rain"] else 18.0, max(44.0, fog_end), env=env_h,
            map_cfg=MAPS.get(getattr(o, "map_id", "canyon"), MAPS["canyon"]),
        )
        self.lib.prog.setUniformValue(self.lib.loc["time"], float(o.anim_time))
        # Neutral inspection booth with a soft key light independent of the flight clock.
        self.lib.draw("sphere", _mat((cam_pos.x(),cam_pos.y(),cam_pos.z()),scale=(85.,85.,85.)), (1,1,1),surface=13)
        self.lib.prog.setUniformValue(self.lib.loc["sunDir"],QVector3D(.52,.86,.48))
        self.lib.prog.setUniformValue(self.lib.loc["sunColor"],QVector3D(1.,.91,.82))
        self.lib.prog.setUniformValue(self.lib.loc["ambientHigh"],QVector3D(.62,.75,.89))
        self.lib.prog.setUniformValue(self.lib.loc["ambientLow"],QVector3D(.21,.29,.45))

        # Pedestal scales dynamically so big Hexa/Octo (15" props) fit cleanly inside the glowing ring
        nm_h = int(o.model_cfg.get("num_motors", 4))
        ped_s = 1.0 + max(0, nm_h - 4) * 0.14
        self.lib.draw("cyl", _mat((0, -0.58, 0), scale=(2.35 * ped_s, 0.12, 2.35 * ped_s)), (0.14, 0.16, 0.24), shininess=48)
        self.lib.draw("cyl", _mat((0, -0.51, 0), scale=(1.96 * ped_s, 0.02, 1.96 * ped_s)), (0.10, 0.15, 0.22), shininess=72,surface=12)
        ring_col = (0.48, 0.95, 0.88) if o.model_cfg.get("can_fly", True) else (0.98, 0.44, 0.44)
        self.lib.draw("cyl", _mat((0, -0.515, 0), scale=(2.05 * ped_s, 0.015, 2.05 * ped_s)),
                      ring_col, emissive=(ring_col[0] * 0.45, ring_col[1] * 0.45, ring_col[2] * 0.45))
        for deg_r in range(0, 360, 45):
            rr = math.radians(deg_r)
            self.lib.draw("box", _mat((math.sin(rr) * 1.92 * ped_s, -0.498, math.cos(rr) * 1.92 * ped_s), rot_yxz=(-deg_r, 0, 0), scale=(0.035, 0.01, 0.13)),
                          ring_col, emissive=(ring_col[0] * 0.35, ring_col[1] * 0.35, ring_col[2] * 0.35))

        o.model_cfg["exploded"] = getattr(o,"exploded",False)
        o.model_cfg["show_vectors"] = getattr(o, "show_vectors", False)
        drone_m = _mat((0.0, 0.05 * math.sin(o.anim_time * 1.8), 0.0))
        thr = 0.55 if o.spin_test else 0.0
        draw_uav_3d(self.lib, drone_m, o.model_cfg, o.prop_angle, thr, False, False, o.anim_time, alpha_pass=False)

        # Keep the opaque viewport alpha at 1 when Qt composites translucent effects.
        _gl.glColorMask(1, 1, 1, 0)
        _gl.glEnable(GL_BLEND)
        _gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        _gl.glDepthMask(0)
        self.lib.draw("cyl", _mat((0, -0.490, 0), scale=(1.08 * ped_s, 0.004, 1.08 * ped_s)), (0.04, 0.05, 0.09), alpha=0.28, surface=5)
        self.lib.draw("ring", _mat((0, -0.475, 0), rot_yxz=(0, 90, 0), scale=(1.68 * ped_s, 1.68 * ped_s, 1.68 * ped_s)),
                      ring_col, emissive=(ring_col[0] * 0.35, ring_col[1] * 0.35, ring_col[2] * 0.35), alpha=0.45, surface=10)
        draw_uav_3d(self.lib, drone_m, o.model_cfg, o.prop_angle, thr, False, False, o.anim_time, alpha_pass=True)
        _draw_weather_vfx_pass2(self.lib, cam_pos, wp, o.anim_time,
                                tornado_xy=(12.5, -24.0) if wp["tornado"] else None,
                                local_scale=0.18, n_drops=36, rain_center=(0.0, 0.25, 0.0))
        _gl.glDepthMask(1)
        _gl.glDisable(GL_BLEND)
        _gl.glColorMask(1, 1, 1, 1)
        self.lib.end_frame()


class _HangarHudOverlay(QWidget):
    """Lớp HUD QPainter trong suốt phủ trên Hangar OpenGL."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._fonts_wide = {
            "num": QFont("Consolas", 13, QFont.Weight.Bold),
            "mono": QFont("Consolas", 9, QFont.Weight.Bold),
            "sm": QFont("Segoe UI", 9, QFont.Weight.DemiBold),
            "xs": QFont("Segoe UI", 8, QFont.Weight.DemiBold),
        }
        self._fonts_narrow = {
            "num": QFont("Consolas", 11, QFont.Weight.Bold),
            "mono": QFont("Consolas", 9, QFont.Weight.Bold),
            "sm": QFont("Segoe UI", 9, QFont.Weight.DemiBold),
            "xs": QFont("Segoe UI", 8, QFont.Weight.DemiBold),
        }
        for d in (self._fonts_wide, self._fonts_narrow):
            d["num"].setStyleHint(QFont.StyleHint.Monospace)
            d["mono"].setStyleHint(QFont.StyleHint.Monospace)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, ev):
        w, h = self.width(), self.height()
        cfg = self.owner.model_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        can_fly = bool(cfg.get("can_fly", True))
        status_col = QColor(THEME["emerald"]) if can_fly else QColor(THEME["crimson"])
        glass_bg = QColor(20, 23, 38, 188)
        glass_border = QColor(123, 241, 225, 115)

        # Top-Left: Frosted Twilight Craft Badge
        tl_rect = QRectF(16, 16, min(358, w - 32), 62)
        draw_hud_panel(p, tl_rect, glass_bg, glass_border, cut=10.0)
        draw_vector_icon(p, "drone", QRectF(26, 25, 22, 22), QColor("#7bf1e1"), stroke=1.7)
        en_h = (getattr(self.owner, "language", "vi") == "en")
        lang_h = "en" if en_h else "vi"
        from i18n import mission_display, part_display
        p.setPen(QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        cat = "Drone" if str(cfg.get("category", "UAV")).upper() == "DRONE" else "UAV"
        craft_name = part_display(lang_h, cfg.get("nickname") or cfg.get("frame_id", "quad450").upper())
        face_disp = part_display(lang_h, cfg.get("face_style", "Mắt Cười"))
        p.drawText(QRectF(55, 21, tl_rect.width() - 65, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{cat} • {craft_name} ({face_disp})")

        p.setBrush(status_col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(59, 46), 3.6, 3.6)
        p.setPen(status_col)
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        st_lbl = ("Flight Ready" if en_h else "Sẵn sàng bay") if can_fly else ("Check Failed" if en_h else "Chưa đạt chuẩn")
        cells = int(cfg.get("battery_cells", 4))
        nmot = int(cfg.get("num_motors", 4))
        p.drawText(QRectF(67, 38, tl_rect.width() - 75, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{st_lbl} • {nmot} {'motors' if en_h else 'motor'} • {cells}S {'LiPo' if en_h else 'Pin'}")
        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Segoe UI", 8))
        raw_mn = str(cfg.get("mission_name", "3D Test Mode" if en_h else "Chế độ kiểm thử 3D"))
        disp_mn = mission_display(lang_h, raw_mn)[0]
        mshort = p.fontMetrics().elidedText(disp_mn, Qt.TextElideMode.ElideRight, int(tl_rect.width() - 36))
        p.drawText(QRectF(26, 56, tl_rect.width() - 36, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, mshort)

        # Top-Right: Active Environment & Orbit Control Chip
        if w >= 710:
            env_item = ENV_PRESETS[self.owner.env_idx % len(ENV_PRESETS)]
            env_en = {"sunset": "Sunset", "day": "Dawn", "night": "Night"}.get(env_item["id"], env_item["label"])
            env_lbl = env_en if en_h else env_item["label"]
            wp_item = WEATHER_PRESETS.get(self.owner.weather_id, WEATHER_PRESETS["clear"])
            wp_lbl = wp_item.get("label_en", wp_item["label"]) if en_h else wp_item["label"]
            chip_w = 296
            chip_r = QRectF(w - chip_w - 16, 16, chip_w, 28)
            draw_hud_panel(p, chip_r, glass_bg, glass_border, cut=10.0)
            spin_on = bool(self.owner.spin_test)
            p.setBrush(QColor("#7bf1e1") if spin_on else QColor("#94a3b8"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(chip_r.left() + 13, chip_r.center().y()), 3.4, 3.4)
            p.setPen(QColor("#fdf6e3"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            p.drawText(QRectF(chip_r.left() + 22, chip_r.top(), chip_w - 28, 28),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"{env_lbl} • {wp_lbl} • {'360° Orbit' if en_h else 'Xoay 360°'}")

        # Callout legend when 3D Exploded View is active
        if getattr(self.owner, "exploded", False):
            en_h = (getattr(self.owner, "language", "vi") == "en")
            layers = (
                [("Layer 1 (Top)", "Propellers & Hubs"), ("Layer 2 (Mid)", "LiPo Battery & Motors"), ("Layer 3 (Core)", "Frame, FC & ESC"), ("Layer 4 (Bottom)", "Payload & Skids")]
                if en_h else
                [("Tầng 1 (Trên)", "Cánh quạt & Hub"), ("Tầng 2 (Giữa)", "Pin LiPo & Motor"), ("Tầng 3 (Lõi)", "Khung, FC & ESC"), ("Tầng 4 (Dưới)", "Tải & Càng đáp")]
            )
            box_r = QRectF(w - 226, 56, 210, 108)
            draw_hud_panel(p, box_r, QColor(12, 18, 32, 212), QColor(148, 163, 184, 72), cut=8.0)
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            for li, (lt, ld) in enumerate(layers):
                yy = box_r.top() + 10 + li * 23
                p.setPen(QColor("#7bf1e1"))
                p.drawText(QRectF(box_r.left() + 10, yy, 84, 18), Qt.AlignmentFlag.AlignLeft, lt)
                p.setPen(QColor("#e2e8f0"))
                p.drawText(QRectF(box_r.left() + 92, yy, 110, 18), Qt.AlignmentFlag.AlignLeft, ld)

        # Prop clearance alert above bottom dock
        prop_d = float(cfg.get("prop_diam_in", 9.4))
        max_p = float(cfg.get("max_prop_in", 11.0))
        if prop_d > max_p + 0.05:
            warn_w = min(360, w - 32)
            warn_r = QRectF((w - warn_w) * 0.5, h - 118, warn_w, 32)
            draw_hud_panel(p, warn_r, QColor(90, 22, 34, 232), QColor("#f97066"), cut=8.0)
            draw_vector_icon(p, "warn", QRectF(warn_r.left() + 10, warn_r.top() + 7, 18, 18), QColor("#fecdd3"), stroke=1.8)
            p.setPen(QColor("#ffe4e6"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(QRectF(warn_r.left() + 34, warn_r.top(), warn_w - 42, 32),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"Warning: {prop_d}\" prop exceeds {max_p}\" frame!" if en_h else f"Cảnh báo: Cánh {prop_d}\" vượt cỡ khung {max_p}\"!")

        # Bottom-Center: Sleek Floating Twilight Specs Dock (4 Columns)
        dock_w = min(560, w - 32)
        dock_r = QRectF((w - dock_w) * 0.5, h - 76, dock_w, 60)
        draw_hud_panel(p, dock_r, glass_bg, glass_border, cut=12.0)

        twr = float(cfg.get("twr", 2.27))
        twr_deg = float(cfg.get("twr_degraded", 0.0))
        mass = float(cfg.get("total_mass_kg", 1.66))
        ftime = float(cfg.get("flight_time_min", 11.6))
        top_spd = float(cfg.get("max_speed_mps", 15.0))
        hov_t = float(cfg.get("hover_throttle_pct", 44.0))
        is_vtol = (cfg.get("frame_style") == "vtol")
        n1_ok = (not is_vtol) and (nmot >= 6) and (twr_deg >= 1.15)
        twr_col = QColor("#7bf1e1") if twr >= 1.8 else (QColor("#fbbf24") if twr >= 1.3 else QColor("#f97066"))
        if is_vtol:
            red_lbl = "VTOL (Cruise only)" if en_h else "VTOL (chỉ bay bằng)"
        elif n1_ok:
            red_lbl = "N-1 Safe" if en_h else "N-1 An toàn"
        else:
            red_lbl = "No Redundancy" if en_h else "Không dự phòng"

        cols = [
            ("Thrust (TWR)" if en_h else "Lực đẩy (TWR)", f"{twr:.2f}x", f"{'N-1' if en_h else 'Hỏng 1M'}: {twr_deg:.2f}x • {'Hov' if en_h else 'Ga'} {hov_t:.0f}%", twr_col),
            ("Endurance" if en_h else "Thời lượng bay", f"~{ftime:.1f} {'min' if en_h else 'phút'}", f"{cells}S LiPo", QColor("#fdf6e3")),
            ("AUW & Safety" if en_h else "Khối lượng & An toàn", f"{mass:.2f} kg", red_lbl,
             QColor("#7bf1e1") if n1_ok else QColor("#fbbf24")),
            ("Max Speed" if en_h else "Tốc độ tối đa", f"{top_spd:.0f} m/s", f"{'Prop' if en_h else 'Cánh'} {prop_d}\"", QColor("#fdf6e3")),
        ]
        col_w = dock_w / 4.0
        for ci, (lbl, val, sub, vcol) in enumerate(cols):
            cx0 = dock_r.left() + ci * col_w
            if ci > 0:
                p.setPen(QPen(QColor(123, 241, 225, 65), 1.0))
                p.drawLine(QPointF(cx0, dock_r.top() + 10), QPointF(cx0, dock_r.bottom() - 10))
            p.setPen(QColor("#cbd5e1"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            p.drawText(QRectF(cx0 + 10, dock_r.top() + 6, col_w - 20, 14), Qt.AlignmentFlag.AlignCenter, lbl)
            p.setPen(vcol)
            p.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
            p.drawText(QRectF(cx0 + 8, dock_r.top() + 21, col_w - 16, 18), Qt.AlignmentFlag.AlignCenter, val)
            p.setPen(QColor("#94a3b8"))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(cx0 + 8, dock_r.top() + 40, col_w - 16, 14), Qt.AlignmentFlag.AlignCenter, sub)
        _draw_brightness_veil(p, w, h, self.owner.brightness_pct)
        p.end()


class HangarGLWidget(QWidget):
    """Màn hình 3D xoay bàn kiểm tra từng bộ phận UAV trước khi bay."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model_cfg = {
            "frame_id": "quad450",
            "num_motors": 4,
            "max_prop_in": 11.0,
            "motor_id": "2212",
            "prop_diam_in": 9.4,
            "battery_id": "4s_4500",
            "battery_cells": 4,
            "payload_type": "camera",
            "can_fly": True,
            "twr": 2.27,
            "twr_degraded": 0.0,
            "total_mass_kg": 1.66,
            "flight_time_min": 11.6,
            "mission_name": "Trinh sát SAR",
        }
        self.yaw = 32.0
        self.pitch = 18.0
        self.dist = 4.95
        self.env_idx = 0
        self.weather_id = "clear"
        self.brightness_pct = 100
        self.language = "vi"
        self.map_id = "canyon"
        self.spin_test = True
        self.show_vectors = False
        self.prop_angle = 0.0
        self.anim_time = 0.0
        self.setMinimumSize(420, 380)

        self.gl = _HangarCanvasGL(self)
        self.hud = _HangarHudOverlay(self)
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.gl, 0, 0)
        lay.addWidget(self.hud, 0, 0)

    def set_model_config(self, cfg):
        self.model_cfg = dict(cfg)
        self.gl.update()
        self.hud.update()

    def set_spin_test(self, enabled):
        self.spin_test = bool(enabled)
        self.gl.update()

    def set_env(self, idx):
        self.env_idx = int(idx) % len(ENV_PRESETS)
        self.gl.update()
        self.hud.update()

    def set_map(self, map_id):
        if map_id in MAPS:
            self.map_id = map_id
            self.gl.update()
            self.hud.update()

    def set_weather(self, weather_id):
        self.weather_id = weather_id if weather_id in WEATHER_PRESETS else "clear"
        self.gl.update()
        self.hud.update()

    def set_brightness(self, pct):
        self.brightness_pct = max(70, min(130, int(pct)))
        self.hud.update()

    def set_language(self, lang):
        self.language = "en" if lang == "en" else "vi"
        self.hud.update()

    def grab_blurred_backdrop(self) -> QPixmap:
        return _grab_blurred_pixmap(self.gl)

    def cleanup_gl(self):
        if hasattr(self.gl, "cleanup_gl"):
            self.gl.cleanup_gl()

    def tick(self, dt):
        self.anim_time += dt
        if not self.gl._dragging:
            self.yaw = (self.yaw + 14.0 * dt) % 360.0
        if self.spin_test:
            self.prop_angle = (self.prop_angle + 1350.0 * dt) % 360.0
        self.gl.update()


# ---------------------------------------------------------------------------
# Widget 2: Thế giới Bay 3D + HUD Chiến Thuật (Tab 2) — Tách GL & HUD Overlay
# ---------------------------------------------------------------------------
from PyQt6.QtOpenGL import QOpenGLFramebufferObject as FrameBuffer

from time import perf_counter

class _FlightScene:
    fast = True
    scales = (.66, .74, .84, .92, 1.)

    # Detail can adapt at the existing thresholds. F11 never scales pixels.
    level = 2
    native_fullscreen = False
    scene_size = (0,0)
    scene_scale = 1.0
    verify_viewport = False
    scene_serial = 0
    _presented_scene = 0

    def _track_frame(self):
        # Widget-only swaps should not drive the 3D quality controller.
        if self.scene_serial == self._presented_scene:
            return
        self._presented_scene = self.scene_serial
        now = perf_counter()
        gap = now - self._last_swap
        self._last_swap = now
        if not self.fast or self.owner.show_title_screen or gap > .5:
            self._samples.clear()
            self._headroom = 0
            return
        self._samples.append(gap)
        if len(self._samples) < 24:
            return
        p90 = sorted(self._samples)[21]
        avg = sum(self._samples)/len(self._samples)
        self._samples.clear()
        if p90 > .032 or avg > .029:
            self.level = max(0,self.level-1)
            self._headroom = 0
        elif p90 < .024 and avg < .021:
            self._headroom += 1
            if self._headroom >= 5:
                self.level = min(len(self.scales)-1,self.level+1)
                self._headroom = 0
        else:
            self._headroom = 0

    buffer_3d = None
    blit = None

    """Canvas OpenGL 3D thuần cho Thế giới bay UAV (không gọi QPainter trong paintGL)."""

    def _init_scene(self,owner):
        self.owner = owner
        self.lib = GLMeshLibrary()
        self._gl_ready = False
        self._dragging = False
        self._last_pos = QPointF()
        self._samples = []
        self._headroom = 0
        self._last_swap = perf_counter()
        self._previous_fbo = None
        self._display_shape = None
        self.frameSwapped.connect(self._track_frame)
        self._cam_pos = QVector3D(60.0, 12.0, 398.0)
        self._cam_target = QVector3D(60.0, 3.0, 380.0)
        self._fov_deg = 56.0
        self._ground_model = _fixed_transform((300,-1,225),scale=(2200,2,2200))
        self.ridges = []
        centres = []
        for i in range(32):
            angle = i * math.tau / 32
            height = 85 + 47 * math.sin(i * 1.71) + 22 * math.cos(i * .8)
            x, z = 300+573*math.cos(angle), 225+524*math.sin(angle)
            self.ridges.append(_mat((x,-2,z), (i*71,0,0), (154,height,149)))
            centres.append((x,height*.5-2,z))
        self.ridge_models=np.asarray([m.copyDataTo() for m in self.ridges],dtype=np.float32)
        self.ridge_identity=QMatrix4x4()
        self.ridge_centres = np.asarray(centres)
        self.ridge_extents = np.tile([170.,87.,170.],(32,1))
        self._canyon_mesas = [
            (_mat((cx, -2.0, cz), rot_yxz=(ci * 28.0, 0.0, 0.0), scale=(cr, ch, cr)), ccol,
             (cx, ch*.5-2., cz, cr*1.4, ch*.5, cr*1.4))
            for ci, (cx, cz, cr, ch, ccol) in enumerate((
                (226.0, 28.0, 28.0, 72.0, (0.76, 0.42, 0.33)),
                (378.0, 22.0, 30.0, 78.0, (0.62, 0.38, 0.45)),
                (218.0, -52.0, 36.0, 96.0, (0.82, 0.50, 0.36)),
                (388.0, -64.0, 38.0, 102.0, (0.58, 0.36, 0.44)),
                (238.0, -135.0, 42.0, 118.0, (0.70, 0.40, 0.38)),
                (372.0, -145.0, 44.0, 125.0, (0.78, 0.46, 0.35)),
            ))
        ]
        pylon_mats, pylon_c = [], []
        for pz in range(65, 390, 48):
            road_x = 300.0 - 28.0 * math.sin(pz * 0.011)
            for side_s in (-1.0, 1.0):
                px_r = road_x + side_s * 16.5
                pylon_mats.append((
                    _mat((px_r, 2.3, float(pz)), scale=(0.48, 4.6, 0.48)),
                    _mat((px_r, 4.8, float(pz)), scale=(0.34, 0.34, 0.34)),
                ))
                pylon_c.append((px_r, 2.5, float(pz)))
        self._road_pylons = pylon_mats
        self._pylon_centres = np.asarray(pylon_c)
        self._pylon_extents = np.tile([1.2, 3.0, 1.2], (len(pylon_c), 1))
        self.last_view = QMatrix4x4()
        self.last_proj = QMatrix4x4()

    hud_pass = None
    hud_cpu = 0.
    hud_updates = 0
    hud_upload = 0.
    _uploaded_image = None
    _pending_hud = None
    _hud_key = None
    _raster = None

    def _snapshot_hud(self):
        o=self.owner
        # Telemetry is replaced on each tick. Copy mutable marker lists only.
        tel=dict(o.tel)
        # Do not pickle the flight path and 3D-only route data for each HUD refresh.
        tel["WORLD_3D"] = {k:v for k,v in tel["WORLD_3D"].items()
                           if k not in ("trail", "waypoints", "rtl_route")}
        tel["MISSION_STATUS"]=dict(tel["MISSION_STATUS"])
        tel["MISSION_STATUS"]["completed_targets"]=tuple(tel["MISSION_STATUS"]["completed_targets"])
        return SimpleNamespace(tel=tel,_overlay_rects={},show_title_screen=False,
            gl=SimpleNamespace(fast=self.fast,level=self.level,last_view=QMatrix4x4(self.last_view),
                               last_proj=QMatrix4x4(self.last_proj)),
            **{k:getattr(o,k) for k in ("cam_idx","env_idx","weather_id","toast_text",
                "toast_timer","brightness_pct","language","anim_time","CAM_MODES")})


    def _free_hud(self):
        if self.hud_pass is not None:
            try:
                self.makeCurrent()
                self.hud_pass.close()
                self.doneCurrent()
            except Exception:
                pass
            self.hud_pass = None
            self._hud_key = None

    def cleanup_gl(self):
        """Release FBOs, HUD texture, and GL mesh buffers cleanly on context teardown."""
        ctx = self.context() if hasattr(self, "context") else None
        if ctx is not None and ctx.isValid():
            try:
                self.makeCurrent()
                self.buffer_3d = None
                self._previous_fbo = None
                if self.hud_pass is not None:
                    self.hud_pass.close()
                    self.hud_pass = None
                    self._hud_key = None
                self.lib.cleanup()
                self._gl_ready = False
                self.doneCurrent()
            except Exception:
                pass
        else:
            self.buffer_3d = None
            self._previous_fbo = None
            self.hud_pass = None
            self._hud_key = None
            self._gl_ready = False

    def _upload_ready_hud(self):
        # Upload a completed raster before issuing scene commands so texture
        # updates do not serialize against the geometry of this same frame.
        hud = self.owner.hud
        if not (hud.on_gpu and self.hud_pass is not None
                and hud.isVisible() and hud._cached_flight()):
            return
        key = hud._key()
        if self._pending_hud is not None and self._pending_hud.done():
            image,hits,painted_key,elapsed,previous,regions=self._pending_hud.result()
            self._pending_hud=None
            if painted_key==key:
                started=perf_counter()
                self.hud_pass.upload(image,regions if previous is self._uploaded_image else None)
                self._uploaded_image=image
                self.hud_upload+=perf_counter()-started
                self.hud_cpu+=elapsed
                self.hud_updates+=1
                self.owner._overlay_rects=hits
                self._hud_key=key
            else:
                hud.instruments_due=True

    def _composite_hud(self):
        hud = self.owner.hud
        active = hud.isVisible() and hud._cached_flight()
        if active and self.hud_pass is None:
            from hud_texture import HudTexture
            self.hud_pass = HudTexture(_gl)
            self.context().aboutToBeDestroyed.connect(self._free_hud)
        active = bool(active and self.hud_pass.valid)
        if active != hud.on_gpu:
            hud.on_gpu = active
            hud.instruments_due = True
            hud.update()  # clear the previous raster layer once on transition
        if not active:
            self._hud_key=None
            self._pending_hud=None
            self._raster=None
            self._uploaded_image=None
            return
        key=hud._key()
        if self._raster is None:
            self._raster=_RasterHud(hud)
        if self._hud_key is None or self._hud_key[:4]!=key[:4]:
            # First frame, resize and camera changes must have correct hit tests.
            hud._render_overlay(True)
            self.hud_pass.upload(hud.layer)
            self._uploaded_image=QImage(hud.layer)
            self._hud_key=key
            hud.instruments_due=False
        self.hud_pass.draw()
        if self is self.owner._direct:
            # Submit only after swap so the HUD worker cannot delay this draw.
            self._post_swap_key = key
        else:
            self._queue_hud(key)

    def _queue_hud(self, key):
        hud = self.owner.hud
        if self._pending_hud is None and (hud.instruments_due or key!=self._hud_key):
            hud.instruments_due=False
            from hud_process import worker
            self._pending_hud=_hud_pool.submit(worker.render,self._raster,self._snapshot_hud(),key,self._uploaded_image)

    def initializeGL(self):
        self.lib.init_gl()
        ctx = self.context() if hasattr(self, "context") else None
        if ctx is not None and ctx is not getattr(self, "_scene_ctx", None):
            self._scene_ctx = ctx
            ctx.aboutToBeDestroyed.connect(self.cleanup_gl)
        self._gl_ready = True

    def resizeGL(self, w, h):
        ratio = self.devicePixelRatioF()
        _gl.glViewport(0, 0, max(1, round(w*ratio)), max(1, round(h*ratio)))

    def handle_orbit_press(self, ev):
        self._dragging = True
        self._last_pos = ev.position()

    def handle_orbit_move(self, ev):
        if self._dragging:
            o = self.owner
            d = ev.position() - self._last_pos
            self._last_pos = ev.position()
            if o.cam_idx == 1:  # Explicit ORBIT mode
                o.orbit_yaw = (o.orbit_yaw + d.x() * 0.45) % 360.0
                o.orbit_pitch = max(6.0, min(78.0, o.orbit_pitch + d.y() * 0.35))
            else:
                # Easy game steering: dragging horizontally steers the drone's nose directly
                # while CHASE/FPV camera stays smoothly locked behind it!
                o.yawSteered.emit(float(d.x()) * 0.36)
            self.update()
            o.hud.update()

    def handle_orbit_release(self):
        self._dragging = False

    def handle_wheel(self, ev):
        o = self.owner
        delta = ev.angleDelta().y() / 120.0
        o.orbit_dist = max(6.0, min(95.0, o.orbit_dist - delta * 2.5))
        self.update()

    def _compute_camera(self, pos, att, world):
        o = self.owner
        if getattr(o, "show_title_screen", False):
            # Cinematic drift down the terraced canyon skyway toward the glowing rings & ringed planet
            sway = math.sin(o.anim_time * 0.28) * 14.0
            c_pos = QVector3D(296.0 + sway, 13.5 + math.sin(o.anim_time * 0.4) * 1.2, 345.0)
            c_tgt = QVector3D(306.0 + sway * 0.35, 16.0, 20.0)
            self._cam_pos = c_pos
            self._cam_target = c_tgt
            return c_pos, c_tgt

        dx = pos["x_m"]
        dy = max(0.0, pos["alt_m"])
        dz = pos["y_m"]
        yaw_rad = math.radians(att["yaw_deg"])
        fwd_x, fwd_z = math.sin(yaw_rad), -math.cos(yaw_rad)

        mode_code = o.CAM_MODES[o.cam_idx][0]
        if mode_code == "CHASE":
            # Closer follow proportional to true-scale UAV_SCALE=0.62 so drone reads crisply vs towering real trees
            desired_pos = QVector3D(dx - fwd_x * 4.5, max(1.6, dy + 1.85), dz - fwd_z * 4.5)
            desired_tgt = QVector3D(dx + fwd_x * 4.6, max(0.6, dy + 0.25), dz + fwd_z * 4.6)
            load = o.tel["MODEL_3D"]
            crate = load.get("dropped_crate")
            spraying = load["active_effect_type"] == "SPRAY" and load["active_effect_timer"] > 0
            if spraying or (crate and not crate["on_ground"]):
                desired_pos = QVector3D(dx - fwd_x * 7.8, dy + 3.4, dz - fwd_z * 7.8)
                desired_tgt = QVector3D(dx, max(.6, dy - 2.2), dz)
        elif mode_code == "ORBIT":
            yr = math.radians(o.orbit_yaw)
            pr = math.radians(o.orbit_pitch)
            desired_pos = QVector3D(
                dx + o.orbit_dist * math.cos(pr) * math.sin(yr),
                max(2.0, dy + o.orbit_dist * math.sin(pr)),
                dz + o.orbit_dist * math.cos(pr) * math.cos(yr),
            )
            desired_tgt = QVector3D(dx, dy + 0.3, dz)
        elif mode_code == "FPV":
            pitch_rad = math.radians(att["pitch_deg"])
            desired_pos = QVector3D(dx + fwd_x * 0.52, max(0.7, dy + 0.25), dz + fwd_z * 0.52)
            desired_tgt = QVector3D(
                dx + fwd_x * 38.0,
                dy + 0.25 - math.sin(pitch_rad) * 26.0 - 2.2,
                dz + fwd_z * 38.0,
            )
        elif mode_code == "BELLY":
            desired_pos = QVector3D(dx, max(1.0, dy - 0.35), dz)
            desired_tgt = QVector3D(dx + fwd_x * 2.5, 0.0, dz + fwd_z * 2.5)
        else:
            home = world.get("home", [60.0, 380.0])
            desired_pos = QVector3D(home[0] - 28.0, 26.0, home[1] + 28.0)
            desired_tgt = QVector3D(dx, max(1.0, dy), dz)

        for hill in world.get("hills", []):
            if math.hypot(desired_pos.x() - hill["x"], desired_pos.z() - hill["y"]) < hill["r"] * 0.98:
                desired_pos.setY(max(desired_pos.y(), hill["h"] + 4.5))

        jump_dist = (desired_pos - self._cam_pos).length()
        if mode_code in ("FPV", "BELLY", "ORBIT") or jump_dist > 45.0:
            self._cam_pos = desired_pos
            self._cam_target = desired_tgt
        else:
            # Smooth frame-rate-independent Chase camera damping eliminates turn & brake jerkiness
            elapsed = min(.1, max(.001, o.frame_dt))
            blend = 1.0 - .84 ** (elapsed / .016)
            alpha = 1.0 - .89 ** (elapsed / .016) if mode_code == "CHASE" else blend
            self._cam_pos = self._cam_pos + (desired_pos - self._cam_pos) * alpha
            self._cam_target = self._cam_target + (desired_tgt - self._cam_target) * blend

        shake = o.trauma * o.trauma
        if shake > 0.002:
            jx = math.sin(o.anim_time * 47.0) * shake * 1.15
            jy = math.cos(o.anim_time * 53.0) * shake * 0.95
            jz = math.sin(o.anim_time * 61.0) * shake * 1.15
            return self._cam_pos + QVector3D(jx, jy, jz), self._cam_target + QVector3D(jx * 0.4, jy * 0.4, jz * 0.4)
        return self._cam_pos, self._cam_target

    def paintGL(self):
        o = self.owner
        if not self._gl_ready or o.tel is None:
            return
        w, h = max(1, self.width()), max(1, self.height())
        full = round(w*self.devicePixelRatioF()), round(h*self.devicePixelRatioF())
        if full != self._display_shape:
            self.buffer_3d = self._previous_fbo = None
            self._display_shape = full
        self.native_fullscreen = self.owner.window().isFullScreen()
        self._upload_ready_hud()
        scaled = not self.native_fullscreen and self.fast and self.level < len(self.scales)-1 and not o.show_title_screen
        if scaled and not self.blit:
            addr = self.context().getProcAddress(b"glBlitFramebuffer")
            bind_addr = self.context().getProcAddress(b"glBindFramebuffer")
            if addr and bind_addr:
                self.blit = getattr(ctypes,"WINFUNCTYPE",ctypes.CFUNCTYPE)(None, *([ctypes.c_int]*10))(int(addr))
                self.bind_fb = getattr(ctypes,"WINFUNCTYPE",ctypes.CFUNCTYPE)(None, ctypes.c_uint, ctypes.c_uint)(int(bind_addr))
        scaled = scaled and bool(self.blit)
        if scaled:
            rw, rh = (max(1,round(n*self.scales[self.level])) for n in full)
            if not self.buffer_3d or self.buffer_3d.width()!=rw or self.buffer_3d.height()!=rh:
                # Keep just the last adjacent scale to avoid reallocating large
                # color/depth attachments when the controller crosses a threshold.
                other = self._previous_fbo
                if not other or other.width()!=rw or other.height()!=rh:
                    other = FrameBuffer(rw,rh,FrameBuffer.Attachment.Depth)
                self._previous_fbo, self.buffer_3d = self.buffer_3d, other
            scaled = self.buffer_3d.isValid() and self.buffer_3d.bind()
            if scaled:
                _gl.glViewport(0,0,rw,rh)
        if not scaled:
            _gl.glViewport(0,0,*full)
        self.scene_size = (rw,rh) if scaled else full
        self.scene_scale = self.scales[self.level] if scaled else 1.0
        if self.verify_viewport:
            viewport = (ctypes.c_int*4)()
            _gl.glGetIntegerv(0x0BA2,viewport)
            assert tuple(viewport)==(0,0,*full) and not scaled, (tuple(viewport),full)
        hb = o.tel["HEARTBEAT"]
        pos = o.tel["GLOBAL_POSITION"]
        att = o.tel["ATTITUDE"]
        world = o.tel["WORLD_3D"]
        m3d = o.tel["MODEL_3D"]
        ms = o.tel["MISSION_STATUS"]
        gp = o.tel.get("GAMEPLAY", {})

        env = ENV_PRESETS[o.env_idx % len(ENV_PRESETS)]
        _gl.glEnable(GL_DEPTH_TEST)
        _gl.glDisable(GL_BLEND)
        _gl.glDepthMask(1)
        sz = env["sky_zenith"]
        _gl.glClearColor(sz[0], sz[1], sz[2], 1.0)
        _gl.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

        cam_pos, cam_tgt = self._compute_camera(pos, att, world)
        proj = QMatrix4x4()
        proj.perspective(self._fov_deg, w / float(h), 0.3, 1500.0)
        view = QMatrix4x4()
        up_vec = QVector3D(0.0, 1.0, 0.0)
        if o.CAM_MODES[o.cam_idx][0] == "FPV":
            roll_r = math.radians(-att["roll_deg"] * 0.65)
            yaw_r = math.radians(att["yaw_deg"])
            rx, rz = math.cos(yaw_r), math.sin(yaw_r)
            up_vec = QVector3D(rx * math.sin(roll_r), math.cos(roll_r), rz * math.sin(roll_r))
        elif o.CAM_MODES[o.cam_idx][0] == "BELLY":
            yaw_r = math.radians(att["yaw_deg"])
            up_vec = QVector3D(math.sin(yaw_r), 0.0, -math.cos(yaw_r))
        view.lookAt(cam_pos, cam_tgt, up_vec)
        self.last_view = QMatrix4x4(view)
        self.last_proj = QMatrix4x4(proj)

        sd = env["sun_dir"]
        wp = WEATHER_PRESETS.get(o.weather_id, WEATHER_PRESETS["clear"])
        is_title_v = bool(getattr(o, "show_title_screen", False))
        active_wp = WEATHER_PRESETS["clear"] if is_title_v else wp
        map_id = "canyon" if is_title_v else world.get("map_id", "pine_valley")
        testing = world.get("testing",False) and not is_title_v
        if testing:
            map_id = "range"
        map_cfg = MAPS.get(map_id, MAPS["pine_valley"])
        if testing:
            map_cfg = dict(map_cfg,lake=None,turbine_count=0,lighthouse=False,lava=False)
        fc_base = env["fog_color"]
        lightning = 0.0
        if active_wp["rain"]:
            pulse_l = math.sin(o.anim_time * 1.37) * math.sin(o.anim_time * 7.9)
            lightning = max(0.0, pulse_l - 0.90) * 4.5
        fc = _mix_rgb(fc_base, (0.20, 0.25, 0.35), 0.56 if active_wp["rain"] else 0.0)
        fc = _mix_rgb(fc, (0.85, 0.92, 1.0), min(0.45, lightning))
        fog_start = 46.0 if active_wp["rain"] else 92.0
        fog_end = max(230.0, 1080.0 * active_wp["fog_scale"])
        self.lib.begin_frame(
            proj, view, cam_pos, QVector3D(sd[0], sd[1], sd[2]), QVector3D(fc[0], fc[1], fc[2]),
            fog_start, fog_end, env=env, map_cfg=map_cfg
        )

        self.lib.prog.setUniformValue(self.lib.breeze_loc,QVector3D(
            ms.get("wind_vx",0)*.018,ms.get("wind_vy",0)*.018,o.anim_time))
        if active_wp["rain"]:
            self.lib.prog.setUniformValue(self.lib.loc["skyZenith"],QVector3D(.07,.12,.21))
            self.lib.prog.setUniformValue(self.lib.loc["sunColor"],QVector3D(.32,.42,.58))
            self.lib.prog.setUniformValue(self.lib.loc["ambientHigh"],QVector3D(.39,.46,.55))
        if not testing:
            self.lib.prepare_forest(ms["mission_name"], world if not is_title_v else {**world, "map_id": "canyon"})
        self.lib.prog.setUniformValue(self.lib.loc["time"], float(o.anim_time))
        if is_title_v:
            self.lib.draw("box", self._ground_model, (1,1,1), surface=14 if testing else 2)
        if testing:
            # Visual calibration markers on UAV Test Range: 10m / 20m / 30m height poles & 50m/100m axis beacons
            for px_h, ph_m, pcol in ((320.0, 10.0, (0.34, 0.96, 0.68)), (340.0, 20.0, (0.98, 0.78, 0.24)), (360.0, 30.0, (0.98, 0.48, 0.48))):
                self.lib.draw("cyl", _mat((px_h, ph_m * 0.5, 225.0), scale=(0.24, ph_m, 0.24)), (0.78, 0.86, 0.92), shininess=30)
                self.lib.draw("cyl", _mat((px_h, ph_m, 225.0), scale=(1.1, 0.22, 1.1)), pcol, emissive=(pcol[0] * 0.45, pcol[1] * 0.45, pcol[2] * 0.45))
            for dist_m in (-100.0, -50.0, 50.0, 100.0):
                for mx_d, mz_d in ((300.0 + dist_m, 225.0), (300.0, 225.0 + dist_m)):
                    self.lib.draw("box", _fixed_transform((mx_d, 0.75, mz_d), scale=(0.35, 1.5, 0.35)), (0.98, 0.68, 0.16), emissive=(0.35, 0.20, 0.02))
        mesa_palette = [(0.78, 0.44, 0.34), (0.64, 0.38, 0.44), (0.84, 0.54, 0.38)]
        hs_raw = map_cfg.get("hill_style", "mountain")
        if hs_raw == "urban_skyline":
            hill_mesh, hill_surf = "box", 16
        elif hs_raw == "mesa":
            hill_mesh, hill_surf = "mesa", 9
        else:
            hill_mesh, hill_surf = "mountain", 3
        colors = mesa_palette if hill_mesh=="mesa" else [(0.30,0.36,0.46) if hill_mesh=="box" else (0.42,0.44,0.42)]
        if self.lib.instanced:
            visible=self.lib.visible_boxes(self.ridge_centres,self.ridge_extents)
        for group,color in enumerate(colors):
            if self.lib.instanced:
                selection=slice(group,None,len(colors))
                models=self.ridge_models[selection][visible[selection]]
                if len(models):
                    self.lib.draw(hill_mesh,self.ridge_identity,color,surface=hill_surf,instances=models)
                continue
            name=f"ridge_{hill_mesh}_{group}"
            if name not in self.lib.vbos:
                # Bake static transforms. Keep the shader's inverse-scale normal
                # correction and the same visibility bounds for each ridge.
                vertex={"mesa":_make_mesa_verts,"box":_make_box_verts,"mountain":_make_mountain_verts}[hill_mesh]()
                src=vertex.reshape(-1,6)
                selection=slice(group,None,len(colors))
                mats=np.array([m.copyDataTo() for m in self.ridges[selection]],dtype=np.float32).reshape(-1,4,4)
                axes=mats[:,:3,:3]
                batch=np.empty((len(mats),len(src),6),dtype=np.float32)
                batch[:,:,:3]=src[:,:3] @ axes.transpose(0,2,1) + mats[:,None,:3,3]
                normals=axes/np.maximum((axes*axes).sum(axis=1,keepdims=True),1e-7)
                batch[:,:,3:]=src[:,3:] @ normals.transpose(0,2,1)
                self.lib.upload(name,batch)
                self.lib.bound_mesh=None
                self.lib.tree_tiles[name]=(self.ridge_centres[selection],self.ridge_extents[selection],
                                           np.arange(len(mats)+1)*len(src))
            self.lib.draw(name,QMatrix4x4(),color,surface=hill_surf)

        # 1. Đường đua & vòng cổng phụ thuộc HOÀN TOÀN vào NHIỆM VỤ ĐUA (mọi địa hình đều có đường đua khi chọn Đua!)
        targets_list = world.get("targets", [])
        hx, hz = world["home"]
        is_race_mission = any(t.get("action") == "VƯỢT CỔNG" for t in targets_list)

        if map_id == "canyon":
            # Conservative bounds include erosion, offset and yaw of each mesa.
            for m_mat, ccol, bounds in self._canyon_mesas:
                if self.lib.in_view(*bounds):
                    self.lib.draw("mesa", m_mat, ccol, surface=9)
            # Cột đá hẻm núi bên rìa cảnh mở màn
            if is_title_v:
                for pi in np.flatnonzero(self.lib.visible_boxes(self._pylon_centres, self._pylon_extents)):
                    post_m, tip_m = self._road_pylons[pi]
                    self.lib.draw("box", post_m, (0.14, 0.16, 0.25), shininess=36)
                    self.lib.draw("sphere", tip_m, (0.48, 0.95, 0.88), emissive=(0.24, 0.72, 0.66), surface=10)
                for ri, rz in enumerate((280.0, 195.0, 105.0, 15.0)):
                    rx = 300.0 - 28.0 * math.sin(rz * 0.011)
                    self.lib.draw("ring", _mat((rx, 16.0, rz), rot_yxz=(0.0, 0.0, o.anim_time * 18.0 + ri * 30.0), scale=(10.5, 10.5, 10.5)),
                                  (0.48, 0.95, 0.88), emissive=(0.18, 0.48, 0.44), shininess=64, surface=10)

        if is_race_mission and not is_title_v:
            if self.lib.prepare_race_track(ms["mission_name"], world):
                ident_trk = QMatrix4x4()
                self.lib.draw("race_deck", ident_trk, (0.10, 0.12, 0.18), shininess=44)
                self.lib.draw("race_curb_a", ident_trk, (0.92, 0.24, 0.22), emissive=(0.14, 0.02, 0.02), shininess=26)
                self.lib.draw("race_curb_b", ident_trk, (0.94, 0.96, 0.99), shininess=30)
                self.lib.draw("race_stripe", ident_trk, (0.92, 0.98, 0.96), emissive=(0.18, 0.26, 0.24), shininess=20)
                self.lib.draw("race_posts", ident_trk, (0.16, 0.18, 0.26), shininess=32)
                self.lib.draw("race_lamps", ident_trk, (0.48, 0.95, 0.88), emissive=(0.24, 0.68, 0.62), surface=10)

        # Hồ nước phản chiếu / Hải đăng đỏ-trắng / Cột khói núi lửa theo từng biome
        lake_spec = map_cfg.get("lake")
        if lake_spec:
            lx, lz, lr = lake_spec
            self.lib.draw("cyl", _mat((lx, 0.04, lz), scale=(lr * 1.08, 0.06, lr * 1.08)), (0.86, 0.78, 0.56), shininess=6)
            self.lib.draw("cyl", _mat((lx, 0.12, lz), scale=(lr, 0.08, lr)), (0.06, 0.56, 0.78), shininess=96, surface=8)
        if map_cfg.get("lighthouse"):
            lhx, lhz = LIGHTHOUSE_POS
            # Rocky island base + stone pier foundation so lighthouse doesn't float on flat grass
            self.lib.draw("cyl", _mat((lhx, 0.8, lhz), scale=(12.0, 1.8, 12.0)), (0.34, 0.36, 0.38), surface=3)
            self.lib.draw("cyl", _mat((lhx, 1.9, lhz), scale=(7.6, 1.2, 7.6)), (0.58, 0.60, 0.62), shininess=18)
            for li in range(5):
                col_lh = (0.94, 0.24, 0.22) if li % 2 == 0 else (0.96, 0.96, 0.98)
                self.lib.draw("cyl", _mat((lhx, 5.4 + li * 7.2, lhz), scale=(3.8 - li * 0.34, 7.2, 3.8 - li * 0.34)), col_lh, shininess=30)
            self.lib.draw("cyl", _mat((lhx, 41.2, lhz), scale=(2.8, 1.2, 2.8)), (0.18, 0.22, 0.28), shininess=40)
            self.lib.draw("sphere", _mat((lhx, 43.2, lhz), scale=(2.2, 2.2, 2.2)), (1.0, 0.93, 0.58), emissive=(0.98, 0.84, 0.36))
        if map_cfg.get("lava"):
            # 3 núi lửa bazan sẫm, miệng núi phẳng khớp chặt đỉnh nón (chia sẻ tọa độ với ObstacleField)
            for vx, vz, vh, vr in VOLCANO_SPECS:
                self.lib.draw("cone", _mat((vx, 0.0, vz), scale=(vr, vh * 0.94, vr)), (0.14, 0.12, 0.14), surface=3)
                self.lib.draw("cyl", _mat((vx, vh * 0.82, vz), scale=(6.8, vh * 0.18, 6.8)), (0.16, 0.13, 0.14), surface=3)
                self.lib.draw("cyl", _mat((vx, vh * 0.92, vz), scale=(5.0, 0.7, 5.0)), (1.0, 0.30, 0.04), emissive=(0.98, 0.28, 0.02))

        # Bãi đáp HOME tỷ lệ thực nhỏ gọn (3.2 m thay vì 9.5 m khổng lồ!)
        if self.lib.in_view(hx,0.2,hz,4,1,4):
            self.lib.draw("cyl", _mat((hx, 0.08, hz), scale=(3.2, 0.16, 3.2)), (0.16, 0.18, 0.25), shininess=28)
            self.lib.draw("cyl", _mat((hx, 0.165, hz), scale=(2.5, 0.03, 2.5)), (0.12, 0.38, 0.38), emissive=(0.04, 0.20, 0.18))
            self.lib.draw("box", _mat((hx - 0.65, 0.19, hz), scale=(0.24, 0.03, 1.55)), (0.95, 0.98, 1.0), emissive=(0.20, 0.20, 0.20))
            self.lib.draw("box", _mat((hx + 0.65, 0.19, hz), scale=(0.24, 0.03, 1.55)), (0.95, 0.98, 1.0), emissive=(0.20, 0.20, 0.20))
            self.lib.draw("box", _mat((hx, 0.19, hz), scale=(1.35, 0.03, 0.24)), (0.95, 0.98, 1.0), emissive=(0.20, 0.20, 0.20))

        if not testing:
            strobe = 0.5 + 0.5 * math.sin(o.anim_time * 5.0)
            bx, bz = hx - 26.0, hz + 16.0
            if self.lib.in_view(bx,6,bz,12,7,7):
                self.lib.draw("box", _mat((bx, 1.8, bz), scale=(9.5, 3.6, 6.5)), (0.18, 0.23, 0.30), shininess=28)
                self.lib.draw("box", _mat((bx, 3.7, bz), scale=(10.2, 0.28, 7.2)), (0.10, 0.68, 0.85), emissive=(0.04, 0.25, 0.32))
                self.lib.draw("cyl", _mat((bx + 7.2, 4.2, bz - 1.5), scale=(1.2, 8.4, 1.2)), (0.24, 0.28, 0.34), shininess=35)
                self.lib.draw("cyl", _mat((bx + 7.2, 8.9, bz - 1.5), scale=(2.2, 1.1, 2.2)), (0.09, 0.28, 0.42), emissive=(0.04, 0.24, 0.36))
                self.lib.draw("box", _mat((bx + 7.2, 10.1, bz - 1.5), rot_yxz=(o.anim_time * 75.0, 0.0, 0.0), scale=(2.8, 0.45, 0.16)),
                              (0.92, 0.96, 1.0), emissive=(0.20, 0.65, 0.85))
                self.lib.draw("sphere", _mat((bx + 7.2, 10.9, bz - 1.5), scale=(0.35, 0.35, 0.35)),
                              (0.15, 0.95, 0.72), emissive=(0.1 * strobe, 0.8 * strobe, 0.55 * strobe))
    
            # Tuabin gió & Cột phát sóng (dùng chung tọa độ với ObstacleField)
            for ti, (wx, wz) in enumerate(TURBINE_PTS[:int(map_cfg.get("turbine_count", 0))]):
                if not self.lib.in_view(wx,24,wz,14,26,14):
                    continue
                self.lib.draw("cyl", _mat((wx, 17.0, wz), scale=(0.95, 34.0, 0.95)), (0.86, 0.90, 0.94), shininess=40)
                self.lib.draw("box", _mat((wx, 34.4, wz + 0.8), scale=(1.5, 1.5, 3.2)), (0.90, 0.94, 0.98), shininess=42)
                for bi in range(3):
                    ang_b = o.anim_time * 85.0 + ti * 35.0 + bi * 120.0
                    bm = _mat((wx, 34.4, wz + 2.4), rot_yxz=(0.0, 0.0, ang_b))
                    self.lib.draw("box", bm * _fixed_transform((0.0, 5.2, 0.0), scale=(0.36, 10.4, 0.12)), (0.94, 0.97, 1.0), shininess=35)
            rtx, rtz = RADIO_TOWER_POS
            if self.lib.in_view(rtx,13,rtz,2,14,2):
                self.lib.draw("cyl", _mat((rtx, 12.0, rtz), scale=(0.55, 24.0, 0.55)), (0.72, 0.24, 0.24), shininess=30)
                self.lib.draw("sphere", _mat((rtx, 24.4, rtz), scale=(0.5, 0.5, 0.5)),
                              (1.0, 0.22, 0.22), emissive=(0.95 * strobe, 0.12 * strobe, 0.12 * strobe))

            # Windsock mast beside takeoff pad reacting gently to wind direction
            wsx, wsz = hx + 7.2, hz - 5.5
            if self.lib.in_view(wsx,3,wsz,4,5,4):
                self.lib.draw("cyl", _mat((wsx, 2.4, wsz), scale=(0.10, 4.8, 0.10)), (0.86, 0.88, 0.92))
                w_vx, w_vy = float(ms.get("wind_vx", 2.0)), float(ms.get("wind_vy", 0.0))
                w_ang = math.degrees(math.atan2(w_vx, w_vy))
                w_spd = math.hypot(w_vx, w_vy)
                w_droop = max(4.0, 42.0 - w_spd * 5.0) + math.sin(o.anim_time * 5.0) * 3.0
                for si in range(3):
                    sc_c = (0.98, 0.36, 0.12) if si % 2 == 0 else (0.98, 0.98, 0.98)
                    wm = _mat((wsx, 4.55, wsz), rot_yxz=(w_ang, 90.0 - w_droop, 0.0)) * _mat((0.0, 0.45 + si * 0.52, 0.0), scale=(0.28 - si * 0.05, 0.52, 0.28 - si * 0.05))
                    self.lib.draw("cyl", wm, sc_c)

            # Specialized Map: Urban Inspection Grid skyscrapers & rooftop helipads
            if map_cfg.get("urban"):
                for bi, (ubx, ubz, hw, hd, bh, has_pad) in enumerate(URBAN_BUILDINGS):
                    if not self.lib.in_view(ubx,bh*.5,ubz,hw*1.1+10,bh*.5+12,hd*1.1+10):
                        continue
                    b_col = ((0.30, 0.36, 0.44), (0.24, 0.30, 0.38), (0.36, 0.42, 0.48))[bi % 3]
                    self.lib.draw("box", _mat((ubx, bh * 0.5, ubz), scale=(hw * 2.0, bh, hd * 2.0)), b_col, surface=16)
                    self.lib.draw("box", _mat((ubx, bh + 0.35, ubz), scale=(hw * 2.08, 0.7, hd * 2.08)), (0.18, 0.22, 0.28))
                    if has_pad:
                        pr_h = min(hw, hd) * 0.65
                        self.lib.draw("cyl", _mat((ubx, bh + 0.78, ubz), scale=(pr_h, 0.16, pr_h)), (0.12, 0.38, 0.40))
                        # Crisp rooftop 'H' helipad markings
                        self.lib.draw("box", _mat((ubx - 1.4, bh + 0.89, ubz), scale=(0.45, 0.04, 3.6)), (0.95, 0.97, 1.0))
                        self.lib.draw("box", _mat((ubx + 1.4, bh + 0.89, ubz), scale=(0.45, 0.04, 3.6)), (0.95, 0.97, 1.0))
                        self.lib.draw("box", _mat((ubx, bh + 0.89, ubz), scale=(2.8, 0.04, 0.45)), (0.95, 0.97, 1.0))
                        self.lib.draw("sphere", _mat((ubx, bh + 1.35, ubz), scale=(0.42, 0.42, 0.42)),
                                      (0.24, 0.98, 0.80), emissive=(0.12 * strobe, 0.75 * strobe, 0.62 * strobe))
                    else:
                        self.lib.draw("box", _mat((ubx - hw * 0.32, bh + 1.6, ubz), scale=(2.8, 1.8, 2.2)), (0.58, 0.62, 0.68))

            # Specialized Map: Industrial Solar PV arrays & central inverter station
            if map_cfg.get("solar"):
                for spx, spz, sw, sd_s in SOLAR_ARRAYS:
                    if not self.lib.in_view(spx,2,spz,sw+1,sd_s+2,sd_s+1):
                        continue
                    self.lib.draw("box", _mat((spx, 0.95, spz), scale=(sw * 0.88, 1.9, 0.45)), (0.56, 0.60, 0.64))
                    self.lib.draw("box", _mat((spx, 2.05, spz), rot_yxz=(0.0, 22.0, 0.0), scale=(sw, 0.22, sd_s)),
                                  (0.10, 0.24, 0.48), shininess=92, surface=17)
                # Central Inverter Substation
                self.lib.draw("box", _fixed_transform((281.0, 2.4, 193.0), scale=(18.0, 4.8, 10.0)), (0.86, 0.88, 0.92), shininess=32)
                self.lib.draw("box", _fixed_transform((281.0, 4.95, 193.0), scale=(18.8, 0.36, 10.8)), (0.20, 0.52, 0.78))
    
        if not is_title_v:
            for hi, hill in enumerate(world["hills"]):
                self.lib.draw(hill_mesh, _mat((hill["x"], 0, hill["y"]), rot_yxz=(hi * 35.0, 0.0, 0.0),
                              scale=(hill["r"] * 0.92, hill["h"], hill["r"] * 0.92)),
                              map_cfg["rock_col"], surface=hill_surf)

        ident = QMatrix4x4()
        foliage_pal = {
            "canyon": ((0.28, 0.18, 0.11), (0.20, 0.32, 0.16), (0.38, 0.39, 0.19)),
            "pine_valley": ((0.24, 0.15, 0.09), (0.07, 0.29, 0.15), (0.24, 0.46, 0.15)),
            "burn_forest": ((0.10, 0.09, 0.09), (0.15, 0.13, 0.12), (0.27, 0.16, 0.11)),
            "coast_wind": ((0.26, 0.18, 0.12), (0.10, 0.34, 0.24), (0.26, 0.50, 0.25)),
        }.get(map_id, ((0.26, 0.16, 0.09), (0.10, 0.29, 0.17), (0.29, 0.45, 0.16)))
        if not testing:
            self.lib.draw("trunks", ident, foliage_pal[0], surface=4)
            self.lib.draw("pines", ident, foliage_pal[1], surface=4)
            self.lib.draw("crowns", ident, foliage_pal[2], surface=4)
            self.lib.draw("rocks", ident, map_cfg["rock_col"], surface=3)
    
        # Cột mốc Geofence 4 góc
        gx1, gz1, gx2, gz2 = world["geofence"]
        for cx, cz in ((gx1, gz1), (gx2, gz1), (gx2, gz2), (gx1, gz2)):
            if not self.lib.in_view(cx,8,cz,2,9,2):
                continue
            self.lib.draw("cyl", _mat((cx, 8.0, cz), scale=(0.65, 16.0, 0.65)),
                          (0.95, 0.62, 0.12), emissive=(0.35, 0.18, 0.02))
        self.lib.draw_cached_polyline(
            ("gf", gx1, gz1, gx2, gz2),
            [(gx1, 2.5, gz1), (gx2, 2.5, gz1), (gx2, 2.5, gz2), (gx1, 2.5, gz2), (gx1, 2.5, gz1)],
            (0.96, 0.64, 0.15),
        )

        # Mục tiêu nhiệm vụ (Đám cháy, Trạm y tế, Cổng đua FPV, Điểm quét SAR / Quay 4K)
        prog_map = ms.get("target_progress", {})
        fires = []
        gate_portals = []
        bloom_spires = []
        targets = world.get("targets", [])
        for idx, tgt in enumerate(targets):
            tx, tz = tgt["x"], tgt["y"]
            # Include the complete gate, smoke column and target beacon.
            top=max(80.,float(tgt.get("alt",20.))+30.)
            if not self.lib.in_view(tx,top*.5,tz,35,top*.5+6,35):
                continue
            act = tgt["action"]
            pct = float(prog_map.get(tgt["name"], 0.0))
            done = pct >= 100.0
            if act == "PHUN NƯỚC":
                pad_col = (0.09, 0.07, 0.08) if map_id == "burn_forest" else (0.18, 0.12, 0.10)
                self.lib.draw("cyl", _mat((tx, 0.08, tz), scale=(10.5, 0.16, 10.5)), pad_col)
                if not done:
                    fires.append((tx, tz, 1.0 - pct / 100.0))
                else:
                    self.lib.draw("cyl", _mat((tx, 0.16, tz), scale=(7.5, 0.1, 7.5)),
                                  (0.14, 0.85, 0.56), emissive=(0.05, 0.35, 0.18))
                    bloom_spires.append((tx, tz))
            elif act == "THẢ HÀNG":
                self.lib.draw("box", _mat((tx, 2.0, tz), scale=(8.5, 3.8, 6.2)), (0.90, 0.94, 0.96), shininess=18)
                self.lib.draw("box", _mat((tx, 4.05, tz), scale=(3.6, 0.22, 1.1)), (0.92, 0.16, 0.18), emissive=(0.35, 0.02, 0.02))
                self.lib.draw("box", _mat((tx, 4.05, tz), scale=(1.1, 0.22, 3.6)), (0.92, 0.16, 0.18), emissive=(0.35, 0.02, 0.02))
                b_col = (0.14, 0.92, 0.56) if done else (0.22, 0.72, 1.0)
                self.lib.draw("cyl", _mat((tx, 0.14, tz), scale=(12.0, 0.12, 12.0)), b_col, emissive=(b_col[0] * 0.3, b_col[1] * 0.3, b_col[2] * 0.3))
                if done:
                    bloom_spires.append((tx, tz))
            elif act == "VƯỢT CỔNG":
                gate_alt = float(tgt.get("alt", 20.0))
                prev_x, prev_z = (hx, hz) if idx == 0 else (targets[idx - 1]["x"], targets[idx - 1]["y"])
                gate_yaw = math.degrees(math.atan2(tx - prev_x, tz - prev_z))
                next_gi = int(ms.get("next_gate_idx", 0))
                is_active_g = (not done) and (idx == next_gi)
                if done:
                    g_col, g_em = (0.28, 0.92, 0.62), (0.12, 0.44, 0.28)
                elif is_active_g:
                    g_col, g_em = (1.0, 0.78, 0.22), (0.65, 0.42, 0.06)
                else:
                    g_col, g_em = (0.38, 0.68, 0.76), (0.10, 0.26, 0.30)
                gm = _mat((tx, 0.0, tz), rot_yxz=(gate_yaw, 0.0, 0.0))
                self.lib.draw("cyl", gm * _fixed_transform((0.0, 0.1, 0.0), scale=(10.5, 0.18, 10.5)), g_col, emissive=g_em)
                self.lib.draw("ring", gm * _mat((0.0, gate_alt, 0.0), scale=(5.8, 5.8, 5.8)), g_col, emissive=g_em, shininess=64, surface=10)
                self.lib.draw("cyl", gm * _mat((0.0, gate_alt * 0.5, 0.0), scale=(0.35, max(1.0, gate_alt - 5.8), 0.35)), (0.20, 0.24, 0.34))
                gate_portals.append((gm, gate_alt, g_col, g_em, is_active_g))
            else:
                b_col = (0.48, 0.95, 0.88) if done else ((0.98, 0.78, 0.36) if act == "QUAY 4K" else (0.98, 0.64, 0.42))
                self.lib.draw("cyl", _mat((tx, 0.14, tz), scale=(10.8, 0.18, 10.8)), b_col, emissive=(b_col[0] * 0.38, b_col[1] * 0.38, b_col[2] * 0.38))
                self.lib.draw("ring", _mat((tx, 4.6 + math.sin(o.anim_time * 2.4 + idx) * 0.8, tz),
                                          rot_yxz=(o.anim_time * 42.0, 0.0, 0.0), scale=(3.6, 3.6, 3.6)),
                              b_col, emissive=(b_col[0] * 0.42, b_col[1] * 0.42, b_col[2] * 0.42), surface=10)
                if done:
                    bloom_spires.append((tx, tz))
                    # Hòn đảo nở hoa & hạt phấn sáng bay lên theo chu kỳ xác định
                    for bi in range(6):
                        ba = bi * math.tau / 6.0 + o.anim_time * 0.8
                        rise = (o.anim_time * 0.35 + bi / 6.0) % 1.0
                        self.lib.draw("sphere", _mat((tx + math.cos(ba) * (4.5 - rise * 1.4), 1.2 + rise * 7.5, tz + math.sin(ba) * (4.5 - rise * 1.4)),
                                                     scale=(1.05 - rise * 0.55, 1.05 - rise * 0.55, 1.05 - rise * 0.55)),
                                      (0.98, 0.56, 0.74) if bi % 2 == 0 else (0.48, 0.95, 0.88),
                                      emissive=(0.28, 0.34, 0.28))

        # Kiện hàng rơi + dù trắng
        crate = m3d.get("dropped_crate")
        if crate:
            cx, cy, cz = crate["x"], max(0.4, crate["z"]), crate["y"]
            self.lib.draw("box", _mat((cx, cy, cz), scale=(1.2, 0.9, 1.3)), (0.92, 0.94, 0.96))
            self.lib.draw("box", _mat((cx, cy + 0.5, cz), scale=(0.75, 0.08, 0.25)), (0.94, 0.16, 0.18))
            if not crate.get("on_ground", False):
                opened = min(1., max(0., (crate["release_z"] - cy - 1.3)/2.2))
                if opened > .01:
                    height = cy + .53 + 2.15*opened
                    radius = 1.64*opened
                    self.lib.draw("sphere", _mat((cx,height,cz),scale=(radius,.54*opened,radius)),
                                  (.96,.78,.34))
                    for j in range(6):
                        angle = j*math.tau/6
                        line = [(cx,cy+.45,cz),(cx+radius*math.cos(angle),height,cz+radius*math.sin(angle))]
                        self.lib.draw_polyline(line, (.38,.37,.34))

        # Vệt đường bay (AUTO/RTL) + Vệt lướt gió cong mượt 2 bên đầu cánh + Lộ trình RTL
        trail = world.get("trail", [])
        if len(trail) >= 2:
            t_col = (1.0, 0.80, 0.32) if gp.get("boost_active") else (0.48, 0.95, 0.88)
            show_route = hb["mode"] in ("AUTO", "RTL_CLIMB", "RTL_CRUISE", "RTL_DESCEND")
            self.lib.draw_trail(trail, show_route, t_col)
        rtl_route = world.get("rtl_route", [])
        if len(rtl_route) >= 2:
            r_alt = ms.get("rtl_alt", 50.0)
            self.lib.draw_polyline([(pt[0], r_alt, pt[1]) for pt in rtl_route], (0.20, 0.95, 0.60))

        # Mô hình UAV/Drone 3D (hoặc Hero Drone bay biểu diễn trên màn hình chào 3D)
        is_title = bool(getattr(o, "show_title_screen", False))
        if is_title:
            half_height = 14.*math.tan(math.radians(self._fov_deg*.5))
            half_width = half_height*w/h
            dx = cam_pos.x() + (cam_tgt.x()-cam_pos.x())*14./325 + half_width*(.45+.026*math.sin(o.anim_time*.51))
            dy = cam_pos.y() + .3 + .26 * math.sin(o.anim_time * 1.25)
            dz = cam_pos.z() - 14.0
            ht_rot = (145.0 + 12.0 * math.cos(o.anim_time * .48), 18.0, -10.0 + 4.*math.sin(o.anim_time*.5))
            drone_mat = _mat((dx, dy, dz), rot_yxz=ht_rot, scale=(min(half_width*.48,half_height*.93),)*3)
            show_airframe = True
        else:
            dx, dy, dz = pos["x_m"], max(0.78, pos["alt_m"]), pos["y_m"]
            drone_rot = (-att["yaw_deg"], -att["pitch_deg"], -att["roll_deg"])
            drone_mat = _mat((dx, dy, dz), rot_yxz=drone_rot, scale=(UAV_SCALE,) * 3)
            show_airframe = o.CAM_MODES[o.cam_idx][0] not in ("FPV", "BELLY")
        if show_airframe:
            if is_title:
                self.lib.prog.setUniformValue(self.lib.loc["sunDir"], QVector3D(.6,.9,.48))
                self.lib.prog.setUniformValue(self.lib.loc["ambientHigh"], QVector3D(.76,.82,.94))
            draw_uav_3d(
                self.lib, drone_mat, m3d,
                o.prop_angle if not is_title else (o.anim_time * 1850.0) % 360.0,
                0.72 if is_title else att["throttle_pct"] / 100.0,
                False if is_title else hb["motor_failed"],
                False if is_title else hb["in_nfz_warning"],
                o.anim_time, alpha_pass=False, low_detail=self.fast and self.level<2 and not is_title,
                speed_mps=16.0 if is_title else float(pos["speed_mps"]),
            )

        # Shade only visible terrain after the opaque depth buffer is populated.
        # LEQUAL keeps the ground's original priority for coincident pixels.
        if not is_title_v:
            _gl.glDepthFunc(0x0203)
            self.lib.draw("box",self._ground_model,(1,1,1),surface=14 if testing else 2)
            _gl.glDepthFunc(0x0201)
        self.lib.draw("sphere", _mat((cam_pos.x(), cam_pos.y(), cam_pos.z()),
                                    scale=(1300, 1300, 1300)), (1, 1, 1), surface=1)
        if is_title:
            self.lib.prog.setUniformValue(self.lib.loc["sunDir"], QVector3D(*sd))
            self.lib.prog.setUniformValue(self.lib.loc["ambientHigh"], QVector3D(*env["ambient_high"]))
        # ---- Pass 2: Bán trong suốt (NFZ, Bóng đất, Phun nước, Quét Camera, Đĩa cánh) ----
        # Keep the opaque viewport alpha at 1 when Qt composites translucent effects.
        _gl.glColorMask(1, 1, 1, 0)
        _gl.glEnable(GL_BLEND)
        _gl.glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        _gl.glDepthMask(0)

        if not testing:
            self.lib.draw("shade", ident, (.018,.033,.042), alpha=.42, surface=11)
        # Dynamic sun-projected UAV contact shadow projected onto true terrain / rooftop elevation
        sun_y = max(0.32, float(sd[1]))
        sh_y = 0.12 if testing else surface_height_at(world, dx, dz)
        h_above = max(0.0, dy - sh_y)
        sh_x = dx - (float(sd[0]) / sun_y) * h_above * 0.65
        sh_z = dz - (float(sd[2]) / sun_y) * h_above * 0.65
        if not testing:
            sh_y = surface_height_at(world, sh_x, sh_z)
        shadow_s = 2.0 + h_above * 0.045
        shadow_a = max(0.08, 0.44 - h_above * 0.004)
        self.lib.draw("cyl", _mat((sh_x, sh_y, sh_z), scale=(shadow_s, 0.05, shadow_s)), (0.01, 0.02, 0.04), alpha=shadow_a, surface=5)

        if not o.show_title_screen:
            for z in world.get("nfz_zones", []):
                if not self.lib.in_view(z["x"],9.,z["y"],z["r"]+1.,10.,z["r"]+1.):
                    continue
                pulse = 0.065 + 0.025 * math.sin(o.anim_time * 3.8)
                # Open cylinder side wall ONLY (no bottom triangle-fan disc spokes!)
                self.lib.draw("open_cyl", _mat((z["x"], 9.0, z["y"]), scale=(z["r"], 18.0, z["r"])),
                              (0.96, 0.20, 0.22), emissive=(0.45, 0.04, 0.05), alpha=pulse, surface=10)
                nfz_key_hi = ("nfz_hi", z["x"], z["y"], z["r"])
                nfz_key_lo = ("nfz_lo", z["x"], z["y"], z["r"])
                nfz_pts_hi, nfz_pts_lo = _zone_rings(z["x"],z["y"],z["r"])
                self.lib.draw_cached_polyline(nfz_key_hi, nfz_pts_hi, (1.0, 0.26, 0.26), alpha=0.72)
                self.lib.draw_cached_polyline(nfz_key_lo, nfz_pts_lo, (1.0, 0.26, 0.26), alpha=0.88)

        # Rotating warm lighthouse beacon beam across the coastal bay
        if map_cfg.get("lighthouse") and not is_title_v:
            lhx, lhz = LIGHTHOUSE_POS
            beam_yaw = o.anim_time * 42.0
            for side_b in (0.0, 180.0):
                bm_l = _mat((lhx, 43.2, lhz), rot_yxz=(beam_yaw + side_b, 86.0, 0.0)) * _fixed_transform((0.0, 26.0, 0.0), scale=(5.8, 52.0, 5.8))
                self.lib.draw("cone", bm_l, (1.0, 0.94, 0.62), emissive=(0.85, 0.72, 0.28), alpha=0.085)

        if map_cfg.get("lava") and not is_title_v:
            t_l = o.anim_time
            for vx, vz, vh, _ in VOLCANO_SPECS:
                for j in range(6):
                    ph = (t_l * 0.15 + j / 6.0) % 1.0
                    rad_s = 4.2 + ph * 11.0
                    self.lib.draw("sphere", _mat((vx + ph * 14.0, vh * 0.90 + ph * 38.0, vz - ph * 5.0),
                                                 scale=(rad_s, rad_s * 1.12, rad_s)),
                                  (0.18, 0.15, 0.16), alpha=0.48 * (1.0 - ph), surface=7)

        light_fx = self.fast and self.level < 2 and not is_title
        for tx, tz, strength in fires:
            if not self.lib.in_view(tx,14.,tz,17.,16.,12.):
                continue
            # Đám khói trôi theo gió, ngọn lửa thu nhỏ theo tiến độ dập lửa.
            t = o.anim_time
            for j in range(0,12,2 if light_fx else 1):
                phase = (t * .24 + j / 12) % 1
                radius = 1.3 + phase * 4.4
                smoke = (tx + phase**2 * 8 + math.sin(j*4), 3 + phase*19, tz + math.cos(j*3) - phase*3)
                self.lib.draw("sphere", _mat(smoke, scale=(radius, radius*1.25, radius)),
                              (.28,.275,.26), alpha=.48*(1-phase)*strength, surface=7)
            for j in range(0,22,2 if light_fx else 1):
                angle = j * 2.4
                r = math.sqrt(j)*.99
                flame = (.45 + .55*strength) * (1.2 + .5*math.sin(9*t+j*4.1))
                height = (3.5 - r*.38)*flame
                pos_f = (tx + math.sin(angle)*r, .2+height*.65, tz + math.cos(angle)*r)
                self.lib.draw("flame", _mat(pos_f,(0,-9,-12+8*math.sin(t*6+j)),(.91*flame,height,.82*flame)),
                              (1,.4,.12), alpha=.93, surface=6)
                if light_fx and j%4: continue
                phase = (t*.84+j*.41)%1
                self.lib.draw("sphere", _mat((pos_f[0]+phase*2,phase*9,pos_f[2]),scale=(.036,.125,.036)),
                              (1,.7,.13),emissive=(.8,.24,.03),alpha=1-phase)

        eff_type = m3d.get("active_effect_type", "")
        eff_timer = float(m3d.get("active_effect_timer", 0.0))
        if eff_timer > 0.0:
            if eff_type == "SPRAY":
                for j in range(0,84,3 if light_fx else 1):
                    # Tia phun tách thành giọt, rơi nhanh dần và mở rộng ở cuối tia.
                    phase = (o.anim_time * (1.14 + .1*math.sin(j*76)) + j * .618034) % 1
                    radius = .15 + phase * (.55 + (j % 9) * .22)
                    angle = j * 4.819 + .47*math.sin(j*87.6)
                    fall = (.27 * phase + .73 * phase**2) * min(dy-.6, 15.)
                    pos_w = (dx+math.cos(angle)*radius, max(.22, dy-.59-fall), dz+math.sin(angle)*radius)
                    width = .025 + phase*.034
                    self.lib.draw("droplet", _mat(pos_w, (0, 0, math.cos(angle)*7), (width,.21+phase*.17,width)),
                                  (.73,.93,1.), emissive=(.16,.25,.32), alpha=.76-.4*phase)
                    if j < 10 and dy < 15:
                        self.lib.draw("sphere", _mat((dx+math.cos(angle)*1.8,.36,dz+math.sin(angle)*1.8),
                                      scale=(1.3,.4+phase*.5,1.2)), (.74,.88,.96), alpha=.25, surface=7)
            elif eff_type == "SCAN":
                scan_r = pos.get("scan_radius_m", 18.0)
                self.lib.draw("cone", _mat((dx, 0.2, dz), scale=(scan_r, max(1.0, dy), scan_r)),
                              (0.16, 0.88, 0.96), emissive=(0.06, 0.35, 0.42), alpha=0.20)

        for gm, g_alt, g_col, g_em, is_act in gate_portals:
            self.lib.draw("cyl", gm * _mat((0.0, g_alt, 0.0), rot_yxz=(0.0, 90.0, 0.0), scale=(5.2, 0.14, 5.2)),
                          g_col, emissive=g_em, alpha=0.22 if is_act else 0.08)

        for btx, btz in bloom_spires:
            self.lib.draw("cone", _mat((btx, 9.0, btz), scale=(2.6, 18.0, 2.6)),
                          (0.48, 0.95, 0.88), emissive=(0.18, 0.56, 0.50), alpha=0.22, surface=10)

        if show_airframe and gp.get("boost_active", False):
            yaw_r = math.radians(att["yaw_deg"])
            fx, fz = math.sin(yaw_r), -math.cos(yaw_r)
            for b_i in range(2):
                lag = 1.6 + ((o.anim_time * 3.8 + b_i * 0.5) % 1.0) * 3.4
                sc_b = 1.15 + b_i * 0.35
                self.lib.draw("ring", _mat((dx - fx * lag, dy, dz - fz * lag), rot_yxz=(-att["yaw_deg"], 0.0, 0.0),
                                           scale=(sc_b, sc_b, sc_b)),
                              (1.0, 0.78, 0.32), emissive=(0.75, 0.45, 0.12), alpha=0.68, surface=10)

        if getattr(o, "_bounce_fx_timer", 0.0) > 0.0:
            prog_b = 1.0 - max(0.0, min(1.0, o._bounce_fx_timer / 0.9))
            bx_fx, by_fx, bz_fx = o._bounce_fx_pos
            rad_b = 2.2 + prog_b * 7.5
            self.lib.draw("ring", _mat((bx_fx, by_fx, bz_fx), rot_yxz=(0.0, 90.0, 0.0), scale=(rad_b, rad_b, rad_b)),
                          (0.48, 0.95, 0.88), emissive=(0.35, 0.85, 0.72), alpha=max(0.05, 0.85 * (1.0 - prog_b)), surface=10)

        if env["id"] == "night" and hb["armed"]:
            self.lib.draw("cone", _mat((dx, 0.1, dz), scale=(3.0 + dy * 0.11, max(0.5, dy - 0.25), 3.0 + dy * 0.11)),
                          (0.75, 0.92, 1.0), emissive=(0.14, 0.28, 0.36), alpha=0.075)

        if show_airframe:
            if is_title:
                self.lib.prog.setUniformValue(self.lib.loc["sunDir"], QVector3D(.6,.9,.48))
                self.lib.prog.setUniformValue(self.lib.loc["ambientHigh"], QVector3D(.76,.82,.94))
            draw_uav_3d(
                self.lib, drone_mat, m3d,
                o.prop_angle if not is_title else (o.anim_time * 1850.0) % 360.0,
                0.72 if is_title else att["throttle_pct"] / 100.0,
                False if is_title else hb["motor_failed"],
                False if is_title else hb["in_nfz_warning"],
                o.anim_time, alpha_pass=True,
                speed_mps=16.0 if is_title else float(pos["speed_mps"]),
            )

        if not is_title_v:
            _draw_weather_vfx_pass2(
                self.lib, cam_pos, active_wp, o.anim_time,
                tornado_xy=world.get("tornado_xy", [300.0, 225.0]) if active_wp["tornado"] else None,
                local_scale=1.0, n_drops=112
            )

        _gl.glDepthMask(1)
        _gl.glDisable(GL_BLEND)
        _gl.glColorMask(1, 1, 1, 1)
        self.lib.end_frame()
        if scaled:
            self.bind_fb(0x8CA9,self.defaultFramebufferObject())
            self.blit(0,0,rw,rh,0,0,*full,GL_COLOR_BUFFER_BIT,0x2601)
            self.bind_fb(0x8D40,self.defaultFramebufferObject())
            _gl.glViewport(0,0,*full)
        # Give the driver the opaque and transparent scene before the final
        # overlay pass. Flush submits commands without waiting for completion.
        if self.native_fullscreen and self is o._direct:
            _gl.glFlush()
        self._composite_hud()
        self.scene_serial += 1



# A second OpenGL surface can composite as opaque black on Windows even
# when QWidget.grab() shows correct alpha. Keep the flight scene as the
# only GL surface and let Qt blend a transparent raster overlay above it.
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from PyQt6.QtGui import QImage
_hud_pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix="HudRaster")

from PyQt6.QtGui import QWindow, QSurface, QOpenGLContext, QSurfaceFormat

class _FlightCanvasGL(_FlightScene,QOpenGLWidget):
    def __init__(self,owner):
        QOpenGLWidget.__init__(self,owner)
        self._init_scene(owner)


class _DirectFlight(_FlightScene,QWindow):
    """Double-buffered native surface for the F11 viewport, including the HUD."""
    aboutToCompose=pyqtSignal()
    frameSwapped=pyqtSignal()
    def __init__(self,owner):
        QWindow.__init__(self)
        self.setSurfaceType(QSurface.SurfaceType.OpenGLSurface)
        fmt=QSurfaceFormat.defaultFormat()
        fmt.setSwapInterval(0)
        fmt.setDepthBufferSize(24)
        self.setFormat(fmt)
        self.ctx=QOpenGLContext(self)
        self.ctx.setFormat(fmt)
        self.pending=False
        self._init_scene(owner)

    def context(self): return self.ctx
    def devicePixelRatioF(self): return self.devicePixelRatio()
    def isValid(self): return self.ctx.isValid()
    def makeCurrent(self): return self.ctx.makeCurrent(self)
    def doneCurrent(self): self.ctx.doneCurrent()
    def defaultFramebufferObject(self): return self.ctx.defaultFramebufferObject()

    def update(self):
        if not self.pending:
            self.pending=True
            QTimer.singleShot(0,self._flush)

    def _flush(self):
        if self.pending:
            self.repaint()

    def _release_current(self):
        if QOpenGLContext.currentContext() is self.ctx:
            self.doneCurrent()

    def exposeEvent(self,event):
        if self.isExposed():
            self.update()
        else:
            self._release_current()

    def repaint(self):
        self.pending=False
        o=self.owner
        if o.gl is not self or not self.isExposed() or not o.window().isFullScreen():
            return
        try:
            if not self.ctx.isValid() and not self.ctx.create():
                raise RuntimeError("OpenGL context unavailable")
            # The native Windows surface owns a dedicated context. Reuse its
            # binding across swaps unless Qt has made another context current.
            bound = (os.name == "nt" and QOpenGLContext.currentContext() is self.ctx
                     and self.ctx.surface() is self)
            if not bound and not self.makeCurrent():
                raise RuntimeError("OpenGL surface unavailable")
            if not self._gl_ready:
                self.initializeGL()
            if getattr(self,"profile_gpu",False):
                if not hasattr(self,"gpu_timer"):
                    from gpu_timing import Timer
                    self.gpu_timer=Timer(self.ctx)
                self.gpu_timer.start()
            start_draw=perf_counter()
            self.paintGL()
            if getattr(self,"profile_gpu",False):
                self.gpu_timer.stop()
            self.last_scene_ms=(perf_counter()-start_draw)*1000
            if not o.hud.on_gpu:
                raise RuntimeError("HUD unavailable")
            self.aboutToCompose.emit()
            self.ctx.swapBuffers(self)
            self.frameSwapped.emit()
            key = getattr(self, "_post_swap_key", None)
            self._post_swap_key = None
            if key is not None and o.gl is self and o.hud.on_gpu and self._raster is not None:
                self._queue_hud(key)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            o._surface_error=str(exc)
            o._select_surface(False)
            o.gl.update()
        finally:
            if os.name != "nt" or o.gl is not self or not self.isExposed():
                self._release_current()

    def mousePressEvent(self,ev): self.owner.hud.mousePressEvent(ev)
    def mouseMoveEvent(self,ev): self.owner.hud.mouseMoveEvent(ev)
    def mouseReleaseEvent(self,ev): self.owner.hud.mouseReleaseEvent(ev)
    def wheelEvent(self,ev): self.owner.hud.wheelEvent(ev)


class _HudPainting:
    def _key(self):
        o=self.owner
        return (self.width(),self.height(),self.devicePixelRatioF(),o.cam_idx,o.env_idx,
                o.toast_text,bool(o.toast_timer),o.gl.level<2,o.language,o.brightness_pct)

    def _render_overlay(self,cache):
        o=self.owner
        w,h=self.width(),self.height()
        if cache:
            key=self._key()
            if key[:3]!=getattr(self,"_layer_size",None):
                dpr=self.devicePixelRatioF()
                from PyQt6.QtGui import QImage
                self.layer=QImage(round(w*dpr),round(h*dpr),QImage.Format.Format_ARGB32_Premultiplied)
                self.layer.setDevicePixelRatio(dpr)
                self._layer_size=key[:3]
            self.layer_key=key
            self.layer.fill(Qt.GlobalColor.transparent)
            p=QPainter(self.layer)
        else:
            self.layer_key=None
            p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        o._overlay_rects.clear()

        hb, sys_s, att = o.tel["HEARTBEAT"], o.tel["SYS_STATUS"], o.tel["ATTITUDE"]
        pos, ms, gp = o.tel["GLOBAL_POSITION"], o.tel["MISSION_STATUS"], o.tel["GAMEPLAY"]
        world, m3d = o.tel["WORLD_3D"], o.tel["MODEL_3D"]
        wide, compact = w >= 1040, w < 860
        cx, cy = w / 2.0, h / 2.0
        fonts = self._fonts_wide if wide else self._fonts_narrow

        next_tgt, next_d = self._nearest_incomplete_target(world, ms, pos)
        if getattr(o, "show_title_screen", False):
            self._draw_title_screen(p, w, h, cx, fonts, ms, gp, sys_s, next_tgt, next_d)
            _draw_brightness_veil(p, w, h, o.brightness_pct)
            p.end()
            return

        lean = o.gl.fast and o.gl.level < 2 and gp['mission_state'] == 'PLAYING'
        if lean:
            p.setRenderHint(QPainter.RenderHint.Antialiasing,False)
            p.setFont(fonts["mono"])
            p.setPen(QColor("#7bf1e1"))
            for x, text in ((14, f"{pos['speed_mps']:.1f} m/s"), (w-108, f"{pos['alt_m']:.1f} m")):
                box = QRectF(x,cy-14,94,28)
                p.fillRect(box,QColor(18,21,36,210))
                p.drawText(box,Qt.AlignmentFlag.AlignCenter,text)
        if not o.tel.get("TECHNICAL") and not lean and (float(pos["speed_mps"]) > 15.0 or gp.get("boost_active", False)):
            self._draw_speed_lines(p, w, h, cx, cy, o.anim_time, float(pos["speed_mps"]), bool(gp.get("boost_active", False)))
        self._draw_edge_frame(p, w, h, o.anim_time, hb, sys_s)
        self._draw_compass_bar(p, w, cx, wide, compact, fonts, hb, ms, gp, att, pos, next_tgt)
        self._draw_systems_panel(p, wide, fonts["mono"], sys_s, att, pos, m3d, gp)
        lines=o.tel.get("READOUT")
        if lines and gp["mission_state"]=="PLAYING":
            p.save()
            p.setFont(QFont("Consolas",9))
            width=max(208,max(p.fontMetrics().horizontalAdvance(v) for v in lines)+20)
            box=QRectF(12,101,width,14+len(lines)*17)
            draw_hud_panel(p,box,QColor(9,24,39,216),QColor(105,202,198,90),cut=7)
            for index,line in enumerate(lines):
                p.setPen(QColor("#ffc062" if "!" in line else "#7bf1e1" if index==0 else "#e0edf5"))
                p.drawText(22,120+index*17,line)
            p.restore()
        self._draw_radar(p, w, wide, compact, o.anim_time, world, ms, pos, float(att["yaw_deg"]) % 360.0)
        if not lean and w >= 760 and h >= 440:
            self._draw_flight_tapes(p, w, cy, fonts["mono"], pos, att)
        if o.tel.get("TECHNICAL") and w>=800 and h>=470:
            p.save()
            p.translate(cx,cy)
            p.setPen(QPen(QColor("#ffc35a"),2))
            p.drawLine(-21,0,-7,0)
            p.drawLine(7,0,21,0)
            p.rotate(-att["roll_deg"])
            offset=round(max(-65,min(65,-att["pitch_deg"]*2)))
            for sign in (-1,1):
                for color,size in (("#112336",4),("#c1fff3",2)):
                    p.setPen(QPen(QColor(color),size))
                    p.drawLine(sign*36,offset,sign*86,offset)
                    p.drawLine(sign*86,offset,sign*86,offset+6)
            p.restore()
        self._draw_center_and_target(p, w, h, cx, cy, fonts, att, pos, gp, o.gl.last_view, o.gl.last_proj, next_tgt, next_d)
        self._draw_bottom_controls(p, w, h, cx, compact, fonts, hb, pos, gp, world, m3d, att, next_tgt, next_d)
        if gp["mission_state"] in ("PAUSED", "VICTORY", "FAILED"):
            self._draw_modal(p, w, h, cx, cy, hb, sys_s, ms, gp)
        _draw_brightness_veil(p, w, h, o.brightness_pct)
        p.end()

    def _blit_hud(self):
        p=QPainter(self)
        p.drawImage(0,0,self.layer)
        p.end()

    def _draw_title_screen(self, p, w, h, cx, fonts, ms, gp, sys_s, next_tgt, next_d):
        o = self.owner
        en = (o.language == "en")
        # Soft twilight gradient scrim on left so typography pops clearly over live 3D sunset canyon
        vig = QLinearGradient(0, 0, w * 0.62, 0)
        vig.setColorAt(0.0, QColor(4,14,29,246))
        vig.setColorAt(0.55, QColor(6,17,33,186))
        vig.setColorAt(1.0, QColor(14, 15, 28, 0))
        p.fillRect(QRectF(0, 0, w * 0.66, h), vig)

        fade = QLinearGradient(0,h*.66,0,h)
        fade.setColorAt(0,QColor(5,14,27,0))
        fade.setColorAt(1,QColor(4,12,22,206))
        p.fillRect(QRectF(0,0,w,h),fade)
        # Chỉ giữ duy nhất nút icon Cài đặt ở góc phải trên (ẩn 100% TopBar & bộ đếm thừa)
        s_w = 112 if not en else 108
        btn_set = QRectF(w - s_w - 28, 22, s_w, 34)
        o._overlay_rects["btn_title_settings"] = btn_set
        draw_hud_panel(p, btn_set, QColor(6, 21, 37, 219), QColor(123, 241, 225, 130), cut=10.0)
        draw_vector_icon(p, "gear", QRectF(btn_set.left() + 10, btn_set.top() + 8, 18, 18), QColor("#7bf1e1"), stroke=1.7)
        p.setPen(QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(QRectF(btn_set.left() + 30, btn_set.top(), btn_set.width() - 36, 34),
                   Qt.AlignmentFlag.AlignCenter, "Settings" if en else "Cài đặt")

        hx0 = w*.068
        hy0 = h*.5-201
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        def label(x,y,width,height,caption,size,color,weight=QFont.Weight.DemiBold,spacing=0):
            font=QFont("Segoe UI")
            font.setPixelSize(int(size))
            font.setWeight(weight)
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing,spacing)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(QRectF(x,y,width,height),left,caption)
        draw_vector_icon(p,"drone",QRectF(hx0,24,32,32),QColor("#85f4e1"),stroke=1.9)
        label(hx0+46,22,460,36,"CODE UAV TO PASS    /    UAV STUDIO",13,"#eaeeff",spacing=2)
        p.fillRect(QRectF(hx0,hy0+16,36,3),QColor("#ffbe57"))
        label(hx0+50,hy0,460,34,"PYTHON FLIGHT SIMULATOR" if en else "MÔ PHỎNG BAY  /  PYTHON",14,"#94ffeb",spacing=2)
        size=min(64,w*.044)
        label(hx0-4,hy0+32,w*.72,130,"CODE UAV TO PASS",size,"#fff7e8",QFont.Weight.Black,-1)
        label(hx0,hy0+164,520,30,"Guided 6-step UAV mission & physics studio." if en else "Lộ trình 6 bước thiết kế, bay & phân tích UAV.",19,"#f8fafc",QFont.Weight.DemiBold)
        label(hx0,hy0+198,520,26,"Select Mission → Map → Weather → Build → Fly → Blackbox" if en else "Nhiệm vụ → Địa hình → Thời tiết → Xưởng 3D → Bay → Hộp đen",13,"#94ffeb",QFont.Weight.Normal)

        # Clean uncluttered dual-action hero CTA aligned with sequential Campaign flow
        btn_w = min(236, w * 0.22)
        btn_camp = QRectF(hx0, hy0 + 252, btn_w, 52)
        o._overlay_rects["btn_title_hangar"] = btn_camp
        draw_hud_panel(p, btn_camp, QColor("#fbbf24"), QColor("#fef08a"), cut=10.0, border_width=1.4)
        draw_vector_icon(p, "takeoff", QRectF(btn_camp.left() + 18, btn_camp.top() + 16, 20, 20), QColor("#0f172a"), stroke=2.0)
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Black))
        p.setPen(QColor("#0f172a"))
        p.drawText(QRectF(btn_camp.left() + 40, btn_camp.top(), btn_camp.width() - 48, 52),
                   Qt.AlignmentFlag.AlignCenter, "CAMPAIGN" if en else "CHIẾN DỊCH")

        btn_range = QRectF(hx0 + btn_w + 14, hy0 + 252, min(198, w * 0.19), 52)
        o._overlay_rects["btn_title_start"] = btn_range
        draw_hud_panel(p, btn_range, QColor(8, 25, 43, 214), QColor(123, 241, 225, 165), cut=10.0, border_width=1.2)
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        p.setPen(QColor("#e0f2fe"))
        p.drawText(btn_range, Qt.AlignmentFlag.AlignCenter, "Test Range" if en else "Bay thử nghiệm")

        # Subtle compact footer shortcuts (measured via QFontMetrics for exact centered dot spacing)
        foot_y = h - 72
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        fm_f = p.fontMetrics()
        p.setPen(QColor("#94a3b8"))
        prefix = "Quick open:" if en else "Lối tắt:"
        pw_pre = fm_f.horizontalAdvance(prefix) + 12
        p.drawText(QRectF(hx0, foot_y, pw_pre, 24), left, prefix)
        sx = hx0 + pw_pre
        for key, vi, english in (
            ("design", "Xưởng 3D", "3D Hangar"),
            ("python", "Python Lab", "Python Lab"),
            ("analysis", "Hộp đen", "Blackbox"),
        ):
            lbl_s = english if en else vi
            sw = fm_f.horizontalAdvance(lbl_s) + 6
            sr = QRectF(sx, foot_y, sw, 24)
            o._overlay_rects[key] = sr
            p.setPen(QColor("#7bf1e1"))
            p.drawText(sr, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lbl_s)
            sx += sw + 6
            if key != "analysis":
                p.setPen(QColor("#64748b"))
                p.drawText(QRectF(sx, foot_y, 12, 24), Qt.AlignmentFlag.AlignCenter, "•")
                sx += 18

        label(hx0, h - 42, 480, 26, "SIMULATION ONLY • 100% PYTHON" if en else "MÔ PHỎNG OFFLINE • 100% PYTHON", 11, "#64748b", spacing=1)
        # Bottom-right biome caption showing active auto sky
        env_t = ENV_PRESETS[o.env_idx % len(ENV_PRESETS)]
        p.setPen(QColor(253, 246, 227, 175))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRectF(w - 300, h - 62, 268, 16), Qt.AlignmentFlag.AlignRight,
                   "F1 Guide • F2 Devices • Ctrl+O Open • Ctrl+S Save" if en else "F1 Hướng dẫn • F2 Thiết bị • Ctrl+O Mở • Ctrl+S Lưu")
        p.setPen(QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        env_cap = env_t.get("label_en", env_t["label"]) if en else env_t["label"]
        p.drawText(QRectF(w - 300, h - 44, 268, 24), Qt.AlignmentFlag.AlignRight, env_cap)

    def _draw_speed_lines(self, p, w, h, cx, cy, anim_time, speed_mps, boost_active):
        intensity = min(1.0, max(0.0, (speed_mps - 15.0) / 14.0))
        if boost_active:
            intensity = max(intensity, 0.72)
        alpha = int(40 + 75 * intensity)
        col = QColor(56, 189, 248, alpha) if not boost_active else QColor(244, 114, 182, alpha)
        p.setPen(QPen(col, 1.4 if boost_active else 1.0))
        r_in = min(w, h) * 0.36
        r_out = max(w, h) * 0.62
        for i in range(16):
            ang = i * (math.tau / 16.0) + (anim_time * 0.35 if boost_active else 0.0)
            phase = (anim_time * (2.6 if boost_active else 1.4) + i * 0.27) % 1.0
            r0 = r_in + phase * 32.0
            r1 = min(r_out, r0 + 28.0 + 38.0 * intensity)
            p.drawLine(QPointF(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                       QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1))

    def _nearest_incomplete_target(self, world, ms, pos):
        targets = world.get("targets", [])
        if targets and any(t.get("action") == "VƯỢT CỔNG" for t in targets):
            ng = int(ms.get("next_gate_idx", 0))
            if 0 <= ng < len(targets) and targets[ng]["name"] not in ms["completed_targets"]:
                t = targets[ng]
                return t, math.hypot(t["x"] - pos["x_m"], t["y"] - pos["y_m"])
        best_t, best_d = None, 1e9
        for tgt in targets:
            if tgt["name"] not in ms["completed_targets"]:
                d = math.hypot(tgt["x"] - pos["x_m"], tgt["y"] - pos["y_m"])
                if d < best_d:
                    best_d, best_t = d, tgt
        return best_t, best_d

    def _draw_edge_frame(self, p, w, h, anim_time, hb, sys_s):
        if hb["in_nfz_warning"] or (sys_s["voltage_per_cell"] < 3.50 and hb["armed"]):
            pulse_a = int(110 + 100 * abs(math.sin(anim_time * 5.0)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(225, 29, 72, pulse_a), 3.0))
            p.drawRoundedRect(QRectF(6, 6, w - 12, h - 12), 12.0, 12.0)

    def _draw_compass_bar(self, p, w, cx, wide, compact, fonts, hb, ms, gp, att, pos, next_tgt):
        t_rem = gp["time_remaining_s"]
        mm, ss = int(t_rem) // 60, int(t_rem) % 60
        t_col = QColor("#f97066") if t_rem < 20.0 else (QColor("#fbbf24") if t_rem < 45.0 else QColor("#fdf6e3"))
        yaw_deg = float(att["yaw_deg"]) % 360.0
        glass_bg = QColor(6, 21, 37, 212)
        glass_border = QColor(123, 241, 225, 110)

        comp_w = min(296, max(190, w - (660 if wide else 460)))
        comp_x = cx - comp_w / 2.0
        comp_r = QRectF(comp_x, 10, comp_w, 44)
        draw_hud_panel(p, comp_r, glass_bg, glass_border, cut=10.0)

        p.save()
        p.setClipRect(QRectF(comp_x + 6, 11, comp_w - 12, 42))
        px_per_deg = comp_w / 100.0
        base_tick = int(math.floor((yaw_deg - 60.0) / 15.0)) * 15
        cardinals = {0: "N", 90: "E", 180: "S", 270: "W"}
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        for deg_raw in range(base_tick, int(yaw_deg + 75), 15):
            diff = ((deg_raw - yaw_deg + 540.0) % 360.0) - 180.0
            tx = cx + diff * px_per_deg
            d_mod = deg_raw % 360
            is_card = d_mod in cardinals
            p.setPen(QPen(QColor("#7bf1e1") if is_card else QColor("#94a3b8"), 1.3 if is_card else 1.0))
            p.drawLine(QPointF(tx, 14), QPointF(tx, 22 if is_card else 19))
            p.setPen(QColor("#7bf1e1") if is_card else QColor("#cbd5e1"))
            p.drawText(QRectF(tx - 16, 22, 32, 14), Qt.AlignmentFlag.AlignCenter, cardinals.get(d_mod, f"{d_mod:03d}"))

        if next_tgt:
            tgt_brg = math.degrees(math.atan2(next_tgt["x"] - pos["x_m"], -(next_tgt["y"] - pos["y_m"]))) % 360.0
            brg_diff = ((tgt_brg - yaw_deg + 540.0) % 360.0) - 180.0
            bx_t = max(comp_x + 12, min(comp_x + comp_w - 12, cx + brg_diff * px_per_deg))
            p.setBrush(QColor("#fbbf24"))
            p.setPen(QPen(QColor("#ffffff"), 1.0))
            p.drawPolygon(QPolygonF([QPointF(bx_t, 40), QPointF(bx_t + 5, 45), QPointF(bx_t, 50), QPointF(bx_t - 5, 45)]))
        p.restore()

        hdg_box = QRectF(cx - 26, 33, 52, 20)
        p.setBrush(QColor("#7bf1e1"))
        p.setPen(QPen(QColor("#ffffff"), 1.0))
        p.drawRoundedRect(hdg_box, 6.0, 6.0)
        p.setPen(QColor("#0f172a"))
        p.setFont(fonts["mono"])
        p.drawText(hdg_box, Qt.AlignmentFlag.AlignCenter, f"{int(round(yaw_deg)) % 360:03d}°")

        en_cb = (getattr(self.owner, "language", "vi") == "en")
        if self.owner.tel["WORLD_3D"].get("testing"):
            row=QRectF(cx-123,58,246,25)
            draw_hud_panel(p,row,glass_bg,glass_border)
            p.setFont(fonts["mono"])
            p.setPen(QColor("#9ffff0"))
            p.drawText(row,Qt.AlignmentFlag.AlignCenter,
                       f"TEST RANGE  {hb['mode']}  Z {pos['target_alt_m']:.1f} m" if en_cb
                       else f"BÃI THỬ   {hb['mode']}   Z đặt {pos['target_alt_m']:.1f} m")
            return
        if ms.get("return_home_required") and not self.owner.tel["WORLD_3D"].get("testing") and gp["mission_state"] == "PLAYING":
            home_xy = self.owner.tel["WORLD_3D"]["home"]
            dh = math.hypot(pos["x_m"] - home_xy[0], pos["y_m"] - home_xy[1])
            rb = QRectF(cx - 170, 58, 340, 26)
            draw_hud_panel(p, rb, QColor(120, 53, 15, 224), QColor("#fbbf24"), cut=8.0)
            p.setPen(QColor("#fef08a"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(rb, Qt.AlignmentFlag.AlignCenter,
                       f"Return to H ({dh:.0f}m) & land [L/H]!" if getattr(self.owner, "language", "vi") == "en"
                       else f"Xong mục tiêu! Bay về bãi H ({dh:.0f}m) & đáp [L/H]")
        elif int(gp.get("combo_count", 0)) >= 2:
            cb_r = QRectF(cx - 56, 57, 112, 18)
            draw_hud_panel(p, cb_r, QColor(88, 28, 135, 220), QColor("#f472b6"), cut=6.0)
            p.setPen(QColor("#fdf6e3"))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.drawText(cb_r, Qt.AlignmentFlag.AlignCenter, f"Combo x{int(gp['combo_count'])}")

        if compact:
            row = QRectF(cx-94,80 if int(gp.get("combo_count",0))>=2 else 58,188,24)
            draw_hud_panel(p,row,glass_bg,glass_border,cut=7)
            p.setFont(fonts["mono"])
            p.setPen(t_col)
            p.drawText(row,Qt.AlignmentFlag.AlignCenter,
                       f"{mm:02d}:{ss:02d}   {len(ms['completed_targets'])}/{ms['total_targets']}   {'SIM' if en_cb else 'MÔ PHỎNG'}")
            return
        tl_flank = QRectF(comp_x - 142, 10, 134, 44)
        draw_hud_panel(p, tl_flank, glass_bg, glass_border, cut=9.0)
        draw_vector_icon(p, "clock", QRectF(tl_flank.left() + 8, 15, 13, 13), t_col, stroke=1.5)
        p.setPen(t_col)
        p.setFont(fonts["num"])
        p.drawText(QRectF(tl_flank.left() + 24, 12, 54, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{mm:02d}:{ss:02d}")
        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(tl_flank.left() + 80, 12, 48, 13), Qt.AlignmentFlag.AlignRight, "Target" if getattr(self.owner, "language", "vi") == "en" else "Mục tiêu")
        p.setPen(QColor("#7bf1e1"))
        p.setFont(fonts["mono"])
        p.drawText(QRectF(tl_flank.left() + 80, 26, 48, 16), Qt.AlignmentFlag.AlignRight, f"{len(ms['completed_targets'])}/{ms['total_targets']}")
        for ti in range(max(1, ms["total_targets"])):
            p.setBrush(QColor("#7bf1e1") if ti < len(ms["completed_targets"]) else QColor("#334155"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(tl_flank.left() + 10 + ti * 18, 42, 14, 4), 1.5, 1.5)

        tr_flank = QRectF(comp_x + comp_w + 8, 10, 174, 44)
        m_col = QColor("#f97066") if hb["mode"] == "CRASHED" else (QColor("#7bf1e1") if hb["armed"] else QColor("#fbbf24"))
        draw_hud_panel(p, tr_flank, glass_bg, glass_border, cut=9.0)
        perf = self.owner.tel.get("PERFORMANCE") or {}
        en_hud = (getattr(self.owner, "language", "vi") == "en")
        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        wh_km = perf.get("wh_per_km")
        rmse_v = float(perf.get("alt_rmse_m", 0.0))
        p.drawText(QRectF(tr_flank.left() + 8, 11, 86, 13), Qt.AlignmentFlag.AlignLeft, "EFF (Wh/km)" if en_hud else "Hiệu suất")
        p.setPen(QColor("#7bf1e1"))
        p.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        p.drawText(QRectF(tr_flank.left() + 8, 25, 86, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{wh_km:.0f} • e{rmse_v:.1f}m" if wh_km is not None else f"— • e{rmse_v:.1f}m")
        p.setBrush(m_col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(tr_flank.left() + 98, 21), 3.2, 3.2)
        p.setPen(m_col)
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(QRectF(tr_flank.left() + 104, 13, 66, 15), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hb["mode"][:9])
        p.setPen(QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(tr_flank.left() + 98, 29, 72, 15), Qt.AlignmentFlag.AlignLeft,
                   f"{'HDG' if en_hud else 'Mũi'}: {hb['heading_mode']}")

    def _draw_systems_panel(self, p, wide, f_mono, sys_s, att, pos, m3d, gp=None):
        sys_w = 212 if wide else 190
        sys_r = QRectF(12, 10, sys_w, 86)
        draw_hud_panel(p, sys_r, QColor(6, 21, 37, 212), QColor(148, 163, 184, 62), cut=10.0)

        soc = sys_s["soc_pct"]
        bat_col = QColor("#f97066") if soc < 25 else (QColor("#fbbf24") if soc < 50 else QColor("#7bf1e1"))
        draw_vector_icon(p, "battery", QRectF(20, 17, 16, 14), bat_col, stroke=1.5)
        draw_segmented_bar(p, QRectF(40, 20, sys_w - 84, 7), soc / 100.0, bat_col, segments=10)
        p.setPen(bat_col)
        p.setFont(f_mono)
        p.drawText(QRectF(sys_r.right() - 42, 15, 34, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{soc:.0f}%")
        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Consolas", 8))
        p.drawText(QRectF(20, 34, sys_w - 28, 14), Qt.AlignmentFlag.AlignLeft,
                   f"{sys_s['voltage_v']:.1f}V ({sys_s['voltage_per_cell']:.2f}V/c) • {sys_s['current_a']:.0f}A")

        ptype = m3d["payload_type"]
        p_icon = "fire" if ptype == "sprayer" else ("medical" if ptype == "cargo" else "sar")
        draw_vector_icon(p, p_icon, QRectF(20, 52, 14, 14), QColor("#7bf1e1"), stroke=1.5)
        if ptype == "sprayer":
            sr = float(m3d["spray_ratio"])
            draw_segmented_bar(p, QRectF(40, 55, sys_w - 92, 6.5), sr, QColor("#7bf1e1"), segments=8)
            p.setPen(QColor("#7bf1e1"))
            p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
            p.drawText(QRectF(sys_r.right() - 48, 50, 40, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{int(sr * 100)}%")
        else:
            en_sys = (getattr(self.owner, "language", "vi") == "en")
            dropped = bool(m3d["cargo_dropped"])
            if ptype == "cargo":
                txt = ("Cargo dropped" if dropped else "Cargo • Drop <16 m") if en_sys else ("Đã thả hàng" if dropped else "Tiếp tế • Thả dưới 16 m")
            else:
                txt = f"{'Scan' if en_sys else 'Quét'} r={pos['scan_radius_m']:.0f}m"
            p.setPen((QColor("#7bf1e1") if dropped else QColor("#fbbf24")) if ptype == "cargo" else QColor("#7bf1e1"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(QRectF(39, 50, sys_w - 48, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)

        draw_signal_bars(p, QRectF(20, 72, 16, 12), sys_s["rssi_pct"], QColor("#7bf1e1"))
        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Consolas", 8))
        hull = float(sys_s.get("hull_hp", 100.0))
        h_col = QColor("#34d399") if hull >= 70 else (QColor("#fbbf24") if hull >= 35 else QColor("#f97066"))
        p.setPen(h_col)
        p.drawText(QRectF(40, 70, 56, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{'HP' if getattr(self.owner, 'language', 'vi') == 'en' else 'VỎ'} {hull:.0f}%")
        sens_d = (self.owner.tel or {}).get("SENSOR_SUITE") or {}
        gps_d = sens_d.get("gps") or {}
        if gps_d:
            p.setPen(QColor("#38bdf8"))
            p.drawText(QRectF(92, 70, 54, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"G{gps_d.get('sats', 0)}/{gps_d.get('hdop', 0):.1f}")
        p.setPen(QColor("#fdf6e3"))
        p.drawText(QRectF(sys_r.right() - 62, 70, 54, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"THR {att['throttle_pct']:.0f}%")

    def _draw_radar(self, p, w, wide, compact, anim_time, world, ms, pos, yaw_deg):
        o = self.owner
        mw, mh = (188, 141) if wide and w>=1150 else (146, 110)
        mx = w - mw - 12
        # Nút góc phải trên duy nhất (vì đã ẩn TopBar 100%): mở Cài đặt + Dừng chuyến bay
        en = (o.language == "en")
        set_r = QRectF(w - 118, 10, 106, 28)
        o._overlay_rects["btn_hud_settings"] = set_r
        draw_hud_panel(p, set_r, QColor(6, 21, 37, 224), QColor(123, 241, 225, 130), cut=8.0)
        draw_vector_icon(p, "gear", QRectF(set_r.left() + 8, set_r.top() + 6, 16, 16), QColor("#7bf1e1"), stroke=1.6)
        p.setPen(QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(set_r.left() + 26, set_r.top(), set_r.width() - 30, 28),
                   Qt.AlignmentFlag.AlignCenter, "Menu [Esc]" if en else "Cài đặt")
        my = 84 if compact else 44
        radar_r = QRectF(mx, my, mw, mh)
        draw_hud_panel(p, radar_r, QColor(18, 21, 36, 196), QColor(148, 163, 184, 62), cut=10.0)

        def map_pt(wx, wy):
            return QPointF(mx + (wx / 600.0) * mw, my + (wy / 450.0) * mh)

        p.save()
        p.setClipPath(chamfer_path(radar_r, 10.0))
        p.setPen(QPen(QColor(123, 241, 225, 36), 0.9))
        p.drawLine(QPointF(mx + mw * 0.5, my), QPointF(mx + mw * 0.5, my + mh))
        p.drawLine(QPointF(mx, my + mh * 0.5), QPointF(mx + mw, my + mh * 0.5))
        p.drawEllipse(QPointF(mx + mw * 0.5, my + mh * 0.5), mw * 0.25, mh * 0.25)

        for z in world.get("nfz_zones", []):
            rx = (z["r"] / 600.0) * mw
            p.setBrush(QColor(249, 112, 102, 48))
            p.setPen(QPen(QColor("#f97066"), 1.1))
            p.drawEllipse(map_pt(z["x"], z["y"]), rx, rx)
        for hill in world.get("hills", []):
            rx = (hill["r"] / 600.0) * mw
            p.setBrush(QColor(232, 129, 90, 56))
            p.setPen(QPen(QColor(232, 129, 90, 120), 0.8))
            p.drawEllipse(map_pt(hill["x"], hill["y"]), rx, rx)
        hp = map_pt(*world["home"])
        p.setBrush(QColor("#34d399"))
        p.setPen(QPen(QColor("#fdf6e3"), 1.0))
        p.drawRect(QRectF(hp.x() - 3.5, hp.y() - 3.5, 7, 7))
        for tgt in world.get("targets", []):
            tp = map_pt(tgt["x"], tgt["y"])
            done = tgt["name"] in ms["completed_targets"]
            p.setBrush(QColor("#7bf1e1") if done else QColor("#fbbf24"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(tp, 3.6, 3.6)
            if not done:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(251, 191, 36, 170), 1.1))
                pr = 6.2 + 1.4 * math.sin(anim_time * 4.0)
                p.drawEllipse(tp, pr, pr)

        p.translate(map_pt(pos["x_m"], pos["y_m"]))
        p.rotate(yaw_deg)
        p.setBrush(QColor(123, 241, 225, 58))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(0, 0), QPointF(-10, -24), QPointF(10, -24)]))
        p.setBrush(QColor("#7bf1e1"))
        p.setPen(QPen(QColor("#fdf6e3"), 1.1))
        p.drawPolygon(QPolygonF([QPointF(0, -6.5), QPointF(4.8, 5.0), QPointF(0, 2.2), QPointF(-4.8, 5.0)]))
        p.restore()

        env = ENV_PRESETS[self.owner.env_idx % len(ENV_PRESETS)]
        wind_vx = float(ms.get("wind_vx", 0.0))
        wind_vy = float(ms.get("wind_vy", 0.0))
        wind_spd = math.hypot(wind_vx, wind_vy)
        if wind_spd > 0.3:
            w_ang = math.degrees(math.atan2(wind_vx, -wind_vy))
            p.save()
            p.translate(mx + 15, my + 15)
            p.setBrush(QColor(18, 21, 36, 175))
            p.setPen(QPen(QColor(251, 191, 36, 130), 0.9))
            p.drawEllipse(QPointF(0, 0), 9.5, 9.5)
            p.rotate(w_ang)
            p.setPen(QPen(QColor("#fbbf24"), 1.6))
            p.drawLine(QPointF(0, 5.5), QPointF(0, -5.5))
            p.setBrush(QColor("#fbbf24"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([QPointF(0, -7.0), QPointF(3.5, -1.5), QPointF(-3.5, -1.5)]))
            p.restore()
        w_r = QRectF(mx, my + mh + 4, mw, 18)
        wp_r = WEATHER_PRESETS.get(self.owner.weather_id, WEATHER_PRESETS["clear"])
        map_r = MAPS.get(world.get("map_id", "pine_valley"), MAPS["pine_valley"])
        draw_hud_panel(p, w_r, QColor(18, 21, 36, 192), QColor(123, 241, 225, 95), cut=6.0)
        p.setPen(QColor(wp_r["accent"]) if self.owner.weather_id != "clear" else QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        wp_name = wp_r.get("label_en", wp_r["label"]) if en else wp_r["label"]
        p.drawText(w_r, Qt.AlignmentFlag.AlignCenter, f"{'Wind' if en else 'Gió'} {wind_spd:.1f}m/s • {wp_name}")
        m_r = QRectF(mx, my + mh + 25, mw, 16)
        draw_hud_panel(p, m_r, QColor(18, 21, 36, 180), QColor(123, 241, 225, 70), cut=5.0)
        p.setPen(QColor("#cbd5e1"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        from i18n import map_text
        m_lbl_r, _, _ = map_text("en" if en else "vi", world.get("map_id", "pine_valley"), (map_r["label"], map_r["badge"], map_r["desc"]))
        map_cap = ("Test Range (10 m)" if en else "Bãi thử nghiệm (10 m)") if world.get("testing") else m_lbl_r
        p.drawText(m_r, Qt.AlignmentFlag.AlignCenter, f"{map_cap} • {'Drag to steer' if en else 'Kéo chuột xoay'}")

    def _draw_vertical_tape(self, p, rect, cy, val, step, span_lo, span_hi, px_per_unit, left_side, unit_fmt, hdr_text, f_mono, bug_val=None):
        p.setBrush(QColor(18, 21, 36, 178))
        p.setPen(QPen(QColor(123, 241, 225, 95), 1.0))
        p.drawRoundedRect(rect, 8.0, 8.0)
        p.save()
        p.setClipRect(rect)
        v_min = max(0, int(math.floor((val - span_lo) / step)) * step)
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        for tick_v in range(v_min, int(val + span_hi), step):
            yy = cy - (tick_v - val) * px_per_unit
            p.setPen(QPen(QColor(148, 163, 184, 120), 1.0))
            if left_side:
                p.drawLine(QPointF(rect.right() - 10, yy), QPointF(rect.right(), yy))
                t_rect = QRectF(rect.left() + 3, yy - 7, 36, 14)
                align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            else:
                p.drawLine(QPointF(rect.left(), yy), QPointF(rect.left() + 10, yy))
                t_rect = QRectF(rect.left() + 13, yy - 7, 38, 14)
                align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            p.setPen(QColor("#d8d5e5"))
            p.drawText(t_rect, align, unit_fmt.format(tick_v))
        if bug_val is not None and not left_side:
            ty_bug = cy - (bug_val - val) * px_per_unit
            p.setBrush(QColor("#7bf1e1"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPolygon(QPolygonF([QPointF(rect.left(), ty_bug), QPointF(rect.left() + 7, ty_bug - 5), QPointF(rect.left() + 7, ty_bug + 5)]))
        p.restore()

        box_x = rect.left() - 2 if left_side else rect.left() + 4
        box_r = QRectF(box_x, cy - 12, 54, 24)
        p.setBrush(QColor("#7bf1e1"))
        p.setPen(QPen(QColor("#fdf6e3"), 1.2))
        p.drawRoundedRect(box_r, 6.0, 6.0)
        p.setPen(QColor("#0f172a"))
        p.setFont(f_mono)
        p.drawText(box_r, Qt.AlignmentFlag.AlignCenter, f"{val:.1f}")

        hdr_r = QRectF(rect.left(), rect.top() - 20, rect.width(), 16)
        draw_hud_panel(p, hdr_r, QColor(18, 21, 36, 192), QColor(123, 241, 225, 95), cut=5.0)
        p.setPen(QColor("#7bf1e1"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(hdr_r, Qt.AlignmentFlag.AlignCenter, hdr_text)

    def _draw_flight_tapes(self, p, w, cy, f_mono, pos, att):
        en_t = (getattr(self.owner, "language", "vi") == "en")
        tape_h = 176.0
        ty0 = cy - tape_h * 0.5
        self._draw_vertical_tape(p, QRectF(14, ty0, 56, tape_h), cy, float(pos["speed_mps"]), 2, 8.0, 10, 12.0, True, "{}", "SPD m/s" if en_t else "Tốc m/s", f_mono)
        att_r = QRectF(12, ty0 + tape_h + 4, 70, 18)
        draw_hud_panel(p, att_r, QColor(18, 21, 36, 192), QColor(123, 241, 225, 95), cut=5.0)
        p.setPen(QColor("#7bf1e1"))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(att_r, Qt.AlignmentFlag.AlignCenter, f"P{-att['pitch_deg']:+.0f}° R{att['roll_deg']:+.0f}°")

        self._draw_vertical_tape(p, QRectF(w - 70, ty0, 56, tape_h), cy, float(pos["alt_m"]), 5, 16.0, 22, 6.0, False, "{}m", "ALT (m)" if en_t else "Cao (m)", f_mono, float(pos["target_alt_m"]))
        vs_r = QRectF(w - 76, ty0 + tape_h + 4, 68, 18)
        draw_hud_panel(p, vs_r, QColor(18, 21, 36, 192), QColor(123, 241, 225, 95), cut=5.0)
        p.setPen(QColor("#7bf1e1"))
        p.setFont(QFont("Consolas", 8, QFont.Weight.Bold))
        p.drawText(vs_r, Qt.AlignmentFlag.AlignCenter, f"V/S {pos['vz_mps']:+.1f}")

    def _draw_center_and_target(self, p, w, h, cx, cy, fonts, att, pos, gp, view, proj, next_tgt, next_d):
        o = self.owner
        cam_code = o.CAM_MODES[o.cam_idx][0]
        if cam_code == "TOWER":
            mark = (proj * view).map(QVector3D(pos["x_m"], max(0.78, pos["alt_m"]), pos["y_m"]))
            point = QPointF((1 + mark.x()) * cx, (1 - mark.y()) * cy)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#151728"), 4))
            p.drawEllipse(point, 16.0, 16.0)
            p.setPen(QPen(QColor("#7bf1e1"), 1.6))
            p.drawEllipse(point, 16.0, 16.0)
            p.setFont(fonts["mono"])
            p.drawText(point + QPointF(21, -10), f"DRONE {pos['alt_m']:.0f}m")
        elif cam_code == "FPV":
            roll_deg, pitch_deg = float(att["roll_deg"]), float(att["pitch_deg"])
            p.save()
            p.setClipRect(QRectF(cx - 140, cy - 110, 280, 220))
            p.translate(cx, cy)
            p.rotate(-roll_deg)
            for p_step in (-15, -10, -5, 0, 5, 10, 15):
                yy = (p_step - pitch_deg) * 4.5
                half_w = 56.0 if p_step == 0 else 28.0
                pen = QPen(QColor(123, 241, 225, 200 if p_step == 0 else 140), 1.5 if p_step == 0 else 1.1)
                if p_step > 0:
                    pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(-half_w, yy), QPointF(-12.0, yy))
                p.drawLine(QPointF(12.0, yy), QPointF(half_w, yy))
            p.restore()
            p.setPen(QPen(QColor("#7bf1e1"), 1.8))
            p.drawPolyline(QPolygonF([QPointF(cx - 16, cy), QPointF(cx - 6, cy), QPointF(cx, cy + 6), QPointF(cx + 6, cy), QPointF(cx + 16, cy)]))
            p.setPen(QPen(QColor(123, 241, 225, 130), 1.2))
            p.drawArc(QRectF(cx - 72, cy - 72, 144, 144), 45 * 16, 90 * 16)

        if not (next_tgt and gp["mission_state"] in ("READY", "PLAYING")):
            return
        clip = (proj * view).map(QVector3D(next_tgt["x"], 4.0, next_tgt["y"]))
        in_front = clip.z() < 1.0
        sx, sy = (clip.x() * 0.5 + 0.5) * w, (0.5 - clip.y() * 0.5) * h
        from i18n import action_display, target_display
        lang_t = "en" if getattr(o, "language", "vi") == "en" else "vi"
        if in_front and 60 <= sx <= w - 60 and 80 <= sy <= h - 100:
            if abs(sx - cx) < 140 and abs(sy - cy) < 155 and o.cam_idx in (0, 1):
                sy = cy - 92
            tag_r = QRectF(sx - 72, sy - 34, 144, 22)
            draw_hud_panel(p, tag_r, QColor(6, 21, 37, 224), QColor("#fbbf24"), cut=7.0)
            p.setPen(QColor("#fdf6e3"))
            p.setFont(fonts["xs"])
            p.drawText(tag_r, Qt.AlignmentFlag.AlignCenter, f"{action_display(lang_t, next_tgt['action'])} • {next_d:.0f}m")
        else:
            ang = math.atan2(sy - cy, sx - cx) + (0.0 if in_front else math.pi)
            ir = min(w, h) * 0.34
            ax = max(92, min(w - 92, cx + math.cos(ang) * ir))
            ay = max(112, min(h - 135, cy + math.sin(ang) * ir))
            p.save()
            p.translate(ax, ay)
            p.rotate(math.degrees(ang))
            p.setBrush(QColor("#fbbf24"))
            p.setPen(QPen(QColor("#fdf6e3"), 1.0))
            p.drawPolygon(QPolygonF([QPointF(12, 0), QPointF(-8, -7), QPointF(-5, 0), QPointF(-8, 7)]))
            p.restore()
            tag_r = QRectF(ax - 74, ay + 14, 148, 21)
            draw_hud_panel(p, tag_r, QColor(6, 21, 37, 224), QColor("#fbbf24"), cut=7.0)
            p.setPen(QColor("#fdf6e3"))
            p.setFont(fonts["xs"])
            p.drawText(tag_r, Qt.AlignmentFlag.AlignCenter, f"{target_display(lang_t, next_tgt['name'])} • {next_d:.0f}m")

    def _draw_bottom_controls(self, p, w, h, cx, compact, fonts, hb, pos, gp, world, m3d, att, next_tgt, next_d):
        o = self.owner
        dist_home = math.hypot(pos["x_m"] - world["home"][0], pos["y_m"] - world["home"][1])
        mstate = gp["mission_state"]
        ptype = m3d["payload_type"]

        en_b = (getattr(o, "language", "vi") == "en")
        if mstate in ("READY", "PLAYING") and o.toast_timer > 0.0 and o.toast_text:
            tw = min(460, w - 260) if compact else 460
            has_ret_banner = bool((o.tel or {}).get("MISSION_STATUS", {}).get("return_home_required"))
            ty = (92 if not compact else 102) if has_ret_banner else (79 if not compact else 90)
            tr = QRectF(cx - tw / 2.0, ty, tw, 26)
            draw_hud_panel(p, tr, QColor(18, 21, 36, 216), QColor("#7bf1e1"), cut=8.0)
            p.setPen(QColor("#fdf6e3"))
            p.setFont(fonts["sm"])
            p.drawText(tr, Qt.AlignmentFlag.AlignCenter, o.toast_text)
        elif not hb["armed"] and mstate == "READY":
            btn_rect = QRectF(cx - 148, h - 84, 296, 36)
            o._overlay_rects["btn_takeoff"] = btn_rect
            draw_hud_panel(p, btn_rect, QColor("#7bf1e1"), QColor("#fdf6e3"), cut=10.0)
            draw_vector_icon(p, "takeoff", QRectF(btn_rect.left() + 14, btn_rect.top() + 9, 18, 18), QColor("#0f172a"), stroke=1.8)
            p.setPen(QColor("#0f172a"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(QRectF(btn_rect.left() + 34, btn_rect.top(), btn_rect.width() - 40, 36),
                       Qt.AlignmentFlag.AlignCenter, "Press [T] or Click to Takeoff" if en_b else "Nhấn [T] hoặc Bấm để Cất cánh")
        elif next_tgt and next_d <= 48.0 and hb["armed"] and hb["mode"] in ("POS_HOLD", "STABILIZE"):
            hint = ""
            if ptype == "cargo" and next_tgt["action"] == "THẢ HÀNG" and not m3d["cargo_dropped"]:
                hint = "Descend <16m (Shift) & press [F] to drop cargo" if en_b else "Hạ độ cao <16m (Shift) & nhấn [F] để thả kiện hàng y tế"
            elif ptype == "sprayer":
                hint = "Descend <15m (Shift) & press [F] to spray water" if en_b else "Hạ <15m (Shift) & nhấn [F] để phun nước dập lửa"
            elif next_tgt["action"] == "VƯỢT CỔNG":
                gate_a = float(next_tgt.get("alt", 20.0))
                hint = f"Fly through glowing gate ({gate_a:.0f}m) • Align center" if en_b else f"Lao qua vòng sáng ({gate_a:.0f}m) • Giữ hướng qua tâm cổng"
            elif next_tgt["action"] == "QUAY 4K":
                hint = "Hold 25-45m alt & press [F] to film 4K target" if en_b else "Giữ độ cao 25-45m & nhấn [F] để ghi hình 4K mục tiêu"
            if hint:
                hr = QRectF(cx - 205, h - 90, 410, 26)
                draw_hud_panel(p, hr, QColor(18, 21, 36, 212), QColor("#fbbf24"), cut=8.0)
                p.setPen(QColor("#fde68a"))
                p.setFont(fonts["sm"])
                p.drawText(hr, Qt.AlignmentFlag.AlignCenter, hint)
        elif hb["armed"] and hb["mode"] in ("POS_HOLD", "STABILIZE") and 0.5 < pos["alt_m"] < 10.2 and dist_home > 18.0:
            hr = QRectF(cx - 175, h - 90, 350, 26)
            draw_hud_panel(p, hr, QColor(18, 21, 36, 212), QColor("#fbbf24"), cut=8.0)
            p.setPen(QColor("#fde68a"))
            p.setFont(fonts["sm"])
            p.drawText(hr, Qt.AlignmentFlag.AlignCenter, "Low altitude (<10m) — watch trees below" if en_b else "Bay thấp (<10m) — chú ý tán cây bên dưới")

        # Bottom-center Camera Mode Dock
        dock_w = min(580, max(320, w - 248))
        cw_btn = (dock_w - 16.0) / 5.0
        cam_x = cx - dock_w / 2.0
        # Preserve native device pixels and hit boxes when reusing the control strip.
        dpr = self.devicePixelRatioF()
        key = (w, h, dpr, o.cam_idx, o.language, tuple(att["sticks"].items()), p.renderHints())
        top = max(0, h-132)
        if getattr(self, "_controls_key", None) != key:
            strip = QImage(math.ceil(w*dpr), math.ceil((h-top)*dpr), QImage.Format.Format_ARGB32_Premultiplied)
            strip.setDevicePixelRatio(dpr)
            strip.fill(Qt.GlobalColor.transparent)
            q = QPainter(strip)
            q.setRenderHints(p.renderHints())
            q.translate(0,-top)
            try:
                self._paint_controls(q,w,h,cam_x,cw_btn,att)
            finally:
                q.end()
            self._controls = strip
            self._control_hits = {k:v for k,v in o._overlay_rects.items()
                                  if k.startswith(("cam_", "stick_"))}
            self._controls_key = key
        o._overlay_rects.update(self._control_hits)
        p.drawImage(0,top,self._controls)

    def _paint_controls(self,p,w,h,cam_x,cw_btn,att):
        o = self.owner
        for i, (_, label) in enumerate(o.CAM_MODES):
            rect = QRectF(cam_x + i * (cw_btn + 4.0), h - 42, cw_btn, 30)
            o._overlay_rects[f"cam_{i}"] = rect
            active = (i == o.cam_idx)
            draw_hud_panel(p, rect, QColor("#7bf1e1") if active else QColor(18, 21, 36, 192),
                           QColor("#7bf1e1") if active else QColor(123, 241, 225, 95), cut=7.0)
            p.setPen(QColor("#0f172a") if active else QColor("#fdf6e3"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold if active else QFont.Weight.DemiBold))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

        # Dual Precision Gimbal RC Sticks (Twilight Translucent Glass)
        sticks, s_sz = att["sticks"], 88
        l_rect = QRectF(14, h - s_sz - 12, s_sz, s_sz)
        r_rect = QRectF(w - s_sz - 14, h - s_sz - 12, s_sz, s_sz)
        o._overlay_rects["stick_left"], o._overlay_rects["stick_right"] = l_rect, r_rect

        en_c = (getattr(o, "language", "vi") == "en")
        for idx_s, (rect, x_val, y_val, title) in enumerate((
            (l_rect, sticks["yaw"], sticks["thr"], "Thr / Yaw • Space/Q/E" if en_c else "Ga / Xoay • Space/Q/E"),
            (r_rect, sticks["roll"], sticks["pitch"], "Move • WASD/Arrows" if en_c else "Bay ngang • WASD/↑↓←→"),
        )):
            p.setBrush(QColor(18, 21, 36, 190))
            p.setPen(QPen(QColor(123, 241, 225, 115), 1.6))
            p.drawEllipse(rect)
            p.setPen(QPen(QColor(123, 241, 225, 55), 1.0))
            p.drawEllipse(rect.adjusted(3, 3, -3, -3))
            p.setPen(QPen(QColor(148, 163, 184, 70), 1.0, Qt.PenStyle.DashLine))
            p.drawEllipse(rect.center(), s_sz * 0.25, s_sz * 0.25)
            p.setPen(QPen(QColor(148, 163, 184, 80), 1.0))
            p.drawLine(QPointF(rect.left() + 8, rect.center().y()), QPointF(rect.right() - 8, rect.center().y()))
            p.drawLine(QPointF(rect.center().x(), rect.top() + 8), QPointF(rect.center().x(), rect.bottom() - 8))

            knob = QPointF(rect.center().x() + x_val * (s_sz * 0.34), rect.center().y() - y_val * (s_sz * 0.34))
            p.setPen(QPen(QColor("#7bf1e1"), 2.0))
            p.drawLine(rect.center(), knob)
            p.setBrush(QColor("#7bf1e1"))
            p.setPen(QPen(QColor("#fdf6e3"), 1.6))
            p.drawEllipse(knob, 10.5, 10.5)
            p.setBrush(QColor("#0f172a"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(knob, 3.2, 3.2)

            caption = QRectF(12 if idx_s == 0 else w - 164, rect.top() - 24, 152, 20)
            draw_hud_panel(p, caption, QColor(18, 21, 36, 190), QColor(123, 241, 225, 95), cut=6.0)
            p.setPen(QColor("#d8d5e5"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(caption, Qt.AlignmentFlag.AlignCenter, title)

    def _draw_modal(self, p, w, h, cx, cy, hb, sys_s, ms, gp):
        o = self.owner
        en_m = (getattr(o, "language", "vi") == "en")
        mstate = gp["mission_state"]
        p.fillRect(0, 0, w, h, QColor(16, 18, 32, 182))
        mw_box, mh_box = min(464, w - 36), 300
        mx_b, my_b = cx - mw_box / 2.0, cy - mh_box / 2.0
        modal_r = QRectF(mx_b, my_b, mw_box, mh_box)
        border_c = QColor("#7bf1e1") if mstate in ("VICTORY", "PAUSED") else QColor("#f97066")
        draw_hud_panel(p, modal_r, QColor(24, 27, 46, 244), border_c, cut=16.0, border_width=1.6)

        emblem_r = QRectF(cx - 26, my_b + 18, 52, 52)
        p.setBrush(QColor(border_c.red(), border_c.green(), border_c.blue(), 34))
        p.setPen(QPen(border_c, 1.8))
        p.drawEllipse(emblem_r)
        if mstate == "VICTORY":
            p.setPen(QColor("#fbbf24"))
            p.setFont(QFont("Consolas", 22, QFont.Weight.Bold))
            p.drawText(emblem_r, Qt.AlignmentFlag.AlignCenter, str(gp["grade"]))
            title_txt = f"Mission Complete! • Grade {gp['grade']}" if en_m else f"Hoàn thành nhiệm vụ! • Hạng {gp['grade']}"
            sub_txt = "All targets cleared and UAV landed safely at home." if en_m else "Drone đã hoàn tất toàn bộ mục tiêu và hạ cánh an toàn."
        elif mstate == "PAUSED":
            draw_vector_icon(p, "pause", emblem_r.adjusted(10, 10, -10, -10), border_c, stroke=2.0)
            title_txt = "Flight Paused" if en_m else "Tạm dừng chuyến bay"
            sub_txt = "Press [Esc] or Resume to continue flying." if en_m else "Nhấn [Esc] hoặc chọn Tiếp tục để điều khiển."
        else:
            draw_vector_icon(p, "alert", emblem_r.adjusted(10, 10, -10, -10), border_c, stroke=2.0)
            title_txt = "Flight Terminated" if en_m else "Chuyến bay tạm ngưng"
            from i18n import log_display
            raw_fail = gp.get("fail_reason") or hb.get("crashed_reason") or ("UAV incident occurred!" if en_m else "Drone gặp sự cố!")
            sub_txt = log_display("en" if en_m else "vi", raw_fail)

        p.setPen(QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        p.drawText(QRectF(mx_b + 16, my_b + 78, mw_box - 32, 26), Qt.AlignmentFlag.AlignCenter, title_txt)
        p.setPen(QColor("#d8d5e5"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(QRectF(mx_b + 24, my_b + 108, mw_box - 48, 38),
                   Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, sub_txt)

        strip_r = QRectF(mx_b + 24, my_b + 154, mw_box - 48, 54)
        draw_hud_panel(p, strip_r, QColor(18, 21, 36, 220), QColor(123, 241, 225, 80), cut=8.0)
        from i18n import landing_quality_display
        perf_m = (o.tel or {}).get("PERFORMANCE") or {}
        lq = landing_quality_display("en" if en_m else "vi", perf_m.get("landing_quality") or "")
        td_v = float(perf_m.get("touchdown_vs_mps", 0.0))
        stats = [
            ("Wh/km" if en_m else "Hiệu suất", energy_label(perf_m), QColor("#7bf1e1")),
            ("Landing" if en_m else "Đáp cánh", f"{lq} ({td_v:.1f}m/s)" if lq else f"{'HP' if en_m else 'Vỏ'} {perf_m.get('hull_hp', 100):.0f}%", QColor("#34d399")),
            ("Hull / SOC" if en_m else "Vỏ / Pin", f"{perf_m.get('hull_hp', 100):.0f}% / {sys_s['soc_pct']:.0f}%", QColor("#fbbf24")),
        ]
        sw = strip_r.width() / 3.0
        for idx_st, (slbl, sval, scol) in enumerate(stats):
            sr_i = QRectF(strip_r.left() + idx_st * sw, strip_r.top() + 6, sw, 42)
            p.setPen(QColor("#9a97b2"))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(QRectF(sr_i.left(), sr_i.top(), sw, 14), Qt.AlignmentFlag.AlignCenter, slbl)
            p.setPen(scol)
            p.setFont(QFont("Consolas", 13, QFont.Weight.Bold))
            p.drawText(QRectF(sr_i.left(), sr_i.top() + 16, sw, 24), Qt.AlignmentFlag.AlignCenter, sval)

        by, bw = my_b + mh_box - 60, (mw_box - 64) / 2.0
        r_left, r_right = QRectF(mx_b + 24, by, bw, 38), QRectF(mx_b + 40 + bw, by, bw, 38)
        if mstate == "PAUSED":
            o._overlay_rects["btn_resume"], o._overlay_rects["btn_retry"] = r_left, r_right
            self._draw_modal_btn(p, r_left, "Resume [Esc]" if en_m else "Tiếp tục [Esc]", QColor("#7bf1e1"), QColor("#0f172a"))
            self._draw_modal_btn(p, r_right, "Restart [R]" if en_m else "Bay lại [R]", QColor("#272b45"), QColor("#fdf6e3"))
        else:
            o._overlay_rects["btn_retry"], o._overlay_rects["btn_blackbox"] = r_left, r_right
            self._draw_modal_btn(p, r_left, "Fly Again [R]" if en_m else "Chơi lại [R]",
                                 QColor("#7bf1e1" if mstate == "VICTORY" else "#f97066"),
                                 QColor("#0f172a" if mstate == "VICTORY" else "#ffffff"))
            self._draw_modal_btn(p, r_right, "Open Blackbox" if en_m else "Xem Hộp Đen", QColor("#272b45"), QColor("#fdf6e3"))

    def _draw_modal_btn(self, p, rect, text, bg_col, fg_col=None):
        draw_hud_panel(p, rect, bg_col, QColor(123, 241, 225, 110), cut=8.0)
        p.setPen(fg_col or QColor("#fdf6e3"))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)



class _RasterHud(_HudPainting):
    """Worker-private QImage painter. No widgets, pixmaps or GL calls."""
    def __init__(self,widget):
        self._fonts_wide={k:QFont(v) for k,v in widget._fonts_wide.items()}
        self._fonts_narrow={k:QFont(v) for k,v in widget._fonts_narrow.items()}

    def width(self): return self.dimensions[0]
    def height(self): return self.dimensions[1]
    def devicePixelRatioF(self): return self.dimensions[2]

    def render(self,snapshot,key,previous):
        from hud_texture import changed_regions
        start=perf_counter()
        self.dimensions=key[:3]
        self.owner=snapshot
        # Alternate two private buffers. Never clear or detach the image still
        # held by the renderer as the reference for incremental uploads.
        if getattr(self,"_layer_size",None)!=self.dimensions:
            w,h,dpr=self.dimensions
            self._buffers=[]
            for _ in range(2):
                image=QImage(round(w*dpr),round(h*dpr),QImage.Format.Format_ARGB32_Premultiplied)
                image.setDevicePixelRatio(dpr)
                self._buffers.append(image)
            self._layer_size=self.dimensions
            self._diff=None
        self.layer=self._buffers[int(previous is self._buffers[0])]
        self._render_overlay(True)
        frame=self.layer
        if self._diff is None:
            self._diff=np.empty((frame.height(),frame.width()),dtype=np.bool_)
        regions=changed_regions(frame,previous,scratch=self._diff)
        return frame,snapshot._overlay_rects,key,perf_counter()-start,previous,regions


class _FlightHudOverlay(QWidget,_HudPainting):
    """Lớp HUD Game QPainter trong suốt phủ trên FlightCanvasGL, xử lý nút & cần RC ảo."""

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._fonts_wide = {
            "num": QFont("Consolas", 13, QFont.Weight.Bold),
            "mono": QFont("Consolas", 9, QFont.Weight.Bold),
            "sm": QFont("Segoe UI", 9, QFont.Weight.DemiBold),
            "xs": QFont("Segoe UI", 8, QFont.Weight.DemiBold),
        }
        self._fonts_narrow = {
            "num": QFont("Consolas", 11, QFont.Weight.Bold),
            "mono": QFont("Consolas", 9, QFont.Weight.Bold),
            "sm": QFont("Segoe UI", 9, QFont.Weight.DemiBold),
            "xs": QFont("Segoe UI", 8, QFont.Weight.DemiBold),
        }
        for d in (self._fonts_wide, self._fonts_narrow):
            d["num"].setStyleHint(QFont.StyleHint.Monospace)
            d["mono"].setStyleHint(QFont.StyleHint.Monospace)

    def _stick_hit(self, pt):
        for key in ("stick_left", "stick_right"):
            r = self.owner._overlay_rects.get(key)
            if r and r.contains(pt):
                return key
        return None

    def _update_virtual_stick(self, which, pt):
        o = self.owner
        r = o._overlay_rects.get(which)
        if not r:
            return
        cx, cy = r.center().x(), r.center().y()
        rad = max(1.0, r.width() * 0.42)
        dx = max(-1.0, min(1.0, (pt.x() - cx) / rad))
        dy = max(-1.0, min(1.0, (cy - pt.y()) / rad))
        if which == "stick_left":
            o._mouse_sticks[2] = dy
            o._mouse_sticks[3] = dx
        else:
            o._mouse_sticks[0] = dy
            o._mouse_sticks[1] = dx
        o.sticksChanged.emit(*o._mouse_sticks)

    def mousePressEvent(self, ev):
        o = self.owner
        o.setFocus()
        pt = ev.position()
        if ev.button() == Qt.MouseButton.LeftButton:
            for name, action in (
                ("design",lambda:o.studioRequested.emit("design")),
                ("python",lambda:o.studioRequested.emit("python")),
                ("analysis",lambda:o.studioRequested.emit("analysis")),
                ("btn_title_start", o.titleStartRequested.emit),
                ("btn_title_hangar", o.titleHangarRequested.emit),
                ("btn_title_settings", o.settingsRequested.emit),
                ("btn_hud_settings", o.settingsRequested.emit),
                ("btn_hud_pause", o.resumeRequested.emit),
                ("btn_hud_sound", o.soundToggleRequested.emit),
                ("btn_retry", o.retryRequested.emit),
                ("btn_resume", o.resumeRequested.emit),
                ("btn_blackbox", o.blackboxRequested.emit),
                ("btn_takeoff", lambda: o.commandRequested.emit("QUICK_TAKEOFF")),
            ):
                r = o._overlay_rects.get(name)
                if r and r.contains(pt):
                    action()
                    return
            if getattr(o, "show_title_screen", False):
                return
            for i in range(5):
                r = o._overlay_rects.get(f"cam_{i}")
                if r and r.contains(pt):
                    o.cycle_camera(i)
                    return

            hit = self._stick_hit(pt)
            if hit:
                o._stick_drag = hit
                self._update_virtual_stick(hit, pt)
                return

            o.gl.handle_orbit_press(ev)

    def mouseMoveEvent(self, ev):
        o = self.owner
        pt = ev.position()
        if o._stick_drag:
            self._update_virtual_stick(o._stick_drag, pt)
            return
        o.gl.handle_orbit_move(ev)

    def mouseReleaseEvent(self, ev):
        o = self.owner
        if o._stick_drag:
            o.release_sticks()
        o.gl.handle_orbit_release()

    def wheelEvent(self, ev):
        self.owner.gl.handle_wheel(ev)

    on_gpu = False
    instruments_due = True

    def refresh_layer(self):
        # Render to a transparent raster layer on the GUI event loop only.
        # Scene repaint requests reuse it without regenerating instruments.
        if self.isVisible() and self.owner.tel and self._cached_flight():
            # Consume this request on the next scene update. Avoid a separate
            # fullscreen composition for a timer tick between two scene frames.
            self.instruments_due = True

    def _cached_flight(self):
        o=self.owner
        return (o.gl.fast and not o.show_title_screen and (not o._stick_drag or o.gl is o._direct)
                and o.tel["GAMEPLAY"]["mission_state"]=="PLAYING")

    def paintEvent(self,event):
        if self.owner.tel is None:
            return
        if self._cached_flight():
            if self.on_gpu or self.owner.gl is self.owner._direct:
                return
            if getattr(self,"instruments_due",False) or getattr(self,"layer_key",None)!=self._key():
                self._render_overlay(True)
                self.instruments_due = False
                if self.owner.gl.native_fullscreen:
                    self.owner.hud_clock.start(85)
            self._blit_hud()
        else:
            self._render_overlay(False)

class FlightGLWidget(QWidget):
    """Không gian bay 3D phần cứng + 5 góc camera + Trauma Shake + CODE UAV TO PASS HUD."""

    sticksChanged = pyqtSignal(float, float, float, float)
    yawSteered = pyqtSignal(float)
    retryRequested = pyqtSignal()
    resumeRequested = pyqtSignal()
    blackboxRequested = pyqtSignal()
    commandRequested = pyqtSignal(str)
    titleStartRequested = pyqtSignal()
    studioRequested = pyqtSignal(str)
    titleHangarRequested = pyqtSignal()
    settingsRequested = pyqtSignal()
    soundToggleRequested = pyqtSignal()

    CAM_MODES = [
        ("CHASE", "[1] Chase"),
        ("ORBIT", "[2] Orbit"),
        ("FPV", "[3] FPV"),
        ("BELLY", "[4] Gimbal"),
        ("TOWER", "[5] Tower"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tel = None
        self.frame_dt = .016
        self.cam_idx = 0
        self.env_idx = 0
        self.weather_id = "clear"
        self.brightness_pct = 100
        self.language = "vi"
        self.orbit_yaw = 35.0
        self.orbit_pitch = 26.0
        self.orbit_dist = 18.0
        self.prop_angle = 0.0
        self.anim_time = 0.0
        self.trauma = 0.0
        self.toast_text = ""
        self.toast_timer = 0.0
        self.show_title_screen = False
        self.sound_enabled = True
        self._bounce_fx_timer = 0.0
        self._bounce_fx_pos = (0.0, 2.0, 0.0)
        self._hud_throttle_acc = 0.0
        self._last_hud_state = None
        self._overlay_rects = {}
        self._stick_drag = None
        self._mouse_sticks = [0.0, 0.0, 0.0, 0.0]

        self.setMinimumSize(480, 360)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.gl = self._widget_canvas = _FlightCanvasGL(self)
        self._direct=None
        self._surface_error=None
        self.hud = _FlightHudOverlay(self)
        self.hud_clock = QTimer(self)
        self.hud_clock.timeout.connect(self.hud.refresh_layer)
        self.hud.setFocusProxy(self)
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.gl, 0, 0)
        lay.addWidget(self.hud, 0, 0)

    def _select_surface(self,direct):
        if direct and self._direct is None:
            self._direct=_DirectFlight(self)
            self._container=QWidget.createWindowContainer(self._direct,self)
            self._container.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.layout().addWidget(self._container,0,0)
        target=self._direct if direct else self._widget_canvas
        if target is self.gl:
            return
        for key in ("fast","level","verify_viewport","_fov_deg","_cam_pos","_cam_target","last_view","last_proj"):
            setattr(target,key,getattr(self.gl,key))
        if self.gl is self._direct:
            self._direct._release_current()
        self.gl=target
        self.hud.on_gpu=False
        self.hud.instruments_due=True
        target._hud_key=None
        target._pending_hud=None
        target._last_swap=perf_counter()
        self._widget_canvas.setVisible(not direct)
        self._container.setVisible(direct)
        self.hud.update()

    def release_sticks(self):
        self._stick_drag = None
        self._mouse_sticks = [0.0] * 4
        self.sticksChanged.emit(*self._mouse_sticks)

    def set_telemetry(self, tel, dt=0.016, present=False):
        self.tel = tel
        self.frame_dt = dt
        hb = tel["HEARTBEAT"]
        att = tel["ATTITUDE"]
        pos = tel["GLOBAL_POSITION"]
        gp = tel["GAMEPLAY"]
        if gp["mission_state"] != "PAUSED":
            self.anim_time += dt
            thr_n = max(0.0, att["throttle_pct"] / 100.0)
            rpm_speed = (1600.0 if hb["armed"] else 0.0) + thr_n * 2400.0
            self.prop_angle = (self.prop_angle + rpm_speed * dt) % 360.0
            self.trauma = max(0.0, self.trauma - 1.4 * dt)
            if self.toast_timer > 0.0:
                self.toast_timer = max(0.0, self.toast_timer - dt)
            if self._bounce_fx_timer > 0.0:
                self._bounce_fx_timer = max(0.0, self._bounce_fx_timer - dt)

        speed = pos["speed_mps"]
        target_fov = 55.0 + min(14.0, speed * 0.85) + (8.0 if self.cam_idx == 2 else 0.0)
        self._select_surface(self._surface_error is None and self.isVisible()
                             and self.window().isFullScreen() and self.hud.isVisible()
                             and self.hud._cached_flight())
        self.gl._fov_deg += (target_fov - self.gl._fov_deg) * min(1.0, 5.0 * dt)
        # Live timer tick: present once now. Accelerated replay and scripted
        # simulation still coalesce multiple updates into one paint.
        # Drive native HUD deadlines from the presentation clock. Keep the
        # 85 ms cadence independent of frame rate and skip missed deadlines.
        if self.gl is self._direct and self.hud._cached_flight():
            if self.hud_clock.isActive():
                self.hud_clock.stop()
            now = perf_counter()
            due = getattr(self, "_hud_deadline", now)
            if now >= due:
                self.hud.instruments_due = True
                self._hud_deadline = due + (1 + int((now - due) / .085)) * .085
        if present and self.gl is self._direct:
            self.gl.repaint()
        else:
            self.gl.update()
        if self.hud._cached_flight():
            period = 85 if (self.gl.native_fullscreen or self.hud.on_gpu) else (90 if self.gl.level<2 else 40)
            if self.gl is not self._direct and (not self.hud_clock.isActive() or self.hud_clock.interval()!=period):
                self.hud_clock.start(period)
            if not self.hud.on_gpu and (self.hud.instruments_due or getattr(self.hud,"layer_key",None)!=self.hud._key()):
                self.hud.update()
            self._last_hud_state = gp["mission_state"]
            return
        if self.hud_clock.isActive():
            self.hud_clock.stop()
        self._hud_throttle_acc += dt
        mstate = gp["mission_state"]
        if (self._hud_throttle_acc >= (.095 if self.gl.fast and self.gl.level < 2 else .032) or self._stick_drag is not None
                or mstate != self._last_hud_state or mstate in ("PAUSED", "VICTORY", "FAILED")):
            self._hud_throttle_acc = 0.0
            self._last_hud_state = mstate
            self.hud.update()

    def handle_gameplay_events(self, events):
        from i18n import target_display
        en = (getattr(self, "language", "vi") == "en")
        lang_e = "en" if en else "vi"
        for ev in events:
            k = ev["kind"]
            ev_name = target_display(lang_e, ev.get("name", ""))
            if k == "TAKEOFF":
                self.add_trauma(0.20)
                self.show_toast(
                    "Takeoff! WASD/Arrows: Fly • Space/Shift: Alt • F: Payload"
                    if en else
                    "Cất cánh! WASD/↑↓←→: Bay • Space/Shift: Lên/Xuống • F: Tải",
                    2.8,
                )
            elif k == "DROP_HIT":
                self.add_trauma(0.42)
                self.show_toast(
                    f"TARGET HIT: {ev_name}! +450" if en else f"THẢ TRÚNG MỤC TIÊU: {ev_name}! +450đ",
                    2.8,
                )
            elif k == "DROP_MISS":
                self.add_trauma(0.24)
                self.show_toast("PAYLOAD DROPPED!" if en else "ĐÃ THẢ KIỆN HÀNG!", 1.8)
            elif k == "SPRAY":
                self.add_trauma(0.09)
            elif k == "SCAN":
                self.add_trauma(0.08)
            elif k == "BOOST":
                self.add_trauma(0.14)
            elif k == "BOUNCE":
                self.add_trauma(0.22)
                self._bounce_fx_timer = 0.9
                if self.tel:
                    gp_p = self.tel["GLOBAL_POSITION"]
                    self._bounce_fx_pos = (gp_p["x_m"], max(1.0, gp_p["alt_m"]), gp_p["y_m"])
                self.show_toast("Impact rebound — drone bounced clear!" if en else "Đệm Nảy An Toàn đã đỡ drone bật ra!", 2.0)
            elif k == "GATE_PASS":
                self.add_trauma(0.28)
                combo = ev.get("combo", 1)
                c_txt = f" • COMBO x{combo}" if combo >= 2 else ""
                g_name = ev_name or ("GATE" if en else "VÒNG SÁNG")
                self.show_toast(
                    (f"PASSED {g_name}!{c_txt} (+{ev.get('points', 400)})"
                     if en else f"VƯỢT {g_name}!{c_txt} (+{ev.get('points', 400)}đ)"),
                    2.2,
                )
            elif k == "TARGET_DONE":
                self.add_trauma(0.32)
                self.show_toast(
                    (f"COMPLETED {ev_name}! (+{ev.get('points', 350)})"
                     if en else f"ĐÁNH THỨC {ev_name}! (+{ev.get('points', 350)}đ)"),
                    2.8,
                )
            elif k == "NFZ_WARN":
                self.add_trauma(0.35)
                self.show_toast("NO-FLY ZONE VIOLATION (-100)!" if en else "VÙNG GIÓ XOÁY (NFZ) -100đ!", 2.5)
            elif k == "VORTEX":
                self.add_trauma(0.30)
                self.show_toast("VORTEX WARNING! Tilt away from core!" if en else "CẢNH BÁO PHỄU LỐC XOÁY! Nghiêng ngược thoát tâm!", 2.8)
            elif k == "MOTOR_FAIL":
                self.add_trauma(0.75)
                self.show_toast("MOTOR FAILURE! SAFE DEGRADED MODE!" if en else "CẢNH BÁO ĐỘNG CƠ! CHẾ ĐỘ AN TOÀN!", 3.2)
            elif k == "CRASH":
                self.add_trauma(0.95)

    def add_trauma(self, amt):
        self.trauma = min(1.0, self.trauma + amt)

    def show_toast(self, text, dur=2.5):
        self.toast_text = text
        self.toast_timer = dur

    def cycle_camera(self, idx=None):
        if idx is None:
            self.cam_idx = (self.cam_idx + 1) % len(self.CAM_MODES)
        else:
            self.cam_idx = max(0, min(len(self.CAM_MODES) - 1, idx))
        self.gl.update()
        self.hud.update()

    def cycle_env(self, idx=None):
        if idx is None:
            self.env_idx = (self.env_idx + 1) % len(ENV_PRESETS)
        else:
            self.env_idx = max(0, min(len(ENV_PRESETS) - 1, idx))
        self.gl.update()
        self.hud.update()
        return ENV_PRESETS[self.env_idx]

    def set_weather(self, weather_id):
        self.weather_id = weather_id if weather_id in WEATHER_PRESETS else "clear"
        self.gl.update()
        self.hud.update()

    def set_brightness(self, pct):
        self.brightness_pct = max(70, min(130, int(pct)))
        self.hud.update()

    def set_language(self, lang):
        self.language = "en" if lang == "en" else "vi"
        self.hud.update()

    def cleanup_gl(self):
        self.hud_clock.stop()
        for canvas in (self._widget_canvas, self._direct):
            if canvas is not None and hasattr(canvas, "cleanup_gl"):
                canvas.cleanup_gl()

    def grab_blurred_backdrop(self) -> QPixmap:
        return _grab_blurred_pixmap(self.gl)
