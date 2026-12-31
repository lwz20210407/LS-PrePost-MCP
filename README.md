<div lang="en">

<a id="top"></a>

<div align="center">

**English** · [简体中文](README.zh-CN.md)

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP · Wireframe and shaded meshes illustrating LS-DYNA modeling and results">

**Primary build** · LS-PrePost 4.13.4 on Windows. [Batch PNG export](#versions) was verified on 4.10, 4.11\*, 4.12, 4.13, and 4.14. Other features vary by build.<br>
\* 4.11 was tested only on a development branch. Support for 4.8 is best effort.

# LS-PrePost-MCP · LS-DYNA preprocessing and postprocessing

**Use your AI assistant to inspect models, edit keywords, read simulation results, and export curves and contour plots with your local LS-PrePost installation.**

Automate repeatable workflows and trace results back to the source files.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.13.4](https://img.shields.io/badge/LS--PrePost-Windows%204.13.4-24589C)](#versions)
[![LSPP batch PNG 4.10–4.14 (4.11 on development branch only)](https://img.shields.io/badge/LSPP%20Batch%20PNG-4.10%E2%80%934.14%2A-176B68)](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

**[1. Gallery](#gallery) · [2. Features](#features) · [3. Examples](#demo) · [4. Quick start](#quick) · [5. AI assistants](#mcp)**

[6. Review results](#impact) · [7. Compatibility](#versions) · [8. FAQ](#faq) · [9. Development](#docs) · [10. Sources and licensing](#license)

</div>

<a id="gallery"></a>

## 🖼️ 1. Native LS-PrePost gallery

**[Full vehicles and aerospace models](#systems) · [Meshes and assemblies](#mesh) · [Deformation and field results](#contours) · [Part filtering](#parts) · [Time histories](#xyplot)**

<a id="systems"></a>

### 1.1 Full vehicles and aerospace models

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/yaris.png"><img src="docs/images/gallery/yaris.png" width="100%" alt="Toyota Yaris · NCAC full-vehicle model with 917 parts"></a><br><sub>Toyota Yaris · NCAC full-vehicle model with 917 parts</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="Twin-engine airliner · Swept wings, winglets, and engine nacelles"></a><br><sub>Twin-engine airliner · Swept wings, winglets, and engine nacelles</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/satellite.png"><img src="docs/images/gallery/satellite.png" width="100%" alt="Communications satellite · Solar arrays on both sides, reflector, and feed"></a><br><sub>Communications satellite · Solar arrays on both sides, reflector, and feed</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="Turbofan engine · Cutaway casing reveals multiple stages of blades and vanes"></a><br><sub>Turbofan engine · Cutaway casing reveals multiple stages of blades and vanes</sub></td>
</tr>
</table>

[Vehicle model sources](#vehicles) · [Edit the mesh of a double-leaf bascule bridge](#pre) · [Batch export images by model](#native)

<a id="mesh"></a>

### 1.2 Meshes and assemblies

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="Centrifugal impeller · Blades and hub. 12 curved blades and 19,248 hexahedral elements"></a><br><b>Centrifugal impeller · Blades and hub</b><br><sub>12 curved blades and 19,248 hexahedral elements</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/coilover.png"><img src="docs/images/gallery/coilover.png" width="100%" alt="Coilover shock absorber · Multipart assembly. Coil spring, piston rod, cylinder, and end mounts"></a><br><b>Coilover shock absorber · Multipart assembly</b><br><sub>Coil spring, piston rod, cylinder, and end mounts</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/flanged-elbow.png"><img src="docs/images/gallery/flanged-elbow.png" width="100%" alt="Flanged elbow · Swept mesh. Inspect the mesh layers through the pipe wall along the 90° bend and the flanges at both ends"></a><br><b>Flanged elbow · Swept mesh</b><br><sub>Inspect the mesh layers through the pipe wall along the 90° bend and the flanges at both ends</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="Honeycomb sandwich panel · Shell mesh. Part of the top face sheet is cut away to reveal the honeycomb core and bottom face sheet"></a><br><b>Honeycomb sandwich panel · Shell mesh</b><br><sub>Part of the top face sheet is cut away to reveal the honeycomb core and bottom face sheet</sub></td>
</tr>
</table>

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/hub-detail.png"><img src="docs/images/gallery/hub-detail.png" width="100%" alt="Impeller inlet close-up. Follow the mesh transition along the blade roots toward the hub"></a><br><b>Impeller inlet close-up</b><br><sub>Follow the mesh transition along the blade roots toward the hub</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/core-detail.png"><img src="docs/images/gallery/core-detail.png" width="100%" alt="Honeycomb core close-up. Inspect the mesh at cell wall junctions and along the edge of the top face sheet"></a><br><b>Honeycomb core close-up</b><br><sub>Inspect the mesh at cell wall junctions and along the edge of the top face sheet</sub></td>
</tr>
</table>

<a id="contours"></a>

### 1.3 Deformation and field results

Each row shows the model on the left and the corresponding `d3plot` contour plot on the right. Each example uses its own color scale and original units.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/hat-profile.png"><img src="docs/images/gallery/hat-profile.png" width="100%" alt="Three-point bending · Initial assembly. Hat-section beam, upper loading roller, and two support rollers"></a><br><b>Three-point bending · Initial assembly</b><br><sub>Hat-section beam, upper loading roller, and two support rollers</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bending-displacement.png"><img src="docs/images/gallery/bending-displacement.png" width="100%" alt="Three-point bending · Displacement magnitude. State 3 shows the beam deflecting under the loading roller and lifting at both ends"></a><br><b>Three-point bending · Displacement magnitude</b><br><sub>State 3 shows the beam deflecting under the loading roller and lifting at both ends</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bolt-assembly.png"><img src="docs/images/gallery/bolt-assembly.png" width="100%" alt="Bolted lap joint · Deformed shape. Check the relative positions of the two plates at state 102"></a><br><b>Bolted lap joint · Deformed shape</b><br><sub>Check the relative positions of the two plates at state 102</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bolt-plastic-strain.png"><img src="docs/images/gallery/bolt-plastic-strain.png" width="100%" alt="Bolted lap joint · Equivalent plastic strain. Inspect the local strain distribution around the hole at the same state"></a><br><b>Bolted lap joint · Equivalent plastic strain</b><br><sub>Inspect the local strain distribution around the hole at the same state</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/shell-solid.png"><img src="docs/images/gallery/shell-solid.png" width="100%" alt="Shell and solid elements · Deformed shape. Four meshes side by side at state 22"></a><br><b>Shell and solid elements · Deformed shape</b><br><sub>Four meshes side by side at state 22</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/shell-solid-uz.png"><img src="docs/images/gallery/shell-solid-uz.png" width="100%" alt="Shell and solid elements · Z displacement. Compare the directions of displacement at both ends using the signed Z component"></a><br><b>Shell and solid elements · Z displacement</b><br><sub>Compare the directions of displacement at both ends using the signed Z component</sub></td>
</tr>
</table>

<a id="parts"></a>

### 1.4 Displacement and shell thickness by part

At state 102 of the bolted lap joint example, which node has the largest displacement magnitude? Which shell element is thinnest?

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/part10-displacement.png"><img src="docs/images/gallery/part10-displacement.png" width="100%" alt="Part 10 · Nodal displacement magnitude. 1,326 nodes, with the maximum at node 101316"></a><br><b>Part 10 · Nodal displacement magnitude</b><br><sub>1,326 nodes, with the maximum at node 101316</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/part20-thickness.png"><img src="docs/images/gallery/part20-thickness.png" width="100%" alt="Part 20 · Shell thickness. 556 shell elements, with the minimum thickness at element 200018"></a><br><b>Part 20 · Shell thickness</b><br><sub>556 shell elements, with the minimum thickness at element 200018</sub></td>
</tr>
</table>

In Part 10, the maximum displacement magnitude is approximately **4.02621** at node **101316**. In Part 20, the minimum shell thickness is approximately **0.877755** at element **200018**.

<a id="xyplot"></a>

### 1.5 Energy and load time histories

As the FE01 bilayer structure is crushed, kinetic energy falls and internal energy rises. The normal force curves for the two rigid walls show that the two sides begin to carry load at different times.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bilayer-energy.png"><img src="docs/images/gallery/bilayer-energy.png" width="100%" alt="GLSTAT · Energy time histories. Kinetic, internal, and total energy, with 401 points per curve"></a><br><b>GLSTAT · Energy time histories</b><br><sub>Kinetic, internal, and total energy, with 401 points per curve</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/wall-forces.png"><img src="docs/images/gallery/wall-forces.png" width="100%" alt="RWFORC · Rigid wall normal forces. Two rigid walls, 401 points per curve, with the original signs preserved"></a><br><b>RWFORC · Rigid wall normal forces</b><br><sub>Two rigid walls, 401 points per curve, with the original signs preserved</sub></td>
</tr>
</table>

Extract the energy data with `check_energy`, group the normal forces from `rwforc` by time and wall ID, then plot the curves with `render_xyplot`.

<a id="sources"></a>

<details>
<summary><b>View sources for meshes, field results, and time histories</b></summary>

| Image group | Model or data source | Native LS-PrePost operations |
|---|---|---|
| Impeller, shock absorber, elbow, sandwich panel | Original mesh examples | 4.13 and 4.14 · Read K files, rotate, zoom, and export PNG images |
| Three-point bending of a hat-section beam | [Renumics / mesh2vec · Hatprofile.k and HAT.d3plot](https://github.com/Renumics/mesh2vec/tree/4b4b95ea465ea33a853728947fb34d374f5181e9/data/hat) · [MIT](https://github.com/Renumics/mesh2vec/blob/4b4b95ea465ea33a853728947fb34d374f5181e9/LICENSE) © 2023 Renumics | 4.13 · Initial assembly and displacement magnitude |
| Bolted lap joint and part filtering | [editOpeniGame · Bolt_B_Explicit](https://github.com/9AE52/editOpeniGame/tree/8e89e01394267a2b18dc314cc3b01461c5735839/test/Format%20Validation%20Test/lsdyna/Bolt_B_Explicit) · [License](https://github.com/9AE52/editOpeniGame/blob/8e89e01394267a2b18dc314cc3b01461c5735839/LICENSE) | 4.13 and 4.14 · Assembly, strain, and shell thickness. The 4.14 development build also uses `render_fringe` for contour plots by part. |
| Shell and solid element comparison | [lasso-python · d3plot_solid_int](https://github.com/open-lasso-python/lasso-python/tree/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/test/test_data/d3plot_solid_int) · [License](https://github.com/open-lasso-python/lasso-python/blob/3ceef6c7a8700afa03c6ffb852dd42d6a12bf676/LICENSE.md) © 2022 lasso-open-source | 4.13 · Deformation and Z displacement |
| Bilayer crush | [DenyW / bilayer-crush-wave · FE01 / AB_s1](https://github.com/DenyW/bilayer-crush-wave/tree/a6571b6fdef7707a38af09ce5654e6d07d072480/data/raw/fe/FE01/AB_s1) · [Data license](https://github.com/DenyW/bilayer-crush-wave/blob/a6571b6fdef7707a38af09ce5654e6d07d072480/LICENSE-DATA) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 4.14 · Select columns from the original GLSTAT and RWFORC files and replot them as native XYPlot curves |

</details>

[↑ Back to top](#top) · [Connect an AI assistant](#mcp)

<a id="features"></a>

## ✨ 2. Key features

LS-PrePost-MCP provides local pre- and post-processing tools for LS-DYNA. Connect an AI assistant through [MCP](https://modelcontextprotocol.io/) and describe your task in plain language. The assistant can use keyword tools, results readers, or your local installation of LS-PrePost. You can open the generated K files, CSV files, plots, and images directly or repeat the same operation from the command line.

> [!TIP]
> **Only have a K file?** Start with the [set creation example](#quick) to check and edit your first model without installing LS-PrePost.
>
> **Already have results files?** Go straight to [results extraction](#post). [Configure LS-PrePost](#native) when you need native views, scripts, or sessions.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/offshore-wind.png"><img src="docs/images/gallery/offshore-wind.png" width="100%" alt="Offshore wind farm · Three turbines with jacket foundations"></a><br><sub>Offshore wind farm · Three turbines with jacket foundations</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/platform.png"><img src="docs/images/gallery/platform.png" width="100%" alt="Semisubmersible platform · Derrick, deck, and twin pontoons"></a><br><sub>Semisubmersible platform · Derrick, deck, and twin pontoons</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/radio-telescope.png"><img src="docs/images/gallery/radio-telescope.png" width="100%" alt="Radio telescope · Reflector and feed support structure"></a><br><sub>Radio telescope · Reflector and feed support structure</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/cooling-towers.png"><img src="docs/images/gallery/cooling-towers.png" width="100%" alt="Power plant · Hyperbolic cooling towers and plant buildings"></a><br><sub>Power plant · Hyperbolic cooling towers and plant buildings</sub></td>
</tr>
</table>

| Engineering task | Example prompt | Main outputs |
|:--|:--|:--|
| 🗂️ **Model inventory** | Which include files does the assembly reference? Which parts share a material? | Include tree and part list |
| 🧱 **Model editing** | Create a node set from the end face, preserve the original IDs, and save a copy of the model. | K file copy and change log |
| 🔎 **Quality checks** | Do the sets referenced by the constraints exist? Which elements exceed the specified threshold? | Flagged IDs and inspection report |
| 🎨 **Field results and contour plots** | How is equivalent stress distributed at the specified state? Where does it peak? | Field data, IDs at extrema, and images |
| 📈 **Time histories and curves** | Export the displacement time histories at the measurement points and compare them on a single plot. | Multiple time histories, CSV file, and plot |
| ⚖️ **Energy analysis** | Compare the total kinetic and internal energies, then show how much each part contributes. | Energy time histories and a list of missing data |
| ⚙️ **Native automation** | Replay the verified command sequence and save the results of each run. | Commands, logs, and output files |

**v0.4.0** offers two access modes. Full mode exposes [163 tools](docs/TOOLS.md) directly. Compact mode provides **3 entry points** to look up and run the same operations on demand. See [development progress](#docs) for v0.5 tasks and their status.

<a id="demo"></a>

## 🎬 3. Worked examples

[Rotate the bridge leaves and check the mesh](#pre) · [Create sets by location](#sets-demo) · [Compare displacements on a beam grid](#post) · [Turn commands into a recipe](#native)

<a id="pre"></a>

### 3.1 Preprocessing · Raise each bridge leaf by 55°

> Rotate the left and right bridge leaves upward by 55° about their respective hinge axes. Keep the towers, approach spans, and foundations fixed. Save a separate K file after each step and check the element connectivity and clearance between the tips.

<table>
<tr>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="① Closed · Measurement points at the leaf tips are 0.28 m apart"></a><br><sub>① Closed · Measurement points at the leaf tips are 0.28 m apart</sub></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/bascule-west.png"><img src="docs/images/gallery/bascule-west.png" width="100%" alt="② Red leaf raised 55° about its hinge axis"></a><br><sub>② Red leaf raised 55° about its hinge axis</sub></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="③ Blue leaf raised · Measurement points are 22.335 m apart"></a><br><sub>③ Blue leaf raised · Measurement points are 22.335 m apart</sub></td>
</tr>
</table>

This custom double-leaf bascule bridge model has **71,800 nodes, 34,444 hexahedral elements, and 14 parts**. Use `mesh_ops` to rotate Part 1 and then Part 2. Check each copy with `check_model`. All three K files were reopened individually in LS-PrePost using the same view.

| Check | Before editing | Both leaves raised |
|---|---:|---:|
| Elevation of tip nodes 832 and 3485 | 1.000 m | 22.183 m |
| Distance between the two tip nodes | 0.280 m | 22.335 m |
| Minimum gap between the leaves along X | 0.280 m | 19.844 m |
| Dangling references / duplicate definitions | 0 / 0 | 0 / 0 |

Each rotation selected 2,684 nodes, including 17 on the hinge axis. The two edits changed the coordinates of 5,334 nodes in total. The other 66,466 nodes and all element connectivity remained unchanged. This geometric edit uses a rotation angle specified by the user.

<details>
<summary><b>View the parameters and check results for both mesh_ops calls</b></summary>

Each call passes a single entry in `operations`. In the first call, `model` points to the K file for the closed bridge. The second call uses `data.main` from the first. The parameters below apply to this example bridge. Lengths are in meters.

| Call | Part | Axis direction | Point on axis | Rotation angle |
|---|---:|---|---|---:|
| First | 1 | `[0, 1, 0]` | `[-26, 0, 1]` | −55° |
| Second | 2 | `[0, 1, 0]` | `[26, 0, 1]` | +55° |

```json
{
  "model": "closed.k",
  "operations": [{
    "op": "transform_nodes",
    "selector": {"entity_type": "node", "predicate": {"kind": "parts", "ids": [1]}},
    "rotate": {"axis": [0, 1, 0], "center": [-26, 0, 1], "angle_deg": -55}
  }]
}
```

After each file was written, an independent check recalculated the selected node coordinates using the axis–angle rotation formula and compared the other 69,116 nodes line by line. With both leaves raised, the checker flagged rounding differences in the X coordinates of 16 nodes. The maximum measured coordinate error was `5.01 × 10⁻¹³ m`. The original output was retained without coordinate cleanup.

</details>

<a id="sets-demo"></a>

#### Create node sets by location

A fuselage has multiple ring frames, and a tunnel lining has multiple rings of segments. Selecting nodes by coordinates alone can easily pick up nodes from adjacent parts. Look up the part IDs with `model_info` first, then restrict the selection to the relevant parts.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/fuselage.png"><img src="docs/images/gallery/fuselage.png" width="100%" alt="Fuselage section · Ring frames, longerons, and floor"></a><br><sub>Fuselage section · Ring frames, longerons, and floor</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/tunnel.png"><img src="docs/images/gallery/tunnel.png" width="100%" alt="Shield tunnel · Lining segments with staggered joints and the tunnel invert"></a><br><sub>Shield tunnel · Lining segments with staggered joints and the tunnel invert</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/roller-bearing.png"><img src="docs/images/gallery/roller-bearing.png" width="100%" alt="Cylindrical roller bearing · Inner and outer rings and rollers"></a><br><sub>Cylindrical roller bearing · Inner and outer rings and rollers</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/brake-rotor.png"><img src="docs/images/gallery/brake-rotor.png" width="100%" alt="Vented brake disc · Cooling passages between the two friction surfaces"></a><br><sub>Vented brake disc · Cooling passages between the two friction surfaces</sub></td>
</tr>
</table>

**How can you verify that both panels share the selected nodes?** This model has just 6 nodes, so you can check each step.

> Inspect this K file and find the edge shared by the two shell panels in the X = 0 plane. Create node set 61 from the nodes on that edge. Save a copy of the model and check the set membership and references. Leave the original file unchanged.

<p align="center">
  <a href="docs/images/panel-sets.svg"><img src="docs/images/panel-sets.svg" width="92%" alt="Parts 7 and 9 share nodes 23 and 37, with node sets 31 and 35 on opposite sides of the shared edge"></a><br>
  <sub>Figure 1　The two panels share an edge. The drawing uses the original coordinates and connectivity from the sample K file.</sub>
</p>

The node set, shell element set, and part set in this example all use ID **31**. Specify both the set type and ID when querying a set.

| Step | MCP call | Observed result |
|:--:|:--|:--|
| ① | Inspect the original model with `model_info` | 6 nodes and 2 shell elements. Parts 7 and 9 share section 1 and material 1. |
| ② | Use `create_entities` to select nodes by plane and create a set | A new `*SET_NODE_LIST` with SID 61 was written to the job directory. |
| ③ | Read the copy with `model_info` | The number of node sets rose from 2 to 3. The new set has 2 members. |
| ④ | Check references with `check_model` | 0 dangling references and 0 duplicate definitions. The original file’s SHA-256 hash was unchanged. |

Open the copy to find the three lines below. Both the `compact` and `full` MCP interfaces returned the same node IDs.

```text
*SET_NODE_LIST
        61
        23        37
```

[Generate the example and try it](#quick) · [Keyword editing parameters](docs/TOOLS.md) · [What the model checks cover](docs/TASKS.md)

<a id="post"></a>

### 3.2 Postprocessing · How far do three points on a beam grid move when a sphere strikes it?

> Open the results for the sphere impact on the beam grid. Select three nodes along the grid centerline. Plot their Z displacements for all states on the same graph, then verify the final readings.

<table>
<tr>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/beam-grid-start.png"><img src="docs/images/gallery/beam-grid-start.png" width="100%" alt="State 1 · Initial positions of the sphere and beam grid"></a><br><sub>State 1 · Initial positions of the sphere and beam grid</sub></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/beam-grid-middle.png"><img src="docs/images/gallery/beam-grid-middle.png" width="100%" alt="State 6 · Grid center moves down 47.254"></a><br><sub>State 6 · Grid center moves down 47.254</sub></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/beam-grid-end.png"><img src="docs/images/gallery/beam-grid-end.png" width="100%" alt="State 12 · Grid center moves down 81.990"></a><br><sub>State 12 · Grid center moves down 81.990</sub></td>
</tr>
</table>

The [public Ansys example](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_beam) uses 544 beam elements for the square grid and 1,512 solid elements for the sphere. All three measurement points lie on the grid, with initial Y and Z coordinates of zero.

<table>
<tr>
<td width="100%" align="center" valign="top"><a href="docs/images/gallery/beam-grid-history.png"><img src="docs/images/gallery/beam-grid-history.png" width="100%" alt="Points selected from the grid center along positive X · 12 states, 3 Z displacement curves"></a><br><sub>Points selected from the grid center along positive X · 12 states, 3 Z displacement curves</sub></td>
</tr>
</table>

| User node ID | Initial X coordinate | Z displacement at state 6 | Z displacement at state 12 |
|---:|---:|---:|---:|
| 145 | 0 | -47.2539 | -81.9900 |
| 213 | 75 | -18.9915 | -36.8142 |
| 264 | 131.25 | -4.0574 | -8.6064 |

Of the three points, node **145** at the grid center moved down the most. At state 12, it had moved **45.1758** farther down than node **213**. Both contour plots show Z displacement, and each color scale includes the values for the sphere. Time and displacement use the model’s units.

<details>
<summary><b>From d3plot to native XYPlot in three steps</b></summary>

Place `d3plot`, `d3plot01`, and `d3plot02` in the same directory. In the request below, `path` points to the main file.

1. Use `extract_history` to export three CSV files, one per node. Keep the original time values from the file.
2. Use `extract_d3plot_nodal` to read `displacement` for the same nodes at states 1 through 12. Match samples by node ID, state number, and time, then compare each Z component in the table with the corresponding point on the curve.
3. Use `render_xyplot` to plot the `time` and `value` columns from the three CSV files. Label each curve in the legend with its node ID.

```json
{
  "path": "d3plot",
  "domain": "node",
  "entity_ids": [145, 213, 264],
  "quantity": "displacement_z",
  "units": "as_stored",
  "time_units": "as_stored"
}
```

The `full` and `compact` interfaces each read 36 samples. Subtracting each node’s initial Z coordinate from its Z coordinate at each state reproduced every value in the nodal table and the time history CSV files.

</details>

#### Read accelerations and section moments from different databases

Postprocessing typically involves three types of input. `d3plot` stores the model and field variables at each state. `binout` and ASCII files contain the database records requested for output. When you receive a results directory, check which quantities were written before selecting entities and components.

For the helmet drop test, read the three acceleration components at the measurement point from `nodout`. For the pendulum tests, read the resultant moment at the upper neck section from each of the two `secforc` files. Plot each curve against its own time column.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/head-acceleration.png"><img src="docs/images/gallery/head-acceleration.png" width="100%" alt="Headform drop · Acceleration along X, Y, and Z"></a><br><sub>Headform drop · Acceleration along X, Y, and Z</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/neck-moment.png"><img src="docs/images/gallery/neck-moment.png" width="100%" alt="Pendulum test · Resultant moment at the upper neck section for two load cases"></a><br><sub>Pendulum test · Resultant moment at the upper neck section for two load cases</sub></td>
</tr>
</table>

| Result | Check first | Extract or process |
|---|---|---|
| Nodal displacement, velocity, or acceleration | Use `result_info` to check states and available variables | Specify node IDs, components, and units in `extract_history` |
| Element stress, plastic strain, and extrema | Confirm the entity type, state, and layer or integration point | Read field data with `extract_field` and keep the element alive flags |
| Database curves | Use `inspect_binout` to list databases and branches | Specify the database and component in `extract_database`. For ASCII files, choose a reader that matches the file format. |
| Global and part energies | Check the GLSTAT and MATSUM time axes | Use `check_energy` to read energy terms and check them against the specified criteria |
| Curve calculations, plots, and animations | Check the horizontal axis, units, and frame range | Use `curve_ops` or `render_xyplot`, or export images and animations from a native session |

> List the states, variables, and databases available in the results files. Export the nodal displacements and element stresses I’m interested in to separate CSV files. Keep the entity IDs, original times, units, and deletion flags. List any missing data separately.

<details>
<summary><b>Postprocessing example · Locate an element on a native contour plot and export its time history</b></summary>

This example focuses on solid elements still active in the final state. At state 16 in the public example of a projectile penetrating a plate, 614 of the 5,664 solid elements had been deleted. Search the remaining 5,050 elements for the maximum to match the peak label on the plot to the user element ID in the CSV file.

<p align="center">
  <a href="docs/images/impact-fringe.png"><img src="docs/images/impact-fringe.png" width="100%" alt="LS-PrePost 4.14 contour plot of equivalent stress in solid elements at state 16 of the plate penetration example, with the maximum at element 1722"></a>
  <br>
  <sub>Figure 2　Ansys example of a projectile penetrating a plate · Equivalent stress at state 16</sub>
</p>

**Element 1722 has the highest stress in the final state.** Its time history across all 16 states shows that the stress peaked at state 15 and stayed at that value through state 16.

<p align="center">
  <a href="docs/images/impact-history.svg"><img src="docs/images/impact-history.svg" width="94%" alt="16 equivalent stress samples for element 1722, with the same peak value in the last two states"></a>
  <br>
  <sub>Figure 3　Time history for element 1722 in the original d3plot state order. Time and stress retain the model’s numerical values. No physical units were specified.</sub>
</p>

The program recalculated the equivalent stress for element 1722 at all 16 states from the six original stress components. The maximum absolute difference from the extracted time history was about `1.73 × 10⁻¹⁸`. Figure 2 comes from a test of the development build with LS-PrePost 4.14. You can independently verify the values on the main branch with `extract_field` and `extract_history`.

</details>

[Recalculate this public example](#impact) · [Read RBDOUT CSV files](docs/DEVELOPMENT.md#q06-rbdout-csv-导出读取) · [NODOUT rotational components](docs/DEVELOPMENT.md#q06-nodout-原始转动分量)

<a id="native"></a>

### 3.3 Native automation · Record and replay

If your project already uses cfiles, SCL, or scripts, start by running a sequence of operations end to end. Identify which parameters change between runs, which inputs you need, and which files the sequence should produce. Then turn it into a recipe.

> First list the model, parameters, and output files this script requires. Once I confirm, run the script in a separate process and verify that the exported files can be read back. Keep the commands, logs, and reasons for any failures.

For example, you can export assembly views for a batch of K files. Write a command sequence to open the model, set the background, adjust the view, center the model, and export a PNG. Recenter each new model and adjust the zoom to suit its aspect ratio. Check that the ship’s bow and the crane’s boom are fully visible.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/container-ship.png"><img src="docs/images/gallery/container-ship.png" width="100%" alt="Container ship · Hull, cargo holds, and superstructure"></a><br><sub>Container ship · Hull, cargo holds, and superstructure</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/port-crane.png"><img src="docs/images/gallery/port-crane.png" width="100%" alt="Quayside container crane · Gantry, outreach boom, and spreader"></a><br><sub>Quayside container crane · Gantry, outreach boom, and spreader</sub></td>
</tr>
</table>

| Existing workflow | Tools | Typical uses |
|---|---|---|
| Command bar or cfile | `prepare_native_program` → `execute_native_program` | Replay a verified sequence of operations |
| SCL or embedded Python | `probe_scl`, `probe_environment`, `run_script` | Query native data, run scripts, and export results |
| Native macros and recorded commands | `create_native_macro`, `import_command_recording` | Organize reusable commands and check model IDs, parameters, and dependencies |
| Recipe library | `find_recipe` → `run_recipe` | Reuse recipes to [count model entities](src/ls_prepost_mcp/native/recipes/model_inventory/recipe.yaml), read node coordinates, take snapshots, and more |
| GUI session | `inspect_gui_mesh`, `set_view`, `export_gui_curve_plot` | Inspect the model, locate entities, adjust the view, and export plots in the specified session |

<details>
<summary><b>View commands for checking the local LS-PrePost environment</b></summary>

After completing the [quick start](#quick), use the same terminal and replace the executable path below with the path to your local installation. Both `probe_environment` and `probe_scl` launch LS-PrePost locally.

```powershell
$env:LSPP_EXECUTABLE = 'C:\path\to\lsprepost4.13.exe'
uv run --no-sync lspp probe_environment
uv run --no-sync lspp probe_scl --json $request
```

The node count should match the 6 nodes in the model. If embedded Python is unavailable, check the installed version, interpreter, and configuration file first. [Installation and troubleshooting](docs/INSTALL.md)

</details>

[↑ Back to top](#top)

<a id="quick"></a>

## 🚀 4. Quick start

**Which of the 164 nodes on the end face of the curved track belong to the rails?** In the model of a curved elevated track below, the end plane also cuts through other components. Filter by both location and part before creating the node set.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="Curved elevated track · Rails, fasteners, and sleepers"></a><br><sub>Curved elevated track · Rails, fasteners, and sleepers</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="Rail tank car · Tank, underframe, and wheelsets"></a><br><sub>Rail tank car · Tank, underframe, and wheelsets</sub></td>
</tr>
</table>

1. `model_info` lists 10 parts. Parts 1, 2, and 3 represent the rail head, web, and foot, respectively.
2. `query_entities` selects the 164 nodes on the end face, then intersects that selection with the nodes in those three parts. This leaves **82 nodes**, with 41 on each rail (inner and outer).
3. `create_entities` writes the selection to node set **8201**. Reading the copy back confirms all 82 node IDs and verifies that the original node coordinates and element connectivity are unchanged.

**Create a node set from scratch.** The commands below generate two shell panels that share an edge at X = 0. With this small model, you can easily verify the two nodes in set 61.

You only need Git, Python 3.11+, and [uv](https://docs.astral.sh/uv/getting-started/installation/). Run all commands in the same PowerShell 7.3 or later session. If you use your own K file, adjust the selection to match the model geometry and choose a SID that avoids conflicts with existing sets.

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

`results` provides the LASSO results reader, and `pydyna` adds keyword support. The two-panel example below requires only the base dependencies.

<details>
<summary><b>4.1 Create panels.k with two shell panels</b></summary>

The following commands create a workspace for this and subsequent examples. The two panels share nodes 23 and 37.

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

</details>

### 4.2 Inspect parts, elements, and sets

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

Expect `succeeded` for the status and `keyword-engine` for the backend. Parts **7 (Left)** and **9 (Right)** each contain one shell element. Both use section 1 and material 1. Node sets 31 and 35 each contain 4 nodes. A shell set and a part set also use ID 31, so specify the set type as well as the ID in your queries.

### 4.3 Select nodes on a plane, save a copy, and verify it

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

The last line should return `True`. Open the new file at `$copy.data.main` and verify that set 61 contains nodes 23 and 37. [Compare your results](#sets-demo)

<a id="mcp"></a>

## 🤖 5. Connect an AI assistant

> Open the four assembly models in the workspace. List the name, ID, and element count for each part. Export one assembly image per model, using the input filename for each image. Leave the original files unchanged.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/chain-drive.png"><img src="docs/images/gallery/chain-drive.png" width="100%" alt="Roller chain drive · Sprockets, pins, and inner and outer link plates"></a><br><sub>Roller chain drive · Sprockets, pins, and inner and outer link plates</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/cranktrain.png"><img src="docs/images/gallery/cranktrain.png" width="100%" alt="Four-cylinder cranktrain · Pistons, connecting rods, and flywheel"></a><br><sub>Four-cylinder cranktrain · Pistons, connecting rods, and flywheel</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/universal-joint.png"><img src="docs/images/gallery/universal-joint.png" width="100%" alt="Cross-type universal joint · Two splined shafts at a 24° angle"></a><br><sub>Cross-type universal joint · Two splined shafts at a 24° angle</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/lift.png"><img src="docs/images/gallery/lift.png" width="100%" alt="Two-stage scissor lift · Hydraulic cylinder and crossed arms"></a><br><sub>Two-stage scissor lift · Hydraulic cylinder and crossed arms</sub></td>
</tr>
</table>

To create a node set on an end face, the assistant finds the operation, checks how to specify the selection and set ID, and submits the request. Compact mode provides one tool for each step.

| Find the operation | Inspect the parameters | Run the operation |
|:--|:--|:--|
| `lspp_find_operations` | `lspp_describe_operation` | `lspp_run_operation` |
| Find `create_entities` for this task | Check the model path, entity type, and selection | Get the path to the copy, the changes, and the check results |

Add a local **stdio** server to your MCP client. The example below uses the common `mcpServers` configuration format. Replace the repository, workspace, input root, and executable paths with your local paths. The client process must be able to find `uv`.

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

You can omit `LSPP_EXECUTABLE` if you only read K files. The server resolves relative input paths against `LSPP_WORKSPACE`. Absolute paths must fall within the workspace or an allowed input root. On Windows, separate multiple roots with semicolons. A client launched separately may not inherit temporary environment variables set in your shell.

Copy `panels.k` from the quick start to the configured workspace, or replace the example path with the path to a file the server can read.

> Use model_info to inspect D:/lspp-jobs/panels.k and list the ID, name, material ID, and section ID for each part. Then list the member counts by set type. Leave the file unchanged.

- The default `full` mode registers tools such as `model_info` and `run_recipe` directly. Both modes use the same tools.
- If your client supports Agent Skills, you can also install [ls-prepost](skills/ls-prepost/SKILL.md). See the [installation guide](docs/INSTALL.md) for client configuration and optional backends.

<details>
<summary>View the actual parameters for this model inventory in compact mode</summary>

Pass the following object to `lspp_run_operation`. In `full` mode, call `model_info` directly with the object inside `arguments`.

```json
{
  "operation": "model_info",
  "execution": "direct",
  "arguments": {
    "model": "D:/lspp-jobs/panels.k"
  }
}
```

</details>

[↑ Back to top](#top)

<a id="impact"></a>

## 📂 6. Reviewing results · Energy, field data, and time histories

When comparing load cases, check the time columns and energy terms first. The plot on the left tracks kinetic, internal, and total energy during a drop. The plot on the right compares internal energy across three load cases for an energy absorber. Each data set comes from its own `glstat` file.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/drop-energy.png"><img src="docs/images/gallery/drop-energy.png" width="100%" alt="Rigid block drop · Kinetic, internal, and total energy"></a><br><sub>Rigid block drop · Kinetic, internal, and total energy</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/absorber-energy.png"><img src="docs/images/gallery/absorber-energy.png" width="100%" alt="Nested energy absorber · Internal energy for three load cases"></a><br><sub>Nested energy absorber · Internal energy for three load cases</sub></td>
</tr>
</table>

To identify a local peak, extract the element field for a single state from `d3plot`, then look up the time history by element ID. Use the commands below to verify the result from [Section 3.2](#post) for element 1722.

<details>
<summary><b>Download the public sample and run the field and time history extraction commands</b></summary>

Use the public Ansys [Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile) example. Keep the main file `d3plot` and continuation files `d3plot01` through `d3plot16` in the same directory (**17 files, 16 states**). Pass only the main file path to the tools.

| Question | Held constant | Comparison | Result |
| --- | --- | --- | --- |
| Where is stress highest in the final state? | State 16 | Of 5,664 solid elements, exclude the 614 deleted elements and compare the remaining 5,050 | User element ID **1722**, von Mises stress ≈ **0.01781219** |
| When does this element reach peak stress? | Element 1722 | Check the alive flag at each of the 16 original states | Stress first reaches its maximum at state 15 (model time ≈ **69.977625**) and matches it at state 16 |

For a requested time of `70.02`, the nearest stored time is `70.02789652944806` (state 16). Use `as_stored` for the calculation. Check the original model documentation for the units of time and stress. You cannot infer ms or MPa from these values alone.

<details>
<summary>Download the 17 public result files from a pinned revision</summary>

Run these commands in the PowerShell session you used for the [Quick start](#quick). They save the files in a new subdirectory of your workspace. You can also supply a complete results directory and set `$source` to the absolute path of the main file.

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

After downloading, keep the main file and all continuation files together. The tools read the states in the order stored in the result files.

</details>

### 6.1 Find the active element with the highest stress in the final state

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

### 6.2 Read all 16 states by element ID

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

Expect a status of `succeeded`, 16 samples, and a verified CSV file. The last two rows list model time, equivalent stress, and the alive flag, in that order.

```csv
69.97762524694306,0.01781219129349309,1
70.02789652944806,0.01781219129349309,1
```

Element 1722 is active in both frames. This time history alone tells you when the element reaches peak stress. To find the model-wide peak, also use `extract_field` to compare all active solid elements at the same state and retain their user-defined element IDs.

</details>

<a id="versions"></a>

## 🖥️ 7. Version compatibility

Most native verification used LS-PrePost 4.13.4 on Windows. For the features verified on 4.10 and 4.8, see the [compatibility notes](docs/COMPATIBILITY.md). See each example's verification record for the scope of testing.

For all three models below, we opened the K file, adjusted the view, and exported a PNG in 4.10.11, 4.11, 4.12, 4.13, and 4.14. **We verified 4.11 on a development branch. The main branch rejects this version before launch.** These tests cover only batch rendering. Default backgrounds, mesh lines, and color scales may vary by version.

<table>
<tr>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/helical-gears.png"><img src="docs/images/gallery/helical-gears.png" width="100%" alt="Helical gear pair · Opposite helix directions"></a><br><sub>Helical gear pair · Opposite helix directions</sub></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/robot.png"><img src="docs/images/gallery/robot.png" width="100%" alt="Six-axis robotic arm · Rotating base and gripper"></a><br><sub>Six-axis robotic arm · Rotating base and gripper</sub></td>
<td width="33%" align="center" valign="top"><a href="docs/images/gallery/dam.png"><img src="docs/images/gallery/dam.png" width="100%" alt="Double-curvature arch dam · Spillway and stilling basin"></a><br><sub>Double-curvature arch dam · Spillway and stilling basin</sub></td>
</tr>
</table>

Set `LSPP_EXECUTABLE` to select the default executable. If you have multiple versions installed, register their paths in `LSPP_EXECUTABLES`, check the configuration with `list_installations`, then use `run_on_version` to run a supported operation in a specific version. [Configuring multiple versions](docs/INSTALL.md) · [Earlier versions and compatibility](docs/COMPATIBILITY.md)

<a id="faq"></a>

## 💡 8. Frequently asked questions

### 8.1 Why does the same point appear in different colors in the two plots?

The left plot uses color to distinguish parts. The right plot shows displacement magnitude at state 3. To read the displacement at a point, confirm the state number and field quantity, then query the original node ID.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/ventricle.png"><img src="docs/images/gallery/ventricle.png" width="100%" alt="Left ventricle model · Initial configuration and part boundaries"></a><br><sub>Left ventricle model · Initial configuration and part boundaries</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/ventricle-disp.png"><img src="docs/images/gallery/ventricle-disp.png" width="100%" alt="Same model · Displacement magnitude at state 3"></a><br><sub>Same model · Displacement magnitude at state 3</sub></td>
</tr>
</table>

### 8.2 Can a displacement contour plot show how total energy changes?

Displacement magnitude measures how far a node has moved from its initial position. To track energy changes across the entire model, read the corresponding time history database. This left ventricle example includes both `d3plot` and `binout`.

<table>
<tr>
<td width="100%" align="center" valign="top"><a href="docs/images/gallery/cardiac-energy.png"><img src="docs/images/gallery/cardiac-energy.png" width="100%" alt="Left ventricle model · Internal and total energy from binout"></a><br><sub>Left ventricle model · Internal and total energy from binout</sub></td>
</tr>
</table>

### 8.3 Installation, execution, and file protection

<details>
<summary><b>What can I do without installing LS-PrePost?</b></summary>

You can inventory models, make supported keyword edits, and extract results directly from files on the host. Reading d3plot or binout requires the corresponding reader. You need a local LS-PrePost installation to run native scripts, use graphical sessions, reopen files in LS-PrePost, or render plots with it.

</details>

<details>
<summary><b>Can I submit LS-DYNA solver jobs directly?</b></summary>

The current scope covers preprocessing and postprocessing. You can prepare and check models and read existing results. Use your usual computing environment and submission workflow for solver jobs.

</details>

<details>
<summary><b>Why does opening a K file work when embedded Python fails?</b></summary>

The host Python environment and the interpreter embedded in LS-PrePost are managed separately. To isolate the failure, run these three checks in order. `model_info` reads the keyword text directly. `probe_scl` uses native SCL. `uv run --no-sync lspp probe_environment` launches a separate native instance and checks embedded Python. If you have multiple versions installed, check whether `LSPP_CONFIG_SOURCE` still points to a copy of another version's configuration. If the working directory contains Chinese characters, try a short local path with English directory names to check how LS-PrePost resolves paths. [Environment and path settings](docs/INSTALL.md)

</details>

<details>
<summary><b>How do I know if a tool call returned usable results?</b></summary>

Check `status`, `backend`, and `scope` first, then review `checks`, `warnings`, and `artifacts`. A `partial` status indicates gaps in coverage. For example, if part IDs are unreliable, limit any conclusions about peaks to the verified model-wide scope. For a `failed` status, look up the logs by job ID. Never treat diagnostic files as deliverables or substitute zeros for deleted elements or missing values.

</details>

<details>
<summary><b>Will the tools modify my original files or run arbitrary scripts?</b></summary>

Model editing tools write output to the job directory and preserve the inputs. Session operations change the current session state. Native scripts run with the permissions of the account that launches them. File scope checks cannot contain the side effects of Python or SCL scripts. Run only trusted code and review its dependencies, paths, and outputs first. How AI clients and their model services handle the data returned by tools depends on their respective settings.

</details>

<a id="docs"></a>

## 📚 9. Development guides and progress

To inspect a structural model, start with the part list and check connectivity by node and element ID. The table below links to tool parameters, example workflows, and verification records.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/cable-bridge.png"><img src="docs/images/gallery/cable-bridge.png" width="100%" alt="Twin-tower cable-stayed bridge · Deck, towers, and two cable planes"></a><br><sub>Twin-tower cable-stayed bridge · Deck, towers, and two cable planes</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/piled-road.png"><img src="docs/images/gallery/piled-road.png" width="100%" alt="Pile-supported embankment · Pavement layers and pile foundations"></a><br><sub>Pile-supported embankment · Pavement layers and pile foundations</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/office-frame.png"><img src="docs/images/gallery/office-frame.png" width="100%" alt="Stepped building frame · Floor slabs, stairs, and elevator shaft"></a><br><sub>Stepped building frame · Floor slabs, stairs, and elevator shaft</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/transmission-tower.png"><img src="docs/images/gallery/transmission-tower.png" width="100%" alt="Double-circuit transmission tower · Lattice structure and insulator strings"></a><br><sub>Double-circuit transmission tower · Lattice structure and insulator strings</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/dome.png"><img src="docs/images/gallery/dome.png" width="100%" alt="Space frame dome · Ring beam and triangular grid"></a><br><sub>Space frame dome · Ring beam and triangular grid</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/observation-wheel.png"><img src="docs/images/gallery/observation-wheel.png" width="100%" alt="Observation wheel · Twin ring trusses, spokes, and cabins"></a><br><sub>Observation wheel · Twin ring trusses, spokes, and cabins</sub></td>
</tr>
</table>

| Topic | Resources |
| --- | --- |
| Setup, versions, and troubleshooting | [Installation](docs/INSTALL.md) · [Compatibility](docs/COMPATIBILITY.md) · [Known issues](docs/KNOWN_ISSUES.md) |
| Tool calls, templates, and workflows | [Tools and parameters](docs/TOOLS.md) · [Example workflows](examples/workflows/) · [Built-in recipes](src/ls_prepost_mcp/native/recipes/) · [Agent Skill](skills/ls-prepost/SKILL.md) |
| Implementation, testing, and contributions | [Architecture](docs/ARCHITECTURE.md) · [Development guide](docs/DEVELOPMENT.md) · [Verification records](docs/decisions/evidence/) |
| Planning and acceptance | [Task catalog](docs/TASKS.md) · [Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md) · [Backlog](backlog.md) |

Run the host tests from the repository root. For native tests, see the [development guide](docs/DEVELOPMENT.md) for installation and sample data requirements.

```powershell
uv sync --locked --extra dev --extra results --extra pydyna
uv run --no-sync python -m pytest -q -m 'not native'
```

<details>
<summary><b>View acceptance status by task</b></summary>

Each status reflects the full acceptance criteria for that task. Before reusing a verified example, check which model, version, and entry point it used.

<!-- tasks:begin -->
| Category | Task | Status | Target release |
|---|---|---|---|
| Preprocessing | P01 Model inspection | Partially implemented | v0.5 |
| Preprocessing | P02 Read, edit, add, and delete keyword cards while preserving includes | Partially implemented | v0.5 |
| Preprocessing | P03 Create and link materials, sections, and parts | Partially implemented | v0.5 |
| Preprocessing | P04 Set creation | Partially implemented | v0.5 |
| Preprocessing | P05 Boundary conditions and loads | Partially implemented | v0.5 |
| Preprocessing | P06 Contact definitions and initial penetration checks | Partially implemented | v0.5 |
| Preprocessing | P07 Structured mesh generation | Partially implemented | v0.6 |
| Preprocessing | P08 Mesh editing | Partially implemented | v0.5 |
| Preprocessing | P09 Model checks | Partially implemented | v0.5 |
| Preprocessing | P10 Control and output cards | Partially implemented | v0.5 |
| Preprocessing | P11 Save and verify by reopening in LS-PrePost | Partially implemented | v0.5 |
| Preprocessing | P12 Joints and rigid body connections | Partially implemented | v0.5 |
| Postprocessing | Q01 Results overview | Partially implemented | v0.5 |
| Postprocessing | Q02 Contour plots | Partially implemented | v0.5 |
| Postprocessing | Q03 Field data extraction | Partially implemented | v0.5 |
| Postprocessing | Q04 Engineering quantities and failure masks | Accepted | v0.5 |
| Postprocessing | Q05 Time history curves | Partially implemented | v0.5 |
| Postprocessing | Q06 Curves from all binout and ASCII databases | Partially implemented | v0.5 |
| Postprocessing | Q07 Curve operations | Partially implemented | v0.5 |
| Postprocessing | Q08 XYPlot rendering | Accepted | v0.5 |
| Postprocessing | Q09 Animation export | Partially implemented | v0.5 |
| Postprocessing | Q10 Section forces and cutting planes | To do | v0.6 |
| Postprocessing | Q11 Measurements | Partially implemented | v0.6 |
| Postprocessing | Q12 Energy checks | Partially implemented | v0.5 |
| Automation | A01 Single native commands in the command bar | Accepted | v0.5 |
| Automation | A02 cfile command sequences | Accepted | v0.5 |
| Automation | A03 SCL scripts | Accepted | v0.5 |
| Automation | A04 Embedded Python scripts | Accepted | v0.5 |
| Automation | A05 Native macro execution | Partially implemented | v0.5 |
| Automation | A06 Macro installation and keyboard shortcuts | To do | v0.6 |
| Automation | A07 Convert recorded commands to recipes | Partially implemented | v0.5 |
| Automation | A08 Recipe library | Partially implemented | v0.5 |
| Automation | A09 Parameterized batch runs | Partially implemented | v0.5 |
| Automation | A10 Knowledge search | Partially implemented | v0.5 |
| General | G01 View controls | Partially implemented | v0.5 |
| General | G02 Display controls | Partially implemented | v0.6 |
| General | G03 Unified selection | Partially implemented | v0.5 |
| General | G04 Entity identification | Partially implemented | v0.5 |
<!-- tasks:end -->

</details>

<a id="license"></a>

## 📄 10. Sources and licensing

<a id="vehicles"></a>

### 10.1 Public full-vehicle models and reference checks

The National Crash Analysis Center (NCAC) at The George Washington University developed the Toyota Yaris v2.g model shown in the gallery and the two models below. The original files are available from the [NHTSA vehicle model library](https://www.nhtsa.gov/crash-simulation-vehicle-models).

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/silverado.png"><img src="docs/images/gallery/silverado.png" width="100%" alt="Chevrolet Silverado v3a · 720 parts"></a><br><sub>Chevrolet Silverado v3a · 720 parts</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/econoline.png"><img src="docs/images/gallery/econoline.png" width="100%" alt="Ford Econoline v0.1e · 400 parts"></a><br><sub>Ford Econoline v0.1e · 400 parts</sub></td>
</tr>
</table>

Both MCP entry points returned identical diagnostics when we ran the development version of `check_model(include_mesh=False)` on the three original vehicle files. The check covered only keyword references and joints. We did not assess mesh quality across the full vehicle models.

| Model | Parts | Joints | Findings for review |
|---|---:|---:|---|
| Toyota Yaris v2.g | 917 | 44 | The check reported no errors or warnings |
| Chevrolet Silverado v3a | 720 | 40 | 2 unresolved references to part set members |
| Ford Econoline v0.1e | 400 | 60 | For 2 joints, the check could not confirm that nodes on the same side belonged to the same rigid body. It also reported 10 warnings. |

[Download Yaris](https://static.nhtsa.gov/nhtsa/downloads/NRD/Research/pre-2026/Yaris.tar.gz) · [Download Silverado](https://static.nhtsa.gov/nhtsa/downloads/NRD/Research/pre-2026/Silverado.zip) · [Download Econoline](https://static.nhtsa.gov/nhtsa/downloads/NRD/Research/pre-2026/Econoline_FEM_2007.zip)

We loaded the NCAC models in a local installation of LS-PrePost and exported the vehicle views. The project does not distribute the original models. Its MIT license does not cover third-party vehicle models.

### 10.2 Mesh and results data

We used original models from aerospace, offshore engineering, power generation, mechanical engineering, civil engineering, and other fields to demonstrate assembly and mesh checks. We ran no simulations on these models. The field data and curves come from publicly available simulation results.

| Example | Data files and sources | Results shown here |
|---|---|---|
| Bending, lap joints, shells and solids, and crushing of a double-layer structure | [Gallery sources and data licenses](#sources) | Displacement, strain, shell thickness, energy, and rigid wall loads |
| Sphere impacting a beam grid | [Ansys Example Data · d3plot_beam](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_beam) | Nodal displacements and time histories for the beam grid |
| Left ventricle | [Ansys PyAnsys-Heart](https://github.com/ansys/pyansys-heart/tree/24a476c3a4b5348b1ac92365c9a8c7564a45c79d/tests/heart/assets/post/main) | Displacement magnitude from `d3plot` and energy from `binout` |
| Headform drop and pendulum tests | [Pranav D · Helmet simulation data](https://github.com/vsk1729/crashmetrics/tree/5c14960351a0c9242c85e3662afbb2405a27c3a8/tests/data/lsdyna/helmet) | Acceleration from `nodout` and cross-sectional moments from `secforc` |
| Rigid block drop | [K-agent · GLSTAT](https://github.com/LLK-LL/K-agent/blob/ef4235c60f0e09619b3005346e5c6a0ec13653f4/skills/lsdyna-kfile/template_build/drop_e2e_full/glstat) | Kinetic, internal, and total energy |
| Nested energy absorbers | [XiaoZhefu · Three GLSTAT datasets](https://github.com/XiaoZhefu/2026-Summer-Course-Design-Postprocessing/tree/7191fd6eac470bbfa03c8cbd656c1bea2f829b9d/raw) | Internal energy for `nested`, `nested_T25`, and `nested_T30` |

### 10.3 Licensing and acknowledgments

The project code is available under the [MIT License](LICENSE). For the source of the third-party command catalog and the Apache-2.0 terms, see [NOTICE](NOTICE.md). The public plate penetration example comes from [Ansys Example Data](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile). All rights to LS-PrePost, LS-DYNA, and the related documentation remain with their respective owners. This repository does not distribute vendor software, manuals, or private models.

<details>
<summary>MIT license and copyright notices for public simulation results</summary>

```text
MIT License

Ansys Example Data
Copyright (c) 2020 - 2026 Synopsys, Inc. and ANSYS, Inc. All rights reserved.

PyAnsys-Heart
Copyright (c) 2023 - 2026 ANSYS, Inc. and/or its affiliates.

Helmet simulation data
Copyright (c) 2026 Pranav D

K-agent
Copyright (c) 2026 K-agent contributors

Nested energy absorbers
Copyright (c) 2026 XiaoZhefu

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>

[↑ Back to top](#top)

</div>
