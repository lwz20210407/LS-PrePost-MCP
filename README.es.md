<div lang="es">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · **Español** · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · Preprocesamiento y posprocesamiento para LS-DYNA

Tu asistente de IA puede inspeccionar archivos K, editar mallas, extraer curvas temporales y exportar mapas de resultados con la instalación local de LS-PrePost.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Compatibilidad y limitaciones")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Galería](#gallery) · [Instalación](#install) · [Inicio rápido](#quick) · [Conectar un asistente de IA](#mcp) · [Verificar resultados](#impact) · [Versiones](#versions) · [Preguntas frecuentes](#faq) · [Avance del desarrollo](#docs)

</div>

<a id="gallery"></a>

## Galería

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Avión comercial bimotor · Alas en flecha, aletas de punta de ala y góndolas de los motores"></a><br><b>Avión comercial bimotor</b><br><sub>Alas en flecha, aletas de punta de ala y góndolas de los motores</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Turbofán · El corte de la carcasa deja ver varias filas de álabes móviles y fijos"></a><br><b>Turbofán</b><br><sub>El corte de la carcasa deja ver varias filas de álabes móviles y fijos</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Rodete centrífugo · 12 álabes curvos y 19 248 elementos hexaédricos"></a><br><b>Rodete centrífugo</b><br><sub>12 álabes curvos y 19 248 elementos hexaédricos</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Panel sándwich · El recorte de la cara superior deja a la vista el núcleo de panal y la cara inferior"></a><br><b>Panel sándwich</b><br><sub>El recorte de la cara superior deja a la vista el núcleo de panal y la cara inferior</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Puente basculante cerrado · Los puntos de medición de los extremos de las hojas distan 0,280 m entre sí"></a><br><b>Puente basculante cerrado</b><br><sub>Los puntos de medición de los extremos de las hojas distan 0,280 m entre sí</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Ambas hojas elevadas 55° · La distancia entre los puntos de medición aumenta a 22,335 m"></a><br><b>Ambas hojas elevadas 55°</b><br><sub>La distancia entre los puntos de medición aumenta a 22,335 m</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Vía elevada en curva · Carriles, sujeciones y traviesas"></a><br><b>Vía elevada en curva</b><br><sub>Carriles, sujeciones y traviesas</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Vagón cisterna · Depósito, bastidor y ejes montados"></a><br><b>Vagón cisterna</b><br><sub>Depósito, bastidor y ejes montados</sub></td>
</tr>
</table>

El plano del extremo de la vía en curva también corta otros componentes. Para aislar los nodos de los carriles, combina el criterio de posición con el de pertenencia a una pieza.

1. Consulta las 10 piezas con `model_info`. Las piezas 1, 2 y 3 corresponden a la cabeza, el alma y el patín del carril, respectivamente.
2. Con `query_entities`, selecciona los 164 nodos de la cara del extremo y calcula la intersección con los nodos de esas tres piezas. Quedan **82 nodos**, 41 en el carril interior y 41 en el exterior.
3. Con `create_entities`, guarda la selección como conjunto de nodos **8201** en una copia del modelo. Vuelve a leer la copia, coteja los 82 identificadores y comprueba que se mantengan las coordenadas de los nodos y la conectividad de los elementos.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Instalación

