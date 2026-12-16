from typing import List


def is_polygon_self_intersecting(points: List[List[float]]) -> bool:
    """Checks if a 2D polygon has self-intersecting line segments."""
    if len(points) < 4:
        return False

    def orientation(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def contains(a, b, c):
        return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])

    def intersect(a, b, c, d):
        abc, abd = orientation(a, b, c), orientation(a, b, d)
        cda, cdb = orientation(c, d, a), orientation(c, d, b)
        return (
            (abc * abd < 0 and cda * cdb < 0)
            or (abc == 0 and contains(a, b, c)) or (abd == 0 and contains(a, b, d))
            or (cda == 0 and contains(c, d, a)) or (cdb == 0 and contains(c, d, b))
        )

    lines = []
    n = len(points)
    for i in range(n):
        p1 = points[i]
        p2 = points[(i + 1) % n]
        lines.append((p1, p2))

    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            # Skip adjacent line segments
            if j == i + 1 or (i == 0 and j == len(lines) - 1):
                continue
            if intersect(lines[i][0], lines[i][1], lines[j][0], lines[j][1]):
                return True
    return False
