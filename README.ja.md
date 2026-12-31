<div lang="ja">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · **日本語**
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · LS-DYNA のプリ・ポスト処理

AI アシスタントを使って K ファイルの確認、メッシュの編集、時刻歴データの抽出ができます。ローカルにインストールした LS-PrePost でコンター図を書き出すこともできます。

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "バージョン別の互換性と制限事項")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[ギャラリー](#gallery) · [インストール](#install) · [クイックスタート](#quick) · [AI アシスタントとの接続](#mcp) · [結果の検証](#impact) · [対応バージョン](#versions) · [よくある質問](#faq) · [開発状況](#docs)

</div>

<a id="gallery"></a>

## ギャラリー

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="双発旅客機 · 後退翼、ウィングレット、エンジンナセル"></a><br><b>双発旅客機</b><br><sub>後退翼、ウィングレット、エンジンナセル</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="ターボファンエンジン · ケーシングの切り欠きから見える多段の動翼と静翼"></a><br><b>ターボファンエンジン</b><br><sub>ケーシングの切り欠きから見える多段の動翼と静翼</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="遠心羽根車 · 12枚の湾曲した羽根と19,248個の六面体要素"></a><br><b>遠心羽根車</b><br><sub>12枚の湾曲した羽根と19,248個の六面体要素</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="サンドイッチパネル · 上面材の一部を切り欠いてハニカムコアと下面材を表示"></a><br><b>サンドイッチパネル</b><br><sub>上面材の一部を切り欠いてハニカムコアと下面材を表示</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="閉じた跳開橋 · 左右の可動桁の先端にある測定点間の距離は0.280 m"></a><br><b>閉じた跳開橋</b><br><sub>左右の可動桁の先端にある測定点間の距離は0.280 m</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="両側の可動桁をそれぞれ55°上げた跳開橋 · 測定点間の距離は22.335 mに拡大"></a><br><b>両側の可動桁をそれぞれ55°上げた跳開橋</b><br><sub>測定点間の距離は22.335 mに拡大</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="高架軌道の曲線区間 · レール、締結装置、まくらぎ"></a><br><b>高架軌道の曲線区間</b><br><sub>レール、締結装置、まくらぎ</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="鉄道用タンク車 · タンク、台枠、輪軸"></a><br><b>鉄道用タンク車</b><br><sub>タンク、台枠、輪軸</sub></td>
</tr>
</table>

曲線区間の端面を含む平面は、レール以外の部材とも交差します。左右のレールの節点だけを抽出するには、位置と所属パートの両方で絞り込みます。

1. `model_info` で10個のパートを一覧表示します。パート1、2、3は、それぞれレールの頭部、腹部、底部に対応します。
2. `query_entities` で端面上の164節点を選び、このうち3つのパートのいずれかに属する節点だけを残します。内軌と外軌にそれぞれ41節点ずつ、合計 **82節点** になります。
3. `create_entities` で選択した節点をモデルのコピーに節点セット **8201** として保存します。コピーを読み直して82個の節点IDを一つずつ照合し、節点座標と要素の接続情報が元のモデルと同じであることを確認します。

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## インストール

Git、Python 3.11 以上、[uv](https://docs.astral.sh/uv/getting-started/installation/) を用意します。以下のコマンドは PowerShell 7.3 以上の同じセッションで順番に実行してください。

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

`results` で結果の読み取りに使う LASSO を、`pydyna` でキーワード処理に必要なパッケージを追加します。次の例は基本パッケージだけで実行できます。

<a id="quick"></a>

## クイックスタート

### 一辺を共有する 2 つのシェル要素を作成する

```powershell
$env:LSPP_WORKSPACE = Join-Path $env:TEMP ('lspp-' + [guid]::NewGuid().ToString('N'))
New-Item -Path $env:LSPP_WORKSPACE -ItemType Directory -ErrorAction Stop | Out-Null
$model = Join-Path $env:LSPP_WORKSPACE 'panels.k'
@'
*KEYWORD
*TITLE
Two unit panels with a common edge
*NODE
11,-1,0,2
23,0,0,2
37,0,1,2
41,-1,1,2
53,1,0,2
67,1,1,2
*ELEMENT_SHELL
105,7,11,23,37,41
207,9,23,53,67,37
*PART
Left
7,1,1
*PART
Right
9,1,1
*SECTION_SHELL
1,2
0.1,0.1,0.1,0.1
*MAT_ELASTIC
1,1,100,0.3
*SET_NODE_LIST
31
11,23,37,41
*SET_NODE_LIST
35
23,53,67,37
*SET_SHELL_LIST
31
105,207
*SET_PART_LIST
31
7,9
*END
'@ | Set-Content -LiteralPath $model -Encoding ascii
```

`panels.k` を確認します。パート 7 と 9 はシェル要素を 1 つずつ持ち、どちらも断面 1 と材料 1 を使います。異なる種類のセットに同じ ID 31 が使われているため、検索時には種類と ID の両方を指定してください。

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

平面 `X = 0` 上の節点を選択し、コピーを保存します。`$copy.data.main` が示すファイルの節点セット 61 に節点 23 と 37 が含まれることを確認してください。元のファイルに変更がなければ、最後の行で `True` が返ります。

```powershell
$before = (Get-FileHash -LiteralPath $model).Hash
$edit = @{
    model = $model
    entities = @(
        @{
            op = 'create_set'
            kind = 'node'
            sid = 61
            select = @{ plane = @{ point = @(0,0,0); normal = @(1,0,0) } }
        }
    )
} | ConvertTo-Json -Depth 8 -Compress
$copy = uv run --no-sync lspp create_entities --json $edit | ConvertFrom-Json
if ($copy.status -ne 'succeeded') { throw ($copy.error | ConvertTo-Json) }
$next = @{ model = $copy.data.main } | ConvertTo-Json -Compress
$after = uv run --no-sync lspp model_info --json $next | ConvertFrom-Json
$after.data.sets | Format-Table keyword, sid, members
$check = uv run --no-sync lspp check_model --json $next | ConvertFrom-Json
$check.data.references | Select-Object dangling, duplicates
$before -eq (Get-FileHash -LiteralPath $model).Hash
```

<a id="mcp"></a>

## AI アシスタントとの接続

MCP クライアントに `stdio` 接続のローカルサーバーを追加します。パスを実際の環境に合わせ、クライアントから `uv` を実行できることを確認してください。設定した作業フォルダーに `panels.k` をコピーします。

```json
{
  "mcpServers": {
    "ls-prepost": {
      "command": "uv",
      "args": ["--directory", "D:/work/LS-PrePost-MCP", "run", "--no-sync", "ls-prepost-mcp"],
      "env": {
        "LSPP_WORKSPACE": "D:/lspp-jobs",
        "LSPP_ALLOWED_ROOTS": "D:/models;D:/results",
        "LSPP_EXECUTABLE": "C:/path/to/lsprepost4.13.exe",
        "LSPP_TOOL_PROFILE": "compact"
      }
    }
  }
}
```

> `model_info` で `panels.k` を調べて、各パートの ID、名前、材料、断面を一覧にしてください。元のファイルは変更しないでください。

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## 結果の検証

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Ansys の公開例の 17 ファイルを同じフォルダーにダウンロードします。状態 16 でミーゼス応力が最大となる有効なソリッド要素を特定し、その要素の応力の時刻歴を抽出します。

```powershell
$base = 'https://raw.githubusercontent.com/ansys/example-data/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile'
$folder = Join-Path $env:LSPP_WORKSPACE 'd3plot_projectile'
New-Item -Path $folder -ItemType Directory -ErrorAction Stop | Out-Null
$files = @('d3plot') + (1..16 | ForEach-Object { 'd3plot{0:D2}' -f $_ })
foreach ($file in $files) {
    Invoke-WebRequest -Uri "$base/$file" -OutFile (Join-Path $folder $file) -ErrorAction Stop
}
$source = Join-Path $folder 'd3plot'
Get-FileHash $source -Algorithm SHA256
```

```powershell
$field = @{
    path = $source
    family = 'solid'
    quantity = 'von_mises'
    state = 16
    mask = 'alive'
    units = 'as_stored'
} | ConvertTo-Json -Compress
$result = uv run --no-sync lspp extract_field --json $field | ConvertFrom-Json
$result.data.extrema.max
$result.data.row_count
```

```powershell
$history = @{
    path = $source
    domain = 'solid'
    quantity = 'von_mises'
    entity_ids = @($result.data.extrema.max.id)
    units = 'as_stored'
    time_units = 'as_stored'
} | ConvertTo-Json -Depth 4 -Compress
$curve = uv run --no-sync lspp extract_history --json $history | ConvertFrom-Json
$curve.status
$curve.data.total_samples
$curve.artifacts | Format-Table path, verification
Get-Content -LiteralPath $curve.artifacts[0].path -Tail 2
```

ソリッド要素 5,664 個のうち 614 個が削除されています。有効な 5,050 個の中で、要素 1722 の応力が最大で、約 0.01781219 です。この要素は状態 15 で初めて最大値に達し、状態 16 でも同じ値を示します。換算の前にモデルの単位系を確認してください。

<a id="versions"></a>

## 対応バージョン

主な検証環境は Windows 版 LS-PrePost 4.13.4 です。PNG の一括出力は 4.10、4.11、4.12、4.13、4.14 で確認しました。4.11 は開発ブランチでのみ検証しており、`main` では起動前に拒否されます。4.8 のサポートは限定的です。

[インストール](docs/INSTALL.md) · [互換性](docs/COMPATIBILITY.md) · [既知の問題](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## よくある質問

### LS-PrePost のインストールは必要ですか？

K ファイルを読むだけなら `LSPP_EXECUTABLE` は省略できます。LS-PrePost で画像を作成したりスクリプトを実行したりする場合は、実行ファイルのパスを指定します。

### ツールが 3 つしか表示されないのはなぜですか？

コンパクトプロファイルでは操作の検索、引数の確認、実行を行えます。v0.4.0 のフルプロファイルでは 163 個のツールを直接呼び出せます。

### ファイルはどこにありますか？

相対パスの基準は `LSPP_WORKSPACE` です。追加で許可する入力フォルダーを `LSPP_ALLOWED_ROOTS` に指定します。信頼できるスクリプトだけを実行してください。

<a id="docs"></a>

## 開発状況

<!-- tasks:begin -->
| 分類 | タスク | 状態 | 対象バージョン |
|---|---|---|---|
| 前処理 | P01 モデル構成の確認 | 一部実装済み | v0.5 |
| 前処理 | P02 インクルード構造を保持したキーワードカードの読み取り・編集・追加・削除 | 一部実装済み | v0.5 |
| 前処理 | P03 材料・断面・パートの作成と関連付け | 一部実装済み | v0.5 |
| 前処理 | P04 セットの作成 | 一部実装済み | v0.5 |
| 前処理 | P05 境界条件と荷重 | 一部実装済み | v0.5 |
| 前処理 | P06 接触の定義と初期貫通のチェック | 一部実装済み | v0.5 |
| 前処理 | P07 構造格子の生成 | 一部実装済み | v0.6 |
| 前処理 | P08 メッシュの編集 | 一部実装済み | v0.5 |
| 前処理 | P09 モデルのチェック | 一部実装済み | v0.5 |
| 前処理 | P10 制御カードと出力カード | 一部実装済み | v0.5 |
| 前処理 | P11 保存後にLS-PrePostで開き直して検証 | 一部実装済み | v0.5 |
| 前処理 | P12 ジョイントと剛体の結合 | 一部実装済み | v0.5 |
| 後処理 | Q01 結果の概要 | 一部実装済み | v0.5 |
| 後処理 | Q02 コンター図の作成 | 一部実装済み | v0.5 |
| 後処理 | Q03 フィールドデータの抽出 | 一部実装済み | v0.5 |
| 後処理 | Q04 工学量と破損マスク | 受け入れ済み | v0.5 |
| 後処理 | Q05 時刻歴曲線 | 一部実装済み | v0.5 |
| 後処理 | Q06 すべてのbinoutおよびASCIIデータベースからの曲線抽出 | 一部実装済み | v0.5 |
| 後処理 | Q07 曲線の演算 | 一部実装済み | v0.5 |
| 後処理 | Q08 XYPlotによるグラフ作成 | 受け入れ済み | v0.5 |
| 後処理 | Q09 アニメーションのエクスポート | 一部実装済み | v0.5 |
| 後処理 | Q10 断面力と切断面 | 未実装 | v0.6 |
| 後処理 | Q11 計測 | 一部実装済み | v0.6 |
| 後処理 | Q12 エネルギーのチェック | 一部実装済み | v0.5 |
| 自動化 | A01 コマンドバーでのネイティブコマンドの個別実行 | 受け入れ済み | v0.5 |
| 自動化 | A02 cfileのコマンド列 | 受け入れ済み | v0.5 |
| 自動化 | A03 SCLスクリプト | 受け入れ済み | v0.5 |
| 自動化 | A04 組み込みPythonスクリプト | 受け入れ済み | v0.5 |
| 自動化 | A05 ネイティブマクロの実行 | 一部実装済み | v0.5 |
| 自動化 | A06 マクロのインストールとショートカットキーの管理 | 未実装 | v0.6 |
| 自動化 | A07 記録したコマンドのレシピ化 | 一部実装済み | v0.5 |
| 自動化 | A08 レシピライブラリ | 一部実装済み | v0.5 |
| 自動化 | A09 パラメータを指定したバッチ実行 | 一部実装済み | v0.5 |
| 自動化 | A10 ナレッジベースの検索 | 一部実装済み | v0.5 |
| 共通 | G01 ビュー制御 | 一部実装済み | v0.5 |
| 共通 | G02 表示制御 | 一部実装済み | v0.6 |
| 共通 | G03 統一選択ツール | 一部実装済み | v0.5 |
| 共通 | G04 エンティティの識別 | 一部実装済み | v0.5 |
<!-- tasks:end -->

**完全版ガイド** · [English](README.md) · [简体中文](README.zh-CN.md)

[出典とライセンス](README.md#license) · [MIT](LICENSE) · [↑ 先頭に戻る](#top)

</div>
