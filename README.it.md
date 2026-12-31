<div lang="it">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · **Italiano** · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · Pre e post-elaborazione per LS-DYNA

L’assistente IA può esaminare file K, modificare la mesh, estrarre storie temporali ed esportare mappe dei risultati con la copia di LS-PrePost installata sul computer.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Compatibilità e limitazioni")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Galleria](#gallery) · [Installazione](#install) · [Guida rapida](#quick) · [Collegare un assistente IA](#mcp) · [Verifica dei risultati](#impact) · [Versioni](#versions) · [Domande frequenti](#faq) · [Stato di sviluppo](#docs)

</div>

<a id="gallery"></a>

## Galleria

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Aereo di linea bimotore · Ali a freccia, alette d’estremità e gondole dei motori"></a><br><b>Aereo di linea bimotore</b><br><sub>Ali a freccia, alette d’estremità e gondole dei motori</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Turboventola · Il carter in sezione mostra più file di pale mobili e fisse"></a><br><b>Turboventola</b><br><sub>Il carter in sezione mostra più file di pale mobili e fisse</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Girante centrifuga · 12 pale curve e 19.248 elementi esaedrici"></a><br><b>Girante centrifuga</b><br><sub>12 pale curve e 19.248 elementi esaedrici</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Pannello sandwich · Il taglio della pelle superiore mette in vista il nucleo a nido d’ape e la pelle inferiore"></a><br><b>Pannello sandwich</b><br><sub>Il taglio della pelle superiore mette in vista il nucleo a nido d’ape e la pelle inferiore</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Ponte basculante chiuso · I punti di misura alle estremità delle due campate mobili distano 0,280 m"></a><br><b>Ponte basculante chiuso</b><br><sub>I punti di misura alle estremità delle due campate mobili distano 0,280 m</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Entrambe le campate sollevate di 55° · La distanza tra i punti di misura sale a 22,335 m"></a><br><b>Entrambe le campate sollevate di 55°</b><br><sub>La distanza tra i punti di misura sale a 22,335 m</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Binario sopraelevato in curva · Rotaie, attacchi e traverse"></a><br><b>Binario sopraelevato in curva</b><br><sub>Rotaie, attacchi e traverse</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Carro cisterna · Serbatoio, telaio e sale montate"></a><br><b>Carro cisterna</b><br><sub>Serbatoio, telaio e sale montate</sub></td>
</tr>
</table>

Il piano di estremità del binario in curva interseca anche altri componenti. Per isolare i nodi delle rotaie, combina il criterio geometrico con l’appartenenza alle parti.

1. Elenca le 10 parti con `model_info`. Le parti 1, 2 e 3 corrispondono rispettivamente a fungo, gambo e suola della rotaia.
2. Con `query_entities` seleziona i 164 nodi della faccia di estremità e calcola l’intersezione con i nodi delle tre parti. Rimangono **82 nodi**, 41 sulla rotaia interna e 41 su quella esterna.
3. Con `create_entities` salva la selezione come insieme di nodi **8201** in una copia del modello. Rileggi la copia, confronta tutti gli 82 identificativi e verifica che le coordinate dei nodi e la connettività degli elementi siano rimaste invariate.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Installazione

