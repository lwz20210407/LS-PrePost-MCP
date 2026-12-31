<div lang="ru">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · **Русский** · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · Подготовка моделей и обработка результатов LS-DYNA

ИИ-ассистент может проверять K-файлы, редактировать сетку, извлекать временные зависимости и строить карты распределения величин с помощью локальной установки LS-PrePost.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Совместимость и ограничения")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Галерея](#gallery) · [Установка](#install) · [Быстрый старт](#quick) · [Подключение ИИ-ассистента](#mcp) · [Проверка результатов](#impact) · [Версии](#versions) · [Частые вопросы](#faq) · [Ход разработки](#docs)

</div>

<a id="gallery"></a>

## Галерея

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Двухдвигательный пассажирский самолёт · Стреловидное крыло, законцовки и мотогондолы"></a><br><b>Двухдвигательный пассажирский самолёт</b><br><sub>Стреловидное крыло, законцовки и мотогондолы</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Двухконтурный турбореактивный двигатель · В разрезе корпуса видны ряды рабочих и направляющих лопаток"></a><br><b>Двухконтурный турбореактивный двигатель</b><br><sub>В разрезе корпуса видны ряды рабочих и направляющих лопаток</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Центробежное рабочее колесо · 12 изогнутых лопаток и 19 248 шестигранных элементов"></a><br><b>Центробежное рабочее колесо</b><br><sub>12 изогнутых лопаток и 19 248 шестигранных элементов</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Трёхслойная панель · Через вырез в верхней обшивке видны сотовый заполнитель и нижняя обшивка"></a><br><b>Трёхслойная панель</b><br><sub>Через вырез в верхней обшивке видны сотовый заполнитель и нижняя обшивка</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Разводной мост в сведённом положении · Расстояние между контрольными точками на концах крыльев составляет 0,280 м"></a><br><b>Разводной мост в сведённом положении</b><br><sub>Расстояние между контрольными точками на концах крыльев составляет 0,280 м</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Оба крыла подняты на 55° · Расстояние между контрольными точками увеличилось до 22,335 м"></a><br><b>Оба крыла подняты на 55°</b><br><sub>Расстояние между контрольными точками увеличилось до 22,335 м</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Криволинейный участок пути на эстакаде · Рельсы, скрепления и шпалы"></a><br><b>Криволинейный участок пути на эстакаде</b><br><sub>Рельсы, скрепления и шпалы</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Вагон-цистерна · Котёл, рама и колёсные пары"></a><br><b>Вагон-цистерна</b><br><sub>Котёл, рама и колёсные пары</sub></td>
</tr>
</table>

Торцевая плоскость криволинейного участка пути пересекает и другие детали. Чтобы выделить только узлы рельсов, учитывайте и положение узла, и его принадлежность к детали.

1. Получите список из 10 деталей с помощью `model_info`. Детали 1, 2 и 3 соответствуют головке, шейке и подошве рельса.
2. С помощью `query_entities` выберите 164 узла на торце и найдите пересечение этой выборки с множеством узлов трёх деталей. Останется **82 узла**, по 41 на внутреннем и наружном рельсах.
3. С помощью `create_entities` сохраните выборку в копии модели как набор узлов **8201**. Повторно прочитайте копию, сверьте все 82 идентификатора и убедитесь, что координаты узлов и связность элементов не изменились.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Установка

