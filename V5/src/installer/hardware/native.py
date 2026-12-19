"""原生探测子进程。标准输出只写一份 JSON，由安装器检查退出码并解析。"""

import json
import sys
from dataclasses import asdict


def main(api: str) -> int:
    # 按需加载对应模块，避免另一个 API 的加载错误干扰本次检测。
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

    rows = [asdict(device) for device in devices]
    print(json.dumps(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
