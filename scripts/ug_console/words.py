"""The library's own words on a page, in English. The code holds the Chinese, which is what a page gets that names no `lang`; `EN` holds the English of each."""

from contextvars import ContextVar

LANG = ContextVar("ug_console_lang", default="zh")

EN = {
    # round every page
    "菜单": "Menu", "范围": "Range", "市场": "Market", "预览": "Preview", "没有预览图": "No preview", "图未放入": "Picture left out",
    # words to copy
    "同意就回：": "To agree, reply: ", "复制": "Copy", "已复制": "Copied", "已选中，请手动复制": "Selected, please copy it by hand",
    # folds
    "表": "Table", "{title}（{n} 行，点开看）": "{title} (rows: {n}, click to open)", "另有 {n} 件，点开看": "{n} more, click to open",
    # choices
    "还没有回答": "No answers yet", "以前的回答（{n} 次）": "Earlier answers ({n})", "甲": "A", "乙": "B", "选了": "Chosen", "原话": "In their words", "谁答的": "Answered by",
    # chart
    "柱": "Columns", "线": "Line", "{name}：最高 {top}": "{name}: highest {top}", "{caption}（两边刻度不同。{left}；{right}）": "{caption} (the two sides have different scales. {left}; {right})",
    # stages
    "已完成": "Done", "现在": "Now", "等您": "Waiting for you", "缺数据": "No data",
    # posts
    "播放": "Plays", "点赞": "Likes", "评论": "Comments", "没有": "Not shown", "比账号平常（{metric}）": "Against the account's usual ({metric})", "比账号平常": "Against the account's usual",
    "{n} 倍": "{n}×", "没有文案": "No caption", " 展开": " Show all", "封面": "Cover", "没有封面": "No cover", "没有日期": "No date", "值得学": "Worth learning from",
    "点开原帖": "Open the post", "没读到的账号": "Accounts that could not be read", "没有帖子": "No posts", "全部账号": "All accounts", "账号": "Account", "排序": "Sort",
    "按时间，新的在前": "By date, newest first", "按比平常高几倍，高的在前": "By times the usual, highest first", "只看值得学": "Only worth learning from",
    "没有符合的帖子": "No posts match", "再看更多": "Show more", "显示 ": "Showing ", " 条": "",
    # recipes and records
    "案例截图": "Screenshot", "看逐张记录": "See the notes, picture by picture", "时间轴": "Timeline", "镜头表": "Shot list", "时间": "Time", "镜头": "Shot", "屏幕文字": "Text on screen",
    "张序": "Order of pictures", "每张内容表": "What each picture shows", "第几张": "Picture", "部分": "Part", "图上文字": "Text on the picture", "画面里有什么": "What it shows",
    "起什么作用": "What it does", "配方 {letter}": "Recipe {letter}", "这种拍法的共同点": "What these have in common", "可以去看的案例": "Examples to look at", "看什么：": "What to look for: ",
    "同样的路子，没那么好的": "Same approach, weaker results", "差在哪：": "What makes the difference: ", "要带什么": "What to bring", "要交什么": "What to deliver", "要做": "Do", "不要做": "Do not",
    "用你们的商品拍，示例": "An example with your own product", "下一步测什么": "What to test next", "还没成配方的": "Not a recipe yet", "还没有配方": "No recipes yet", "怎么拍的": "How it was made",
    "值不值得试：": "Is it worth trying: ", "画面": "Picture", "位置": "Position", "景别 / 谁": "Framing / who",
    # finished pieces
    "没有图": "No picture", "点开看": "Open", "每个镜头说什么": "What each shot says", "提醒": "Reminders", "还没有成品": "No finished pieces yet",
}


def t(text, /, **values):
    """The library's own words in the page's language, with the values in them. What the role wrote never goes through here."""
    text = EN[text] if LANG.get() == "en" else text
    return text.format(**values) if values else text
