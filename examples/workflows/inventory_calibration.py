"""Build a tiny nonuniform Q01 calibration family without starting a solver.

The same three channels are deliberately distinct from plastic strain in each
family. The element and Part IDs are nonconsecutive. Pass the resulting d3plot
to examples.workflows.inventory_readback for an optional native comparison.
"""

import argparse
from pathlib import Path

import numpy as np


def write(directory):
    from lasso.dyna import ArrayType as field
    from lasso.dyna import D3plot

    directory.mkdir(parents=True, exist_ok=False)
    plot = D3plot()
    arrays = plot.arrays
    cube = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                     [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=float)
    nodes = np.vstack([cube, cube + [2., 0., 0.], cube + [4., 0., 0.]])
    cells = np.arange(24).reshape(3, 8)
    arrays[field.node_coordinates] = nodes
    arrays[field.node_ids] = np.arange(1, len(nodes) + 1)
    arrays[field.element_solid_node_indexes] = cells
    arrays[field.element_solid_part_indexes] = np.array([0, 0, 0])
    arrays[field.element_solid_ids] = np.array([101, 201, 301])
    arrays[field.element_shell_node_indexes] = cells[:, :4]
    arrays[field.element_shell_part_indexes] = np.array([1, 1, 1])
    arrays[field.element_shell_ids] = np.array([11, 21, 31])
    arrays[field.part_ids] = np.array([35, 80])
    arrays[field.part_titles_ids] = np.array([35, 80])
    arrays[field.part_titles] = np.array([b"cube".ljust(72), b"plate".ljust(72)])
    arrays[field.global_timesteps] = np.array([0., .01, .02])
    arrays[field.node_displacement] = np.repeat(nodes[None], 3, axis=0)
    arrays[field.element_solid_stress] = np.zeros((3, 3, 1, 6))
    arrays[field.element_shell_stress] = np.zeros((3, 3, 3, 6))
    arrays[field.element_solid_effective_plastic_strain] = np.full((3, 3, 1), .25)
    arrays[field.element_shell_effective_plastic_strain] = np.full((3, 3, 3), .5)
    arrays[field.element_solid_history_variables] = 1. + np.arange(27).reshape(3, 3, 1, 3)
    arrays[field.element_shell_history_vars] = 50. + np.arange(81).reshape(3, 3, 3, 3)
    arrays[field.element_solid_is_alive] = np.ones((3, 3))
    arrays[field.element_shell_is_alive] = np.ones((3, 3)) * 2
    path = directory / "d3plot"
    plot.write_d3plot(str(path))
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New empty source directory to create")
    print(write(parser.parse_args().directory))
