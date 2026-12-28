"""Reading files that people upload."""

import csv
import logging
import traceback
from contextlib import contextmanager

# The library logs lines it does not understand, with everything the bank wrote in them.
logging.getLogger("mt940").setLevel(logging.CRITICAL + 1)
log = logging.getLogger("bankguru.import")


@contextmanager
def broken_files_as(error: type[Exception]):
    """A damaged file breaks the reading anywhere. The user gets a clear answer, the log only the place."""
    try:
        yield
    except error:
        raise
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError, csv.Error) as e:
        place = traceback.extract_tb(e.__traceback__)[-1]
        log.warning("unreadable file: %s at %s:%s", type(e).__name__, place.name, place.lineno)
        raise error(
            "Die Datei ist beschädigt oder unvollständig. Lade sie am besten noch einmal herunter."
        ) from None
