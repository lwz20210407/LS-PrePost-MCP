<div lang="fr">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · **Français** · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · Prétraitement et post-traitement pour LS-DYNA

Votre assistant IA peut examiner des fichiers K, modifier un maillage, extraire des courbes temporelles et exporter des cartes de résultats avec votre installation locale de LS-PrePost.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Compatibilité et limites")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Galerie](#gallery) · [Installation](#install) · [Prise en main](#quick) · [Connexion à un assistant IA](#mcp) · [Vérification des résultats](#impact) · [Versions](#versions) · [Questions fréquentes](#faq) · [Avancement](#docs)

</div>

<a id="gallery"></a>

## Galerie

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Avion de ligne biréacteur · Ailes en flèche, ailettes de bout d’aile et nacelles des moteurs"></a><br><b>Avion de ligne biréacteur</b><br><sub>Ailes en flèche, ailettes de bout d’aile et nacelles des moteurs</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Turboréacteur à double flux · La coupe du carter révèle plusieurs rangées d’aubes mobiles et fixes"></a><br><b>Turboréacteur à double flux</b><br><sub>La coupe du carter révèle plusieurs rangées d’aubes mobiles et fixes</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Roue centrifuge · 12 aubes courbes et 19 248 éléments hexaédriques"></a><br><b>Roue centrifuge</b><br><sub>12 aubes courbes et 19 248 éléments hexaédriques</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Panneau sandwich · La découpe du parement supérieur révèle l’âme en nid d’abeilles et le parement inférieur"></a><br><b>Panneau sandwich</b><br><sub>La découpe du parement supérieur révèle l’âme en nid d’abeilles et le parement inférieur</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Pont basculant fermé · Les points de mesure aux extrémités des deux volées sont distants de 0,280 m"></a><br><b>Pont basculant fermé</b><br><sub>Les points de mesure aux extrémités des deux volées sont distants de 0,280 m</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Deux volées relevées de 55° · La distance entre les points de mesure atteint 22,335 m"></a><br><b>Deux volées relevées de 55°</b><br><sub>La distance entre les points de mesure atteint 22,335 m</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Voie ferrée en courbe sur viaduc · Rails, attaches et traverses"></a><br><b>Voie ferrée en courbe sur viaduc</b><br><sub>Rails, attaches et traverses</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Wagon-citerne · Citerne, châssis et essieux montés"></a><br><b>Wagon-citerne</b><br><sub>Citerne, châssis et essieux montés</sub></td>
</tr>
</table>

À l’extrémité de la voie en courbe, le plan de coupe traverse aussi d’autres composants. Pour isoler les nœuds des rails, combinez le critère de position avec l’appartenance à une pièce.

1. Recensez les 10 pièces avec `model_info`. Les pièces 1, 2 et 3 correspondent respectivement au champignon, à l’âme et au patin du rail.
2. Avec `query_entities`, sélectionnez les 164 nœuds de la face d’extrémité et prenez l’intersection avec les nœuds de ces trois pièces. Il reste **82 nœuds**, soit 41 sur le rail intérieur et 41 sur le rail extérieur.
3. Avec `create_entities`, enregistrez la sélection dans l’ensemble de nœuds **8201** sur une copie du modèle. Relisez la copie, comparez les 82 identifiants et vérifiez que les coordonnées des nœuds et la connectivité des éléments restent inchangées.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Installation

