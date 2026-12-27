"""Independent raw-word and keyword checks for Kitware VTK's single hemi.draw family.

The explicit layout is an oracle for this one input. It is not a general reader.
Compare the VTK IO/LSDyna control-word reader at COMMIT and the supplied keyword
mesh. Use read_inputs before interpreting any data and never edit the source.
"""

import hashlib

import numpy as np

COMMIT = "3401f288fab60cac9f423b4dbf1fe0f376cb557b"
SOURCE = "https://github.com/Kitware/VTK/tree/" + COMMIT + "/Testing/Data/LSDyna/hemi.draw"
INPUTS = {
    "hemi_draw.d3plot": (10143744, "6eede538e7ecb2fdca55f07cc6c23ceb31b7431cec5f35e360da053d8badf2b7"),
    "hemi_draw.d3plot01": (325632, "29184b26f6a1427c0a8ae13e68ec31d3350ec92310b889aea3a699376a5b3fa6"),
    "hemi_draw.k": (209621, "db5099054d60021814a37647568fbe5167e604314ab6c833a914de1b6cb59999"),
    "hemi_draw.glstat": (123080, "f73682a78cc31c934f50ec6d932671bf8b93a6bccdca9c0b4b6b58a1311f7ce1"),
}


def require(test, why):
    if not test:
        raise ValueError(why)


def read_inputs(folder):
    """Admit just this published family. Do not infer a file type for other legacy databases."""
    require(folder.is_absolute() and folder.resolve(strict=True) == folder, "Expected a resolved input directory")
    require({p.name for p in folder.iterdir() if p.name.casefold().startswith("hemi_draw.d3plot")}
            == {"hemi_draw.d3plot", "hemi_draw.d3plot01"}, "Missing or unexpected plot family member")
    data = {}
    for name, (size, digest) in INPUTS.items():
        path = folder / name
        require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size == size,
                f"Wrong or redirected VTK input {name}")
        with path.open("rb") as stream:
            value = stream.read(size + 1)
        require(len(value) == size and hashlib.sha256(value).hexdigest() == digest, f"Unrecognized {name}")
        data[name] = value
    return data


def copy_for_lasso(directory, data):
    """Explicit compatibility copy for this exact 2009 family, never sent to LS-PrePost."""
    for name, (size, checksum) in INPUTS.items():
        require(len(data[name]) == size and hashlib.sha256(data[name]).hexdigest() == checksum,
                f"Unrecognized VTK source {name}")
    primary = data["hemi_draw.d3plot"]
    require(primary[44:48] == bytes(4), "Expected an empty 971 file-type word")
    directory.mkdir(exist_ok=False)
    main = directory / "d3plot"
    # LASSO 2.0.4 checks the file type before consulting the 4-byte version word.
    with main.open("xb") as stream:
        stream.write(primary[:44] + b"\x01" + primary[45:])
    with (directory / "d3plot01").open("xb") as stream:
        stream.write(data["hemi_draw.d3plot01"])
    check_copy(main, data)
    return main


def check_copy(main, data):
    """Check every translated byte, exact membership and the unchanged continuation."""
    primary = data["hemi_draw.d3plot"]
    other = main.with_name("d3plot01")
    require({p.name for p in main.parent.iterdir()} == {"d3plot", "d3plot01"}
            and all(path.resolve(strict=True) == path for path in (main, other))
            and main.stat().st_size == len(primary) and other.stat().st_size == len(data["hemi_draw.d3plot01"])
            and main.read_bytes() == primary[:44] + b"\x01" + primary[45:]
            and other.read_bytes() == data["hemi_draw.d3plot01"], "Compatibility copy changed")


def block(raw, offset, count):
    """Read complete states only. The two EOF words enclose the final block padding."""
    end = offset + 81311 * count
    require(raw[end] == raw[-1] == -999999. and np.all(raw[end + 1:-1] == 0), "Unexpected state trailer")
    return raw[offset:end].reshape(count, 81311)


