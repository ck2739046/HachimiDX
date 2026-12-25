from . import en_us, zh_cn


def bilingual(key: str) -> str:
    """语言选择前或独立启动器中的提示，按英文、中文的顺序显示。"""
    english = en_us.TEXT.get(key)
    chinese = zh_cn.TEXT.get(key)
    if english and chinese:
        return f"{english} / {chinese}"
    return english or chinese or key
