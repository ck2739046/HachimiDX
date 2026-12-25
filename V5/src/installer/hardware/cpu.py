from shared.op_result import OpResult, err, ok


def cpu_name() -> OpResult[str]:
    """只读 CPU 型号供菜单展示，读取失败不影响 ONNX CPU 可用性。"""
    try:
        import winreg

        path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
    except (ImportError, OSError) as exc:
        return err("Cannot query CPU", code="hardware.cpu.detect_failed", error_raw=exc)

    if not isinstance(name, str) or not name.strip():
        return err("Unknown CPU", code="hardware.cpu.detect_failed", error_raw=name)
    return ok(name.strip())
