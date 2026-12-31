<div lang="nb">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · **Norsk bokmål** · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · For- og etterbehandling for LS-DYNA

Med LS-PrePost installert lokalt kan KI-assistenten din undersøke K-filer, redigere elementnett, hente ut tidsserier og eksportere konturplott.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Kompatibilitet og begrensninger")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Galleri](#gallery) · [Installasjon](#install) · [Kom i gang](#quick) · [Koble til en KI-assistent](#mcp) · [Kontroller resultatene](#impact) · [Versjoner](#versions) · [Vanlige spørsmål](#faq) · [Utviklingsstatus](#docs)

</div>

<a id="gallery"></a>

## Galleri

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Tomotors passasjerfly · Bakoverstrøkne vinger, vingetippfinner og motorgondoler"></a><br><b>Tomotors passasjerfly</b><br><sub>Bakoverstrøkne vinger, vingetippfinner og motorgondoler</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Turbofanmotor · Snittet i motorhuset viser flere rader med rotorblader og ledeskovler"></a><br><b>Turbofanmotor</b><br><sub>Snittet i motorhuset viser flere rader med rotorblader og ledeskovler</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Sentrifugalhjul · 12 krumme skovler og 19 248 heksaederelementer"></a><br><b>Sentrifugalhjul</b><br><sub>12 krumme skovler og 19 248 heksaederelementer</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Sandwichpanel · Utsparingen i den øvre platen viser bikakekjernen og den nedre platen"></a><br><b>Sandwichpanel</b><br><sub>Utsparingen i den øvre platen viser bikakekjernen og den nedre platen</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Lukket klaffebru · Avstanden mellom målepunktene ytterst på klaffene er 0,280 m"></a><br><b>Lukket klaffebru</b><br><sub>Avstanden mellom målepunktene ytterst på klaffene er 0,280 m</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Begge klaffene hevet 55° · Avstanden mellom målepunktene øker til 22,335 m"></a><br><b>Begge klaffene hevet 55°</b><br><sub>Avstanden mellom målepunktene øker til 22,335 m</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Jernbanespor i kurve på viadukt · Skinner, skinnefester og sviller"></a><br><b>Jernbanespor i kurve på viadukt</b><br><sub>Skinner, skinnefester og sviller</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Tankvogn · Tank, understell og hjulsett"></a><br><b>Tankvogn</b><br><sub>Tank, understell og hjulsett</sub></td>
</tr>
</table>

Endeplanet i sporkurven skjærer også gjennom andre deler. For å velge bare nodene i skinnene må du ta hensyn til både plasseringen og hvilken del hver node tilhører.

1. List opp de 10 delene med `model_info`. Del 1, 2 og 3 er henholdsvis skinnehodet, skinnesteget og skinnefoten.
2. Bruk `query_entities` til å velge de 164 nodene på endeflaten. Finn snittet mellom dette utvalget og nodene i de tre delene. Da står du igjen med **82 noder**, 41 på innerskinnen og 41 på ytterskinnen.
3. Lagre utvalget som nodesett **8201** i en kopi av modellen med `create_entities`. Les inn kopien på nytt, sammenlign alle 82 node-ID-ene og kontroller at både nodekoordinatene og koblingene mellom elementer og noder er uendret.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Installasjon

