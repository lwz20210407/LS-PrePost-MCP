"""Check the standalone CSV report without a browser, solver or LS-PrePost."""

import base64
import hashlib
import json
from copy import deepcopy
from html.parser import HTMLParser

import pytest

from examples.workflows.force_report import render_report


def sample(time, x, y, z, impulse):
    return dict(time=time, x_force=x, y_force=y, z_force=z, resultant_force=(x*x + y*y + z*z)**0.5,
                impulse_x=impulse[0], impulse_y=impulse[1], impulse_z=impulse[2])


def contact():
    summary = dict(database="rcforc", entity_id=71, force_unit="kN", time_unit="ms", native_check=True,
                   series=[dict(side=1, csv="side-1.csv", peak=dict(time=2, value=5)),
                           dict(side=0, csv="side-0.csv", peak=dict(time=0, value=2))])
    curves = [[sample(0, 0, 0, 0, (0, 0, 0)), sample(2, 3, -4, 0, (3, -4, 0))],
              [sample(0, 0, 0, -2, (0, 0, 0)), sample(2, 0, 0, 2, (0, 0, 0))]]
    return summary, curves


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.content = {}
        self.feed(html)
        self.close()
        script, = self.content["script"]
        self.series = json.loads(script.split("const data = ", 1)[1].split(";", 1)[0])

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        if self.lasttag in ("script", "style") and data.strip():
            self.content.setdefault(self.lasttag, []).append(data)


def test_contact_series_are_separate_ordered_and_retain_signed_impulses():
    summary, curves = contact()
    original = deepcopy((summary, curves))
    html = render_report(summary, curves)
    assert (summary, curves) == original
    doc = Document(html)
    assert [attrs["data-csv"] for tag, attrs in doc.tags if "data-csv" in attrs] == ["side-1.csv", "side-0.csv"]
    assert [series["peak"] for series in doc.series] == [1, 0]
    assert doc.series[0]["rows"][1] == [2, 3, -4, 0, 5, 3, -4, 0]
    assert doc.series[1]["rows"][1] == [2, 0, 0, 2, 2, 0, 0, 0]
    assert "kN·ms" in html and "SURFA" in html and "SURFB" in html and "不合并" in html
    assert "三轴分量已与原生读数对照" in html and "未转换坐标" in html
    assert "MCP CSV" in html and "非 LS-PrePost 图像" in html
    assert {a["id"] for tag, a in doc.tags if tag == "svg"} == {"forces", "impulses"}
    assert any(tag == "input" and a.get("type") == "range" for tag, a in doc.tags)


def test_section_single_sample_keeps_impulses_null_and_units_unknown():
    summary = dict(database="secforc", entity_id=12, force_unit="as_stored", time_unit="as_stored",
                   native_check=False, series=[dict(side=None, csv="sec.csv", peak=dict(time=7, value=0))])
    html = render_report(summary, [[sample(7, 0, 0, 0, (None, None, None))]])
    assert "截面力时程" in html and "未进行三轴原生对照" in html and "单位未知" in html
    assert "SURFA" not in html and "SURFB" not in html and "无法计算冲量" in html
    assert Document(html).series == [dict(peak=0, rows=[[7, 0, 0, 0, 0, None, None, None]])]


def test_user_strings_are_inert_and_script_and_style_are_hash_pinned():
    summary, curves = contact()
    summary.update(force_unit='</script><img src=x onerror="alert(1)">', time_unit="s & ms",
                   inputs=["private-source-path"])
    summary["series"][0]["csv"] = 'a" onfocus="alert(2).csv'
    curves[0][0]["unrelated"] = "private-state"
    html = render_report(summary, curves)
    doc = Document(html)
    assert "&lt;/script&gt;&lt;img" in html and "s &amp; ms" in html
    assert "private-source-path" not in html and "private-state" not in html
    assert not any(tag in {"img", "a", "iframe", "link", "object", "form"} for tag, attrs in doc.tags)
    for _, attrs in doc.tags:
        assert not any(k.startswith("on") or k in ("href", "src", "style") for k in attrs)
    policy, = [attrs["content"] for tag, attrs in doc.tags if attrs.get("http-equiv") == "Content-Security-Policy"]
    assert "default-src 'none'" in policy and "unsafe-inline" not in policy
    for tag in ("script", "style"):
        source, = doc.content[tag]
        assert "alert(" not in source
        digest = base64.b64encode(hashlib.sha256(source.encode("utf8")).digest()).decode("ascii")
        assert f"{tag}-src 'sha256-{digest}'" in policy


@pytest.mark.parametrize("fault", [
    "nan", "infinite", "script", "duplicate-side", "wrong-side", "path", "mismatch",
    "empty", "stale-peak", "time-order", "invalid-native-flag", "single-impulse",
])
def test_inconsistent_or_unsafe_inputs_are_refused(fault):
    summary, curves = contact()
    if fault == "nan":
        curves[0][0]["impulse_x"] = float("nan")
    elif fault == "infinite":
        curves[1][0]["x_force"] = float("inf")
    elif fault == "script":
        curves[0][0]["time"] = "</script>"
    elif fault == "duplicate-side":
        summary["series"][0]["side"] = 0
    elif fault == "wrong-side":
        summary["series"][0]["side"] = None
    elif fault == "path":
        summary["series"][0]["csv"] = "../unexpected.csv"
    elif fault == "mismatch":
        curves.pop()
    elif fault == "empty":
        curves[0].clear()
    elif fault == "stale-peak":
        summary["series"][1]["peak"]["time"] = 2  # Equal maxima use the first occurrence.
    elif fault == "time-order":
        curves[1][1]["time"] = 0
    elif fault == "invalid-native-flag":
        summary["native_check"] = "false"
    else:
        curves[1].pop()
    with pytest.raises(ValueError):
        render_report(summary, curves)