def raw_arrays(data):
    """Read the original little-endian 971 data with no LASSO call and no header change."""
    integers = np.frombuffer(data["hemi_draw.d3plot"], dtype="<i4")
    raw = integers.view("<f4")
    require(integers[10:14].tolist() == [0, 0, -971, 53450000] and raw[14] == 960.
            and integers[15:23].tolist() == [4, 1603, 6, 45, 0, 1, 1, 1]
            and integers[31:40].tolist() == [1453, 5, 45, 6, 0, -10003, 0, 0, 3081],
            "Unexpected MPP971 control words")
    xyz = raw[64:4873].reshape(1603, 3)
    connections = integers[4873:12138].reshape(1453, 5)
    numbering = integers[12138:15219]
    require(numbering[5:10].tolist() == [1603, 0, 0, 1453, 0], "Numbering table does not match geometry")
    node_ids, shell_ids = numbering[10:1613], numbering[1613:3066]
    require(np.array_equal(node_ids, np.arange(1, 1604)) and np.array_equal(shell_ids, np.arange(1, 1454)),
            "Unexpected user number sequence")
    second = np.frombuffer(data["hemi_draw.d3plot01"], dtype="<f4")
    table = np.vstack((block(raw, 15219, 31), block(second, 0, 1)))
    require(np.isfinite(table).all() and np.all(np.diff(table[:, 0]) > 0), "Nonfinite or unordered results")
    # 1 time + 45 global entries, 3 node vectors and 45 entries per shell, then the deletion slots.
    points = table[:, 46:14473].reshape(32, 3, 1603, 3)
    shell = table[:, 14473:79858].reshape(32, 1453, 45)
    layers = shell[:, :, :21].reshape(32, 1453, 3, 7)
    slots = table[:, 79858:]
    require(np.all(slots == connections[:, 4]) and np.min(slots) > 0, "Unexpected deletion or material slot")
    require(np.min(connections[:, :4]) > 0 and np.max(connections[:, :4]) <= len(node_ids),
            "Out-of-range shell connectivity")
    require(np.array_equal(points[0, 0], xyz), "Initial state positions differ from reference geometry")
    return dict(timesteps=table[:, 0], global_kinetic_energy=table[:, 1], global_internal_energy=table[:, 2],
                global_total_energy=table[:, 3], node_coordinates=xyz, node_ids=node_ids, element_shell_ids=shell_ids,
                element_shell_is_alive=slots, element_shell_node_indexes=connections[:, :4] - 1,
                element_shell_part_indexes=connections[:, 4] - 1, node_displacement=points[:, 0],
                node_velocity=points[:, 1], node_acceleration=points[:, 2], element_shell_stress=layers[..., :6],
                element_shell_effective_plastic_strain=layers[..., 6], element_shell_thickness=shell[:, :, 29])


def workpiece(data, arrays):
    """Match only the actual input-deck entities. Leave the extra solver geometry unassigned."""
    blocks = {}
    section = []
    for row in data["hemi_draw.k"].decode("ascii").splitlines():
        if row.startswith("*"):
            section = blocks.setdefault(row, [])
        elif row.strip() and not row.lstrip().startswith("$"):
            section.append(row.strip())
    require(blocks["*TITLE"] == [data["hemi_draw.d3plot"][:40].decode("ascii").rstrip()],
            "Keyword and database titles differ")
    nodes = np.array([r.split()[:4] for r in blocks["*NODE"]], dtype=float)
    elems = np.array([r.split()[:6] for r in blocks["*ELEMENT_SHELL"]], dtype=int)
    require(nodes.shape == (1599, 4) and elems.shape == (1452, 6), "Unexpected input mesh")
    require(np.array_equal(nodes[:, 0], arrays["node_ids"][:1599])
            and np.array_equal(nodes[:, 1:].astype("<f4"), arrays["node_coordinates"][:1599]),
            "Input node identity or geometry differs")
    connect = arrays["node_ids"][arrays["element_shell_node_indexes"][:1452]]
    require(np.array_equal(elems[:, 0], arrays["element_shell_ids"][:1452])
            and np.array_equal(elems[:, 2:], connect)
            and np.array_equal(elems[:, 1], arrays["element_shell_part_indexes"][:1452] + 1),
            "Input shell identity, connectivity or material slot differs")
    ids = elems[elems[:, 1] == 1, 0].tolist()
    require(blocks["*PART"][0] == "Power Law Plasticity - Workpiece"
            and blocks["*PART"][1].split()[:3] == ["1", "1", "1"] and ids == list(range(1, 529)),
            "Missing the workpiece Part")
    return ids


def mises(tensor):
    x, y, z, xy, yz, zx = np.moveaxis(tensor.astype(float), -1, 0)
    return np.sqrt(((x-y)**2 + (y-z)**2 + (z-x)**2) / 2 + 3 * (xy**2 + yz**2 + zx**2))
