"""What the crawler takes when the operator sets nothing: a key of ``crawler.yml``, an option."""

from datetime import timedelta
from pathlib import PurePath
from typing import Final

# The config files a command reads when no option names them, under the working directory.
DEFAULT_CONFIG_PATH = PurePath("deploy/crawler.yml")
DEFAULT_TARGETS_PATH = PurePath("deploy/targets.yml")
DEFAULT_MATCHER_PATH = PurePath("deploy/matcher.yml")

DEFAULT_LOG_LEVEL: Final = "INFO"
DEFAULT_NOTIFICATION_TIMEOUT_SECONDS = 5.0
DEFAULT_NODE_PREFIX = True

# The no-proxy case: aMule's web UI on its published port.
DEFAULT_AMULE_URL = "http://localhost:4711"
# 3 x (300 + 30): the carried role's max age at the shipped intervals
# (2026-10-13-append-only-source-points.md, D6).
DEFAULT_SOURCE_PERIOD_GAP = timedelta(seconds=990)

DEFAULT_DOWNLOAD_ENABLED = False
# The knobs of 2026-09-13 default rather than fail fast: a config written before them boots.
DEFAULT_MIN_FREE_BYTES = 10_737_418_240  # 10 GiB
DEFAULT_LOST_AFTER = timedelta(hours=24)  # absorbs an amuled restart or a night of downtime
DEFAULT_OUTPUT_DIRECTORY = "/downloads"  # the bind mount in deploy/compose.yml
DEFAULT_REAPPEARED_AFTER = timedelta(hours=12)  # a night off does not notify (stage 4 spec, D9)
# 5 min: enough to recognise a sharer, a tenth of the detail calls
# (2026-10-13-append-only-source-points.md, D3).
DEFAULT_SOURCES_INTERVAL = timedelta(minutes=5)

DEFAULT_CLIENT_STATUS_INTERVAL = timedelta(minutes=1)
# Above twice the shipped backoff's longest wait (2 x 390 s): a channel refused twice stalls not.
DEFAULT_NO_PROGRESS_ALERT_AFTER = timedelta(minutes=15)
