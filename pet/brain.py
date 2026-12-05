"""台词与接梗引擎：纯本地规则，不联网。

reply(text) 返回 (吐槽, 可直接粘贴的建议回复 or None)
"""
from __future__ import annotations

import random
import re

WELCOME = "大便超人已就位！拖我、戳我、右键点我，都行。"

IDLE_LINES = [
    "你桌面图标越来越多了，要不要我帮你踢几个？",
    "我一直想问，你那个回收站里到底有什么宝贝？",
    "别看我，我不是便便，我是便便超人。",
    "坐久了记得起来走两步，不然你会和我一样圆。",
    "刚刚有个图标看了我一眼，很不服气的样子。",
    "需要我扔点什么吗？我手法很准的。",
    "你的壁纸挺好看，就是被我占了点地方。",
    "摸鱼一时爽，一直摸鱼一直爽。",
    "检测到桌面很空，检测到你很忙。",
    "我披风都戴好了，随时可以出发。",
]

PATROL_LINES = [
    "巡逻中……这个图标看起来有点可疑。",
    "报告！发现一枚孤零零的快捷方式。",
    "我顶一下它，看它稳不稳。",
    "这个图标摆得不够整齐，我帮你挪挪。",
]

THROW_LINES = [
    "看招！这一坨送给你！",
    "便便飞弹，发射！",
    "别躲，粘上就不掉了。",
    "精准打击，误差三厘米。",
]

CLICK_LINES = [
    "哎哟！戳我干嘛，我又不是按钮。",
    "轻点轻点，我很软的。",
    "再戳我就扔东西了啊。",
    "摸头可以，别摸脸。",
]

SLEEP_LINES = [
    "哈……我先眯一会，有事戳我。",
    "困了，梦里见。",
    "Zzz……别吵，我在充电。",
]

WAKE_LINES = [
    "嗯？谁叫我？我醒着呢，一直醒着。",
    "醒了醒了，刚才只是闭目养神。",
    "我梦见自己变成了黄金便便。",
]

CHAT_LINES = [
    "我蹲这儿陪你聊，你打字我点评。",
    "复制一句话我就接得住，真的。",
    "这个聊天窗口不错，很有安全感。",
]

# (关键词, 吐槽, 建议回复)
RULES: list[tuple[tuple[str, ...], str, str | None]] = [
    (("你好", "您好", "在吗", "在么", "hi", "hello", "哈喽"),
     "在的在的，我一直蹲在你桌面上没走。", "在的，怎么啦？"),
    (("吃饭", "吃了", "外卖", "饿"), "吃饭这事我最有发言权——毕竟我出场自带饭味。", "吃了吗？我正要点外卖"),
    (("加班", "忙", "累", "困", "熬夜"), "又是搬砖的一天。要不要我扔个便便给你提提神？", "今天有点忙，晚点回你"),
    (("老板", "领导", "汇报", "开会"), "老板来了记得切屏，我帮你盯着门口。", "收到，我马上处理"),
    (("工资", "钱", "红包", "转账", "付款", "价格"), "谈钱伤感情，谈感情伤钱，我两样都伤。", "这个价格能不能再优惠点？"),
    (("哈哈", "笑死", "搞笑", "233", "笑"), "笑点比我的人设还低，我喜欢。", "哈哈哈哈笑死我了"),
    (("晚安", "睡了", "睡觉", "困了"), "晚安，我守着你的桌面，有动静叫你。", "晚安，明天聊～"),
    (("生气", "烦", "气死", "崩溃", "难受", "emo"), "别气别气，气大伤身，伤的还是我这种挨骂的。", "我理解你的感受，先别急"),
    (("谢谢", "感谢", "多谢"), "不客气，我只是个路过的便便。", "不客气～"),
    (("？", "?", "吗", "什么", "怎么", "为什么", "多少"), "这问题有深度，我需要三秒钟的便便智慧。", "这个我得查一下，稍后回你"),
    (("约会", "喜欢", "爱", "想你"), "哟，粉红泡泡飘我脸上了。", "我也是这么想的"),
    (("游戏", "开黑", "上号", "steam"), "上号可以，别把我当投掷武器。", "上号，我马上来"),
    (("文件", "文档", "表格", "报告", "PPT"), "又到改文档的时间了？我精神上支持你。", "文件我收到了，稍后看看"),
]

