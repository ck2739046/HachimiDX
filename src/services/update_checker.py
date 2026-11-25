"""Check for updates from GitHub daily — async, non-blocking via QNetworkAccessManager."""

import json
from collections.abc import Callable
from datetime import datetime

import i18n
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from src.core.schemas.op_result import OpResult, err, ok
from src.core.schemas.settings_config import SettingsConfig_Definitions as S_Defs
from src.core.tools import show_confirm_dialog, show_notify_dialog

from .app_info_manage import AppInfoManage
from .settings_manage import SettingsManage

# Transfer timeout: abort if no data for 10 seconds.
REQUEST_TIMEOUT_MS = 10_000


def _extract_tag_name(reply: QNetworkReply) -> OpResult[str]:
    """Safely extract tag_name from a GitHub release JSON reply."""
    try:
        data = json.loads(bytes(reply.readAll()).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return err(f"JSON parse: {e}")
    tag = data.get("tag_name", "")
    if not tag:
        return err("tag_name is empty")
    return ok(tag)


# ---------------------------------------------------------------------------
# public entry point
# ---------------------------------------------------------------------------


def check_update(
    force: bool = False, on_finished: Callable[[], None] | None = None
) -> None:
    """
    Main Entry point

    Reads the 'check_update' and 'last_check_update_time' settings internally.
    If force=True (manual trigger), skips the enabled-setting and daily-already-checked guards.
    Otherwise only runs when enabled and not yet checked today.
    Only on a successful check (network OK + valid response) will it persist
    today's date to last_check_update_time, preventing retries on failure.

    on_finished: optional callback invoked exactly once when this check is done
    (including early skips, errors and the async reply completion).
    """
    finished = False

    def _finish() -> None:
        nonlocal finished
        if finished:
            return
        finished = True
        if on_finished is not None:
            on_finished()

    try:
        if not force:
            # 先查看设置项，决定是否检查更新
            result = SettingsManage.get(S_Defs.check_update.key)
            if not result.is_ok:
                print(
                    i18n.t("check_update.notice_check_failed", error=result.error_msg)
                )
                _finish()
                return
            if not result.value:
                print(i18n.t("check_update.notice_skipped"))
                _finish()
                return

            # 检查今天是否已经检查过更新
            today_str = datetime.now().astimezone().date().isoformat()
            last_result = SettingsManage.get(S_Defs.last_check_update_time.key)
            if (
                last_result.is_ok
                and last_result.value
                and str(last_result.value) >= today_str
            ):
                print(i18n.t("check_update.notice_already_checked_today"))
                _finish()
                return
        else:
            today_str = datetime.now().astimezone().date().isoformat()

        try:
            app_info = AppInfoManage.get()
        except RuntimeError as e:
            msg = i18n.t("check_update.notice_check_failed", error=str(e))
            print(msg)
            if force:
                show_notify_dialog(i18n.t("check_update.dialog_title"), msg)
            _finish()
            return

        # create NAM
        nam = QNetworkAccessManager()
        nam.setTransferTimeout(REQUEST_TIMEOUT_MS)
        nam.setAutoDeleteReplies(True)

        def _on_reply_finished(reply: QNetworkReply) -> None:
            """Handle the completed network reply — compare versions, optionally show dialog."""
            dialog_title = i18n.t("check_update.dialog_title")
            try:
                # 1. Network-level error (DNS, timeout, connection refused, etc.)
                error = reply.error()
                if error != QNetworkReply.NetworkError.NoError:
                    msg = i18n.t("check_update.notice_network_error")
                    print(msg)
                    if force:
                        show_notify_dialog(dialog_title, msg)
                    return

                # 2. HTTP status
                status = reply.attribute(
                    QNetworkRequest.Attribute.HttpStatusCodeAttribute
                )
                if status != 200:
                    msg = i18n.t(
                        "check_update.notice_fetch_failed",
                        status=status or 0,
                        error=reply.reasonPhrase() or "unknown",
                    )
                    print(msg)
                    if force:
                        show_notify_dialog(dialog_title, msg)
                    return

                # 3. Parse JSON body
                tag_result = _extract_tag_name(reply)
                if not tag_result.is_ok:
                    msg = i18n.t(
                        "check_update.notice_fetch_failed",
                        status=200,
                        error=tag_result.error_msg,
                    )
                    print(msg)
                    if force:
                        show_notify_dialog(dialog_title, msg)
                    return
                latest_tag = tag_result.value

                # 4. Compare versions
                latest_ver = AppInfoManage.parse_version(latest_tag)
                current_ver = AppInfoManage.parse_version(app_info.version)

                if latest_ver is None or current_ver is None:
                    msg = i18n.t(
                        "check_update.notice_parse_failed",
                        current=app_info.version,
                        latest=latest_tag,
                    )
                    print(msg)
                    if force:
                        show_notify_dialog(dialog_title, msg)
                    return

                if latest_ver <= current_ver:
                    msg = i18n.t(
                        "check_update.notice_is_latest", version=app_info.version
                    )
                    print(msg)
                    if force:
                        show_notify_dialog(dialog_title, msg)
                    SettingsManage.set(S_Defs.last_check_update_time.key, today_str)
                    return

                # 5. New version available — confirm
                print(
                    i18n.t(
                        "check_update.notice_new_version",
                        latest=latest_tag,
                        current=app_info.version,
                    )
                )
                SettingsManage.set(S_Defs.last_check_update_time.key, today_str)
                if show_confirm_dialog(
                    i18n.t("check_update.dialog_title"),
                    i18n.t(
                        "check_update.dialog_prompt",
                        latest_version=latest_tag,
                        current_version=f"v{app_info.version}",
                    ),
                ):
                    QDesktopServices.openUrl(QUrl(f"{app_info.repo}/releases/latest"))
            finally:
                # cleanup
                try:
                    nam.finished.disconnect(_on_reply_finished)
                    nam.deleteLater()
                finally:
                    _finish()

        nam.finished.connect(_on_reply_finished)

        # Build request — GitHub requires User-Agent
        req = QNetworkRequest(QUrl(app_info.api_release_latest))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setRawHeader(b"User-Agent", b"HachimiDX")
        nam.get(req)

        print(i18n.t("check_update.notice_checking"))

    except Exception as e:
        # 此处静默捕获并打印错误，不影响上级调用方
        msg = i18n.t("check_update.notice_check_failed", error=str(e))
        print(msg)
        if force:
            show_notify_dialog(i18n.t("check_update.dialog_title"), msg)
        _finish()
