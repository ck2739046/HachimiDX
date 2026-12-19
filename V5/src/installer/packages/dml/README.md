# Ultralytics 8.4.249 DirectML

原件来自 [PyPI 官方 wheel](https://pypi.org/project/ultralytics/8.4.249/#files) 的 `ultralytics/nn/backends/onnx.py` 和 `ultralytics/engine/exporter.py`。该 wheel 的 SHA256 为 `26b44172101f8c3a73e689c43986115561ed26fbd4ba99299a6de380f6ee8575`。保留上游 AGPL-3.0 声明。

2026-12-19，HachimiDX 修改了 `modified/` 中的副本。ONNX 会话使用 DirectML 和 CPU 回退，禁用内存模式并按顺序执行。运行时可以通过 `HACHIMIDX_DML_DEVICE_ID` 选卡。加载和导出 ONNX 时跳过可能另装 Runtime 的自动依赖检查。升级 Ultralytics 时需从对应 wheel 重新提取并移植这两处改动。
