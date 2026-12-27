"""Public command examples with source locations. No script or command execution."""

import hashlib
import inspect
from pathlib import Path

from .native import commands as cmd


def examples():
    """Produce concrete grammar from the product's own command builders."""
    yield cmd.open_model, ("model.k",), "打开关键字模型。 Open a keyword model file."
    yield cmd.open_model, ("d3plot", "d3plot"), "打开结果数据库。 Open a binary result database."
    yield cmd.save_keyword, ("model.k",), "保存当前关键字模型。 Export a model to a keyword file."
    yield cmd.import_keyword, ("mesh.k",), "导入关键字文件。 Import a keyword deck."
    yield cmd.open_xydata, ("curves.txt",), "读取曲线文件。 Load XY curves."
    yield cmd.save_xypair, ("curves.csv",), "保存曲线数据。 Save XY pairs from plot window one."
    yield cmd.print_png, ("image.png",), "导出 PNG 图片。 Print an opaque image of the graphics window."
    yield cmd.movie, ("view", 640, 480, 24), "导出视频。 Record an animation in H.264 format."
    yield cmd.modelcheck_report, ("check.txt",), "输出模型检查报告。 Write a model check report."
    for language, suffix in (("python", "py"), ("scl", "scl"), ("cfile", "cfile")):
        yield (
            cmd.run_script,
            ("program." + suffix, language),
            f"执行 {language} 脚本文件。 Run a {language} script.",
        )
    for action, description in (
        ("clear", "清空选择。 Clear the current selection."),
        ("reverse", "反选。 Invert the current selection."),
        ("whole", "全选。 Select all entities."),
        ("adjacent", "扩展到相邻实体。 Extend selection to adjacent entities."),
    ):
        yield cmd.selection, (action,), description
    for target in sorted(cmd.TARGETS):
        yield cmd.selection_target, (target,), f"设置选择对象。 Set the selection target to {target}."
        yield cmd.selection_add, (target, 101), f"按用户编号选择。 Select a {target} by user ID."
    for action in ("save", "load"):
        yield (
            cmd.selection_buffer,
            (action, 0),
            f"选择缓冲区，从零计数。 {action.title()} selection buffer 0.",
        )
    for action in ("stop", "start", "forward", "backward", "cycle", "first", "last", "incr"):
        args = (action, 1) if action in ("first", "last", "incr") else (action,)
        yield cmd.animation, args, "动画播放控制。 Animation playback controls."
    yield cmd.state, (1,), "切换结果状态，从一计数。 Select the first result state."
    yield cmd.fringe, (1,), "选择云图分量。 Select a fringe component by numeric code."
    yield cmd.plot_fringe, (), "显示云图。 Plot a fringe contour."
    yield cmd.fringe_bounds, (0, 1), "设置云图范围。 Set lower and upper legend bounds."
    for mode in ("none", "nodal", "minmax"):
        yield cmd.averaging, (mode,), f"云图平均方式。 Set fringe averaging to {mode}."
    for enabled in (False, True):
        yield cmd.selection_transfer, (int(enabled),), "选择转移开关。 Selection transfer."
        yield cmd.selection_propagation, (enabled,), "扩展选择。 Selection propagation."
        yield cmd.selection_surface, (enabled,), "表面选择。 Surface selection."
        yield cmd.reverse_signs, (enabled,), "反转符号。 Reverse fringe signs."
    yield cmd.feature_angle, (45,), "选择特征角。 Selection propagation feature angle."


# Only the checked-in MIT examples, never user macros or an arbitrary directory glob.
# A changed or absent example is excluded instead of indexing unreviewed local content.
EXAMPLES = (
    (
        "examples/native/box.cfile",
        "b5a2cfea77c78c4d55901d69d097f05e6d9cc95edb27aa8a88c50bbb94d7c18f",
        "实体盒体网格。 Create a box mesh with solid elements.",
    ),
    (
        "examples/native/part_sets/panel_distance.cfile",
        "a0bd60b370302a3ecbcf643814b8f2d6ac19eaab3cfbbec38f2ea3da4a0e0e97",
        "测量节点距离。 Measure the distance between nodes.",
    ),
)


def documents(root, document):
    revision = "sha256:" + hashlib.sha256(Path(cmd.__file__).read_bytes()).hexdigest()
    # Keep variants from the same function together. A broad request should
    # never spend all three result slots on the same command signature.
    grouped = {}
    for builder, args, description in examples():
        line = builder(*args)
        grouped.setdefault((builder, line.split()[0]), []).append((line, description))
    for (builder, verb), variants in grouped.items():
        source, start = inspect.getsourcelines(builder)
        locator = "repo://src/ls_prepost_mcp/native/commands.py#" + builder.__name__
        lines = []
        for line, description in variants:
            if description not in lines:
                lines.append(description)
            lines.append(line)
        title = variants[0][0] if len(variants) == 1 else verb + " / " + builder.__name__
        yield document(
            "native-command-builders",
            "command",
            title,
            "\n".join(lines),
            locator,
            "MIT",
            "public",
            revision,
            start,
            start + len(source) - 1,
        )
    root = Path(root).resolve()
    for relative, digest, description in EXAMPLES:
        path = root / relative
        if path.resolve() != path or not path.is_file() or path.stat().st_size > 4096:
            continue
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != digest:
            continue
        lines = raw.decode("ascii").splitlines()
        selected = [n for n, line in enumerate(lines, 1) if line.startswith(("meshing ", "measure "))]
        if selected:
            start, end = min(selected), max(selected)
            yield document(
                relative,
                "command",
                lines[start - 1].split()[0],
                description + "\n" + "\n".join(lines[start - 1 : end]),
                "repo://" + relative,
                "MIT",
                "public",
                "sha256:" + digest,
                start,
                end,
            )
