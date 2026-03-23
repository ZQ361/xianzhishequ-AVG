import hashlib


def md5(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def is_meaningless_text(text: str) -> bool:
    """
    过滤明显无意义内容
    """

    blacklist = [
        "转载","关注公众号","点赞","收藏","扫码","广告",
        "打码","联系作者","本文由","原文链接","声明：",
        "如有侵权","版权归","本文来自","作者：","来源：",
        "本文转载自","个人观点","未经授权",
    ]

    return any(bad in text for bad in blacklist)