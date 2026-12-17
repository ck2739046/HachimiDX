# Ultralytics 8.4.240 DirectML

原件来自 [PyPI 官方 wheel](https://pypi.org/project/ultralytics/8.4.240/#files) 的 `ultralytics/nn/backends/onnx.py` 和 `ultralytics/engine/exporter.py`。该 wheel 的 SHA256 为 `a2b0106de3ca902a90876f752e805432b14dd1cb79faa7d5b37ae388af162601`。保留上游 AGPL-3.0 声明。

2026-12-16，HachimiDX 修改了 `modified/` 中的副本。ONNX 会话使用 DirectML 和 CPU 回退，禁用内存模式并按顺序执行。运行时可以通过 `HACHIMIDX_DML_DEVICE_ID` 选卡。加载和导出 ONNX 时跳过可能另装 Runtime 的自动依赖检查。升级 Ultralytics 时需从对应 wheel 重新提取并移植这两处改动。