GENERIC_COMMENTS = [
    "「{snip}」——这句我记住了，回头帮你拉一坨大的。",
    "我读完了，结论是：你说得对。",
    "这段信息量不小，我需要蹲一会儿消化。",
    "听君一席话，如听一席话。",
    "复制这段是想让我点评吗？我的评价是：可以。",
]

GENERIC_REPLIES = [
    "收到，我看看",
    "好的，没问题",
    "稍等，我处理一下",
    "嗯嗯，明白了",
]


def _snip(text: str, limit: int = 10) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    return t[:limit] + ("…" if len(t) > limit else "")


class Brain:
    def __init__(self) -> None:
        self.rng = random.Random()

    def welcome(self) -> str:
        return WELCOME

    def idle_line(self) -> str:
        return self.rng.choice(IDLE_LINES)

    def patrol_line(self) -> str:
        return self.rng.choice(PATROL_LINES)

    def throw_line(self) -> str:
        return self.rng.choice(THROW_LINES)

    def click_line(self) -> str:
        return self.rng.choice(CLICK_LINES)

    def sleep_line(self) -> str:
        return self.rng.choice(SLEEP_LINES)

    def wake_line(self) -> str:
        return self.rng.choice(WAKE_LINES)

    def chat_line(self) -> str:
        return self.rng.choice(CHAT_LINES)

    def reply(self, text: str) -> tuple[str, str | None]:
        """对一段文本接梗，返回 (吐槽, 建议回复)。"""
        t = (text or "").strip()
        if not t:
            return ("你复制了个寂寞。", None)
        low = t.lower()
        for keys, comment, suggestion in RULES:
            if any(k.lower() in low for k in keys):
                return comment, suggestion
        comment = self.rng.choice(GENERIC_COMMENTS).format(snip=_snip(t))
        return comment, self.rng.choice(GENERIC_REPLIES)

    def icon_dirty(self, name: str) -> str:
        n = (name or "").strip() or "这个图标"
        return self.rng.choice([
            f"「{n}」糊上了，看着挺配的。",
            f"「{n}」被我标记了，擦一下就好。",
            f"「{n}」中招，别怪我手准。",
            f"「{n}」现在很有味道。",
        ])

    def clean_line(self) -> str:
        return self.rng.choice([
            "擦干净了，桌面又体面了。",
            "抹布一过，啥都不剩。",
            "别急着擦，我还想多留一会儿。",
            "干净了，下次再来。",
        ])

    def icon_comment(self, name: str) -> str:
        n = (name or "").strip()
        low = n.lower()
        if not n:
            return "这个图标连名字都没有，神秘。"
        if any(k in low for k in ("微信", "wechat", "qq")):
            return f"「{n}」，你一天点它八十次，它都烦你了。"
        if any(k in low for k in ("豆包", "doubao")):
            return f"「{n}」是我同事，我们经常一起加班。"
        if any(k in low for k in ("回收站", "recycle")):
            return "回收站里还堆着东西呢，什么时候清一清？"
        if any(k in low for k in ("抖音", "douyin", "bilibili", "b站", "游戏", "steam", "英雄联盟", "wow")):
            return f"「{n}」——我知道，这是你计划里“只看五分钟”的地方。"
        if any(k in low for k in ("文档", "doc", "xls", "ppt", "pdf", "表格", "报告")):
            return f"「{n}」这个文件，是不是又拖了好几天了？"
        if any(k in low for k in ("文件夹", "folder", "新建")):
            return f"「{n}」，名字起得真有你的风格。"
        return self.rng.choice([
            f"「{n}」？我顶一下试试结实不结实。",
            f"「{n}」这个名字，读起来有点上头。",
            f"我盯上「{n}」了，它摆得不够正。",
        ])