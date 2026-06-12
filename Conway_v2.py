"""
Conway's Game of Life — v2
Strictly follows Conway_SPEC.txt:
  - 10x10 grid (SPEC §6)
  - Initialized with exactly 10 alive cells, 1 per row (SPEC §6)
  - Moore neighborhood (SPEC §2)
  - Fixed boundaries: cells outside grid = DEAD (SPEC §5)
  - Simultaneous updates via double-buffer (SPEC §4)
  - Deterministic: no randomness after initialization (SPEC §7)
  - Discrete time steps, local rules only, no in-place updates (SPEC §8)
"""

import time
import os

# ---------------------------------------------------------------------------
# Constants (SPEC §1 & §6)
# ---------------------------------------------------------------------------
ROWS = 30
COLS = 30

ALIVE = 1
DEAD  = 0

ALIVE_CHAR = "█"
DEAD_CHAR  = "·"

GENERATIONS = 50   # total generations to simulate (0 = run until all cells die)
FRAME_DELAY = 0.3  # seconds between frames


# ---------------------------------------------------------------------------
# Grid helpers
# ---------------------------------------------------------------------------

def create_grid(rows: int, cols: int) -> list[list[int]]:
    """Return an all-DEAD grid."""
    return [[DEAD] * cols for _ in range(rows)]


def init_one_per_row(col_positions: list[int]) -> list[list[int]]:
    """
    Build a 10x10 grid with exactly one ALIVE cell per row (SPEC §6).
    col_positions: list of 10 column indices, one per row.
    """
    if len(col_positions) != ROWS:
        raise ValueError(f"Need exactly {ROWS} column positions, got {len(col_positions)}")
    grid = create_grid(ROWS, COLS)
    for row, col in enumerate(col_positions):
        if not (0 <= col < COLS):
            raise ValueError(f"Column {col} is out of range [0, {COLS - 1}]")
        grid[row][col] = ALIVE
    return grid


# ---------------------------------------------------------------------------
# Neighborhood counting (SPEC §2 & §5 — Moore, fixed boundaries)
# ---------------------------------------------------------------------------

def count_alive_neighbors(grid: list[list[int]], row: int, col: int) -> int:
    """
    Count ALIVE cells in the 8-cell Moore neighborhood.
    Out-of-bounds positions are treated as DEAD (fixed boundary).
    """
    count = 0
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue                          # skip the cell itself
            nr, nc = row + dr, col + dc
            if 0 <= nr < ROWS and 0 <= nc < COLS:
                count += grid[nr][nc]
    return count


# ---------------------------------------------------------------------------
# Core rules + simultaneous update (SPEC §3 & §4)
# ---------------------------------------------------------------------------

def next_generation(grid: list[list[int]]) -> list[list[int]]:
    """
    Compute the next generation into a fresh grid (double-buffer).
    Rules (SPEC §3):
      ALIVE, neighbors < 2  → DEAD   (underpopulation)
      ALIVE, neighbors in {2,3} → ALIVE (survival)
      ALIVE, neighbors > 3  → DEAD   (overpopulation)
      DEAD,  neighbors == 3 → ALIVE  (reproduction)
      DEAD,  otherwise      → DEAD
    """
    new_grid = create_grid(ROWS, COLS)
    for r in range(ROWS):
        for c in range(COLS):
            n = count_alive_neighbors(grid, r, c)
            if grid[r][c] == ALIVE:
                new_grid[r][c] = ALIVE if n in (2, 3) else DEAD
            else:
                new_grid[r][c] = ALIVE if n == 3 else DEAD
    return new_grid


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def count_alive(grid: list[list[int]]) -> int:
    return sum(cell for row in grid for cell in row)


def render(grid: list[list[int]], generation: int) -> None:
    """Clear the screen and print the current generation."""
    os.system("cls" if os.name == "nt" else "clear")
    alive = count_alive(grid)
    border = "+" + "-" * (COLS * 2 - 1) + "+"
    print(f"  Conway's Game of Life  |  Gen: {generation:>4}  |  Alive: {alive:>3}/{ROWS * COLS}")
    print(border)
    for row in grid:
        line = " ".join(ALIVE_CHAR if cell == ALIVE else DEAD_CHAR for cell in row)
        print(f"|{line}|")
    print(border)


# ---------------------------------------------------------------------------
# Main (SPEC §6 execution loop)
# ---------------------------------------------------------------------------

def main() -> None:
    # Auto-generate initial columns from ROWS and COLS so the pattern
    # always adapts when you change those constants (SPEC §6 & §7).
    # Alternates between the two centre columns → adjacent rows always
    # have distance=1, guaranteeing neighbours from the first generation.
    mid = COLS // 2
    initial_columns = [mid - (i % 2) for i in range(ROWS)]

    grid = init_one_per_row(initial_columns)

    limit = GENERATIONS if GENERATIONS > 0 else float("inf")
    generation = 0

    while generation < limit:
        render(grid, generation)

        if count_alive(grid) == 0:
            print("\n  All cells are DEAD. Simulation ended early.")
            return

        time.sleep(FRAME_DELAY)
        grid = next_generation(grid)   # simultaneous update (SPEC §4)
        generation += 1

    # Show final state
    render(grid, generation)
    print(f"\n  Simulation complete — {generation} generation(s) run.")


if __name__ == "__main__":
    main()
