import sys

from .color import note_on_hint, red, yellow


def choose(
    T,
    options: list[str],
    default_index: int = 0,
    pre_text: str | None = None,
    post_text: str | None = None,
) -> int:
    """
    统一的选择菜单

    Args:
        T: 文本语言（en_us / zh_cn）
        options: 选项列表
        default_index: 默认选项的索引
        pre_text: 选项列表之前的说明（可选）
        post_text: 选项列表之后的说明（可选）

    Returns:
        -1 表示退出
        其他 表示选中的选项，对应的输入列表的索引
    """
    if not options:
        raise ValueError("options must not be empty")

    if not 0 <= default_index < len(options):
        raise ValueError("default_index out of range")

    exit_text = _clean(T.choice.exit)
    default_marker = _clean(T.choice.default_marker)
    default_hint = _clean(T.choice.default_hint)
    input_hint = _clean(T.choice.input_hint)
    invalid_text = _clean(T.choice.invalid)
    default_option = _clean(options[default_index])
    defaulting_text = _clean(T.choice.defaulting.format(default=default_option))

    print("\n-----\n")

    if pre_text:
        print(_clean(pre_text))
        print()

    _print_options(options, default_index, default_marker, exit_text)

    if post_text:
        print()
        print(_clean(post_text))

    return _ask_choice_index(
        len(options),
        default_index,
        default_hint,
        input_hint,
        invalid_text,
        defaulting_text,
    )


def choose_language(en, zh, default_index: int = 0) -> int:
    """
    语言选择专用菜单，因为这时候还没有确定语言，所以要同时显示中英文两份。

    Returns:
        -1 表示退出
        其他 表示选中的语言索引
    """
    en_config = en.ask_language
    zh_config = zh.ask_language
    option_count = len(en_config.options)
    if option_count == 0 or len(zh_config.options) != option_count:
        raise ValueError("language options are missing or mismatched")

    if not 0 <= default_index < option_count:
        raise ValueError("default_index out of range")

    print("\n-----\n")

    # 第一份：纯英文
    print(_clean(en_config.pre_text))
    print()
    _print_options(
        en_config.options,
        default_index,
        _clean(en_config.default_marker),
        _clean(en_config.exit),
    )
    print()

    # 第二份：纯中文
    print(_clean(zh_config.pre_text))
    print()
    _print_options(
        zh_config.options,
        default_index,
        _clean(zh_config.default_marker),
        _clean(zh_config.exit),
    )

    if default_index == 1:
        target = en
        default_option = _clean(en_config.options[default_index])
    else:
        target = zh
        default_option = _clean(zh_config.options[default_index])
    defaulting_text = _clean(target.choice.defaulting.format(default=default_option))

    default_hint = (
        f"{_clean(en_config.default_hint)} / {_clean(zh_config.default_hint)}"
    )
    input_hint = f"{_clean(en_config.input_hint)} / {_clean(zh_config.input_hint)} -> "
    invalid_text = f"{_clean(en_config.invalid)} / {_clean(zh_config.invalid)}"

    return _ask_choice_index(
        option_count,
        default_index,
        default_hint,
        input_hint,
        invalid_text,
        defaulting_text,
    )


def _flush_stdin() -> None:
    """
    丢弃控制台 stdin 缓冲区中已积累、尚未被读取的按键。
    在提问前清空，避免历史按键被误当作下一次 input() 的答案。
    """
    # Windows: 用 msvcrt 抽干控制台输入队列
    try:
        import msvcrt

        while msvcrt.kbhit():
            msvcrt.getch()
        return
    except ImportError:
        pass

    # POSIX: 直接刷掉输入队列
    try:
        import termios

        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except (ImportError, OSError):
        # 非 TTY（重定向/管道）时无需处理
        pass


def _clean(text: str) -> str:
    """统一去掉文本首尾的换行，保留空格。"""
    return text.strip("\r\n")


def _print_options(
    options: list[str],
    default_index: int,
    default_marker: str,
    exit_text: str,
) -> None:
    """
    打印选项，引索从 1 开始
    默认选项后加标记
    再打印固定的退出项 (引索0)
    """
    for index, option in enumerate(options, start=1):
        marker = default_marker if index - 1 == default_index else ""
        print(f"{index}. {_clean(option)}{marker}")
    print(f"0. {exit_text}")


def _ask_choice_index(
    option_count: int,
    default_index: int,
    default_hint: str,
    input_hint: str,
    invalid_text: str,
    defaulting_text: str,
) -> int:
    """
    Returns:
        -1 表示退出
        其他 表示选中的选项，对应的输入列表的索引
    """
    print()
    print(default_hint)

    while True:
        _flush_stdin()  # 先清空输入缓冲，再向用户提问
        content = input(yellow(input_hint)).strip()

        if content == "":
            print(note_on_hint(yellow(input_hint), defaulting_text))
            return default_index

        try:
            selected = int(content)
        except ValueError:
            print(red(invalid_text))
            continue

        if selected == 0:
            return -1
        if 1 <= selected <= option_count:
            return selected - 1

        print(red(invalid_text))
