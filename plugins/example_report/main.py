"""Example plugin: simple custom report."""

from config.logging_config import get_logger

log = get_logger(__name__)


def generate(*args, **kwargs):
    """Generate the example report."""

    log.info("Example plugin generate() called")
    return {
        "plugin": "example_report",
        "message": "This is a custom plugin output",
        "data": [],
    }
