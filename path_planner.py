# -*- coding: utf-8 -*-
"""
path_planner.py — Thuật toán tìm đường Grid A* né Vùng Cấm Bay (No-Fly Zone) & vật cản AABB/tròn.
Chia bản đồ 600m x 450m thành lưới mịn 60x45 ô vuông (10m/ô), tìm đường đi ngắn nhất
và làm mượt đoạn thẳng nhìn thấy nhau (Line-of-Sight smoothing) với biên an toàn thống nhất.
"""

import heapq
import math
from catalog import WORLD_HEIGHT_M, WORLD_WIDTH_M

PLAN_CELL_M = 10.0
PLAN_COLS = int(round(WORLD_WIDTH_M / PLAN_CELL_M))
PLAN_ROWS = int(round(WORLD_HEIGHT_M / PLAN_CELL_M))


def _is_aabb(obs) -> bool:
    return isinstance(obs, dict) and ("hw" in obs and "hd" in obs)


def point_in_obstacle(x, y, obs, margin=8.0) -> bool:
    """Kiểm tra điểm (x, y) có nằm trong vật cản tròn (r) hoặc hộp AABB (hw, hd) kèm biên an toàn."""
    if _is_aabb(obs):
        return (
            abs(x - obs["x"]) <= obs["hw"] + margin
            and abs(y - obs["y"]) <= obs["hd"] + margin
        )
    return math.hypot(x - obs["x"], y - obs["y"]) <= obs["r"] + margin


def _point_in_nfz(x, y, nfz_zones, margin=8.0):
    """Kiểm tra điểm (x, y) có nằm trong bất kỳ NFZ/vật cản nào (tròn hoặc AABB) kèm biên an toàn."""
    for zone in nfz_zones:
        if point_in_obstacle(x, y, zone, margin=margin):
            return True
    return False


def segment_intersects_circle(x1, y1, x2, y2, cx, cy, r):
    """Kiểm tra đoạn thẳng (x1,y1)->(x2,y2) có cắt qua hình tròn tâm (cx,cy), bán kính r không."""
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq < 1e-6:
        return math.hypot(x1 - cx, y1 - cy) <= r
    t = max(0.0, min(1.0, ((cx - x1) * dx + (cy - y1) * dy) / len_sq))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(proj_x - cx, proj_y - cy) <= r


def segment_intersects_aabb(x1, y1, x2, y2, cx, cy, hw, hd) -> bool:
    """Kiểm tra đoạn thẳng (x1,y1)->(x2,y2) có cắt hình chữ nhật AABB [cx-hw, cx+hw] x [cy-hd, cy+hd] (slab method)."""
    min_x, max_x = cx - hw, cx + hw
    min_y, max_y = cy - hd, cy + hd
    dx = x2 - x1
    dy = y2 - y1
    t_min, t_max = 0.0, 1.0
    for p0, dp, lo, hi in ((x1, dx, min_x, max_x), (y1, dy, min_y, max_y)):
        if abs(dp) < 1e-9:
            if p0 < lo or p0 > hi:
                return False
        else:
            t1 = (lo - p0) / dp
            t2 = (hi - p0) / dp
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return False
    return True


def line_clear_of_nfz(x1, y1, x2, y2, nfz_zones, margin=8.0):
    """Trả về True nếu đoạn thẳng không chạm bất kỳ NFZ hoặc vật cản AABB/tròn nào."""
    for zone in nfz_zones:
        if _is_aabb(zone):
            if segment_intersects_aabb(x1, y1, x2, y2, zone["x"], zone["y"], zone["hw"] + margin, zone["hd"] + margin):
                return False
        else:
            if segment_intersects_circle(x1, y1, x2, y2, zone["x"], zone["y"], zone["r"] + margin):
                return False
    return True


def _to_grid(x, y):
    c = max(0, min(PLAN_COLS - 1, int(x / PLAN_CELL_M)))
    r = max(0, min(PLAN_ROWS - 1, int(y / PLAN_CELL_M)))
    return c, r


def _to_world(c, r):
    return (c + 0.5) * PLAN_CELL_M, (r + 0.5) * PLAN_CELL_M


def _nearest_free_cell(start_c, start_r, blocked):
    """Nếu điểm đầu/cuối sát rìa NFZ bị đánh dấu chặn, tìm ô trống gần nhất."""
    if (start_c, start_r) not in blocked:
        return start_c, start_r
    best = None
    best_d = 1e9
    for c in range(PLAN_COLS):
        for r in range(PLAN_ROWS):
            if (c, r) not in blocked:
                d = (c - start_c) ** 2 + (r - start_r) ** 2
                if d < best_d:
                    best_d = d
                    best = (c, r)
    return best


