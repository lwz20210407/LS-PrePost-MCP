<div lang="pt-BR">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · **Português (Brasil)** · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · [العربية](README.ar.md) · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

# LS-PrePost-MCP · Pré e pós-processamento para LS-DYNA

Com o LS-PrePost instalado no computador, seu assistente de IA pode inspecionar arquivos K, editar malhas, extrair históricos e exportar mapas de resultados.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "Compatibilidade e limitações")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

[Galeria](#gallery) · [Instalação](#install) · [Primeiros passos](#quick) · [Conexão com um assistente de IA](#mcp) · [Verificação dos resultados](#impact) · [Versões](#versions) · [Perguntas frequentes](#faq) · [Andamento do projeto](#docs)

</div>

<a id="gallery"></a>

## Galeria

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Avião comercial bimotor · Asas enflechadas, aletas nas pontas das asas e naceles dos motores"></a><br><b>Avião comercial bimotor</b><br><sub>Asas enflechadas, aletas nas pontas das asas e naceles dos motores</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Motor turbofan · O corte na carcaça revela várias fileiras de pás móveis e fixas"></a><br><b>Motor turbofan</b><br><sub>O corte na carcaça revela várias fileiras de pás móveis e fixas</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Rotor centrífugo · 12 pás curvas e 19.248 elementos hexaédricos"></a><br><b>Rotor centrífugo</b><br><sub>12 pás curvas e 19.248 elementos hexaédricos</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Painel sanduíche · O recorte da face superior expõe o núcleo em colmeia e a face inferior"></a><br><b>Painel sanduíche</b><br><sub>O recorte da face superior expõe o núcleo em colmeia e a face inferior</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="Ponte basculante fechada · Os pontos de medição nas extremidades dos dois vãos móveis estão a 0,280 m um do outro"></a><br><b>Ponte basculante fechada</b><br><sub>Os pontos de medição nas extremidades dos dois vãos móveis estão a 0,280 m um do outro</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="Dois vãos elevados em 55° · A distância entre os pontos de medição passa para 22,335 m"></a><br><b>Dois vãos elevados em 55°</b><br><sub>A distância entre os pontos de medição passa para 22,335 m</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Via férrea elevada em curva · Trilhos, fixações e dormentes"></a><br><b>Via férrea elevada em curva</b><br><sub>Trilhos, fixações e dormentes</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Vagão-tanque · Tanque, chassi e rodeiros"></a><br><b>Vagão-tanque</b><br><sub>Tanque, chassi e rodeiros</sub></td>
</tr>
</table>

O plano na extremidade da via em curva também corta outros componentes. Para selecionar apenas os nós dos trilhos, combine a posição de cada nó com a peça à qual ele pertence.

1. Liste as 10 peças com `model_info`. As peças 1, 2 e 3 correspondem ao boleto, à alma e ao patim do trilho, respectivamente.
2. Com `query_entities`, selecione os 164 nós da face de extremidade e faça a interseção com os nós dessas três peças. Restam **82 nós**, 41 no trilho interno e 41 no externo.
3. Com `create_entities`, grave a seleção no conjunto de nós **8201** em uma cópia do modelo. Leia a cópia novamente, confira os 82 identificadores e verifique se as coordenadas dos nós e a conectividade dos elementos permanecem inalteradas.

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

<a id="install"></a>

## Instalação

Instale o Git, o Python 3.11 ou posterior e o [uv](https://docs.astral.sh/uv/getting-started/installation/). Execute todos os comandos na mesma sessão do PowerShell 7.3 ou posterior.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

A opção `results` instala o leitor LASSO e `pydyna` adiciona suporte às palavras-chave do LS-DYNA. O exemplo a seguir usa apenas as dependências básicas.

<a id="quick"></a>

## Primeiros passos

### Criar dois elementos de casca com uma aresta em comum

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

Inspecione `panels.k`. As peças 7 e 9 têm um elemento de casca cada uma e usam a seção 1 e o material 1. O ID 31 aparece em conjuntos de tipos diferentes. Informe o tipo e o ID em cada consulta.

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Selecione os nós no plano `X = 0` e salve uma cópia. No arquivo indicado por `$copy.data.main`, confira se o conjunto 61 contém os nós 23 e 37. A última linha retorna `True` se o arquivo original estiver intacto.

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

## Conexão com um assistente de IA

Adicione um servidor MCP local com transporte `stdio`. Substitua os caminhos do exemplo e confirme que o cliente consegue localizar o `uv`. Copie `panels.k` para a pasta de trabalho configurada.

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

> Use `model_info` para inspecionar `panels.k`. Liste o ID, o nome, o material e a seção de cada peça. Mantenha o arquivo original intacto.

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

<a id="impact"></a>

## Verificação dos resultados

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

Baixe os 17 arquivos do exemplo público da Ansys e mantenha todos na mesma pasta. No estado 16, localize o elemento sólido ativo com a maior tensão de von Mises e extraia seu histórico.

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

Dos 5.664 elementos sólidos, 614 foram excluídos. Entre os 5.050 ativos, o valor máximo é de aproximadamente 0,01781219 no elemento 1722. Esse elemento atinge o pico no estado 15 e mantém o valor no estado 16. Confira as unidades do modelo antes de converter os valores.

<a id="versions"></a>

## Versões

A maioria dos testes usou o LS-PrePost 4.13.4 no Windows. A exportação de PNG em lote foi verificada nas versões 4.10, 4.11, 4.12, 4.13 e 4.14. A versão 4.11 foi testada apenas em um ramo de desenvolvimento. O ramo `main` bloqueia essa versão antes da execução. O suporte à versão 4.8 é limitado.

[Instalação](docs/INSTALL.md) · [Compatibilidade](docs/COMPATIBILITY.md) · [Problemas conhecidos](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## Perguntas frequentes

### Preciso instalar o LS-PrePost?

Para ler arquivos K, você pode omitir `LSPP_EXECUTABLE`. Para imagens e scripts nativos, informe o caminho do executável.

### Por que só vejo três ferramentas?

O perfil compacto permite buscar, descrever e executar operações. O perfil completo da v0.4.0 oferece acesso direto a 163 ferramentas.

### Onde ficam os arquivos?

Os caminhos relativos partem de `LSPP_WORKSPACE`. Defina as demais pastas de entrada permitidas em `LSPP_ALLOWED_ROOTS`. Execute apenas scripts confiáveis.

<a id="docs"></a>

## Andamento do projeto

<!-- tasks:begin -->
| Categoria | Tarefa | Status | Versão prevista |
|---|---|---|---|
| Pré-processamento | P01 Inspeção do modelo | Parcialmente implementada | v0.5 |
| Pré-processamento | P02 Leitura, edição, inclusão e exclusão de cartões de palavras-chave com preservação da estrutura dos arquivos incluídos | Parcialmente implementada | v0.5 |
| Pré-processamento | P03 Criação e associação de materiais, seções e peças | Parcialmente implementada | v0.5 |
| Pré-processamento | P04 Criação de conjuntos | Parcialmente implementada | v0.5 |
| Pré-processamento | P05 Condições de contorno e carregamentos | Parcialmente implementada | v0.5 |
| Pré-processamento | P06 Definição de contatos e verificação de penetrações iniciais | Parcialmente implementada | v0.5 |
| Pré-processamento | P07 Geração de malhas estruturadas | Parcialmente implementada | v0.6 |
| Pré-processamento | P08 Edição da malha | Parcialmente implementada | v0.5 |
| Pré-processamento | P09 Verificação do modelo | Parcialmente implementada | v0.5 |
| Pré-processamento | P10 Cartões de controle e de saída | Parcialmente implementada | v0.5 |
| Pré-processamento | P11 Salvamento e verificação ao reabrir o modelo no LS-PrePost | Parcialmente implementada | v0.5 |
| Pré-processamento | P12 Juntas e conexões entre corpos rígidos | Parcialmente implementada | v0.5 |
| Pós-processamento | Q01 Visão geral dos resultados | Parcialmente implementada | v0.5 |
| Pós-processamento | Q02 Gráficos de contorno | Parcialmente implementada | v0.5 |
| Pós-processamento | Q03 Extração de dados de campo | Parcialmente implementada | v0.5 |
| Pós-processamento | Q04 Grandezas de engenharia e máscaras de falha | Aceita | v0.5 |
| Pós-processamento | Q05 Curvas de histórico temporal | Parcialmente implementada | v0.5 |
| Pós-processamento | Q06 Curvas de todos os bancos de dados binout e ASCII | Parcialmente implementada | v0.5 |
| Pós-processamento | Q07 Operações com curvas | Parcialmente implementada | v0.5 |
| Pós-processamento | Q08 Geração de gráficos com XYPlot | Aceita | v0.5 |
| Pós-processamento | Q09 Exportação de animações | Parcialmente implementada | v0.5 |
| Pós-processamento | Q10 Forças de seção e planos de corte | A implementar | v0.6 |
| Pós-processamento | Q11 Medições | Parcialmente implementada | v0.6 |
| Pós-processamento | Q12 Verificações de energia | Parcialmente implementada | v0.5 |
| Automação | A01 Comandos nativos individuais na barra de comandos | Aceita | v0.5 |
| Automação | A02 Sequências de comandos cfile | Aceita | v0.5 |
| Automação | A03 Scripts SCL | Aceita | v0.5 |
| Automação | A04 Scripts do Python integrado | Aceita | v0.5 |
| Automação | A05 Execução de macros nativas | Parcialmente implementada | v0.5 |
| Automação | A06 Instalação de macros e gerenciamento de atalhos de teclado | A implementar | v0.6 |
| Automação | A07 Conversão de comandos gravados em receitas | Parcialmente implementada | v0.5 |
| Automação | A08 Biblioteca de receitas | Parcialmente implementada | v0.5 |
| Automação | A09 Processamento em lote parametrizado | Parcialmente implementada | v0.5 |
| Automação | A10 Pesquisa na base de conhecimento | Parcialmente implementada | v0.5 |
| Geral | G01 Controles de vista | Parcialmente implementada | v0.5 |
| Geral | G02 Controles de exibição | Parcialmente implementada | v0.6 |
| Geral | G03 Seleção unificada | Parcialmente implementada | v0.5 |
| Geral | G04 Identificação de entidades | Parcialmente implementada | v0.5 |
<!-- tasks:end -->

**Guias completos** · [English](README.md) · [简体中文](README.zh-CN.md)

[Fontes e licença](README.md#license) · [MIT](LICENSE) · [↑ Voltar ao topo](#top)

</div>
