<div lang="de">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · **Deutsch** · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · Vor- und Nachbearbeitung für LS-DYNA

Mit LS-PrePost-MCP kann Ihr KI-Assistent K-Dateien prüfen, Netze bearbeiten, Zeitverläufe auslesen und mit Ihrer lokalen LS-PrePost-Installation Konturdiagramme exportieren.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Kompatibilität und Einschränkungen")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Galerie](#gallery) · [Installation](#install) · [Erste Schritte](#quick) · [KI-Assistent anbinden](#mcp) · [Ergebnisse prüfen](#impact) · [Versionen](#versions) · [Häufige Fragen](#faq) · [Entwicklungsstand](#docs)

</div>

<a id="gallery"></a>

## Galerie

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Zweistrahliges Verkehrsflugzeug · Gepfeilte Tragflächen, Winglets und Triebwerksgondeln"></a><br><b>Zweistrahliges Verkehrsflugzeug</b><br><sub>Gepfeilte Tragflächen, Winglets und Triebwerksgondeln</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Mantelstromtriebwerk · Das aufgeschnittene Gehäuse zeigt mehrere Reihen von Lauf- und Leitschaufeln"></a><br><b>Mantelstromtriebwerk</b><br><sub>Das aufgeschnittene Gehäuse zeigt mehrere Reihen von Lauf- und Leitschaufeln</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Radiallaufrad · 12 gekrümmte Schaufeln und 19.248 Hexaederelemente"></a><br><b>Radiallaufrad</b><br><sub>12 gekrümmte Schaufeln und 19.248 Hexaederelemente</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Sandwichplatte · Unter der teilweise entfernten Deckschicht sind der Wabenkern und die untere Deckschicht zu sehen"></a><br><b>Sandwichplatte</b><br><sub>Unter der teilweise entfernten Deckschicht sind der Wabenkern und die untere Deckschicht zu sehen</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Geschlossene Klappbrücke · Die Messpunkte an den Klappenspitzen liegen 0,280 m auseinander"></a><br><b>Geschlossene Klappbrücke</b><br><sub>Die Messpunkte an den Klappenspitzen liegen 0,280 m auseinander</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Beide Brückenklappen um 55° angehoben · Der Abstand der Messpunkte beträgt jetzt 22,335 m"></a><br><b>Beide Brückenklappen um 55° angehoben</b><br><sub>Der Abstand der Messpunkte beträgt jetzt 22,335 m</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Aufgeständertes Gleis im Bogen · Schienen, Befestigungen und Schwellen"></a><br><b>Aufgeständertes Gleis im Bogen</b><br><sub>Schienen, Befestigungen und Schwellen</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Kesselwagen · Tank, Untergestell und Radsätze"></a><br><b>Kesselwagen</b><br><sub>Tank, Untergestell und Radsätze</sub></td>
</tr>
</table>

Die Ebene am Ende des Gleisbogens schneidet auch andere Bauteile. Um nur die Knoten der beiden Schienen zu erfassen, kombinieren Sie die Lage mit der Bauteilzugehörigkeit.

1. Ermitteln Sie mit `model_info` die 10 Bauteile. Die IDs 1, 2 und 3 stehen für Schienenkopf, Steg und Fuß.
2. Wählen Sie mit `query_entities` die 164 Knoten auf der Stirnfläche aus und bilden Sie die Schnittmenge mit den Knoten dieser drei Bauteile. Es bleiben **82 Knoten**, je 41 auf der Innen- und Außenschiene.
3. Speichern Sie die Auswahl mit `create_entities` als Knotenmenge **8201** in einer Kopie. Lesen Sie die Kopie erneut ein, gleichen Sie alle 82 Knoten-IDs ab und prüfen Sie, ob Knotenkoordinaten und Elementkonnektivität unverändert sind.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Installation