def plan_astar_path(start_xy, goal_xy, nfz_zones, margin=8.0):
    """
    Tìm chuỗi tọa độ [(x1, y1), ..., goal_xy] né hoàn toàn NFZ & vật cản (tròn + AABB).
    Nếu đường thẳng đã thông thoáng thì trả về trực tiếp [goal_xy].
    Trả về [] nếu không tồn tại đường đi an toàn (không bao giờ cắt xuyên NFZ).
    """
    sx, sy = float(start_xy[0]), float(start_xy[1])
    gx, gy = float(goal_xy[0]), float(goal_xy[1])
    if not all(math.isfinite(v) for v in (sx, sy, gx, gy)):
        return []

    # Kẹp vào biên thế giới
    gx = max(15.0, min(WORLD_WIDTH_M - 15.0, gx))
    gy = max(15.0, min(WORLD_HEIGHT_M - 15.0, gy))
    m = max(0.0, float(margin))

    # Nếu đích nằm ngay trong lòng NFZ/vật cản thì không tồn tại đường đi an toàn
    if _point_in_nfz(gx, gy, nfz_zones, margin=0.0):
        return []

    if line_clear_of_nfz(sx, sy, gx, gy, nfz_zones, margin=m):
        return [(gx, gy)]

    # Đánh dấu các ô lưới bị NFZ / vật cản chiếm (dùng cùng margin thống nhất)
    blocked = set()
    for c in range(PLAN_COLS):
        for r in range(PLAN_ROWS):
            wx, wy = _to_world(c, r)
            if _point_in_nfz(wx, wy, nfz_zones, margin=m):
                blocked.add((c, r))

    start_cell = _nearest_free_cell(*_to_grid(sx, sy), blocked)
    goal_cell = _nearest_free_cell(*_to_grid(gx, gy), blocked)
    if start_cell is None or goal_cell is None:
        return []

    # Chạy thuật toán A* 8 hướng trên lưới 10m x 10m
    open_heap = []
    heapq.heappush(open_heap, (0.0, start_cell))
    came_from = {}
    g_score = {start_cell: 0.0}

    neighbors = (
        (-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
        (-1, -1, 1.41421356), (-1, 1, 1.41421356), (1, -1, 1.41421356), (1, 1, 1.41421356),
    )

    found = False
    while open_heap:
        _, current = heapq.heappop(open_heap)
        if current == goal_cell:
            found = True
            break

        cc, cr = current
        cur_g = g_score[current]
        for dc, dr, step_cost in neighbors:
            nc, nr = cc + dc, cr + dr
            if not (0 <= nc < PLAN_COLS and 0 <= nr < PLAN_ROWS):
                continue
            if (nc, nr) in blocked:
                continue
            # Tránh cắt góc chéo sát ô bị chặn
            if dc != 0 and dr != 0:
                if (cc + dc, cr) in blocked or (cc, cr + dr) in blocked:
                    continue

            tentative_g = cur_g + step_cost
            nxt = (nc, nr)
            if tentative_g < g_score.get(nxt, 1e9):
                came_from[nxt] = current
                g_score[nxt] = tentative_g
                h = math.hypot(goal_cell[0] - nc, goal_cell[1] - nr)
                heapq.heappush(open_heap, (tentative_g + h, nxt))

    if not found:
        return []

    # Truy vết đường đi theo ô lưới
    cell_path = []
    cur = goal_cell
    while cur != start_cell:
        cell_path.append(cur)
        cur = came_from[cur]
    cell_path.reverse()

    world_pts = [_to_world(c, r) for c, r in cell_path]
    if world_pts:
        # Chỉ nối tới đích (gx, gy) nếu đoạn cuối không cắt xuyên NFZ/vật cản
        prev_pt = world_pts[-2] if len(world_pts) >= 2 else (sx, sy)
        if line_clear_of_nfz(prev_pt[0], prev_pt[1], gx, gy, nfz_zones, margin=max(0.0, m * 0.5)):
            world_pts[-1] = (gx, gy)
        elif line_clear_of_nfz(world_pts[-1][0], world_pts[-1][1], gx, gy, nfz_zones, margin=0.0):
            world_pts.append((gx, gy))
        else:
            return []
    else:
        if not line_clear_of_nfz(sx, sy, gx, gy, nfz_zones, margin=0.0):
            return []
        world_pts = [(gx, gy)]

    # Làm mượt (Line-of-Sight Smoothing) với cùng margin để bỏ zic-zac nhưng không bao giờ cắt vật cản
    smoothed = []
    anchor = (sx, sy)
    idx = 0
    while idx < len(world_pts):
        farthest = idx
        for j in range(len(world_pts) - 1, idx, -1):
            if line_clear_of_nfz(anchor[0], anchor[1], world_pts[j][0], world_pts[j][1], nfz_zones, margin=m):
                farthest = j
                break
        chosen = world_pts[farthest]
        smoothed.append(chosen)
        anchor = chosen
        idx = farthest + 1

    return smoothed


def path_length_m(start_xy, points):
    """Tính tổng chiều dài (mét) của chuỗi tọa độ."""
    total = 0.0
    cx, cy = start_xy
    for px, py in points:
        total += math.hypot(px - cx, py - cy)
        cx, cy = px, py
    return total
