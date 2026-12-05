import io
import sys
import traceback
from pathlib import Path

# 解决 Windows 控制台 Unicode 编码问题
sys.stdout = io.TextIOWrapper(
    sys.stdout.buffer, encoding="utf-8", errors="replace", write_through=True
)
sys.stderr = io.TextIOWrapper(
    sys.stderr.buffer, encoding="utf-8", errors="replace", write_through=True
)


if len(sys.argv) <= 1:
    print("No root args provided. Exiting.")
    sys.exit(1)

# 第一个参数是项目根目录
# 确保能正确使用间接导入
root = str(Path(sys.argv[1]).resolve())
if root not in sys.path:
    sys.path.insert(0, root)


from src.core.schemas.op_result import OpResult, err, ok
from src.core.tools import (
    extract_worker_result_path,
    redirect_native_stderr,
    write_worker_result,
)
from src.services import I18nManage

# worker 子进程没有经过 I18nManage.init(), 这里按父进程传入的 locale 环境变量初始化
I18nManage.init_headless()

from src.core.check_device.check_ncnn import check as check_ncnn_vulkan
from src.core.check_device.check_onnx_cpu import check as check_onnx_cpu
from src.core.check_device.check_onnx_cuda import check as check_onnx_cuda
from src.core.check_device.check_onnx_dml import check as check_onnx_dml
from src.core.check_device.check_trt import check as check_tensorrt


def _collect_devices(runtime: str) -> OpResult[dict]:
    runtime_norm = str(runtime or "").strip().lower()

    devices = None
    if runtime_norm == "onnx_cpu":
        devices = check_onnx_cpu()
    elif runtime_norm == "onnx_cuda":
        devices = check_onnx_cuda()
    elif runtime_norm == "onnx_dml":
        devices = check_onnx_dml()
    elif runtime_norm == "tensorrt":
        devices = check_tensorrt()
    elif runtime_norm == "ncnn":
        devices = check_ncnn_vulkan()
    else:
        return err(f"Unknown runtime: {runtime}")

    if devices is None:
        return err(f"Device check returned no result for runtime: {runtime_norm}")

    successful_devices = [device for device in devices if device.error is None]
    if not successful_devices:
        return err(f"No available device for runtime: {runtime_norm}")

    return ok(
        {
            "runtime": runtime_norm,
            "devices": [
                {
                    "device_id": device.device_id,
                    "name": device.name,
                    "half": device.half,
                }
                for device in successful_devices
            ],
        }
    )


def main(runtime: str, result_path: Path | None) -> bool:
    try:
        result = _collect_devices(runtime)
    except Exception as exc:
        traceback.print_exc()
        result = err("Unexpected error while checking devices", error_raw=exc)

    if result_path is not None:
        written = write_worker_result(result_path, result)
        if not written.is_ok:
            print(f"[CHECK_DEVICE_WORKER] [ERROR] {written.error_msg}")
            if written.error_raw:
                print(f"[CHECK_DEVICE_WORKER] [DETAIL] {written.error_raw}")

    if not result.is_ok:
        print(f"[CHECK_DEVICE_WORKER] [ERROR] {result.error_msg}")
        return False

    for device in result.value["devices"]:
        print(f"Detected device: {device['device_id']} ({device['name']})")

    return True


if __name__ == "__main__":
    # 探测 ONNX 设备时会真实创建 session, ORT 原生日志走 stderr。
    # 转发到 stdout 并加前缀, 免得原生日志的 \r\n 行尾被日志组件当成进度行。
    native_stderr = redirect_native_stderr("check_device")

    try:
        parsed = extract_worker_result_path(sys.argv[2:])
        if not parsed.is_ok:
            print(f"[CHECK_DEVICE_WORKER] [ERROR] {parsed.error_msg}")
            if parsed.error_raw:
                print(f"[CHECK_DEVICE_WORKER] [DETAIL] {parsed.error_raw}")
            sys.exit(1)

        args, result_path = parsed.value
        if not args:
            print("No runtime argument provided. Exiting.")
            if result_path is not None:
                written = write_worker_result(
                    result_path, err("No runtime argument provided.")
                )
                if not written.is_ok:
                    print(f"[CHECK_DEVICE_WORKER] [ERROR] {written.error_msg}")
                    if written.error_raw:
                        print(f"[CHECK_DEVICE_WORKER] [DETAIL] {written.error_raw}")
            sys.exit(1)

        result = main(args[0], result_path)
        sys.exit(0 if result else 1)
    finally:
        native_stderr.close()
