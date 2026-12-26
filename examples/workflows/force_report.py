"""Standalone read-only view of the validated force_history CSV series."""

import base64
import hashlib
import json
import math
from html import escape
from pathlib import PureWindowsPath

_FIELDS = ("time", "x_force", "y_force", "z_force", "resultant_force", "impulse_x", "impulse_y", "impulse_z")


def _digest(text):
    return base64.b64encode(hashlib.sha256(text.encode("utf8")).digest()).decode("ascii")


def _unit(label):
    if label.strip().casefold() in {"", "as_stored", "unknown", "unspecified", "model_units", "time", "未知"}:
        return "未知"
    return escape(label.strip())


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("Report requires finite numeric samples")
    return value


def _series(info, rows):
    """Only numeric fields are embedded in the script. Display metadata stays in HTML."""
    if not rows:
        raise ValueError("Empty force series")
    data = []
    for row in rows:
        values = [_number(row[key]) for key in _FIELDS[:5]]
        if data and values[0] <= data[-1][0]:
            raise ValueError("Times must increase within each series")
        if len(rows) == 1:
            if any(row[k] is not None for k in _FIELDS[5:]):
                raise ValueError("A single sample cannot provide impulse")
            values.extend([None] * 3)
        else:
            values.extend(_number(row[key]) for key in _FIELDS[5:])
        data.append(values)
    peak = max(range(len(data)), key=lambda i: data[i][4])
    if (data[peak][0], data[peak][4]) != (_number(info["peak"]["time"]), _number(info["peak"]["value"])):
        raise ValueError("Peak does not match the first maximum in the selected series")
    return {"peak": peak, "rows": data}


def render_report(summary, curves) -> str:
    """Return a UTF-8 HTML document without reading files or requiring network access."""
    database, uid = summary["database"], summary["entity_id"]
    if database not in ("rcforc", "secforc") or type(uid) is not int or type(summary["native_check"]) is not bool:
        raise ValueError("Invalid force report identity")
    contact = database == "rcforc"
    title = "接触力时程" if contact else "截面力时程"
    force, time = _unit(summary["force_unit"]), _unit(summary["time_unit"])
    unknown = "未知" in (force, time)
    impulse = "未知" if unknown else f"{force}·{time}"
    declaration = "单位未知的量按原始数值显示，未推断单位。" if unknown else "单位由用户声明，未换算。"
    side_note = "接触两侧分别统计，不合并。" if contact else "截面分量沿用原始参考系。"
    checked = "三轴分量已与原生读数对照" if summary["native_check"] else "未进行三轴原生对照"
    labels = {0: "侧 0 · SURFA", 1: "侧 1 · SURFB", None: "截面"}
    datasets, selectors, fallback, seen = [], [], [], set()
    for i, (info, rows) in enumerate(zip(summary["series"], curves, strict=True)):
        side, filename = info["side"], info["csv"]
        if (contact and (type(side) is not int or side not in (0, 1))) or (not contact and side is not None):
            raise ValueError("Unexpected side for this database")
        if (side in seen or not isinstance(filename, str) or PureWindowsPath(filename).name != filename
                or not filename.lower().endswith(".csv")):
            raise ValueError("Expected a unique series and a relative CSV filename")
        seen.add(side)
        data = _series(info, rows)
        datasets.append(data)
        selectors.append(f'<button type="button" data-index="{i}" data-csv="{escape(filename)}" '
                         f'aria-pressed="{str(i == 0).lower()}">{labels[side]}</button>')
        peak = data["rows"][data["peak"]]
        fallback.append(f"<li>{labels[side]} · 合力峰值 {peak[4]} {force} · 时刻 {peak[0]} {time}</li>")
    if not datasets:
        raise ValueError("No force series supplied")
    script = _SCRIPT.replace("__DATA__", json.dumps(datasets, allow_nan=False, separators=(",", ":")))
    csp = (f"default-src 'none'; base-uri 'none'; form-action 'none'; "
           f"script-src 'sha256-{_digest(script)}'; style-src 'sha256-{_digest(_CSS)}'")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · {database.upper()} {uid}</title><style>{_CSS}</style></head>