Installez Git, Python 3.11 ou une version ultérieure et [uv](https://docs.astral.sh/uv/getting-started/installation/). Exécutez toutes les commandes dans la même session PowerShell 7.3 ou ultérieure.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

L’option `results` installe le lecteur LASSO et `pydyna` ajoute la prise en charge des mots-clés. Les dépendances de base suffisent pour l’exemple suivant.

<a id="quick"></a>

## Prise en main

### Créer deux éléments de coque partageant une arête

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

Examinez `panels.k`. Les pièces 7 et 9 contiennent chacune un élément de coque. Elles utilisent la section 1 et le matériau 1. Plusieurs types d’ensembles portent le numéro 31. Précisez le type et le numéro lors de chaque requête.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Sélectionnez les nœuds du plan `X = 0` et enregistrez une copie. Dans `$copy.data.main`, vérifiez que l’ensemble 61 contient les nœuds 23 et 37. La dernière ligne renvoie `True` si le fichier d’origine est intact.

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

## Connexion à un assistant IA

Ajoutez un serveur MCP local en mode `stdio`. Adaptez les chemins et vérifiez que le client trouve `uv`. Copiez `panels.k` dans le répertoire de travail configuré.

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

> Examine le fichier `panels.k` avec `model_info`. Pour chaque pièce, indique son identifiant, son nom, son matériau et sa section. Ne modifie pas le fichier.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Vérification des résultats

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Téléchargez les 17 fichiers de l’exemple public d’Ansys et conservez-les ensemble. À l’état 16, recherchez l’élément volumique actif dont la contrainte de von Mises est la plus élevée. Extrayez ensuite son historique.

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

Sur 5 664 éléments volumiques, 614 ont été supprimés. Parmi les 5 050 éléments actifs, le maximum vaut environ 0,01781219 pour l’élément 1722. Celui-ci atteint cette valeur dès l’état 15 et la conserve à l’état 16. Vérifiez les unités du modèle avant toute conversion.

<a id="versions"></a>

## Versions

La plupart des vérifications portent sur LS-PrePost 4.13.4 sous Windows. L’export PNG par lots a été testé avec les versions 4.10, 4.11, 4.12, 4.13 et 4.14. Seule une branche de développement a servi à tester la 4.11. La branche `main` la refuse avant le lancement. La prise en charge de la 4.8 est limitée.

[Installation](docs/INSTALL.md) · [Compatibilité](docs/COMPATIBILITY.md) · [Problèmes connus](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Questions fréquentes

### Faut-il installer LS-PrePost ?

La lecture des fichiers K fonctionne sans `LSPP_EXECUTABLE`. Pour les images et scripts natifs, indiquez le chemin de l’exécutable.

### Pourquoi seulement trois outils ?

Le profil compact permet de rechercher, de décrire et d’exécuter les opérations. Le profil complet de la v0.4.0 expose directement 163 outils.

### Où sont mes fichiers ?

Les chemins relatifs partent de `LSPP_WORKSPACE`. Déclarez les autres dossiers autorisés dans `LSPP_ALLOWED_ROOTS`. Exécutez uniquement des scripts de confiance.

<a id="docs"></a>

## Avancement

<!-- tasks:begin -->
| Catégorie | Tâche | État | Version cible |
|---|---|---|---|
| Prétraitement | P01 Inspection du modèle | Mise en œuvre partielle | v0.5 |
| Prétraitement | P02 Lecture, modification, ajout et suppression de cartes de mots-clés en préservant la structure des inclusions | Mise en œuvre partielle | v0.5 |
| Prétraitement | P03 Création et association de matériaux, de sections et de pièces | Mise en œuvre partielle | v0.5 |
| Prétraitement | P04 Création d’ensembles | Mise en œuvre partielle | v0.5 |
| Prétraitement | P05 Conditions aux limites et chargements | Mise en œuvre partielle | v0.5 |
| Prétraitement | P06 Définition des contacts et vérification des pénétrations initiales | Mise en œuvre partielle | v0.5 |
| Prétraitement | P07 Génération de maillages structurés | Mise en œuvre partielle | v0.6 |
| Prétraitement | P08 Modification du maillage | Mise en œuvre partielle | v0.5 |
| Prétraitement | P09 Vérification du modèle | Mise en œuvre partielle | v0.5 |
| Prétraitement | P10 Cartes de contrôle et de sortie | Mise en œuvre partielle | v0.5 |
| Prétraitement | P11 Enregistrement et vérification par réouverture dans LS-PrePost | Mise en œuvre partielle | v0.5 |
| Prétraitement | P12 Liaisons cinématiques et connexions entre corps rigides | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q01 Vue d’ensemble des résultats | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q02 Cartes d’isovaleurs | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q03 Extraction de données de champ | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q04 Grandeurs d’ingénierie et masques de rupture | Acceptée | v0.5 |
| Post-traitement | Q05 Courbes d’évolution temporelle | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q06 Courbes de toutes les bases de données binout et ASCII | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q07 Opérations sur les courbes | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q08 Tracé de courbes avec XYPlot | Acceptée | v0.5 |
| Post-traitement | Q09 Export d’animations | Mise en œuvre partielle | v0.5 |
| Post-traitement | Q10 Efforts de section et plans de coupe | À faire | v0.6 |
| Post-traitement | Q11 Mesures | Mise en œuvre partielle | v0.6 |
| Post-traitement | Q12 Vérification des énergies | Mise en œuvre partielle | v0.5 |
| Automatisation | A01 Commandes natives individuelles dans la barre de commandes | Acceptée | v0.5 |
| Automatisation | A02 Séquences de commandes cfile | Acceptée | v0.5 |
| Automatisation | A03 Scripts SCL | Acceptée | v0.5 |
| Automatisation | A04 Scripts Python intégrés | Acceptée | v0.5 |
| Automatisation | A05 Exécution de macros natives | Mise en œuvre partielle | v0.5 |
| Automatisation | A06 Installation de macros et gestion des raccourcis clavier | À faire | v0.6 |
| Automatisation | A07 Conversion des commandes enregistrées en recettes | Mise en œuvre partielle | v0.5 |
| Automatisation | A08 Bibliothèque de recettes | Mise en œuvre partielle | v0.5 |
| Automatisation | A09 Traitements par lots paramétrés | Mise en œuvre partielle | v0.5 |
| Automatisation | A10 Recherche dans la base de connaissances | Mise en œuvre partielle | v0.5 |
| Général | G01 Contrôle de la vue | Mise en œuvre partielle | v0.5 |
| Général | G02 Contrôle de l’affichage | Mise en œuvre partielle | v0.6 |
| Général | G03 Sélection unifiée | Mise en œuvre partielle | v0.5 |
| Général | G04 Identification des entités | Mise en œuvre partielle | v0.5 |
<!-- tasks:end -->

**Guides complets** · [English](README.md) · [简体中文](README.zh-CN.md)

[Sources et licence](README.md#license) · [MIT](LICENSE) · [↑ Haut de page](#top)

</div>