Sie benötigen Git, Python 3.11 oder neuer und [uv](https://docs.astral.sh/uv/getting-started/installation/). Führen Sie alle Befehle in derselben Sitzung von PowerShell 7.3 oder neuer aus.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

`results` installiert den LASSO-Reader, `pydyna` ergänzt die Keyword-Verarbeitung. Für das folgende Beispiel reichen die Basisabhängigkeiten.

<a id="quick"></a>

## Erste Schritte

### Zwei Schalen mit einer gemeinsamen Kante anlegen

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

Lesen Sie `panels.k` ein. Die Teile 7 und 9 enthalten je ein Schalenelement. Beide verwenden den Querschnitt 1 und das Material 1. Die Kennung 31 kommt in mehreren Mengenarten vor. Geben Sie deshalb bei Abfragen auch die Art der Menge an.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Wählen Sie die Knoten in der Ebene `X = 0` aus und speichern Sie eine Kopie. Die Knotenmenge 61 muss in `$copy.data.main` die Knoten 23 und 37 enthalten. Die letzte Zeile ergibt `True`, wenn die Eingabedatei unverändert geblieben ist.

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

## KI-Assistent anbinden

Richten Sie einen lokalen MCP-Server mit `stdio` ein. Ersetzen Sie die Beispielpfade durch Ihre eigenen. Der Client muss `uv` finden. Kopieren Sie `panels.k` in den konfigurierten Arbeitsordner.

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

> Prüfe mit `model_info` die Datei `panels.k`. Liste für jedes Teil ID, Name, Material und Querschnitt auf. Lass die Datei unverändert.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Ergebnisse prüfen

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Laden Sie die 17 Dateien des öffentlichen Ansys-Beispiels herunter. Lassen Sie die Folgedateien neben `d3plot` liegen. Ermitteln Sie im Zustand 16 das aktive Volumenelement mit der höchsten von-Mises-Spannung und lesen Sie dessen Zeitverlauf aus.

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

Von 5.664 Volumenelementen sind 614 gelöscht. Unter den 5.050 aktiven Elementen erreicht Element 1722 etwa 0,01781219. Es erreicht diesen Wert erstmals im Zustand 15 und erneut im Zustand 16. Prüfen Sie die Einheiten des Modells vor einer Umrechnung.

<a id="versions"></a>

## Versionen

Die meisten nativen Prüfungen wurden unter Windows mit LS-PrePost 4.13.4 durchgeführt. Der PNG-Batchexport wurde mit 4.10, 4.11, 4.12, 4.13 und 4.14 getestet. 4.11 lief nur im Entwicklungszweig. `main` lehnt diese Version vor dem Start ab. Für 4.8 ist die Unterstützung eingeschränkt.

[Installation](docs/INSTALL.md) · [Kompatibilität](docs/COMPATIBILITY.md) · [Bekannte Probleme](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Häufige Fragen

### Brauche ich LS-PrePost?

Zum Lesen von K-Dateien können Sie `LSPP_EXECUTABLE` weglassen. Für native Bilder und Skripte geben Sie den Pfad zur Programmdatei an.

### Warum sehe ich nur drei Werkzeuge?

Das kompakte Profil sucht, beschreibt und startet Operationen. Das vollständige Profil von v0.4.0 stellt 163 Werkzeuge direkt bereit.

### Wo liegen meine Dateien?

Relative Pfade beziehen sich auf `LSPP_WORKSPACE`. Weitere zulässige Eingabeverzeichnisse legen Sie mit `LSPP_ALLOWED_ROOTS` fest. Führen Sie nur vertrauenswürdige Skripte aus.

<a id="docs"></a>

## Entwicklungsstand

<!-- tasks:begin -->
| Kategorie | Aufgabe | Status | Zielversion |
|---|---|---|---|
| Präprozessierung | P01 Modellinspektion | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P02 Keyword-Karten unter Beibehaltung der Include-Struktur lesen, bearbeiten, hinzufügen und löschen | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P03 Materialien, Querschnitte und Teile anlegen und verknüpfen | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P04 Mengen erstellen | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P05 Randbedingungen und Lasten | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P06 Kontakte definieren und Anfangsdurchdringungen prüfen | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P07 Strukturierte Netze erzeugen | Teilweise umgesetzt | v0.6 |
| Präprozessierung | P08 Netzbearbeitung | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P09 Modellprüfung | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P10 Steuer- und Ausgabekarten | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P11 Speichern und durch erneutes Öffnen in LS-PrePost prüfen | Teilweise umgesetzt | v0.5 |
| Präprozessierung | P12 Gelenke und Starrkörperverbindungen | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q01 Ergebnisübersicht | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q02 Konturplots | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q03 Felddaten extrahieren | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q04 Technische Größen und Versagensmasken | Abgenommen | v0.5 |
| Postprozessierung | Q05 Zeitverläufe | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q06 Kurven aus allen binout- und ASCII-Datenbanken | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q07 Kurvenoperationen | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q08 Diagramme mit XYPlot erstellen | Abgenommen | v0.5 |
| Postprozessierung | Q09 Animationen exportieren | Teilweise umgesetzt | v0.5 |
| Postprozessierung | Q10 Schnittkräfte und Schnittebenen | Offen | v0.6 |
| Postprozessierung | Q11 Messungen | Teilweise umgesetzt | v0.6 |
| Postprozessierung | Q12 Energieprüfung | Teilweise umgesetzt | v0.5 |
| Automatisierung | A01 Einzelne native Befehle in der Befehlszeile | Abgenommen | v0.5 |
| Automatisierung | A02 cfile-Befehlsfolgen | Abgenommen | v0.5 |
| Automatisierung | A03 SCL-Skripte | Abgenommen | v0.5 |
| Automatisierung | A04 Eingebettete Python-Skripte | Abgenommen | v0.5 |
| Automatisierung | A05 Native Makros ausführen | Teilweise umgesetzt | v0.5 |
| Automatisierung | A06 Makros installieren und Tastenkürzel verwalten | Offen | v0.6 |
| Automatisierung | A07 Aufgezeichnete Befehle in Rezepte umwandeln | Teilweise umgesetzt | v0.5 |
| Automatisierung | A08 Rezeptbibliothek | Teilweise umgesetzt | v0.5 |
| Automatisierung | A09 Parametrisierte Stapelläufe | Teilweise umgesetzt | v0.5 |
| Automatisierung | A10 Wissensdatenbank durchsuchen | Teilweise umgesetzt | v0.5 |
| Allgemein | G01 Ansichtssteuerung | Teilweise umgesetzt | v0.5 |
| Allgemein | G02 Anzeigesteuerung | Teilweise umgesetzt | v0.6 |
| Allgemein | G03 Einheitliche Auswahl | Teilweise umgesetzt | v0.5 |
| Allgemein | G04 Entitäten identifizieren | Teilweise umgesetzt | v0.5 |
<!-- tasks:end -->

**Vollständige Anleitungen** · [English](README.md) · [简体中文](README.zh-CN.md)

[Quellen und Lizenz](README.md#license) · [MIT](LICENSE) · [↑ Zum Seitenanfang](#top)

</div>