Installa Git, Python 3.11 o successivo e [uv](https://docs.astral.sh/uv/getting-started/installation/). Esegui i comandi nella stessa sessione di PowerShell 7.3 o successivo.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

L’opzione `results` installa il lettore LASSO e `pydyna` aggiunge il supporto per le keyword. Per questo esempio bastano le dipendenze di base.

<a id="quick"></a>

## Guida rapida

### Creare due elementi shell con un lato in comune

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

Esamina `panels.k`. Le parti 7 e 9 contengono un elemento shell ciascuna e usano la sezione 1 e il materiale 1. Poiché insiemi di tipo diverso condividono l’ID 31, indica sia il tipo sia il numero nelle richieste.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Seleziona i nodi sul piano `X = 0` e salva una copia. Verifica che nel file `$copy.data.main` l’insieme 61 contenga i nodi 23 e 37. Se il file originale è rimasto invariato, l’ultima riga restituisce `True`.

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

## Collegare un assistente IA

Aggiungi un server MCP locale con trasporto `stdio`. Sostituisci i percorsi di esempio e verifica che il client trovi `uv`. Copia `panels.k` nella cartella di lavoro configurata.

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

> Esamina `panels.k` con `model_info`. Elenca ID, nome, materiale e sezione di ogni parte senza modificare il file.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Verifica dei risultati

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Scarica i 17 file dell’esempio pubblico di Ansys e mantienili nella stessa cartella. Allo stato 16 individua l’elemento solido attivo con la massima tensione equivalente di von Mises, poi estrai la sua storia temporale.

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

Dei 5.664 elementi solidi, 614 sono stati eliminati. Tra i 5.050 elementi attivi, il massimo è circa 0,01781219 sull’elemento 1722. Questo elemento raggiunge il picco allo stato 15 e lo mantiene allo stato 16. Verifica le unità del modello prima di effettuare conversioni.

<a id="versions"></a>

## Versioni

La maggior parte delle verifiche riguarda LS-PrePost 4.13.4 su Windows. L’esportazione PNG in batch è stata provata con le versioni 4.10, 4.11, 4.12, 4.13 e 4.14. La 4.11 è stata verificata solo su un ramo di sviluppo. Il ramo `main` la rifiuta prima dell’avvio. Il supporto per la 4.8 è limitato.

[Installazione](docs/INSTALL.md) · [Compatibilità](docs/COMPATIBILITY.md) · [Problemi noti](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Domande frequenti

### Serve LS-PrePost?

Per leggere file K puoi omettere `LSPP_EXECUTABLE`. Per immagini e script nativi indica il percorso dell’eseguibile.

### Perché vedo solo tre strumenti?

Il profilo compatto consente di cercare, descrivere ed eseguire le operazioni. Il profilo completo della v0.4.0 espone direttamente 163 strumenti.

### Dove sono i file?

I percorsi relativi partono da `LSPP_WORKSPACE`. Indica le altre cartelle di input consentite in `LSPP_ALLOWED_ROOTS`. Esegui solo script attendibili.

<a id="docs"></a>

## Stato di sviluppo

<!-- tasks:begin -->
| Categoria | Attività | Stato | Versione di destinazione |
|---|---|---|---|
| Pre-elaborazione | P01 Ispezione del modello | Implementata in parte | v0.5 |
| Pre-elaborazione | P02 Lettura, modifica, aggiunta ed eliminazione delle schede delle parole chiave preservando la struttura delle inclusioni | Implementata in parte | v0.5 |
| Pre-elaborazione | P03 Creazione e associazione di materiali, sezioni e parti | Implementata in parte | v0.5 |
| Pre-elaborazione | P04 Creazione di insiemi | Implementata in parte | v0.5 |
| Pre-elaborazione | P05 Condizioni al contorno e carichi | Implementata in parte | v0.5 |
| Pre-elaborazione | P06 Definizione dei contatti e verifica delle compenetrazioni iniziali | Implementata in parte | v0.5 |
| Pre-elaborazione | P07 Generazione di mesh strutturate | Implementata in parte | v0.6 |
| Pre-elaborazione | P08 Modifica della mesh | Implementata in parte | v0.5 |
| Pre-elaborazione | P09 Verifica del modello | Implementata in parte | v0.5 |
| Pre-elaborazione | P10 Schede di controllo e di output | Implementata in parte | v0.5 |
| Pre-elaborazione | P11 Salvataggio e verifica tramite riapertura in LS-PrePost | Implementata in parte | v0.5 |
| Pre-elaborazione | P12 Giunti cinematici e collegamenti tra corpi rigidi | Implementata in parte | v0.5 |
| Post-elaborazione | Q01 Panoramica dei risultati | Implementata in parte | v0.5 |
| Post-elaborazione | Q02 Mappe a isolivelli | Implementata in parte | v0.5 |
| Post-elaborazione | Q03 Estrazione dei dati di campo | Implementata in parte | v0.5 |
| Post-elaborazione | Q04 Grandezze ingegneristiche e maschere di cedimento | Accettata | v0.5 |
| Post-elaborazione | Q05 Curve temporali | Implementata in parte | v0.5 |
| Post-elaborazione | Q06 Curve da tutti i database binout e ASCII | Implementata in parte | v0.5 |
| Post-elaborazione | Q07 Operazioni sulle curve | Implementata in parte | v0.5 |
| Post-elaborazione | Q08 Tracciamento di curve con XYPlot | Accettata | v0.5 |
| Post-elaborazione | Q09 Esportazione di animazioni | Implementata in parte | v0.5 |
| Post-elaborazione | Q10 Forze di sezione e piani di taglio | Da implementare | v0.6 |
| Post-elaborazione | Q11 Misurazioni | Implementata in parte | v0.6 |
| Post-elaborazione | Q12 Verifica delle energie | Implementata in parte | v0.5 |
| Automazione | A01 Singoli comandi nativi nella barra dei comandi | Accettata | v0.5 |
| Automazione | A02 Sequenze di comandi cfile | Accettata | v0.5 |
| Automazione | A03 Script SCL | Accettata | v0.5 |
| Automazione | A04 Script Python incorporati | Accettata | v0.5 |
| Automazione | A05 Esecuzione di macro native | Implementata in parte | v0.5 |
| Automazione | A06 Installazione di macro e gestione delle scorciatoie da tastiera | Da implementare | v0.6 |
| Automazione | A07 Conversione dei comandi registrati in ricette | Implementata in parte | v0.5 |
| Automazione | A08 Libreria di ricette | Implementata in parte | v0.5 |
| Automazione | A09 Elaborazioni batch parametriche | Implementata in parte | v0.5 |
| Automazione | A10 Ricerca nella base di conoscenza | Implementata in parte | v0.5 |
| Generale | G01 Controlli della vista | Implementata in parte | v0.5 |
| Generale | G02 Controlli di visualizzazione | Implementata in parte | v0.6 |
| Generale | G03 Selezione unificata | Implementata in parte | v0.5 |
| Generale | G04 Identificazione delle entità | Implementata in parte | v0.5 |
<!-- tasks:end -->

**Guide complete** · [English](README.md) · [简体中文](README.zh-CN.md)

[Fonti e licenza](README.md#license) · [MIT](LICENSE) · [↑ Torna in alto](#top)

</div>
