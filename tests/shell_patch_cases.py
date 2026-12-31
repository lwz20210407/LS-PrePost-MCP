"""Known QUAD4 geometry for the native P08 recipe. All expectations are in user IDs."""
import math


def grid():
    points = {1+x+4*y: (4*x, 5*y, (0, 3, 6, 3)[x]) for y in range(4) for x in range(4)}
    points[6] = (5, 4, 3.75)
    faces = {101+x+3*y: (n, n+1, n+5, n+4) for y in range(3) for x in range(3) for n in [1+x+4*y]}
    parts = dict.fromkeys(faces, 1)
    parts[103] = 73
    return points, faces, parts


def model():
    points, faces, parts = grid()
    rows = ["*KEYWORD", "*MAT_ELASTIC", "1,1,100,0.3", "*SECTION_SHELL", "1,2", "0.1,0.1,0.1,0.1",
            "*PART", "Bent sheet", "1,1,1", "*PART", "Unselected corner", "73,1,1", "*NODE"]
    rows.extend(",".join(map(str, (uid,) + xyz)) for uid, xyz in points.items())
    rows.append("*ELEMENT_SHELL")
    rows.extend(",".join(map(str, (eid, parts[eid]) + face)) for eid, face in faces.items())
    return ("\n".join(rows + ["*END"])+"\n").encode("ascii")


CASES = {
    "offset_shells": dict(ids=[108, 109], distance=1.25, copy=True),
    "array_elements": dict(ids=[101, 102], count=2, keyword="*ELEMENT_SHELL", translate=[.25, -.5, 2]),
    "detach_shells": dict(ids=[105]),
    "smooth_shells": dict(ids=[101, 102, 104, 105], iterations=1, relaxation=.5, fixed_nodes=[1]),
}

REFUSED = {
    "offset_shells": (dict(ids=[999]), "Unknown selected shell ID"),
    "array_elements": (dict(translate=[4, 0, 3]), "Coincident layer node"),
    "detach_shells": (dict(ids=list(range(101, 110))), "No shared nodes to detach"),
    "smooth_shells": (dict(fixed_nodes=[6]), "No movable interior nodes"),
}


def inputs(op, negative=False):
    values = dict(CASES[op], units="mm", op=op)
    if negative:
        values.update(REFUSED[op][0])
    return values


def expected(op):
    points, faces, owner = grid()
    if op == "offset_shells":
        # Left and right slope normals are (-.6, 0, .8) and (.6, 0, .8).
        # Equal-area contributions give a vertical normal along the crease.
        for new, old in enumerate([10, 11, 12, 14, 15, 16], 17):
            x, y, z = points[old]
            dx = {4: -.75, 8: 0, 12: .75}[x]
            points[new] = (x+dx, y, z+(1 if dx else 1.25))
        faces.update({110: (17, 18, 21, 20), 111: (18, 19, 22, 21)})
    elif op == "array_elements":
        for layer in (1, 2):
            for uid, original in enumerate((1, 2, 3, 5, 6, 7), 17+6*(layer-1)):
                x, y, z = points[original]
                points[uid] = (x+.25*layer, y-.5*layer, z+2*layer)
        faces.update({110: (17, 18, 21, 20), 111: (18, 19, 22, 21),
                      112: (23, 24, 27, 26), 113: (24, 25, 28, 27)})
    elif op == "detach_shells":
        points.update({17: points[6], 18: points[7], 19: points[10], 20: points[11]})
        faces[105] = (17, 18, 20, 19)
    elif op == "smooth_shells":
        points[6] = (4.5, 4.5, 3.375)
    else:
        raise ValueError("Unknown test case")
    return points, faces, {eid: owner.get(eid, 1) for eid in faces}


def compare(observed, target):
    points, faces, owner = observed
    xyz, conn, parts = target
    assert {int(k): tuple(v) for k, v in faces.items()} == conn
    assert {int(k): v for k, v in owner.items()} == parts
    assert {int(k) for k in points} == set(xyz)
    for uid, coords in points.items():
        assert math.dist(coords, xyz[int(uid)]) < 1e-7
