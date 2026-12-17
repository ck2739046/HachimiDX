"""Process boundary for driver calls. A crash or hang affects only this API."""

import json
import sys
from dataclasses import asdict


def main(api):
    try:
        if api == "d3d12":
            from . import d3d12 as module
        elif api == "vulkan":
            from . import vulkan as module
        else:
            return 1
        devices = module.enumerate_devices()
    except (ImportError, OSError, RuntimeError, AttributeError) as exc:
        print(json.dumps({"api": api, "error": repr(exc)}))
        return 1
    print(json.dumps([asdict(device) for device in devices]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
