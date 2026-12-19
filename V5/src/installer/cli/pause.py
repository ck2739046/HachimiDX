import sys


def pause() -> None:
    """交互窗口关闭前等待按键，重定向输入时跳过。"""
    if not sys.stdin.isatty():
        return
    import msvcrt

    print("\nPress any key to continue / 请按任意键继续. . .", flush=True)
    try:
        msvcrt.getwch()
    except KeyboardInterrupt:
        # 已经完成日志收尾，此时 Ctrl+C 与其他按键效果相同。
        return