<body><main>
<header><div><div class="eyebrow">MCP CSV　/　{database.upper()}　/　实体 {uid}</div>
<h1>{title}</h1><p>{side_note}未转换坐标。{declaration}</p></div>
<div class="source"><strong>离线工程报告</strong><br>{checked}<br>数据来自 MCP CSV，非 LS-PrePost 图像</div></header>
<noscript><ul>{''.join(fallback)}</ul>请启用本地 JavaScript 查看交互曲线与样本。</noscript>
<div id="app" hidden>
<div class="bar"><div id="sides" role="group" aria-label="选择数据序列">{''.join(selectors)}</div>
<span id="filename"></span></div>
<div class="metrics">
<section><h2>合力峰值 <small>{force}</small></h2><strong id="peak"></strong></section>
<section><h2>峰值时刻 <small>{time}</small></h2><strong id="peakTime"></strong></section>
<section><h2>末时刻冲量 <small>{impulse}</small></h2><div id="last"></div></section>
</div>
<div class="layout"><article>
<div class="bar"><h2>力时程 <small>{force}</small></h2><div id="legend" role="group" aria-label="显示或隐藏分量">
<button class="c4" aria-pressed="true">合力</button><button class="c1" aria-pressed="true">X</button>
<button class="c2" aria-pressed="true">Y</button><button class="c3" aria-pressed="true">Z</button></div></div>
<svg id="forces" role="img" aria-label="合力及三个分量随时间变化"></svg>
<div class="bar divider"><h2>分量冲量 <small>{impulse}</small></h2><small>时间 / {time}</small></div>
<svg id="impulses" role="img" aria-label="三个分量的累计冲量"></svg>
<p id="single" hidden>仅有一个样本，无法计算冲量。</p>
<p class="hint">点击曲线或拖动滑块查看最近的原始样本。<span id="thin"></span></p>
</article>
<aside><div class="bar"><h2>样本读数</h2><button id="goPeak">定位峰值</button></div>
<p id="position" aria-live="polite"></p><div class="slider">
<button id="prev" aria-label="上一个样本">−</button><input type="range" min="0" step="1" id="cursor" aria-label="样本位置">
<button id="next" aria-label="下一个样本">+</button></div>
<p>时刻 <b id="time"></b> {time}</p>
<table><thead><tr><th>分量</th><th>力<br>{force}</th><th>冲量<br>{impulse}</th></tr></thead><tbody id="reading"></tbody></table>
<p class="method">合力按同一时刻三个分量的欧氏范数计算。并列峰值取首次出现的样本。</p>
<p>冲量从首个样本起，按每个分量的正负号做梯形积分。单点无法积分。</p>
</aside></div>
<section class="details"><div class="bar"><h2>样本明细</h2><div class="pages">
<button id="back">上一页</button><span id="page"></span><button id="forward">下一页</button></div></div>
<div class="scroll"><table><thead><tr><th>序号</th><th>时间 / {time}</th><th>合力 / {force}</th>
<th>Fx</th><th>Fy</th><th>Fz</th><th>Ix</th><th>Iy</th><th>Iz</th></tr></thead><tbody id="samples"></tbody></table></div>
<p class="hint">力分量 / {force}　·　冲量分量 / {impulse}　·　横线表示无数据。表中数值经显示舍入，完整精度见对应 CSV。</p>
</section></div></main><script>{script}</script></body></html>"""


_CSS = """
:root{color-scheme:light;--ink:#142c45;--muted:#486177;--line:#d8e2ed;--blue:#194eae}
*{box-sizing:border-box}body{margin:0;background:#f2f6fa;color:var(--ink);font:15px/1.55 system-ui,"Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums}main{max-width:1280px;padding:32px 28px 52px;margin:auto;overflow-wrap:anywhere}
header,.bar,.slider,.pages,#legend,#sides{display:flex;align-items:center;gap:10px}
header,.bar{justify-content:space-between;flex-wrap:wrap}header{margin-bottom:22px}
.eyebrow{font-weight:700;font-size:12px;color:var(--blue);letter-spacing:.08em}h1{font-size:32px;letter-spacing:.02em;margin:4px 0}
p,.source,#filename,.pages{color:var(--muted);font-size:14px;margin:0}.source{text-align:right;line-height:1.8}.source strong{color:var(--ink)}
button,input{font:inherit;cursor:pointer}button{color:var(--blue);font-size:14px;font-weight:600;border:1px solid var(--line);
padding:6px 12px;background:white;border-radius:7px}button:hover:not(:disabled){border-color:currentColor}
button:disabled{color:#8192a5;cursor:default}button:focus-visible,input:focus-visible{outline:3px solid #4289e6;outline-offset:2px}
#sides{gap:4px;flex-wrap:wrap}#sides [aria-pressed=true]{color:white;background:var(--blue);border-color:var(--blue)}
.metrics,.layout{display:grid;grid-template-columns:1fr 1fr 1.45fr;gap:16px;margin-top:16px}
.layout{grid-template-columns:minmax(0,2.4fr) minmax(305px,1fr)}
article,section,aside{background:white;border:1px solid var(--line);border-radius:14px;min-width:0;padding:20px 22px}
h2{font-size:16px;margin:0}small,.hint{font-weight:400;font-size:13px;color:var(--muted)}h2 small{margin-left:5px}
.metrics strong{display:block;color:var(--blue);font-size:clamp(22px,2.6vw,32px);margin-top:4px;line-height:1.5}
#last{display:flex;gap:15px;flex-wrap:wrap;font-size:17px;font-weight:650;margin-top:10px}
.c1{color:#007568}.c2{color:#b54c0a}.c3{color:#7950ad}.c4{color:var(--blue)}
#legend{gap:6px}#legend button{padding:3px 10px;border:1px solid currentColor}
#legend [aria-pressed=false]{color:#68798a;border-color:var(--line);text-decoration:line-through}
svg{display:block;width:100%;height:222px;cursor:crosshair;touch-action:pan-y}
[hidden]{display:none!important}svg text{font-size:11px;fill:var(--muted)}.grid{stroke:#e0e8f0}.zero{stroke:#9cb0c7}
.trace{stroke:currentColor;fill:none;stroke-width:1.8;stroke-linejoin:round}.trace.c4{stroke-width:2.8}
.guide{stroke:#637f9a;stroke-dasharray:4 3}.dot{fill:currentColor;stroke:white;stroke-width:1.2}
.divider,.method{margin-top:16px;border-top:1px solid var(--line);padding-top:16px}
aside p,.hint{margin-top:12px}.slider{margin-top:8px}.slider button{padding:3px 10px}.slider input{min-width:0;width:100%;accent-color:var(--blue)}
#time{font-weight:700;color:var(--ink);font-size:18px}#single{margin:18px 0;background:#f3f7fb;padding:12px}
table{border-collapse:collapse;width:100%;margin-top:14px;text-align:right;font-size:14px}
th,td{border-bottom:1px solid #e4ebf2;padding:10px 6px}th{font-size:13px;color:var(--muted);background:#f6f9fc}
:is(th,td):first-child{text-align:left}aside td:first-child{font-weight:bold}aside table{table-layout:fixed}
aside :is(th,td):first-child{width:48px}.details{margin-top:16px}.scroll{overflow:auto}.scroll table{white-space:nowrap}
.scroll td{padding:5px 8px}.scroll button{border:0;background:transparent;padding:4px 8px;text-decoration:underline}
tr[aria-current=true]{background:#e8f1ff}.pages{flex-wrap:wrap}
@media(max-width:900px){.layout{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr}.metrics section:last-child{grid-column:1/-1}}
@media(max-width:640px){main{padding:18px 10px}.source{text-align:left}h1{font-size:27px}.layout,.metrics{gap:9px;margin-top:9px}
article,section,aside{padding:14px 12px}.metrics strong{font-size:20px}#last{font-size:15px}h2{font-size:15px}.details{margin-top:9px}}
"""


_SCRIPT = r"""
'use strict';
const data = __DATA__;
const el = id => document.getElementById(id);
const labels = ['', 'X', 'Y', 'Z', '合力'];
const toggles = [...el('legend').children], sides = [...el('sides').children];
const order = [4,1,2,3], pageSize = 10;
let rows, peak, index, charts, currentPage;
function fmt(v, digits=7) {
  if (v === null) return '—';
  if (v === 0) return '0';
  return Number(v.toPrecision(digits)).toString();
}
function put(parent, tag, text, cls='') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = cls;
  parent.append(node);
  return node;
}
function svg(parent, tag, attrs, text='') {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
  node.textContent = text;
  parent.append(node);
  return node;
}
function ratio(v, lo, hi) {
  if (hi === lo) return 0.5;
  return Number.isFinite(hi-lo) ? (v-lo)/(hi-lo) : (v/2-lo/2)/(hi/2-lo/2);
}
// For dense data, keep first, last and both signed extrema within each pixel in time order.
function trace(column, x, y, dense) {
  let path = '';
  for (let i=0; i<rows.length;) {
    let j=i+1, low=i, high=i;
    const pixel = Math.floor(x(i));
    while (dense && j<rows.length && Math.floor(x(j)) === pixel) {
      if (rows[j][column] < rows[low][column]) low=j;
      if (rows[j][column] > rows[high][column]) high=j;
      ++j;
    }
    const keep = j===i+1 ? [i] : [...new Set([i, Math.min(low,high), Math.max(low,high), j-1])];
    for (const k of keep) path += (path ? 'L' : 'M') + x(k).toFixed(2) + ' ' + y(rows[k][column]).toFixed(2);
    i=j;
  }
  return path;
}
function chart(id, columns) {
  const root=el(id), width=Math.max(root.clientWidth,240), left=75, right=width-31, top=15, bottom=190;
  root.replaceChildren();
  root.setAttribute('viewBox','0 0 '+width+' 222');
  const first=rows[0][0], last=rows[rows.length-1][0];
  let lo=0, hi=0;
  for (const row of rows) for (const col of columns) {
    lo=Math.min(lo,row[col]); hi=Math.max(hi,row[col]);
  }
  if (hi === lo) { lo=-1; hi=1; }
  const x = i => left + (right-left)*ratio(rows[i][0],first,last);
  const y = value => bottom - (bottom-top)*ratio(value,lo,hi);
  for (let i=0; i<=4; ++i) {
    const t=i/4, raw=lo*(1-t)+hi*t;
    // Label a grid line within one pixel of the zero axis at zero. Keep raw samples intact.
    const value=Math.abs(y(raw)-y(0))<1 ? 0 : raw, pos=y(value);
    svg(root,'line',{x1:left,x2:right,y1:pos,y2:pos,class:'grid'});
    svg(root,'text',{x:left-8,y:pos+4,'text-anchor':'end'},fmt(value,4));
  }
  svg(root,'line',{x1:left,x2:right,y1:y(0),y2:y(0),class:'zero'});
  const ticks=rows.length===1 ? [0.5] : width<440 ? [0,0.5,1] : [0,0.25,0.5,0.75,1];
  for (const t of ticks) {
    const pos=left+(right-left)*t;
    svg(root,'text',{x:pos,y:211,'text-anchor':'middle'},fmt(first*(1-t)+last*t,4));
  }
  const dense=rows.length>width*3;
  const dots=[];
  for (const col of columns) {
    const color=col>4 ? col-4 : col, cls='c'+color;
    if (toggles[order.indexOf(color)].getAttribute('aria-pressed')==='false') continue;
    svg(root,'path',{d:trace(col,x,y,dense),class:'trace '+cls});
    dots.push([col,svg(root,'circle',{r:4.5,class:'dot '+cls})]);
  }
  const line=svg(root,'line',{y1:top,y2:bottom,class:'guide'});
  root.onclick = event => {
    const p=event.clientX-root.getBoundingClientRect().left;
    let a=0,b=rows.length-1;
    while (a<b) { const m=Math.floor((a+b)/2); if (x(m)<p) a=m+1; else b=m; }
    pick(a && p-x(a-1)<x(a)-p ? a-1 : a);
  };
  return i => {
    const pos=x(i);
    line.setAttribute('x1',pos); line.setAttribute('x2',pos);
    for (const [col,dot] of dots) { dot.setAttribute('cx',pos); dot.setAttribute('cy',y(rows[i][col])); }
  };
}
function page(p) {
  const count=Math.ceil(rows.length/pageSize);
  currentPage=Math.max(0,Math.min(count-1,p));
  el('page').textContent=(currentPage+1)+' / '+count;
  el('back').disabled=currentPage===0;
  el('forward').disabled=currentPage===count-1;
  const start=currentPage*pageSize, body=el('samples');
  body.replaceChildren();
  for (let i=start;i<Math.min(start+pageSize,rows.length);i++) {
    const row=put(body,'tr','');
    row.setAttribute('aria-current',String(i===index));
    const btn=put(put(row,'td',''),'button',String(i+1));
    btn.onclick=()=>pick(i);
    for (const col of [0,4,1,2,3,5,6,7]) put(row,'td',fmt(rows[i][col]));
  }
}
function pick(i) {
  index=Math.max(0,Math.min(rows.length-1,i));
  const row=rows[index], slider=el('cursor');
  slider.value=index;
  slider.setAttribute('aria-valuetext','样本 '+(index+1)+'，时刻 '+row[0]);
  el('position').textContent='第 '+(index+1)+' / '+rows.length+' 个样本'+(index===peak?'　·　合力峰值':'');
  el('time').textContent=fmt(row[0],10);
  el('prev').disabled=index===0; el('next').disabled=index===rows.length-1;
  el('reading').replaceChildren();
  for (const k of order) {
    const tr=put(el('reading'),'tr','');
    put(tr,'td',labels[k],'c'+k); put(tr,'td',fmt(row[k])); put(tr,'td',fmt(k===4 ? null : row[k+4]));
  }
  for (const update of charts) update(index);
  page(Math.floor(index/pageSize));
}
function draw() {
  charts=[chart('forces',[1,2,3,4])];
  const single=rows.length===1, show=!single && toggles.slice(1).some(btn=>btn.getAttribute('aria-pressed')==='true');
  el('single').hidden=show;
  el('single').textContent=single?'仅有一个样本，无法计算冲量。':'已隐藏全部分量。选择 X、Y 或 Z 查看冲量。';
  if (show) {
    el('impulses').removeAttribute('hidden');
    charts.push(chart('impulses',[5,6,7]));
  } else el('impulses').setAttribute('hidden','');
  el('thin').textContent=rows.length>Math.max(el('forces').clientWidth,240)*3?'密集曲线按像素保留首尾和极值，明细包含全部样本。':'';
  pick(index);
}
function select(n) {
  rows=data[n].rows; peak=data[n].peak; index=peak;
  sides.forEach((btn,i)=>btn.setAttribute('aria-pressed',String(i===n)));
  el('filename').textContent=sides[n].dataset.csv;
  el('peak').textContent=fmt(rows[peak][4]);
  el('peakTime').textContent=fmt(rows[peak][0],10);
  const end=rows[rows.length-1], single=rows.length===1;
  el('last').replaceChildren();
  if (single) el('last').textContent='单点，无法积分';
  else for (const i of [1,2,3]) put(el('last'),'span',labels[i]+' '+fmt(end[i+4]),'c'+i);
  el('cursor').max=rows.length-1; el('cursor').disabled=single;
  draw();
}
sides.forEach((btn,i)=>btn.onclick=()=>select(i));
toggles.forEach(btn=>btn.onclick=()=>{
  const pressed=btn.getAttribute('aria-pressed')==='true';
  if (pressed && toggles.filter(x=>x.getAttribute('aria-pressed')==='true').length===1) return;
  btn.setAttribute('aria-pressed',String(!pressed));
  draw();
});
el('goPeak').onclick=()=>pick(peak);
el('prev').onclick=()=>pick(index-1); el('next').onclick=()=>pick(index+1);
el('cursor').oninput=event=>pick(Number(event.target.value));
el('back').onclick=()=>page(currentPage-1); el('forward').onclick=()=>page(currentPage+1);
el('app').hidden=false;
select(0);
window.addEventListener('resize',draw);
"""
