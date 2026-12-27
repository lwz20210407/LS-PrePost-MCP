"""Index reviewed LS-PrePost calls from this project's own source, without executing it."""

import hashlib
import re
import stat
from pathlib import Path

SOURCE_ID = "project-scripting-examples"
ROOT = "src/ls_prepost_mcp/"
MOTION = ROOT + "native/recipes/node_motion/template.scl"
SELECTION = ROOT + "native/recipes/node_set_overlap/template.scl"
PARTS = ROOT + "native/recipes/part_set_summary/template.scl"
INVENTORY = ROOT + "native/recipes/model_inventory/template.py"
BINOUT = ROOT + "native_binout_scl.py"
FRINGE = ROOT + "gui_fringe.py"
EMBEDDED = ROOT + "embedded.py"

# Only these LF-normalized files have been reviewed for public extraction.
# A checkout with other versions must not publish arbitrary script contents.
SOURCES = {
    MOTION: "9276e547ceb4daf8ebcd0c64590a07b841137b13254507cb55f82a9f3b412cf3",
    SELECTION: "7711c5490b9aabc78de4819895f0353590c492b8274d1b1e341b4b0d15d5cd9f",
    PARTS: "6e9e32a75938439f58a9855d1f10ad38e5288ced6917eeef47d84e052f9fc404",
    INVENTORY: "da931afc62f3a6129710ba4fe036ed8cc312baf5eaaca4cd977a21ec37ec5f2b",
    BINOUT: "4c27ee9abe0da211c53432628e61c6a873e886ac94f2c201ba941dda233a1d2d",
    FRINGE: "0b922581b2b5195b5ce8b078c724808d4c1f262f16fae2663db77c64e2b86708",
    EMBEDDED: "393209842059ee070c84682019b382b881022f4c6eba95012cf0353c82d4a593",
}

# One entry per operation. The Chinese and English annotations describe the
# observed usage. The source line range covers only the literal call example.
EXAMPLES = (
    (MOTION, 8, 9, "SCLGetDataCenterInt",
     "读取节点总数和状态数，返回整数。 Read integer node and state counts."),
    (MOTION, 13, 14, "SCLGetInternalID",
     "从用户节点号转换成内部索引，检查范围。 Map a user node ID to an internal index."),
    (MOTION, 15, 15, "SCLGetUserId",
     "从内部索引反查用户节点编号。 Recover the user ID from the internal node index."),
    (MOTION, 16, 17, "SCLGetDataCenterFloatArray",
     "读取状态时间浮点数组，检查返回长度。 Read a floating-point array of result state times."),
    (MOTION, 24, 26, "SCLSwitchStateTo",
     "切换到指定结果状态，再检查节点数。 Switch to a result state and check node count."),
    (SELECTION, 9, 11, "ExecuteCommand",
     "清空选择并按节点集选择。 Execute commands to clear selection and select a node set."),
    (SELECTION, 12, 15, "SCLGetDataCenterIntArray",
     "把已选实体编号读入整数数组。 Read selected entity IDs into an integer array."),
    (PARTS, 19, 20, "SCLInquiryPartTypeU",
     "用用户部件号查询单元类型。 Query element type by user part ID."),
    (PARTS, 23, 25, "SCLGetUserPartIDFromUserElementID",
     "按用户单元编号与类型查询所属部件号。 Get the owning part ID for a user element ID and type."),
    (BINOUT, 92, 93, "SCLBinoutOpen",
     "打开 binout 并检查句柄。 Open a binout database and check the handle."),
    (BINOUT, 95, 95, "SCLBinoutClose",
     "输出文件打开失败时关闭 binout。 Close the binout handle on an output error."),
    (BINOUT, 105, 105, "SCLBinoutInit",
     "初始化 binout 读取参数，设置编号。 Initialize binout parameters and set an ID."),
    (BINOUT, 126, 127, "SCLBinoutReadInt",
     "从 binout 读取一个整数计数。 Read an integer count from binout."),
    (BINOUT, 128, 131, "SCLBinoutReadIntArray",
     "从 binout 读取整数编号数组。 Read an array of integer IDs from binout."),
    (BINOUT, 56, 59, "SCLBinoutReadFloatArray",
     "从 binout 读取浮点数组并复读。 Read a floating-point array from binout twice."),
    (FRINGE, 73, 76, "SCLCheckIfElementisActiveI",
     "按内部索引检查单元显示状态。 Check element visibility by internal index."),
    (FRINGE, 32, 32, "SCLCheckIfPartIsActiveU",
     "按用户部件号检查部件显隐。 Check part visibility by user part ID."),
    (FRINGE, 128, 128, "SCLFringeDCToModel",
     "用场值数组、状态号和标签生成模型云图。 Display a scalar array as a fringe contour with a state and label."),
    (INVENTORY, 3, 5, "DataCenter.get_data",
     "读取节点、单元、状态和部件数量。 Read counts for nodes, elements, states and parts."),
    (EMBEDDED, 242, 242, "LsPrePost.check_if_part_is_active_u",
     "按用户部件编号检查显隐。 Check if a part is visible by user PID, not internal index."),
    (EMBEDDED, 395, 395, "LsPrePost.check_if_element_is_active_u",
     "按用户编号和类型检查单元显示状态。 Query element visibility by user ID and type."),
    (EMBEDDED, 653, 654, "LsPrePost.switch_state",
     "校验状态号后切换结果状态。 Validate the requested state before switching."),
    (EMBEDDED, 1189, 1190, "LsPrePost.execute_command",
     "执行测量查询命令。 Execute a measurement command."),
    (EMBEDDED, 1190, 1191, "LsPrePost.cmd_result_get_value_count",
     "查询上一条测量命令返回的数值个数。 Count numeric values returned by a measurement command."),
    (EMBEDDED, 1191, 1193, "LsPrePost.cmd_result_get_value",
     "按索引读取命令结果并检查有限数值。 Read command results by index and check for finite numbers."),
)


def _source(root, relative):
    path = root
    for component in Path(relative).parts:
        path /= component
        try:
            info = path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            return None
    if not stat.S_ISREG(info.st_mode) or info.st_size > 256 * 1024:
        return None
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != SOURCES[relative]:
        return None
    return raw.decode("utf8").splitlines()


def documents(root, document):
    """Read exact line excerpts only. Python string generators remain source text."""
    root = Path(root).resolve()
    sources = {path: _source(root, path) for path in SOURCES}
    for relative, start, end, title, note in EXAMPLES:
        lines = sources[relative]
        if lines is None:
            continue
        actual = title.replace("LsPrePost.", "lp.").replace("DataCenter.", "dc.")
        excerpt = "\n".join(lines[start - 1:end])
        if end > len(lines) or not re.search(r"\b" + re.escape(actual) + r"\s*\(", excerpt):
            raise ValueError(f"Scripting reference {title} is missing from the selected lines")
        language = "Python" if "." in title else "SCL"
        text = f"{language} · {note}\n{excerpt}"
        yield document(SOURCE_ID, "api", title, text, "repo://" + relative, "MIT", "public",
                       "sha256:" + SOURCES[relative], start, end)


def source_example(row):
    """An external manual with a similar name is still documentation."""
    if row["source_id"] != SOURCE_ID or row["visibility"] != "public" or row["license"] != "MIT":
        return False
    return any(row["title"] == title and row["locator"] == "repo://" + path
               and row["version"] == "sha256:" + SOURCES[path]
               and (row["line_start"], row["line_end"]) == (start, end)
               for path, start, end, title, _ in EXAMPLES)
