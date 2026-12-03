"""GTK accelerators using the desktop's primary keyboard modifier."""

import sys


def primary_accel(keys: str) -> str:
    """Use Command under Quartz and Control on the other desktops."""
    modifier = "<Meta>" if sys.platform == "darwin" else "<Control>"
    return modifier + keys