Instala Git, Python 3.11 o posterior y [uv](https://docs.astral.sh/uv/getting-started/installation/). Ejecuta los comandos en una misma sesión de PowerShell 7.3 o posterior.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

La opción `results` instala el lector LASSO y `pydyna` añade compatibilidad con las palabras clave de LS-DYNA. Para este ejemplo bastan las dependencias básicas.

<a id="quick"></a>

## Inicio rápido

### Crear dos elementos de lámina con una arista común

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

Examina `panels.k`. Las piezas 7 y 9 tienen un elemento de lámina cada una. Ambas usan la sección 1 y el material 1. Varios tipos de conjuntos comparten el ID 31, así que especifica el tipo y el ID en cada consulta.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Selecciona los nodos del plano `X = 0` y guarda una copia. En `$copy.data.main`, comprueba que el conjunto 61 contiene los nodos 23 y 37. La última línea devuelve `True` si el original sigue intacto.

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

## Conectar un asistente de IA

Añade un servidor MCP local con transporte `stdio`. Sustituye las rutas de ejemplo y comprueba que el cliente encuentre `uv`. Copia `panels.k` en la carpeta de trabajo configurada.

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

> Inspecciona `panels.k` con `model_info`. Indica el ID, el nombre, el material y la sección de cada pieza. Conserva el archivo original sin cambios.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Verificar resultados

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Descarga los 17 archivos del ejemplo público de Ansys y guárdalos en la misma carpeta. En el estado 16, localiza el elemento sólido activo con la mayor tensión de von Mises y extrae su historial.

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

De los 5664 elementos sólidos, se han eliminado 614. Entre los 5050 activos, el máximo es de aproximadamente 0,01781219 y corresponde al elemento 1722. Este elemento alcanza el máximo en el estado 15 y lo mantiene en el 16. Comprueba las unidades del modelo antes de convertir los valores.

<a id="versions"></a>

## Versiones

La mayoría de las pruebas se realizaron con LS-PrePost 4.13.4 en Windows. Se verificó la exportación de PNG por lotes en 4.10, 4.11, 4.12, 4.13 y 4.14. La versión 4.11 solo se probó en una rama de desarrollo. La rama `main` la rechaza antes del inicio. La compatibilidad con 4.8 es limitada.

[Instalación](docs/INSTALL.md) · [Compatibilidad](docs/COMPATIBILITY.md) · [Problemas conocidos](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Preguntas frecuentes

### ¿Necesito instalar LS-PrePost?

Para leer archivos K puedes omitir `LSPP_EXECUTABLE`. Para generar imágenes y ejecutar scripts nativos, indica la ruta del ejecutable.

### ¿Por qué solo aparecen tres herramientas?

El perfil compacto permite buscar, describir y ejecutar operaciones. El perfil completo de v0.4.0 ofrece acceso directo a 163 herramientas.

### ¿Dónde están los archivos?

Las rutas relativas parten de `LSPP_WORKSPACE`. Define las demás carpetas de entrada permitidas en `LSPP_ALLOWED_ROOTS`. Ejecuta solo scripts de confianza.

<a id="docs"></a>

## Avance del desarrollo

<!-- tasks:begin -->
| Categoría | Tarea | Estado | Versión prevista |
|---|---|---|---|
| Preprocesamiento | P01 Inspección del modelo | Implementada en parte | v0.5 |
| Preprocesamiento | P02 Lectura, edición, adición y eliminación de tarjetas de palabras clave conservando la estructura de los archivos incluidos | Implementada en parte | v0.5 |
| Preprocesamiento | P03 Creación y vinculación de materiales, secciones y piezas | Implementada en parte | v0.5 |
| Preprocesamiento | P04 Creación de conjuntos | Implementada en parte | v0.5 |
| Preprocesamiento | P05 Condiciones de contorno y cargas | Implementada en parte | v0.5 |
| Preprocesamiento | P06 Definición de contactos y comprobación de penetraciones iniciales | Implementada en parte | v0.5 |
| Preprocesamiento | P07 Generación de mallas estructuradas | Implementada en parte | v0.6 |
| Preprocesamiento | P08 Edición de la malla | Implementada en parte | v0.5 |
| Preprocesamiento | P09 Comprobación del modelo | Implementada en parte | v0.5 |
| Preprocesamiento | P10 Tarjetas de control y salida | Implementada en parte | v0.5 |
| Preprocesamiento | P11 Guardado y verificación al volver a abrir el modelo en LS-PrePost | Implementada en parte | v0.5 |
| Preprocesamiento | P12 Articulaciones y conexiones entre cuerpos rígidos | Implementada en parte | v0.5 |
| Posprocesamiento | Q01 Resumen de resultados | Implementada en parte | v0.5 |
| Posprocesamiento | Q02 Gráficos de contornos | Implementada en parte | v0.5 |
| Posprocesamiento | Q03 Extracción de datos de campo | Implementada en parte | v0.5 |
| Posprocesamiento | Q04 Magnitudes de ingeniería y máscaras de fallo | Aceptada | v0.5 |
| Posprocesamiento | Q05 Curvas de evolución temporal | Implementada en parte | v0.5 |
| Posprocesamiento | Q06 Curvas de todas las bases de datos binout y ASCII | Implementada en parte | v0.5 |
| Posprocesamiento | Q07 Operaciones con curvas | Implementada en parte | v0.5 |
| Posprocesamiento | Q08 Trazado de curvas con XYPlot | Aceptada | v0.5 |
| Posprocesamiento | Q09 Exportación de animaciones | Implementada en parte | v0.5 |
| Posprocesamiento | Q10 Fuerzas de sección y planos de corte | Pendiente | v0.6 |
| Posprocesamiento | Q11 Mediciones | Implementada en parte | v0.6 |
| Posprocesamiento | Q12 Comprobaciones de energía | Implementada en parte | v0.5 |
| Automatización | A01 Comandos nativos individuales en la barra de comandos | Aceptada | v0.5 |
| Automatización | A02 Secuencias de comandos cfile | Aceptada | v0.5 |
| Automatización | A03 Scripts SCL | Aceptada | v0.5 |
| Automatización | A04 Scripts para el intérprete de Python integrado | Aceptada | v0.5 |
| Automatización | A05 Ejecución de macros nativas | Implementada en parte | v0.5 |
| Automatización | A06 Instalación de macros y gestión de atajos de teclado | Pendiente | v0.6 |
| Automatización | A07 Conversión de comandos grabados en recetas | Implementada en parte | v0.5 |
| Automatización | A08 Biblioteca de recetas | Implementada en parte | v0.5 |
| Automatización | A09 Procesamiento por lotes parametrizado | Implementada en parte | v0.5 |
| Automatización | A10 Búsqueda en la base de conocimientos | Implementada en parte | v0.5 |
| General | G01 Controles de vista | Implementada en parte | v0.5 |
| General | G02 Controles de visualización | Implementada en parte | v0.6 |
| General | G03 Selección unificada | Implementada en parte | v0.5 |
| General | G04 Identificación de entidades | Implementada en parte | v0.5 |
<!-- tasks:end -->

**Guías completas** · [English](README.md) · [简体中文](README.zh-CN.md)

[Fuentes y licencia](README.md#license) · [MIT](LICENSE) · [↑ Volver arriba](#top)

</div>