Установите Git, Python 3.11 или новее и [uv](https://docs.astral.sh/uv/getting-started/installation/). Выполняйте команды в одном сеансе PowerShell версии 7.3 или новее.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

Опция `results` устанавливает модуль LASSO для чтения результатов, а `pydyna` добавляет поддержку ключевых слов LS-DYNA. Для этого примера достаточно базовых зависимостей.

<a id="quick"></a>

## Быстрый старт

### Создание двух оболочечных элементов с общим ребром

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

Проверьте файл `panels.k`. Детали 7 и 9 содержат по одному оболочечному элементу. Обеим назначены сечение 1 и материал 1. Номер 31 используется в нескольких наборах разных типов, поэтому указывайте и тип, и номер набора.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Выберите узлы на плоскости `X = 0` и сохраните копию. Убедитесь, что в файле `$copy.data.main` набор 61 содержит узлы 23 и 37. Если исходный файл не изменился, последняя команда вернёт `True`.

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

## Подключение ИИ-ассистента

Добавьте локальный сервер MCP с транспортом `stdio`. Замените пути в примере и убедитесь, что клиент может запустить `uv`. Скопируйте `panels.k` в указанную рабочую папку.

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

> Проверь файл `panels.k` с помощью `model_info`. Для каждой детали укажи номер, название, материал и сечение. Сохрани исходный файл без изменений.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Проверка результатов

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Скачайте 17 файлов открытого примера Ansys в одну папку. Для состояния 16 найдите активный объёмный элемент с наибольшим эквивалентным напряжением по Мизесу. Затем проследите изменение напряжения в этом элементе во времени.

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

Из 5 664 объёмных элементов удалено 614. Среди 5 050 активных элементов максимальное значение составляет примерно 0,01781219 у элемента 1722. Впервые оно достигается в состоянии 15 и сохраняется в состоянии 16. Перед пересчётом уточните единицы измерения модели.

<a id="versions"></a>

## Версии

Основные проверки выполнены в LS-PrePost 4.13.4 под Windows. Пакетный экспорт PNG проверен в версиях 4.10, 4.11, 4.12, 4.13 и 4.14. Версия 4.11 проверена только в ветке разработки. Ветка `main` отклоняет её до запуска. Поддержка 4.8 ограничена.

[Установка](docs/INSTALL.md) · [Совместимость](docs/COMPATIBILITY.md) · [Известные проблемы](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Частые вопросы

### Требуется ли LS-PrePost?

Для чтения K-файлов можно опустить `LSPP_EXECUTABLE`. Для построения изображений и выполнения скриптов в LS-PrePost укажите путь к исполняемому файлу.

### Почему доступны только три инструмента?

В компактном профиле они отвечают за поиск, описание и запуск операций. В полном профиле v0.4.0 напрямую доступны 163 инструмента.

### Где находятся файлы?

Относительные пути отсчитываются от `LSPP_WORKSPACE`. Дополнительные разрешённые каталоги укажите в `LSPP_ALLOWED_ROOTS`. Запускайте только проверенные скрипты.

<a id="docs"></a>

## Ход разработки

<!-- tasks:begin -->
| Категория | Задача | Статус | Целевая версия |
|---|---|---|---|
| Предобработка | P01 Обзор модели | Реализована частично | v0.5 |
| Предобработка | P02 Чтение, изменение, добавление и удаление карточек ключевых слов с сохранением структуры подключаемых файлов | Реализована частично | v0.5 |
| Предобработка | P03 Создание и связывание материалов, сечений и деталей | Реализована частично | v0.5 |
| Предобработка | P04 Создание наборов | Реализована частично | v0.5 |
| Предобработка | P05 Граничные условия и нагрузки | Реализована частично | v0.5 |
| Предобработка | P06 Задание контактов и проверка начальных взаимопроникновений | Реализована частично | v0.5 |
| Предобработка | P07 Построение структурированной сетки | Реализована частично | v0.6 |
| Предобработка | P08 Редактирование сетки | Реализована частично | v0.5 |
| Предобработка | P09 Проверка модели | Реализована частично | v0.5 |
| Предобработка | P10 Карточки управления расчётом и вывода данных | Реализована частично | v0.5 |
| Предобработка | P11 Сохранение и проверка при повторном открытии в LS-PrePost | Реализована частично | v0.5 |
| Предобработка | P12 Кинематические пары и соединения абсолютно твёрдых тел | Реализована частично | v0.5 |
| Постобработка | Q01 Обзор результатов | Реализована частично | v0.5 |
| Постобработка | Q02 Построение изополей | Реализована частично | v0.5 |
| Постобработка | Q03 Извлечение полевых данных | Реализована частично | v0.5 |
| Постобработка | Q04 Инженерные величины и маски разрушения | Принята | v0.5 |
| Постобработка | Q05 Графики изменения величин во времени | Реализована частично | v0.5 |
| Постобработка | Q06 Кривые из всех баз данных binout и ASCII | Реализована частично | v0.5 |
| Постобработка | Q07 Операции с кривыми | Реализована частично | v0.5 |
| Постобработка | Q08 Построение графиков в XYPlot | Принята | v0.5 |
| Постобработка | Q09 Экспорт анимации | Реализована частично | v0.5 |
| Постобработка | Q10 Усилия в сечениях и секущие плоскости | Требует реализации | v0.6 |
| Постобработка | Q11 Измерения | Реализована частично | v0.6 |
| Постобработка | Q12 Проверка энергетических показателей | Реализована частично | v0.5 |
| Автоматизация | A01 Отдельные встроенные команды в командной строке | Принята | v0.5 |
| Автоматизация | A02 Последовательности команд cfile | Принята | v0.5 |
| Автоматизация | A03 Скрипты SCL | Принята | v0.5 |
| Автоматизация | A04 Скрипты на встроенном Python | Принята | v0.5 |
| Автоматизация | A05 Выполнение штатных макросов | Реализована частично | v0.5 |
| Автоматизация | A06 Установка макросов и настройка сочетаний клавиш | Требует реализации | v0.6 |
| Автоматизация | A07 Преобразование записанных команд в рецепты | Реализована частично | v0.5 |
| Автоматизация | A08 Библиотека рецептов | Реализована частично | v0.5 |
| Автоматизация | A09 Параметризованная пакетная обработка | Реализована частично | v0.5 |
| Автоматизация | A10 Поиск по базе знаний | Реализована частично | v0.5 |
| Общие функции | G01 Управление видом | Реализована частично | v0.5 |
| Общие функции | G02 Управление отображением | Реализована частично | v0.6 |
| Общие функции | G03 Единый механизм выбора | Реализована частично | v0.5 |
| Общие функции | G04 Идентификация объектов | Реализована частично | v0.5 |
<!-- tasks:end -->

**Полные руководства** · [English](README.md) · [简体中文](README.zh-CN.md)

[Источники и лицензия](README.md#license) · [MIT](LICENSE) · [↑ Наверх](#top)

</div>
