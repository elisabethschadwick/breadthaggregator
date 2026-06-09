import sys
import logging
from datetime import datetime
import config
import ingest, c1, c2, c3, c4, c5, composite

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s %(name)-12s %(levelname)-8s %(message)s',
    handlers=[
        logging.FileHandler("/home/lisa/dev/breadthaggregator/logs/run.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
log = logging.getLogger(__name__)

STAGES = [
    ("Ingest", ingest.compute),
    ("C1", c1.compute),
    ("C2", c2.compute),
    ("C3", c3.compute),
    ("C4", c4.compute),
    ("C5", c5.compute),
    ("Composite", composite.compute),
]

def run(engine):
    log.info("Starting run")
    start = datetime.now()

    for name, fn in STAGES:
        log.info(f"Running {name}")
        try:
            fn(engine)
            log.info(f"Finished {name}")
        except Exception as e:
            log.error(f"Failed {name}: {e}", exc_info=True)
            log.error("Pipeline halted")
            sys.exit(1)

    elapsed = (datetime.now() - start).total_seconds()
    log.info(f"Finished in {elapsed} seconds")

if __name__ == "__main__":
    engine = config.get_engine()
    run(engine)