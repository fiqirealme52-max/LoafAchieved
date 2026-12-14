# Loaf Achieved

[![make.fun](https://make.fun/badge/u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7.svg)](https://make.fun/bounty/u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7)
[![rank](https://make.fun/badge/u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7/fiqirealme52-max/LoafAchieved/rank.svg)](https://make.fun/bounty/u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7)
[![reward](https://make.fun/badge/u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7/fiqirealme52-max/LoafAchieved/reward.svg)](https://make.fun/bounty/u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-loaf-achieved-a-flour-dusted-robot-s-fd7d35c7)

A flour-dusted kitchen robot proudly lifts its first sourdough — a giant,
sagging loaf held high on a wooden board, one amber eye squinted shut with
pride, flour everywhere, while a tiny mouse in a chef scarf applauds from
the table and a tipped flour sack spills beside them. The steam curls into
a little heart. No text: the joke is purely visual.

## How it works

`main.py` is pure Python standard library — no Pillow, no numpy, no image
assets. It draws the whole scene with span-filled primitives (ellipses,
polygons, thick lines, arcs, beziers) on an internal 2048x2048 canvas,
box-averages down to 1024x1024 for smooth anti-aliased edges, and encodes
the PNG by hand with `zlib` and `struct`. The only randomness (airborne
flour motes) uses a fixed seed, so the output is deterministic.

## Run

```sh
python3 main.py
```

Writes a 1024x1024 PNG (well under 1 MiB) to `/output/entry.png`, falling
back to `entry.png` beside the program if `/output` is not writable.
The output path is resolved from the program's own location, not the
working directory. Exits 0 and runs in about two seconds.
