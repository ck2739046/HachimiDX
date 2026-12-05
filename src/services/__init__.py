from importlib import import_module

# 全量 lazy loading
# 所有可导入符号均通过 __getattr__ 延迟导入；不再有任何 eager import。
# 用法：from src.services import PathManage, SettingsManage, ...

_LAZY_MAP: dict[str, str] = {
    # 核心管理
    "PathManage": ".path_manage",
    "ModelPaths": ".path_manage",
    "ResolvedModels": ".path_manage",
    "AppInfoManage": ".app_info_manage",
    "AppInfo": ".app_info_manage",
    "SettingsManage": ".settings_manage",
    "InstallReceiptManage": ".install_receipt_manage",
    "ReceiptApplyResult": ".install_receipt_manage",
    "ModelInferenceManage": ".model_inference_manage",
    "ModelInferenceCheckResult": ".model_inference_manage",
    "I18nManage": ".i18n_manage",
    # majdata
    "MajdataSession": ".majdata_session",
    "VideoSyncServer": ".majdata_sync_server",
    "MajdataCommandClient": ".majdata_command_client",
    # 聚合入口
    "AllServices": ".all_services",
    # 调度器数据模型
    "TaskInfo": ".task_scheduler",
    "TaskStatus": ".task_scheduler",
    "TaskType": ".task_scheduler",
    # 进程树清理
    "kill_process_tree": ".watchdog",
    # pipeline
    "AutoRechartPipeline": ".pipeline.auto_rechart_pipeline",
    "MediaPipeline": ".pipeline.media_pipeline",
    # 更新检查
    "check_update": ".update_checker",
}


# 子模块命名空间（用于区分同名函数，如 cancel / get_signals）
_SUBMODULE_NAMES = ("process_manager_api", "task_scheduler_api")


def __getattr__(name: str):
    # 子模块命名空间（用于区分同名函数，如 cancel / get_signals）
    if name in _SUBMODULE_NAMES:
        module = import_module(f".{name}", __name__)
        return module

    if name in _LAZY_MAP:
        module = import_module(_LAZY_MAP[name], __name__)
        return getattr(module, name)

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# 从 _LAZY_MAP 派生，避免新增符号时漏改 __all__
__all__ = list(_LAZY_MAP) + list(_SUBMODULE_NAMES)
