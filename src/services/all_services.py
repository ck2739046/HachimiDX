import os

import i18n

from src.core.schemas.op_result import OpResult, err, ok, print_op_result

from .app_info_manage import AppInfoManage
from .i18n_manage import I18nManage
from .install_receipt_manage import InstallReceiptManage
from .majdata_sync_server import VideoSyncServer
from .path_manage import PathManage
from .pipeline.media_pipeline import MediaPipeline
from .process_manager import ProcessManager
from .settings_manage import SettingsManage


class AllServices:
    _is_pre_initialized = False
    _is_post_initialized = False
    # 本次进程消费 receipt 时是否应用了模型后端。
    # 只在内存里保留，供 MainWindow 在第一次显示时取一次。
    _pending_model_setup_notice = False

    @classmethod
    def pre_initialize(cls) -> OpResult[None]:
        """阶段1: 前初始化（在 QApplication 创建之前调用）"""

        if cls._is_pre_initialized:
            return ok()

        cls._pending_model_setup_notice = False

        print("Initializing all services...")  # 此时i18n尚未初始化，只能英语

        # PathManage
        # 后续其他组件都依赖它提供的路径，因此必须最先初始化
        result = PathManage.init()
        if result.is_ok:
            print("PathManage initialization completed.")
        else:
            return err("Failed to initialize PathManage.", inner=result)

        # AppInfoManage
        result = AppInfoManage.init()
        if not result.is_ok:
            return result
        app_info = AppInfoManage.get()
        print(
            f"AppInfoManage initialization completed: "
            f"v{app_info.version}-{app_info.edition}."
        )

        # full 版还要检查模型文件是否存在
        if not AppInfoManage.is_lite():
            result = PathManage.validate_source_models()
            if not result.is_ok:
                return err(
                    "Critical Error: Required source model artifact not found",
                    inner=result,
                )

        # SettingsManage
        result = SettingsManage.init()
        if result.is_ok:
            print("SettingsManage initialization completed.")
        else:
            return err("Failed to initialize SettingsManager.", inner=result)

        # 消费安装器交接文件。必须在 I18nManage.init() 之前，
        # 否则 receipt 里的语言要等到下次启动才生效。
        # 失败不阻塞启动：写入失败时 receipt 保留，下次启动重试。
        receipt_result = InstallReceiptManage.consume()
        if receipt_result.is_ok:
            # Lite 版没有模型推理区和「检查」按钮，直接不设置提醒。
            if (
                not AppInfoManage.is_lite()
                and receipt_result.value.found
                and "model_backend" in receipt_result.value.applied
            ):
                cls._pending_model_setup_notice = True
            if receipt_result.value.applied:
                applied_text = ", ".join(
                    f"{key}={value}"
                    for key, value in receipt_result.value.applied.items()
                )
                print(f"Install receipt applied: {applied_text}.")
            if receipt_result.value.found and not receipt_result.value.removed:
                print(
                    "--Warning: failed to remove install receipt: "
                    f"{receipt_result.value.remove_error}"
                )
        else:
            print("--Warning: failed to consume install receipt.")
            print(print_op_result(receipt_result))

        # 应用 UI 缩放（必须在 QApplication 创建之前设置环境变量，100 = 不做处理）
        scale_result = SettingsManage.get("main_app_ui_scale")
        if scale_result.is_ok and scale_result.value != 100:
            os.environ["QT_SCALE_FACTOR"] = str(scale_result.value / 100)

        # I18nManage
        # 依赖 SettingsManage 获取语言设置，因此必须在 SettingsManage 之后初始化
        result = I18nManage.init()
        if result.is_ok:
            print("I18nManage initialization completed.")
        else:
            return err("Failed to initialize I18nManage.", inner=result)

        # Majdata sync server (global singleton)
        try:
            VideoSyncServer.get_instance()
            print("Majdata sync server initialization completed.")
        except Exception as e:
            return err(f"Failed to initialize Majdata sync server: {e}")

        # 清理残留的 bpm_notify 文件
        for pattern in ("bpm_parse_notify_*.json", "bpm_notify_*.json"):
            for f in PathManage.TEMP_DIR.glob(pattern):
                try:
                    f.unlink()
                except OSError:
                    pass

        # worker 结果文件只在当前会话内有效，启动时清掉上一次会话的残留
        try:
            for f in PathManage.WORKER_RESULTS_DIR.iterdir():
                if not f.is_file():
                    continue
                try:
                    f.unlink()
                except OSError:
                    pass
        except OSError:
            pass

        cls._is_pre_initialized = True
        return ok()

    @classmethod
    def post_initialize(cls) -> OpResult[None]:
        """阶段2: 后初始化（在 QApplication 创建之后调用）"""

        if cls._is_post_initialized:
            return ok()

        # 设置进程级应用名（依赖 AppInfoManage）
        from PyQt6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.setApplicationName(AppInfoManage.display_name())

        # pipeline 必须在创建 QApplication 之后初始化
        # 因为内部用到了 QTimer, 依赖于 QApplication 的事件调度器
        result = MediaPipeline.init()
        if result.is_ok:
            print("MediaPipeline initialization completed.")
        else:
            return err("Failed to initialize MediaPipeline.", inner=result)

        # Lite 版没有自动抄谱
        if not AppInfoManage.is_lite():
            from .pipeline.auto_rechart_pipeline import AutoRechartPipeline  # 惰性导入

            result = AutoRechartPipeline.init()
            if result.is_ok:
                print("AutoRechartPipeline initialization completed.")
            else:
                return err("Failed to initialize AutoRechartPipeline.", inner=result)

        print(i18n.t("all_services.notice_all_initialized"))
        cls._is_post_initialized = True
        return ok()

    @classmethod
    def take_pending_model_setup_notice(cls) -> bool:
        """取走本次启动的模型设置提醒；取一次后清空。"""
        pending = cls._pending_model_setup_notice
        cls._pending_model_setup_notice = False
        return pending

    @classmethod
    def shutdown_all(cls) -> None:

        if not cls._is_post_initialized:
            return

        print(i18n.t("all_services.notice_shutting_down_all"))

        # 强杀所有仍在运行的子进程任务
        try:
            ProcessManager.get_instance().kill_all_running()
        except Exception:
            pass

        # Stop Majdata sync server
        try:
            VideoSyncServer.shutdown_instance()
        except Exception:
            pass

        print(i18n.t("all_services.notice_all_shutdown"))
        cls._pending_model_setup_notice = False
        cls._is_post_initialized = False
        cls._is_pre_initialized = False
