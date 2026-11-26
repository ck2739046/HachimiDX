"""读取 CPU 型号名称，用于安装器的检测结果展示。"""

from .op_result import OpResult, err, ok

_PROCESSOR_KEY = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
_PROCESSOR_VALUE = "ProcessorNameString"


def get_cpu_name() -> OpResult[str]:
    """从 Windows 注册表读取 CPU 型号名称。"""

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            _PROCESSOR_KEY,
            0,
            winreg.KEY_READ,
        ) as key:
            cpu_name, _ = winreg.QueryValueEx(key, _PROCESSOR_VALUE)
    except (ImportError, OSError) as e:
        return err("Failed to read CPU name.", error_raw=e)

    cpu_name = str(cpu_name).strip()
    if not cpu_name:
        return err("CPU name is empty.")
    return ok(cpu_name)
