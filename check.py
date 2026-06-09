import pandas as pd
import numpy as np
from cosmo.utils import bb

import config

engine = config.get_engine()

INPUT_TABLE = "breadth_aggregator.breadth_inputs"
OUTPUT_TABLE = "breadth_aggregator.score"

from cosmo.utils import bb

breadth =  bb.fetch('SPX Index', "PX_LAST", sdate='2026-06-01', edate='2026-06-08=7')
print(breadth)
print(breadth.head())