Installer Git, Python 3.11 eller nyere og [uv](https://docs.astral.sh/uv/getting-started/installation/). Kjør alle kommandoene i samme økt i PowerShell 7.3 eller nyere.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

Valget `results` installerer LASSO for lesing av resultater. `pydyna` gir støtte for nøkkelord i LS-DYNA. Grunnpakken er nok til dette eksemplet.

<a id="quick"></a>

## Kom i gang

### Opprett to skallelementer med en felles kant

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

Undersøk `panels.k`. Del 7 og del 9 inneholder ett skallelement hver. Begge bruker tverrsnitt 1 og materiale 1. Flere typer sett har ID 31. Oppgi derfor både type og ID når du slår opp et sett.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Velg nodene i planet `X = 0` og lagre en kopi. Kontroller at nodesett 61 i `$copy.data.main` inneholder nodene 23 og 37. Den siste linjen gir `True` hvis originalfilen er uendret.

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

## Koble til en KI-assistent

Legg til en lokal MCP-server med `stdio` som transport. Bytt ut filbanene i eksemplet og sjekk at klienten finner `uv`. Kopier `panels.k` til arbeidsmappen du har angitt.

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

> Bruk `model_info` til å undersøke `panels.k`. Vis ID, navn, materiale og tverrsnitt for hver del. La originalfilen være uendret.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Kontroller resultatene

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Last ned de 17 filene i det åpne eksemplet fra Ansys og legg dem i samme mappe. Finn det aktive volumelementet med høyest von Mises-spenning i tilstand 16. Hent deretter tidsserien for dette elementet.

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

Av 5 664 volumelementer er 614 slettet. Blant de 5 050 aktive elementene har element 1722 den høyeste verdien, omtrent 0,01781219. Elementet når denne verdien i tilstand 15 og beholder den i tilstand 16. Sjekk modellens enheter før du regner om verdiene.

<a id="versions"></a>

## Versjoner

De fleste testene er utført med LS-PrePost 4.13.4 på Windows. Satsvis eksport til PNG er testet i 4.10, 4.11, 4.12, 4.13 og 4.14. Versjon 4.11 er bare testet i en utviklingsgren. Grenen `main` avviser denne versjonen før oppstart. Støtten for 4.8 er begrenset.

[Installasjon](docs/INSTALL.md) · [Kompatibilitet](docs/COMPATIBILITY.md) · [Kjente problemer](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Vanlige spørsmål

### Trenger jeg LS-PrePost?

Du kan lese K-filer uten å angi `LSPP_EXECUTABLE`. Oppgi banen til programfilen for å lage bilder og kjøre skript i LS-PrePost.

### Hvorfor ser jeg bare tre verktøy?

Den kompakte profilen lar deg finne, beskrive og kjøre operasjoner. Den fulle profilen i v0.4.0 gir direkte tilgang til 163 verktøy.

### Hvor ligger filene?

Relative filbaner tar utgangspunkt i `LSPP_WORKSPACE`. Angi andre tillatte inndatamapper i `LSPP_ALLOWED_ROOTS`. Kjør bare skript du stoler på.

<a id="docs"></a>

## Utviklingsstatus

<!-- tasks:begin -->
| Kategori | Oppgave | Status | Målversjon |
|---|---|---|---|
| Forbehandling | P01 Inspeksjon av modellen | Delvis implementert | v0.5 |
| Forbehandling | P02 Lese, redigere, legge til og slette nøkkelordkort med bevart Include-struktur | Delvis implementert | v0.5 |
| Forbehandling | P03 Opprette og koble sammen materialer, tverrsnitt og deler | Delvis implementert | v0.5 |
| Forbehandling | P04 Opprette sett | Delvis implementert | v0.5 |
| Forbehandling | P05 Randbetingelser og laster | Delvis implementert | v0.5 |
| Forbehandling | P06 Definere kontakt og kontrollere innledende inntrengning | Delvis implementert | v0.5 |
| Forbehandling | P07 Generere strukturerte elementnett | Delvis implementert | v0.6 |
| Forbehandling | P08 Redigere elementnett | Delvis implementert | v0.5 |
| Forbehandling | P09 Kontroll av modellen | Delvis implementert | v0.5 |
| Forbehandling | P10 Kort for styring og resultatuttak | Delvis implementert | v0.5 |
| Forbehandling | P11 Lagre og kontrollere ved å åpne modellen på nytt i LS-PrePost | Delvis implementert | v0.5 |
| Forbehandling | P12 Ledd og forbindelser mellom stive legemer | Delvis implementert | v0.5 |
| Etterbehandling | Q01 Resultatoversikt | Delvis implementert | v0.5 |
| Etterbehandling | Q02 Konturplott | Delvis implementert | v0.5 |
| Etterbehandling | Q03 Uttrekk av feltdata | Delvis implementert | v0.5 |
| Etterbehandling | Q04 Tekniske størrelser og bruddmasker | Godkjent | v0.5 |
| Etterbehandling | Q05 Tidsforløpskurver | Delvis implementert | v0.5 |
| Etterbehandling | Q06 Kurver fra alle binout- og ASCII-databaser | Delvis implementert | v0.5 |
| Etterbehandling | Q07 Kurveoperasjoner | Delvis implementert | v0.5 |
| Etterbehandling | Q08 Tegne kurver med XYPlot | Godkjent | v0.5 |
| Etterbehandling | Q09 Eksportere animasjoner | Delvis implementert | v0.5 |
| Etterbehandling | Q10 Snittkrefter og snittplan | Gjenstår | v0.6 |
| Etterbehandling | Q11 Målinger | Delvis implementert | v0.6 |
| Etterbehandling | Q12 Energikontroll | Delvis implementert | v0.5 |
| Automatisering | A01 Kjøre én LS-PrePost-kommando om gangen på kommandolinjen | Godkjent | v0.5 |
| Automatisering | A02 Kommandosekvenser i cfile | Godkjent | v0.5 |
| Automatisering | A03 SCL-skript | Godkjent | v0.5 |
| Automatisering | A04 Skript for innebygd Python | Godkjent | v0.5 |
| Automatisering | A05 Kjøre makroer i LS-PrePosts eget format | Delvis implementert | v0.5 |
| Automatisering | A06 Installere makroer og administrere hurtigtaster | Gjenstår | v0.6 |
| Automatisering | A07 Gjøre om registrerte kommandoer til oppskrifter | Delvis implementert | v0.5 |
| Automatisering | A08 Oppskriftsbibliotek | Delvis implementert | v0.5 |
| Automatisering | A09 Parametriserte satsvise kjøringer | Delvis implementert | v0.5 |
| Automatisering | A10 Søk i kunnskapsbasen | Delvis implementert | v0.5 |
| Generelt | G01 Styring av synsvinkel og utsnitt | Delvis implementert | v0.5 |
| Generelt | G02 Visningsinnstillinger | Delvis implementert | v0.6 |
| Generelt | G03 Felles utvalgsverktøy | Delvis implementert | v0.5 |
| Generelt | G04 Identifisering av objekter | Delvis implementert | v0.5 |
<!-- tasks:end -->

**Fullstendige veiledninger** · [English](README.md) · [简体中文](README.zh-CN.md)

[Kilder og lisens](README.md#license) · [MIT](LICENSE) · [↑ Til toppen](#top)

</div>
