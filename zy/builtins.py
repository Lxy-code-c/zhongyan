# -*- coding: utf-8 -*-
"""中言内置函数表（解释器与编译器共用一份定义，避免两边不一致）。"""

from __future__ import annotations


class Builtin:
    __slots__ = ("name", "min_args", "max_args", "ret", "doc", "example")

    def __init__(self, name, min_args, max_args, ret, doc, example=""):
        self.name = name
        self.min_args = min_args
        self.max_args = max_args      # None 表示不限
        self.ret = ret                # 返回类型；"随参" 表示跟第一个参数一致
        self.doc = doc
        self.example = example

    def check_args(self, n):
        if n < self.min_args or (self.max_args is not None and n > self.max_args):
            if self.max_args is None:
                need = f"至少 {self.min_args} 个"
            elif self.min_args == self.max_args:
                need = f"{self.min_args} 个"
            else:
                need = f"{self.min_args}~{self.max_args} 个"
            return f"“{self.name}”需要{need}参数，你给了 {n} 个"
        return None


BUILTINS = {}
_ALIASES = {}


def _reg(name, mn, mx, ret, doc, example="", alias=()):
    b = Builtin(name, mn, mx, ret, doc, example)
    BUILTINS[name] = b
    for a in alias:
        _ALIASES[a] = name
    return b


_reg("打印", 0, None, "空", "把内容打印到屏幕（多个内容直接接在一起），最后换行", '打印("你好", 42)')
_reg("输出", 0, None, "空", "同“打印”：多个内容直接接在一起", '输出("你好")')
_reg("不换行打印", 0, None, "空", "打印但不换行", '不换行打印("加载中")')
_reg("输入", 0, 1, "文本", "从键盘读一行文字，可以先给一句提示", '设 名字 = 输入("你叫什么？")')
_reg("长度", 1, 1, "整数", "求文本的字数或列表的格数", '长度("中言")   # 2')
_reg("转整数", 1, 1, "整数", "把文本或小数变成整数（小数直接舍去小数部分）", '转整数("42")')
_reg("转小数", 1, 1, "小数", "把文本或整数变成小数", '转小数("3.14")')
_reg("转文本", 1, 1, "文本", "把任何值变成文字", '转文本(2026)')
_reg("取整", 1, 1, "整数", "同“转整数”", '取整(3.9)   # 3')
_reg("绝对值", 1, 1, "随参", "求绝对值", '绝对值(-5)  # 5')
_reg("平方根", 1, 1, "小数", "开平方", '平方根(16)  # 4')
_reg("随机", 0, 2, "整数", "随机数：随机() 得 0~99；随机(n) 得 0~n-1；随机(a, b) 得 a~b", '随机(1, 6)  # 掷骰子')
_reg("范围", 1, 3, "列表", "生成一串整数：范围(5)、范围(1, 5)、范围(0, 10, 2)", '范围(1, 4)  # [1,2,3]')
_reg("追加", 2, 2, "空", "往列表末尾加一个元素", '追加(名单, "小明")')
_reg("删除", 2, 2, "空", "按位置删掉列表中的一格", '删除(名单, 0)')
_reg("包含", 2, 2, "布尔", "判断列表里有没有某个值", '包含(名单, "小明")')
_reg("查找", 2, 2, "整数", "找出值第一次出现的位置，找不到得 -1", '查找(名单, "小明")')
_reg("排序", 1, 2, "空", "把列表从小到大排好（第二参数写“大”则从大到小）", '排序(成绩)')
_reg("求和", 1, 1, "小数", "把列表里的数字加起来", '求和(范围(1, 101))  # 5050')
_reg("最大", 1, 1, "随参", "列表里的最大值", '最大(成绩)')
_reg("最小", 1, 1, "随参", "列表里的最小值", '最小(成绩)')
_reg("反转", 1, 1, "空", "把列表顺序倒过来", '反转(名单)')
_reg("随机打乱", 1, 1, "空", "把列表的顺序随机打乱", '随机打乱(牌堆)')
_reg("是整数", 1, 1, "布尔", "判断是不是整数", '是整数(5)')
_reg("是文本", 1, 1, "布尔", "判断是不是文本", '是文本("中")')
_reg("是列表", 1, 1, "布尔", "判断是不是列表", '是列表([1,2])')
_reg("是空", 1, 1, "布尔", "判断是不是空值", '是空(空)')
_reg("退出", 0, 1, "空", "立刻结束程序，可以给一个整数作为退出码", '退出(0)')

# 常见别名（让人写起来更顺手）
_ALIASES.update({
    "打印行": "打印",
    "print": "打印",
    "len": "长度",
    "int": "转整数",
    "float": "转小数",
    "str": "转文本",
    "abs": "绝对值",
    "sqrt": "平方根",
    "range": "范围",
    "append": "追加",
    "input": "输入",
})


def resolve(name):
    """把名字解析成内置函数定义（支持别名），不是内置则返回 None。"""
    if name in BUILTINS:
        return BUILTINS[name]
    canonical = _ALIASES.get(name)
    if canonical:
        return BUILTINS[canonical]
    return None


def is_builtin(name):
    return resolve(name) is not None


def catalog():
    """给 IDE / 帮助面板用的清单。"""
    out = []
    for name, b in BUILTINS.items():
        out.append({
            "名称": name,
            "参数": "<br>".join([]) or (
                f"{b.min_args}" if b.min_args == b.max_args else
                (f"{b.min_args}+" if b.max_args is None else f"{b.min_args}~{b.max_args}")
            ),
            "返回": b.ret,
            "说明": b.doc,
            "示例": b.example,
        })
    return out
