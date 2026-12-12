"""Convert an ASCII FBX (7.x) to binary FBX 7300, optionally replacing the base mesh vertices.

Replaces the Autodesk FBX SDK step in LAM's tools/generateARKITGLBWithBlender.py (Blender cannot import ASCII FBX).
Written for LAM's ARKit template (assets/sample_oac/template_file.fbx): one mesh, 51 blendshape geometries, skeleton,
skin clusters, bind pose, no animation curves. Types follow Blender's own FBX writer conventions.

Usage: python fbx_ascii2bin.py template_file.fbx out_binary.fbx [shaped_mesh.obj]
"""
import re
import struct
import sys
import zlib

DOUBLE_ARRAYS = {b"Vertices", b"Normals", b"FullWeights", b"Weights", b"Matrix", b"Transform", b"TransformLink",
                 b"UV", b"NormalsW", b"Binormals", b"Tangents", b"KeyValueFloat_d", b"Colors"}
INT_ARRAYS = {b"PolygonVertexIndex", b"Edges", b"Indexes", b"Materials", b"UVIndex", b"ColorIndex", b"Smoothing",
              b"KeyAttrFlags", b"KeyAttrRefCount"}
LONG_ARRAYS = {b"KeyTime"}
FLOAT_ARRAYS = {b"KeyValueFloat", b"KeyAttrDataFloat"}
LONG_SCALARS = {b"RootNode", b"Node", b"KeyCount_l"}
P_INT_TYPES = {b"int", b"enum", b"bool", b"Integer", b"Visibility Inheritance", b"Enum", b"Bool"}
P_LONG_TYPES = {b"KTime", b"ULongLong"}

TOKEN = re.compile(rb'\s*(?:;[^\n]*|("(?:[^"\\]|\\.)*")|([A-Za-z_][A-Za-z0-9_|]*)\s*:|(\*\d+)|([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)|([{},])|([A-Za-z_][A-Za-z0-9_]*))')


def tokenize(data):
    pos, n = 0, len(data)
    while pos < n:
        m = TOKEN.match(data, pos)
        if not m:
            if data[pos:].strip() == b"":
                return
            raise ValueError(f"cannot tokenize at {pos}: {data[pos:pos+60]!r}")
        pos = m.end()
        s, key, arr, num, punct, word = m.groups()
        if s is not None:
            yield ("S", s[1:-1])
        elif key is not None:
            yield ("K", key.encode() if isinstance(key, str) else key)
        elif arr is not None:
            yield ("A", int(arr[1:]))
        elif num is not None:
            yield ("N", num)
        elif punct is not None:
            yield (punct.decode(), None)
        elif word is not None:
            yield ("W", word)


class Node:
    __slots__ = ("name", "props", "children", "braces")

    def __init__(self, name):
        self.name, self.props, self.children, self.braces = name, [], [], False


def parse(data):
    toks = list(tokenize(data))
    i = 0

    def parse_node(name):
        nonlocal i
        node = Node(name)
        # properties until '{' or next key or '}'
        while i < len(toks):
            t, v = toks[i]
            if t in ("S", "N", "W"):
                node.props.append((t, v)); i += 1
            elif t == ",":
                i += 1
            elif t == "A":  # *N { a: v, v, ... }
                i += 1
                assert toks[i][0] == "{"; i += 1
                assert toks[i] == ("K", b"a"), toks[i]; i += 1
                vals = []
                while toks[i][0] != "}":
                    if toks[i][0] == "N":
                        vals.append(toks[i][1])
                    i += 1
                i += 1
                node.props.append(("ARR", (v, vals)))
            else:
                break
        if i < len(toks) and toks[i][0] == "{":
            i += 1
            node.braces = True
            while toks[i][0] != "}":
                t, v = toks[i]
                assert t == "K", (t, v, name)
                i += 1
                node.children.append(parse_node(v))
            i += 1
        return node

    roots = []
    while i < len(toks):
        t, v = toks[i]
        assert t == "K", (t, v)
        i += 1
        roots.append(parse_node(v))
    return roots


def fix_class_name(s):
    # "Model::Name" -> b"Name\x00\x01Model" (binary FBX convention)
    m = re.match(rb"^([A-Za-z]+)::(.*)$", s, re.S)
    return m.group(2) + b"\x00\x01" + m.group(1) if m else s


def is_float(tok):
    return any(c in tok for c in b".eE")


