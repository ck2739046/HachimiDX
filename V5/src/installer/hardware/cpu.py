from shared.op_result import OpResult, err, ok


def cpu_name() -> OpResult[str]:
    try:
        import winreg

        path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        if isinstance(name, str) and name.strip():
            return ok(name.strip())
        return err("Unknown CPU", code="cpu_unknown", error_raw=name)
    except (ImportError, OSError) as exc:
        return err("Cannot query CPU", code="cpu_unknown", error_raw=exc)
