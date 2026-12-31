<div lang="ko">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · **한국어** · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · LS-DYNA 전처리 및 후처리

AI 어시스턴트로 K 파일을 검사하고 메시를 편집할 수 있습니다. 시간 이력을 추출하고 로컬에 설치된 LS-PrePost에서 결과를 등고선도로 내보낼 수도 있습니다.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "버전별 호환성 및 제한 사항")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[갤러리](#gallery) · [설치](#install) · [빠른 시작](#quick) · [AI 어시스턴트 연결](#mcp) · [결과 검증](#impact) · [버전 호환성](#versions) · [자주 묻는 질문](#faq) · [개발 현황](#docs)

</div>

<a id="gallery"></a>

## 갤러리

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="쌍발 여객기 · 후퇴익, 윙렛 및 엔진 나셀"></a><br><b>쌍발 여객기</b><br><sub>후퇴익, 윙렛 및 엔진 나셀</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="터보팬 엔진 · 케이싱 절개부로 보이는 여러 단의 회전익과 고정익"></a><br><b>터보팬 엔진</b><br><sub>케이싱 절개부로 보이는 여러 단의 회전익과 고정익</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="원심 임펠러 · 곡선형 날개 12개와 육면체 요소 19,248개"></a><br><b>원심 임펠러</b><br><sub>곡선형 날개 12개와 육면체 요소 19,248개</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="샌드위치 패널 · 상부 표면재를 일부 제거해 드러난 벌집형 코어와 하부 표면재"></a><br><b>샌드위치 패널</b><br><sub>상부 표면재를 일부 제거해 드러난 벌집형 코어와 하부 표면재</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="닫힌 도개교 · 양쪽 가동 경간 끝에 있는 측정점 사이의 거리는 0.280 m"></a><br><b>닫힌 도개교</b><br><sub>양쪽 가동 경간 끝에 있는 측정점 사이의 거리는 0.280 m</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="두 경간을 각각 55° 들어 올린 도개교 · 측정점 사이의 거리가 22.335 m로 증가"></a><br><b>두 경간을 각각 55° 들어 올린 도개교</b><br><sub>측정점 사이의 거리가 22.335 m로 증가</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="곡선 고가 선로 · 레일, 체결 장치 및 침목"></a><br><b>곡선 고가 선로</b><br><sub>레일, 체결 장치 및 침목</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="철도용 탱크 화차 · 탱크, 하부 프레임 및 윤축"></a><br><b>철도용 탱크 화차</b><br><sub>탱크, 하부 프레임 및 윤축</sub></td>
</tr>
</table>

곡선 선로의 끝단을 지나는 평면은 다른 부품과도 교차합니다. 두 레일의 절점만 선택하려면 절점 위치와 소속 파트를 함께 확인합니다.

1. `model_info`로 파트 10개의 목록을 확인합니다. 파트 1, 2, 3은 각각 레일의 두부, 복부, 저부입니다.
2. `query_entities`로 끝면의 절점 164개를 선택한 뒤, 이 선택 집합과 세 파트에 속한 절점 집합의 교집합을 구합니다. 안쪽 레일과 바깥쪽 레일에 각각 41개씩 총 **82개**의 절점이 남습니다.
3. `create_entities`로 선택한 절점을 모델 사본의 절점 세트 **8201**에 저장합니다. 사본을 다시 읽어 절점 ID 82개를 하나씩 대조하고, 원본의 절점 좌표와 요소 연결 정보가 그대로 유지되는지 확인합니다.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## 설치

Git, Python 3.11 이상, [uv](https://docs.astral.sh/uv/getting-started/installation/)를 설치하세요. PowerShell 7.3 이상에서 같은 세션을 유지한 채 아래 명령을 순서대로 실행하세요.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

`results` 옵션은 LASSO 결과 판독기를 설치하고 `pydyna` 옵션은 키워드 처리를 지원합니다. 다음 예제에는 기본 패키지만 있으면 됩니다.

<a id="quick"></a>

## 빠른 시작

### 한 모서리를 공유하는 셸 요소 두 개 만들기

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

`panels.k`를 확인하세요. 파트 7과 9에는 셸 요소가 하나씩 있으며 두 파트 모두 단면 1과 재료 1을 사용합니다. 서로 다른 종류의 세트에 ID 31이 쓰이므로 조회할 때 세트 종류와 ID를 함께 지정하세요.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

`X = 0` 평면 위의 절점을 선택하고 사본을 저장하세요. `$copy.data.main`에 저장된 파일에서 절점 세트 61에 절점 23과 37이 있는지 확인하세요. 원본이 그대로라면 마지막 줄은 `True`를 반환합니다.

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

## AI 어시스턴트 연결

MCP 클라이언트에 `stdio` 방식의 로컬 서버를 추가하세요. 예제 경로를 실제 경로로 바꾸고 클라이언트에서 `uv`를 실행할 수 있는지 확인하세요. 설정한 작업 폴더에 `panels.k`를 복사하세요.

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

> `model_info`로 `panels.k`를 검사하고 각 파트의 ID, 이름, 재료, 단면을 알려 줘. 원본 파일은 변경하지 마.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## 결과 검증

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Ansys 공개 예제 파일 17개를 같은 폴더에 내려받으세요. 16번째 상태에서 폰 미세스 응력이 가장 높은 활성 솔리드 요소를 찾고, 해당 요소의 응력 시간 이력을 추출하세요.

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

솔리드 요소 5,664개 중 614개가 삭제되었습니다. 활성 요소 5,050개 중 요소 1722의 응력이 약 0.01781219로 가장 높습니다. 이 요소는 15번째 상태에서 처음 최댓값에 도달하고 16번째 상태에서도 같은 값을 유지합니다. 변환 전 모델의 단위계를 확인하세요.

<a id="versions"></a>

## 버전 호환성

주요 검증 환경은 Windows용 LS-PrePost 4.13.4입니다. PNG 일괄 내보내기는 4.10, 4.11, 4.12, 4.13, 4.14에서 확인했습니다. 4.11은 개발 브랜치에서만 검증했으며 `main` 브랜치에서는 실행 전에 차단됩니다. 4.8은 제한적으로 지원합니다.

[설치](docs/INSTALL.md) · [호환성](docs/COMPATIBILITY.md) · [알려진 문제](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## 자주 묻는 질문

### LS-PrePost를 설치해야 하나요?

K 파일만 읽을 때는 `LSPP_EXECUTABLE`을 생략할 수 있습니다. LS-PrePost에서 이미지를 만들거나 스크립트를 실행하려면 실행 파일 경로를 지정하세요.

### 도구가 세 개만 보이는 이유는 무엇인가요?

간소화 프로필은 작업 검색, 매개변수 조회, 실행을 위한 도구를 제공합니다. v0.4.0의 전체 프로필에서는 도구 163개를 직접 사용할 수 있습니다.

### 파일은 어디에 있나요?

상대 경로의 기준은 `LSPP_WORKSPACE`입니다. 추가로 허용할 입력 폴더는 `LSPP_ALLOWED_ROOTS`에 지정하세요. 신뢰할 수 있는 스크립트만 실행하세요.

<a id="docs"></a>

## 개발 현황

<!-- tasks:begin -->
| 분류 | 작업 | 상태 | 목표 버전 |
|---|---|---|---|
| 전처리 | P01 모델 구성 확인 | 부분 구현 | v0.5 |
| 전처리 | P02 파일 포함 구조를 유지하면서 키워드 카드 읽기, 수정, 추가 및 삭제 | 부분 구현 | v0.5 |
| 전처리 | P03 재료, 단면 및 파트 생성과 연결 | 부분 구현 | v0.5 |
| 전처리 | P04 세트 생성 | 부분 구현 | v0.5 |
| 전처리 | P05 경계 조건 및 하중 | 부분 구현 | v0.5 |
| 전처리 | P06 접촉 정의 및 초기 관통 검사 | 부분 구현 | v0.5 |
| 전처리 | P07 정렬 격자 생성 | 부분 구현 | v0.6 |
| 전처리 | P08 격자 편집 | 부분 구현 | v0.5 |
| 전처리 | P09 모델 검사 | 부분 구현 | v0.5 |
| 전처리 | P10 제어 및 출력 카드 | 부분 구현 | v0.5 |
| 전처리 | P11 저장 후 LS-PrePost에서 다시 열어 검증 | 부분 구현 | v0.5 |
| 전처리 | P12 조인트 및 강체 연결 | 부분 구현 | v0.5 |
| 후처리 | Q01 결과 개요 | 부분 구현 | v0.5 |
| 후처리 | Q02 등고선도 작성 | 부분 구현 | v0.5 |
| 후처리 | Q03 필드 데이터 추출 | 부분 구현 | v0.5 |
| 후처리 | Q04 공학량 및 파손 마스크 | 검수 완료 | v0.5 |
| 후처리 | Q05 시간이력 곡선 | 부분 구현 | v0.5 |
| 후처리 | Q06 모든 binout 및 ASCII 데이터베이스의 곡선 | 부분 구현 | v0.5 |
| 후처리 | Q07 곡선 연산 | 부분 구현 | v0.5 |
| 후처리 | Q08 XYPlot 그래프 작성 | 검수 완료 | v0.5 |
| 후처리 | Q09 애니메이션 내보내기 | 부분 구현 | v0.5 |
| 후처리 | Q10 단면력 및 절단면 | 미구현 | v0.6 |
| 후처리 | Q11 측정 | 부분 구현 | v0.6 |
| 후처리 | Q12 에너지 검사 | 부분 구현 | v0.5 |
| 자동화 | A01 명령 표시줄에서 기본 명령 개별 실행 | 검수 완료 | v0.5 |
| 자동화 | A02 cfile 명령 시퀀스 | 검수 완료 | v0.5 |
| 자동화 | A03 SCL 스크립트 | 검수 완료 | v0.5 |
| 자동화 | A04 내장 Python 스크립트 | 검수 완료 | v0.5 |
| 자동화 | A05 네이티브 매크로 실행 | 부분 구현 | v0.5 |
| 자동화 | A06 매크로 설치 및 단축키 관리 | 미구현 | v0.6 |
| 자동화 | A07 기록한 명령을 레시피로 변환 | 부분 구현 | v0.5 |
| 자동화 | A08 레시피 라이브러리 | 부분 구현 | v0.5 |
| 자동화 | A09 매개변수 기반 일괄 실행 | 부분 구현 | v0.5 |
| 자동화 | A10 지식 베이스 검색 | 부분 구현 | v0.5 |
| 공통 | G01 뷰 제어 | 부분 구현 | v0.5 |
| 공통 | G02 표시 제어 | 부분 구현 | v0.6 |
| 공통 | G03 통합 선택 도구 | 부분 구현 | v0.5 |
| 공통 | G04 엔티티 식별 | 부분 구현 | v0.5 |
<!-- tasks:end -->

**전체 가이드** · [English](README.md) · [简体中文](README.zh-CN.md)

[출처 및 라이선스](README.md#license) · [MIT](LICENSE) · [↑ 맨 위로](#top)

</div>