def encode_props(node, parent_name):
    out = []
    name = node.name
    p_type = node.props[1][1] if name == b"P" and len(node.props) > 1 else None
    for idx, (t, v) in enumerate(node.props):
        if t == "S":
            s = fix_class_name(v)
            out.append(b"S" + struct.pack("<I", len(s)) + s)
        elif t == "W":
            out.append(b"C" + (b"\x01" if v in (b"T", b"Y") else b"\x00"))
        elif t == "N":
            if name == b"P" and idx >= 4:
                if p_type in P_INT_TYPES:
                    out.append(b"I" + struct.pack("<i", int(float(v))))
                elif p_type in P_LONG_TYPES:
                    out.append(b"L" + struct.pack("<q", int(float(v))))
                else:
                    out.append(b"D" + struct.pack("<d", float(v)))
            elif is_float(v):
                out.append(b"D" + struct.pack("<d", float(v)))
            else:
                iv = int(v)
                is_id = idx == 0 and (len(node.props) > 1 and node.props[1][0] == "S" or parent_name == b"Objects")
                if name == b"C" or name in LONG_SCALARS or is_id or not (-2**31 <= iv < 2**31):
                    out.append(b"L" + struct.pack("<q", iv))
                else:
                    out.append(b"I" + struct.pack("<i", iv))
        elif t == "ARR":
            count, vals = v
            assert count == len(vals), (name, count, len(vals))
            if name in INT_ARRAYS:
                code, raw = b"i", struct.pack(f"<{len(vals)}i", *[int(x) for x in vals])
            elif name in LONG_ARRAYS:
                code, raw = b"l", struct.pack(f"<{len(vals)}q", *[int(x) for x in vals])
            elif name in FLOAT_ARRAYS:
                code, raw = b"f", struct.pack(f"<{len(vals)}f", *[float(x) for x in vals])
            elif name in DOUBLE_ARRAYS or any(is_float(x) for x in vals):
                code, raw = b"d", struct.pack(f"<{len(vals)}d", *[float(x) for x in vals])
            else:
                code, raw = b"i", struct.pack(f"<{len(vals)}i", *[int(x) for x in vals])
            comp = zlib.compress(raw, 6)
            out.append(code + struct.pack("<III", len(vals), 1, len(comp)) + comp)
    return out


SENTINEL = b"\x00" * 13


def write_node(buf, node, parent_name):
    props = encode_props(node, parent_name)
    plen = sum(len(p) for p in props)
    start = len(buf)
    buf += b"\x00" * 12  # end offset, num props, prop list len (filled later)
    buf += struct.pack("<B", len(node.name)) + node.name
    for p in props:
        buf += p
    if node.children or (node.braces and not props):
        for c in node.children:
            write_node(buf, c, node.name)
        buf += SENTINEL
    struct.pack_into("<III", buf, start, len(buf), len(props), plen)


def write_fbx(roots, path, version=7300):
    buf = bytearray(b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack("<I", version))
    for r in roots:
        write_node(buf, r, b"")
    buf += SENTINEL
    # minimal footer: Blender's parser stops at the top-level sentinel and ignores the rest
    buf += b"\x00" * ((16 - len(buf) % 16) % 16 or 16)
    buf += b"\x00" * 4 + struct.pack("<I", version) + b"\x00" * 120
    with open(path, "wb") as f:
        f.write(buf)


def find(nodes, name):
    return [n for n in nodes if n.name == name]


def replace_mesh_vertices(roots, obj_path):
    verts = []
    with open(obj_path, "rb") as f:
        for line in f:
            if line.startswith(b"v "):
                verts.extend(line.split()[1:4])
    objects = find(roots, b"Objects")[0]
    meshes = [g for g in find(objects.children, b"Geometry") if len(g.props) > 2 and g.props[2][1] == b"Mesh"]
    assert len(meshes) == 1, f"expected one Mesh geometry, found {len(meshes)}"
    vnode = find(meshes[0].children, b"Vertices")[0]
    count, old = vnode.props[0][1]
    assert len(verts) == count, f"OBJ has {len(verts) // 3} vertices, template mesh has {count // 3}"
    vnode.props[0] = ("ARR", (count, [b"%.6f" % float(v) for v in verts]))
    return len(verts) // 3


def main():
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, "rb") as f:
        roots = parse(f.read())
    if len(sys.argv) > 3:
        print("replaced vertices:", replace_mesh_vertices(roots, sys.argv[3]))
    write_fbx(roots, dst)
    print("wrote", dst, "top-level:", [r.name.decode() for r in roots])


if __name__ == "__main__":
    main()
