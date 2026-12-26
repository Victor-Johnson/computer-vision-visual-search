"""Create synthetic photos in an isolated CI volume; never run on production data."""
import os
from pathlib import Path

import numpy as np
from PIL import Image

root = Path(os.environ['VISUAL_SEARCH_DATA']) / 'MSRC_ObjCategImageDatabase_v2/Images'
if root.exists():
    raise SystemExit('Refusing to overwrite an existing image collection')
root.mkdir(parents=True)
rng = np.random.default_rng(7)
for index in range(24):
    Image.fromarray(rng.integers(0, 256, (24, 24, 3), dtype=np.uint8)).save(root / f'{index:02}.bmp')
