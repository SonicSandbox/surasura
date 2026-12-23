"""Distil CC-CEDICT into app/cedict_data.py (DEV ONLY — never shipped).

Why this exists
---------------
jieba, the Chinese cutter, works from a dictionary of its own that holds phrases no dictionary lists as words — 吃了饭
'ate (a meal)', 一碗 'a bowl (of)', 电影吧 'the film, then', 很快 'very fast' — and counts each as a word: the words inside
(吃饭, 碗, 电影) lose those uses, and the list fills with phrases. What a word IS is judged from Chinese as a whole —
here CC-CEDICT, the community Chinese–English dictionary MDBG publishes, and the Universal Dependencies Chinese
treebanks — never from the user's own content. So the tables are built HERE, once, from those sources and jieba's own
dictionary, and the app ships only the result:

  SPLITS   jieba's dictionary entries that are read as their words, with the length of each word: an entry CC-CEDICT
           doesn't list is cut the way jieba's own route cuts it through the words both dictionaries hold, when those
           words hold grammar where grammar stands —
             an aspect marker (了 着 过) after a verb or an adjective, or inside an entry jieba tags a verb: 吃了饭,
               看过, 想着, 结了婚;
             的 after a word: 漂亮的, 我的;
             the adverb-making 地 after an adjective, an adverb or a doubled word of two characters or more:
               认真地, 慢慢地 — never after a verb, a noun or one character (用地 'land use', 满地, 地安门 stay whole);
             the complement 得 between a verb or an adjective (or inside a verb entry) and its complement: 跑得快,
               好得多 — never after a noun, never last (种瓜得瓜, 录得 'record (a figure)', 募得 stay whole);
             a sentence-final particle after a verb, an adjective, a noun or a pronoun: 电影吧, 走吧 — never after an
               adverb (甚么 'what' stays whole);
             the degree adverb 很 before a word: 很多, 很着急; 十分 非常 特别 相当 比较 有点 before an adjective (a tag of
               jieba's starting a or b: a, ad, an, b): 十分高兴, 比较简单 — never before another word (十分钟 'ten minutes', 非常规
               'unconventional', 比较法 'comparative law' stay whole);
             a number, or a one-character pronoun (这, 那, 每), before a measure word: 一碗, 这次, 两杯.
           A name jieba tags as one (王小明), and a doubled word whose single form CC-CEDICT lists (开开心心, 休息休息),
           stay whole. And VERB_OBJECT, a hand-checked list of literal verb + object phrases CC-CEDICT doesn't list,
           is read as the verb and its object (喝咖啡 is 喝 + 咖啡, even where jieba tags it a name); DEGREE_VERBS, a
           hand-checked list of 十分 / 非常 … + a verb, as their two words (十分想念 is 十分 + 想念); and POTENTIALS, a
           hand-checked list of a verb + 不 / 得 + its complement, as the three (看不到 is 看 + 不 + 到; 愿不愿意 is
           愿 + 不 + 愿意). A number written in several pieces is one piece (一万二千 + 名, never 一 + 万一 + 千 + 名).
           Where CC-CEDICT lists a number + a measure word, the dictionary still wins — unless it is a count: one the
           treebanks cut after the number in most of their uses, at least twice (一个, 一次, 一种, 一家 are cut; 一下,
           一些, 一样, 一起 are kept whole by the treebanks, the months, 一方面, 两岸 have no measure word).
  NOT_COUNTS  the words made only of numerals (GB/T 15835's, with 两) that are no number: a common word CC-CEDICT lists
           (its pinyin in lower case — 十一 'National Day' is a name, 十一 'eleven' a number) with a sense that is
           neither a number (twelve, 12, ten million, 5-1) nor a quantity (countless, a few, a hundred or so) — 千万
           'by all means', 万一 'just in case', 一一 'one by one', 二百五 'idiot'. Every other numbers-only token is
           a number, never a word (the app: analyzer.chinese_word).
  FOLDS    jieba's doubled forms (AABB) that are their word said doubled — 开开心心 is 开心, 高高兴兴 is 高兴: the form's
           first and third characters make a word CC-CEDICT lists, and the form has no meaning of its own — fewer than
           half of CC-CEDICT's senses for it share no word, by stem, with the base's (马马虎虎 'so-so', 形形色色 'all
           kinds of' stay whole; 方方面面 'all aspects' is 方面 'aspect'). A form made only of numerals is a number's
           (三三两两: NOT_COUNTS decides).
  SOUNDS   the sounds and laughs a run of one character is read as: for each character CC-CEDICT lists said over, its
           shortest such word, when that word has a sound or a laugh among its senses (哈哈, 呵呵, 汪汪 — never 好好 'well',
           太太 'wife', 爱爱 'make love'): 哈哈哈哈哈 is one 哈哈.
  INTERJECTIONS  the words that are only said, not meant: one or two characters of jieba's dictionary at least half of
           whose CC-CEDICT senses are an interjection's, an exclamation's or an onomatopoeia's (a particle's sense,
           a variant or a pronunciation note counts with them: 啊, 嗯, 哦, 唉, 哎呀 — never 喂 'hello; to feed', 吧 'bar',
           哈 'Harbin'), those jieba's tag table files as interjections (嘘, 嗨) or, one character, as modal particles
           (呃, 呀), and SOUNDS (哈哈, 呵呵, 嘻嘻). Standing on its own — between marks, spaces or its line's edges —
           such a word is a sound, no word (the app: analyzer.chinese_sounds); 好啊's 啊 is grammar and stays.

  MEASURE_NOUNS  jieba's entries of 2-3 characters CC-CEDICT doesn't list that are a measure word (a single
           character CC-CEDICT gives a classifier sense) + a word CC-CEDICT lists — 本书, 段时间, 首歌: right after a
           number or 这 / 那 / 哪 / 几 / 每 / 某 the app cuts the measure word off (三本书 is 三 + 本 + 书), and elsewhere
           leaves them whole (本书 'this book'; app/analyzer.py chinese_cut).
  MEASURE_CHARS  the measure words of one character: a CC-CEDICT classifier sense or jieba's measure tag (碗). One
           right after a number or a demonstrative never stands in a show's name or term (十九个钱's 个钱, 一碗酒's 碗酒:
           app/names.py § Chinese).
  SURNAMES, GRAMMAR_CHARS, VERB_CHARS  what the guard on jieba's guessed names reads (app/analyzer.py chinese_cut):
           the single characters CC-CEDICT gives a surname sense (李 'surname Li', 王, 龙), and those jieba's tag table
           files as grammar (prepositions, conjunctions, particles, modal particles, interjections, onomatopoeia,
           pronouns, adverbs, numerals, measure words, localisers) or as verbs.

Inputs live in docs/assets/zh_gold/ (gitignored; fetched by fetch_gold.py, each checked against FETCHED.json's
sha256): cedict_1_0_ts_utf-8_mdbg.zip and ud/*.conllu (GSDSimp, HK, CFL). jieba's dictionary and its tag table are
read from the installed jieba (0.42.1 when this was written): an entry of another jieba version that the table
doesn't name is simply cut as jieba cuts it. Output is committed and ships: app/cedict_data.py. Rebuilding it
changes what the token store caches: bump SCHEMA_VERSION (app/token_index.py) and ENGINE_REVISION
(app/analyzer.py) with it, and the Chinese パターン builder's BUILDER_VERSION (modules/junban/patterns_zh.py).

Usage:  python scripts/build_cedict_data.py
"""

import hashlib
import json
import math
import os
import re
import sys
import zipfile
from collections import Counter
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

GOLD_DIR = os.path.join(ROOT, "docs", "assets", "zh_gold")
CEDICT = "cedict_1_0_ts_utf-8_mdbg.zip"
OUTPUT = os.path.join(ROOT, "app", "cedict_data.py")
_ENTRY = re.compile(r"^(\S+) (\S+) \[([^\]]*)\] /(.*)/\s*$")
_DATE = re.compile(r"^#! date=(\S+)", re.M)

# The numerals of Chinese running text (GB/T 15835-2011, 出版物上数字用法: 〇 一 … 九 十 百 千 万 亿, with 零 and the
# Traditional 萬 億) and 两 / 兩, the numeral a count takes (两个). Unicode's numeric property is no test: it numbers the
# financial forms (拾 10, 陆 6, 参 3 — also the words 'pick up', 'land', 'take part') and gives 两 no value.
NUMERALS = frozenset("〇零一二三四五六七八九十百千万亿萬億两兩")
# jieba's tags for names: people, places, organisations, other proper nouns — an entry so tagged stays whole.
NAME_TAGS = frozenset(("nr", "nrfg", "nrt", "ns", "nt", "nz"))
ASPECT_TAGS = frozenset(("ul", "uz", "ug", "uguo"))      # 了 着 过
DE_TAG, DI_TAG, DE2_TAG, MODAL_TAG = "uj", "uv", "ud", "y"   # 的, 地, 得, sentence-final particles
# jieba's tags for grammar: prepositions, conjunctions, particles, modal particles, interjections, onomatopoeia,
# pronouns, adverbs, numerals, measure words, localisers — a character tagged so is no piece of a name.
GRAMMAR_TAGS = frozenset(("p", "c", "u", "uj", "ul", "uz", "ug", "uguo", "uv", "ud", "y", "e", "o", "r", "d", "m", "q",
                          "f"))
# The degree adverbs of more than one character that are cut off an adjective after them, as 很 is off any word
# (ZH-CUT-1, Sonic 2026-12-04: ANKIMINER-ZH Q2). Each is also another word before other words (十分钟, 非常规, 比较法),
# so only before an adjective: jieba's tags a, ad, an and b (高兴 is b).
DEGREE_ADVERBS = frozenset(("十分", "非常", "特别", "相当", "比较", "有点"))
# Literal verb + object phrases jieba keeps as one entry, read as the verb and its object (ZH-CUT-1, Sonic 2026-12-04:
# ANKIMINER-ZH Q3, "list only"). Read one by one by hand from jieba's entries CC-CEDICT lacks whose route is a
# one-character verb + a CC-CEDICT word: kept are the everyday literal ones; left out are figurative phrases (坐江山,
# 喝墨水, 放长线 — Chinese has no phrase rows, so cut they would lose their meaning), nouns (学杂费, 修理工, 送风口),
# names (戴大夫, 发罗拉) and a verb + a complement (看不到). Each is the verb's one character + the object.
VERB_OBJECT = frozenset("""
    拍桌子 说梦话 发高烧 说胡话 拍巴掌 说瞎话 看电视 踢毽子 放电影 说空话 戴眼镜 发消息 炒黄豆 买房子 买手机 交学费
    交租金 交费用 修房子 修铁路 做习题 做手势 做手术 做假账 做零工 写序言 写文章 写日记 写错字 卖东西 卖房子 卖火柴
    卖烧饼 卖狗肉 发传单 发低烧 发信号 发图片 发工资 发帖子 发彩信 发文件 发电报 发红包 发薪水 发高热 发邮件 吃喜糖
    吃宵夜 吃快餐 吃晚饭 吃水果 吃海鲜 吃火锅 吃零嘴 吃零食 吃饺子 唱国歌 唱山歌 唱歌曲 喝咖啡 喝啤酒 喝牛奶 坐公车
    坐地铁 坐板凳 坐火车 坐轮椅 坐轿子 坐飞机 学法语 寄挂号信 带徒弟 带电池 弹棉花 弹钢琴 戴假发 戴面具 戴面纱 拍照片
    拍电报 拍肩膀 拍苍蝇 拿薪水 拿大奖 换尿布 换衣服 换车票 换零钱 搬东西 搬书本 放唱片 放寒假 放烟火 放长假 洗地板
    洗头发 洗照片 洗衣服 炒年糕 炒栗子 炒花生 炒青菜 炒豆子 爬楼梯 玩电脑 看球赛 租厂房 租房子 穿便衣 穿耳洞 穿衣服
    订合同 订房间 订机票 订杂志 说坏话 说心里话 跳交谊舞 跳街舞 踢足球 送礼物 逛公园 逛商场 逛商店 逛庙会
""".split())
# 十分 / 非常 / 特别 / 相当 / 比较 / 有点 + a verb, entries jieba keeps whole that CC-CEDICT lacks, read as the adverb and the
# verb (ZH-CUT-2, the lead's call 2026-12-08: a hand-checked list; the Japanese anchor: とても + 会いたい). Read one by one
# from jieba's entries a degree adverb + a verb (a word, or one character) jieba tags no noun: left out is 比较认知
# 'comparative cognition', a field's name.
DEGREE_VERBS = frozenset("""
    十分想念 十分注意 十分满意 十分相似 十分重视 有点像 有点烦 比较完善 比较忙 比较满意 比较烦 特别注意 非常感激 非常适合
    非常重视
""".split())
# A verb's potential complement, entries jieba keeps whole that CC-CEDICT lacks (看不到 ×723 in its dictionary), read as
# the verb, 不 / 得 and the complement — and a verb asked A-not-A (愿不愿意) as its three (ZH-CUT-2, the lead's call
# 2026-12-08: a hand-checked list; the Japanese anchor: 見えない is 見える + ない, the verb counts). Read one by one from
# jieba's entries of 3-4 characters that are a one-character verb + 不 / 得 + a word or one character, tagged a verb:
# left out are idioms and set words (倒不如 'had better', 切不可 'must never', 弄不好 'maybe', 抹不开 'embarrassed',
# 备不住, 倒不开, 吃不香, 担不是 / 陪不是 'apologise'), pieces of longer idioms (爱不释, 遇不惊, 死不降), names (包不同),
# no potential (避不作答, 谢不当) and V不得 'must not V' (吃不得, 看不得, 听不得, 受不得, 认不得: 得 is no complement).
# Each is cut 1 + 1 + the rest.
POTENTIALS = frozenset("""
    买不到 做不了 做不来 做得来 停不下 停不下来 停不住 像不像 关不上 关不了 关不住 养不起 凑不出来 出不去
    出不来 出不起 分不出 分不开 分得出 办不完 办不成 办得到 卖不掉 印不出 印不到 压不住 压不碎 去不成
    发不出 发不起 吃不出 吃不完 吃不起 吃得出 吓不了 吓不倒 听不出 听不出来 听不清 听不进 听得出 咽不下
    嚼不了 回不去 回不来 回得来 坐不住 坐不稳 坐不起 射不出 射不到 带不带 帮不上 帮不了 应不应该 开不动
    弹不出 待不住 忘不掉 想不出 想不起 想得到 愿不愿 愿不愿意 懂不懂 打不住 打不倒 打不垮 打不开 扯不上
    扳不倒 扶不起 找不出 承不承认 抓不住 投不准 投不出 投不到 折不断 抬不动 抹不掉 抽不出 担不起 拔不出
    拔不到 拥不拥护 拦不住 拿不住 拿不出 拿不定 挂不上 挂不下 挂不住 挑不出 挣不脱 推不开 掩不住 提不出
    提不到 提不起 提不起来 搁不下 搁不住 搞不到 搞不定 搞不搞 摆不下 摔不掉 撑不住 擦不掉 攀不上 收不到
    改不了 攻不上 攻不下 攻不破 放不开 斗不过 服不服 查不出 查不到 查不清 治不好 洗不掉 活不成 混不开
    演不下 烧不死 熬不住 熬不过 猜得出 猜得到 甩不开 甩不掉 留不住 看不上 看不下去 看不出来 看不到 看不完
    看不看 看不透 看得出来 睡不到 睡不醒 离不了 称不上 站不住 答不答应 算不算 管不住 考不上 考不倒 考不到
    肯不肯 背不住 背不动 能不能够 脱不了 脱不开 装不下 解不开 认不出 认不出来 认不清 说不完 请不动 请不起
    谈不出 谈不到 谈不完 谈不成 谈不来 谈得出 赔不起 走不开 赶不出 赶不出来 赶不到 赶得出 赶得到 起不来
    跑不掉 踢不出 踢不起 躲不开 进不了 进不去 进不来 进不起 追不上 逃不了 逃不掉 逃不过 透不过 遇不到
    遮不住 配不上 锁不住 需不需要 顶不住 顶不起 饿不死
""".split())


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def check_fetched(gold_dir, name):
    """Stop when FETCHED.json records `name` with another sha256 than the file has (a changed download)."""
    try:
        with open(os.path.join(gold_dir, "FETCHED.json"), encoding="utf-8") as handle:
            fetched = {item["file"]: item for item in json.load(handle)}
    except (OSError, ValueError):
        return
    want = fetched.get(name, {}).get("sha256")
    if want and _sha256(os.path.join(gold_dir, name)) != want:
        sys.exit(f"{name} differs from the download FETCHED.json records — fetch it again (fetch_gold.py)")


def parse_cedict(text):
    """CC-CEDICT's lines -> ({Simplified headword: [(Traditional, pinyin, [senses])]}, its date)."""
    entries = {}
    for line in text.splitlines():
        found = None if line.startswith("#") else _ENTRY.match(line)
        if found:
            traditional, simplified, pinyin, senses = found.groups()
            entries.setdefault(simplified, []).append(
                (traditional, pinyin, [sense.strip() for sense in senses.split("/") if sense.strip()]))
    dated = _DATE.search(text)
    return entries, (dated.group(1)[:10] if dated else "")


def load_cedict(gold_dir=GOLD_DIR):
    check_fetched(gold_dir, CEDICT)
    with zipfile.ZipFile(os.path.join(gold_dir, CEDICT)) as archive:
        return parse_cedict(archive.read("cedict_ts.u8").decode("utf-8"))


def classifier_chars(entries):
    """The single characters CC-CEDICT gives a measure-word sense — "classifier for books …", or "(classifier used
    before a noun that has no specific classifier)" as it writes 个."""
    return frozenset(word for word, held in entries.items() if len(word) == 1 and any(
        sense.lstrip("(").startswith("classifier") for _t, _p, senses in held for sense in senses))


def ud_number_cuts(ud_dir, to_simplified):
    """(whole, cut) Counters over the UD Chinese treebanks: how often a word is one token, and how often it is a
    number token followed by the rest of it (一 + 个 counts 一个 as cut). The Traditional treebank (HK) is read as
    Simplified."""
    whole, cut = Counter(), Counter()

    def tally(forms):
        whole.update(forms)
        for first, second in zip(forms, forms[1:]):
            if first and all(ch in NUMERALS for ch in first):
                cut[first + second] += 1
    for name in sorted(os.listdir(ud_dir)):
        if not name.endswith(".conllu"):
            continue
        check_fetched(os.path.dirname(ud_dir), "ud/" + name)
        forms = []
        with open(os.path.join(ud_dir, name), encoding="utf-8") as handle:
            for line in handle:
                columns = line.rstrip("\n").split("\t")
                if len(columns) > 1 and columns[0].isdigit():
                    forms.append(to_simplified(columns[1]))
                elif not line.strip():
                    tally(forms)
                    forms = []
        tally(forms)
    return whole, cut


def is_number(text):
    return bool(text) and all(ch in NUMERALS for ch in text)


def numeral_units(entries, whole, cut, tags, measure):
    """The counts CC-CEDICT lists: a number + a measure word (jieba tags it one, or CC-CEDICT gives it a classifier
    sense) that the treebanks cut after the number in most of their uses, at least twice. -> {word: number length}"""
    units = {}
    for word in entries:
        k = 0
        while k < len(word) and word[k] in NUMERALS:
            k += 1
        rest = word[k:]
        if not k or not rest or (tags.get(rest) != "q" and rest not in measure):
            continue
        if cut[word] >= 2 and cut[word] > whole[word]:
            units[word] = k
    return units


def recut(token, freq, logtotal, listed):
    """jieba's own route through `token` (its frequencies, its sum of logs) over the words jieba's dictionary and
    CC-CEDICT both hold and single characters — never the whole token. -> the pieces."""
    n = len(token)
    route = [None] * n + [(0.0, n)]
    for i in range(n - 1, -1, -1):
        route[i] = max((math.log(freq.get(token[i:j]) or 1) - logtotal + route[j][0], j)
                       for j in range(i + 1, n + 1)
                       if j == i + 1 or ((i, j) != (0, n) and token[i:j] in listed and freq.get(token[i:j])))
    pieces, i = [], 0
    while i < n:
        j = route[i][1]
        pieces.append(token[i:j])
        i = j
    return pieces


def join_numbers(pieces):
    """A number written in several pieces is one piece: 一 + 万 + 二 + 千 + 名 -> 一万二千 + 名 (and never 一 + 万一 + 千)."""
    out = []
    for piece in pieces:
        if out and is_number(piece) and is_number(out[-1]):
            out[-1] += piece
        else:
            out.append(piece)
    return out


_NUMBER_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                 "sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundreds "
                 "hundred thousands thousand millions million billions billion trillions trillion and an a or of the")
_COUNT = re.compile(r"^(?:[\d.,%+/:;\s\-–]|(?:" + "|".join(_NUMBER_WORDS.split()) + r")\b|giga-|mega-)+$", re.I)
_QUANTITY = re.compile(r"\b(?:numbers?|numerous|innumerable|countless|many|myriads?|multitud\w*|several|few|lots?|"
                       r"plenty|little|bit|some|untold|dozens?|enormous quantity|or so)\b", re.I)


def counts_nothing(sense):
    """Is a CC-CEDICT sense no count — neither a number (twelve, 12, ten million, 5-1) nor a quantity (countless, a
    few, a hundred or so)? 'one by one', 'by all means', 'just in case', 'idiot' count nothing."""
    sense = re.sub(r"\([^)]*\)", "", sense).strip(" ;,")
    return bool(sense) and not _COUNT.match(sense) and not _QUANTITY.search(sense)


def not_counts(entries):
    """NOT_COUNTS (this module's docstring): the numbers-only headwords that are a common word counting nothing."""
    return frozenset(word for word, held in entries.items() if len(word) > 1 and is_number(word)
                     and any(pinyin[:1].islower() and any(counts_nothing(sense) for sense in senses)
                             for _t, pinyin, senses in held))


_STOP = frozenset("the and for with sth one ones very not".split())
_SUFFIXES = (("iedly", "y"), ("ingly", ""), ("iness", "y"), ("edly", ""), ("ness", ""), ("ment", ""), ("ies", "y"),
             ("ied", "y"), ("ily", "y"), ("ing", ""), ("ed", ""), ("ly", ""), ("es", ""), ("s", ""))


def stem(word):
    """An English gloss word without its endings (two at most), so a meaning matches however it is worded: aspects ~
    aspect, hurriedly ~ hurried, happiness ~ happy, families ~ family, movements ~ moving ~ move."""
    for _ in range(2):
        for suffix, keep in _SUFFIXES:
            if (word.endswith(suffix) and len(word) - len(suffix) >= 3
                    and not (suffix in ("s", "es") and word.endswith("ss"))):    # class, glass
                word = word[:-len(suffix)] + keep
                break
        else:
            break
    return word[:-1] if word.endswith("e") and len(word) > 3 else word


def gloss_words(sense):
    """A sense's words, by stem — no bracketed note, nothing under three letters, no 'the', 'sth' or 'one'."""
    return {stem(word) for word in re.findall(r"[a-z]{3,}", re.sub(r"\([^)]*\)", "", sense.lower()))
            if word not in _STOP}


def own_meaning(form, base, entries):
    """Does CC-CEDICT list the doubled `form` with meanings mostly its base lacks — fewer than half of its senses
    sharing a word (by stem) with any of the base's? 马马虎虎 'careless / casual / vague / not so bad / so-so /
    tolerable / fair' shares one of seven with 马虎 'careless / sloppy': a word of its own. 方方面面 'all aspects'
    shares 'aspect' with 方面: 方面 said doubled."""
    if form not in entries or base not in entries:
        return False
    base_words = set().union(*(gloss_words(sense) for _t, _p, senses in entries[base] for sense in senses))
    senses = [sense for _t, _p, held in entries[form] for sense in held]
    return sum(1 for sense in senses if gloss_words(sense) & base_words) * 2 < len(senses)


def fold_table(entries, freq, to_simplified):
    """(FOLDS, the forms kept whole for a meaning of their own) — FOLDS as this module's docstring says, over jieba's
    entries as the cut meets them (in Simplified)."""
    listed = frozenset(word for word in entries if len(word) > 1)
    folds, own = set(), set()
    for word, count in freq.items():
        if (not count or len(word) != 4 or word[0] != word[1] or word[2] != word[3] or word[0] == word[2]
                or is_number(word) or word[0] + word[2] not in listed or to_simplified(word) != word):
            continue
        (own if own_meaning(word, word[0] + word[2], entries) else folds).add(word)
    return frozenset(folds), frozenset(own)


_SOUND = re.compile(r"onom|\blaugh|giggl|chuckl|titter|snicker|guffaw|hee hee|boo hoo|\bsound (?:of|made)\b|"
                    r"\b\w+ing sound\b", re.I)


def sound_runs(entries):
    """SOUNDS (this module's docstring): each character's shortest word of itself said over, when it is a sound."""
    shortest = {}
    for word in entries:
        if len(word) > 1 and word == word[0] * len(word):
            known = shortest.get(word[0])
            if known is None or len(word) < len(known):
                shortest[word[0]] = word
    return frozenset(word for word in shortest.values()
                     if any(_SOUND.search(sense) for _t, _p, senses in entries[word] for sense in senses))


# A sense that says its word is said, not meant (INTERJECTIONS): CC-CEDICT marks an interjection, an exclamation or an
# onomatopoeia so, or glosses it with an English one alone (Ah!, hey, oh dear); a particle's sense, a variant or a
# pronunciation note is neither said nor meant.
_SAID = re.compile(
    r"^\((?:interj|onom|exclamation|nonverbal|a groaning)"         # (onom.) bang · (interj.) ha! · (exclamation)
    r"|^(?:interjection|exclamation|grunt)\b(?=[ ,])(?! \(part| point| mark)"   # interjection of …, never the term
    r"|^expression of (?:surprise|recognition|regret|disapproval|agreement|contempt|pain|dismay|doubt|admiration)"
    r"|\(interj"                                                    # oh (interjection indicating that …)
    r"|^(?:oh|ah|aha|eh|hey|wow|alas|ouch|ow|oops|uh|uhm|um|hmm|huh|phew|ugh|yo|ha|hee hee|he he|boo hoo|pah|bah|pooh|"
    r"humph|hush|tut|oh dear|oh my|my)\b[!?]?(?:$|;| \()", re.I)    # Ah! · hey · oh (used to …) · oh dear
_NEITHER = re.compile(r"particle|syllable filler|^replaces |^variant of|^also pr\.|^Taiwan pr\.|^see |^used in |"
                      r"^\(Tw\)", re.I)
INTERJECTION_TAG, MODAL_TAGS = "e", ("y",)


def interjections(entries, freq, tags, sounds):
    """INTERJECTIONS (this module's docstring): the words of jieba's dictionary, one or two characters, that are only
    said — more than half of their CC-CEDICT senses are said ones (a particle's sense, a variant or a pronunciation
    note counts with them: 啊, 嗯, 哦, 唉, 哎呀 — never 恭喜 'to congratulate; congratulations!'), jieba's tag table
    files it as an interjection (嘘, 嗨) or, one character, as a modal particle (呃, 呀) — and the sounds a run is
    read as (SOUNDS: 哈哈, 呵呵, 嘻嘻)."""
    out = set(sounds)
    for word, held in entries.items():
        if len(word) > 2 or word not in freq:
            continue
        senses = [sense for _t, _p, said in held for sense in said]
        if any(map(_SAID.search, senses)) and 2 * sum(1 for sense in senses if _SAID.search(sense)
                                                      or _NEITHER.search(sense)) > len(senses):
            out.add(word)
    out.update(word for word, tag in tags.items() if word in freq and (
        (tag == INTERJECTION_TAG and len(word) <= 2) or (tag in MODAL_TAGS and len(word) == 1)))
    return frozenset(out)


def surnames(entries):
    """SURNAMES: the single characters CC-CEDICT gives a surname sense (李 'surname Li', 王, 龙)."""
    return frozenset(word for word, held in entries.items() if len(word) == 1 and any(
        sense.startswith("surname ") for _t, _p, senses in held for sense in senses))


def name_characters(tags):
    """(GRAMMAR_CHARS, VERB_CHARS): the single characters jieba's tag table files as grammar (GRAMMAR_TAGS) and as
    verbs (a tag starting v)."""
    return (frozenset(word for word, tag in tags.items() if len(word) == 1 and tag in GRAMMAR_TAGS),
            frozenset(word for word, tag in tags.items() if len(word) == 1 and str(tag).startswith("v")))


def _verbal(tag):
    return bool(tag) and tag[0] in "va"


def _doubled(word):
    return len(word) >= 2 and (len(set(word)) == 1 or (len(word) == 4 and word[0] == word[1] and word[2] == word[3]))


def grammar(pieces, tags, measure, token_tag=None):
    """Do `pieces` hold grammar where grammar stands (the list in this module's docstring)? `token_tag` is jieba's tag
    for the whole entry: an aspect marker or a complement 得 inside an entry jieba tags as a verb follows its verb,
    however the verb's own character is tagged alone (结了婚 is a verb; 结 alone is tagged a noun, 'knot')."""
    verb_entry = bool(token_tag) and token_tag[0] == "v"
    for i, piece in enumerate(pieces):
        tag = tags.get(piece)
        prev = pieces[i - 1] if i else None
        prev_tag = tags.get(prev) if prev else None
        last = i == len(pieces) - 1
        if piece == "很" and not last:
            return True
        if piece in DEGREE_ADVERBS and not last and (tags.get(pieces[i + 1]) or "")[:1] in ("a", "b"):
            return True
        if not prev:
            continue
        if tag in ASPECT_TAGS and (_verbal(prev_tag) or verb_entry):
            return True
        if tag == DE_TAG:
            return True
        if tag == DI_TAG and (_doubled(prev) or (len(prev) >= 2 and bool(prev_tag) and prev_tag[0] in "adz")):
            return True
        if tag == DE2_TAG and not last and (_verbal(prev_tag) or verb_entry):
            return True
        if tag == MODAL_TAG and last and bool(prev_tag) and prev_tag[0] in "vanr":
            return True
    return any((is_number(first) or (len(first) == 1 and tags.get(first) == "r"))
               and (tags.get(second) == "q" or second in measure)
               for first, second in zip(pieces, pieces[1:]))


def doubled_form(word, listed):
    """Is `word` a doubled form of a word CC-CEDICT lists — AABB (开开心心: 开心), ABAB (休息休息), a run of one character —
    left whole here for the fold (app/analyzer.py chinese_base) to read as its word?"""
    n = len(word)
    if n == 4 and word[0] == word[1] and word[2] == word[3] and word[0] != word[2]:
        return word[0] + word[2] in listed
    if n == 4 and word[:2] == word[2:] and word[0] != word[1]:
        return word[:2] in listed
    return n >= 3 and len(set(word)) == 1


def split_table(entries, units, freq, total, tags, measure):
    """{jieba entry: the lengths of its words} — the rule of SPLITS (this module's docstring)."""
    listed = frozenset(word for word in entries if len(word) > 1)
    logtotal = math.log(total)
    table = {}
    for token, count in freq.items():
        if not count or len(token) < 2:
            continue
        if token in units:
            k = units[token]
            table[token] = (k, len(token) - k)
            continue
        if token in VERB_OBJECT and token not in listed:
            table[token] = (1, len(token) - 1)
            continue
        if token in DEGREE_VERBS and token not in listed:
            k = next(len(adverb) for adverb in DEGREE_ADVERBS if token.startswith(adverb))
            table[token] = (k, len(token) - k)
            continue
        if token in POTENTIALS and token not in listed:
            table[token] = (1, 1, len(token) - 2)
            continue
        if token in listed or tags.get(token) in NAME_TAGS or doubled_form(token, listed):
            continue
        pieces = join_numbers(recut(token, freq, logtotal, listed))
        if len(pieces) > 1 and grammar(pieces, tags, measure, tags.get(token)):
            table[token] = tuple(len(piece) for piece in pieces)
    return table


def measure_nouns(entries, freq, measure):
    """MEASURE_NOUNS: jieba's entries of 2-3 characters CC-CEDICT doesn't list that are a measure word + a word it
    lists (本书, 段时间) — cut after the measure word by the app only right after a number or a demonstrative."""
    return frozenset(word for word, count in freq.items()
                     if count and 2 <= len(word) <= 3 and word not in entries and word[0] in measure
                     and word[1:] in entries)


def jieba_tables():
    """jieba's dictionary (word -> frequency), its total, and its tag table (posseg's word_tag_tab)."""
    import jieba
    import jieba.posseg as posseg
    jieba.setLogLevel(60)
    jieba.initialize()
    import importlib.metadata as metadata
    try:
        version = metadata.version("jieba")
    except Exception:
        version = getattr(jieba, "__version__", "?")
    return jieba.dt.FREQ, jieba.dt.total, posseg.dt.word_tag_tab, version


def _chars(chars, width=60):
    """A set of characters as a string literal's lines, in code-point order, `width` to a line."""
    text = "".join(sorted(chars))
    return "\n".join(f'    "{text[at:at + width]}"' for at in range(0, len(text), width)) or '    ""'


def _hex(lines):
    import zlib
    return zlib.compress("\n".join(lines).encode("utf-8"), 9).hex()


_REVISION_LINE = re.compile(r'^(Revision: |REVISION = ").*$', re.M)


def _write(path, text):
    """Write `text` to `path` — unless the file there differs only in its Revision lines (a rebuild from unchanged
    inputs then moves nothing). -> whether it was written."""
    try:
        with open(path, encoding="utf-8") as handle:
            old = handle.read()
    except OSError:
        old = None
    if old is not None and _REVISION_LINE.sub("", old) == _REVISION_LINE.sub("", text):
        return False
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return True


def build(gold_dir=GOLD_DIR, jieba_data=None):
    """Every table, from the sources -> a dict of tables and counts (main writes them; tests read them)."""
    from app import zh_script
    entries, cedict_date = load_cedict(gold_dir)
    freq, total, tags, jieba_version = jieba_data or jieba_tables()
    measure = classifier_chars(entries)
    whole, cut = ud_number_cuts(os.path.join(gold_dir, "ud"), zh_script.to_simplified)
    units = numeral_units(entries, whole, cut, tags, measure)
    splits = split_table(entries, units, freq, total, tags, measure)
    folds, own = fold_table(entries, freq, zh_script.to_simplified)
    grammar_chars, verb_chars = name_characters(tags)
    sounds = sound_runs(entries)
    return {"entries": entries, "cedict_date": cedict_date, "jieba_version": jieba_version, "measure": measure,
            "units": units, "splits": splits, "not_counts": not_counts(entries), "folds": folds, "own_meaning": own,
            "sounds": sounds, "interjections": interjections(entries, freq, tags, sounds),
            "surnames": surnames(entries), "grammar_chars": grammar_chars,
            "measure_nouns": measure_nouns(entries, freq, measure),
            "measure_chars": measure | {word for word, tag in tags.items() if len(word) == 1 and tag == "q"},
            "verb_chars": verb_chars}


def main(gold_dir=GOLD_DIR, output=OUTPUT, jieba_data=None):
    print(f"CC-CEDICT and the UD Chinese treebanks from {gold_dir}")
    tables = build(gold_dir, jieba_data)
    splits = tables["splits"]
    lines = [f"{token}\t{','.join(str(n) for n in cuts)}" for token, cuts in sorted(splits.items())]
    revision = date.today().isoformat()
    text = TEMPLATE.format(revision=revision, cedict_date=tables["cedict_date"], jieba=tables["jieba_version"],
                           n_splits=len(splits), n_units=len(tables["units"]), splits_hex=_hex(lines),
                           n_not_counts=len(tables["not_counts"]),
                           not_counts=", ".join(sorted(tables["not_counts"])),
                           not_counts_tuple="".join(f'"{word}", ' for word in sorted(tables["not_counts"])),
                           n_folds=len(tables["folds"]), folds_hex=_hex(sorted(tables["folds"])),
                           n_own=len(tables["own_meaning"]), own=", ".join(sorted(tables["own_meaning"])),
                           n_sounds=len(tables["sounds"]), sounds=", ".join(sorted(tables["sounds"])),
                           sounds_tuple="".join(f'"{word}", ' for word in sorted(tables["sounds"])),
                           n_interjections=len(tables["interjections"]),
                           interjections_tuple="".join(f'"{word}", ' for word in sorted(tables["interjections"])),
                           n_surnames=len(tables["surnames"]), surnames=_chars(tables["surnames"]),
                           grammar_chars=_chars(tables["grammar_chars"]), verb_chars=_chars(tables["verb_chars"]),
                           n_measure_nouns=len(tables["measure_nouns"]), measure_chars=_chars(tables["measure_chars"]),
                           n_measure_chars=len(tables["measure_chars"]),
                           measure_nouns_hex=_hex(sorted(tables["measure_nouns"])))
    wrote = _write(output, text)
    print(f"{'Wrote' if wrote else 'Kept (unchanged)'} {output} ({os.path.getsize(output) / 1024:,.0f} KB): "
          f"{len(splits):,} jieba entries read as their words")
    print(f"The counts CC-CEDICT lists that are cut ({len(tables['units'])}): "
          + " ".join(sorted(tables["units"])))
    print(f"The numbers that are words ({len(tables['not_counts'])}): " + " ".join(sorted(tables["not_counts"])))
    print(f"{len(tables['folds']):,} doubled forms read as their word; kept whole for a meaning of their own "
          f"({len(tables['own_meaning'])}): " + " ".join(sorted(tables["own_meaning"])))
    print(f"The sounds a run is read as ({len(tables['sounds'])}): " + " ".join(sorted(tables["sounds"])))
    print(f"The words only said ({len(tables['interjections'])}): " + " ".join(sorted(tables["interjections"])))


TEMPLATE = '''"""Chinese words distilled from CC-CEDICT — GENERATED, DO NOT EDIT BY HAND.

Regenerate with:  python scripts/build_cedict_data.py

Revision: {revision}   CC-CEDICT: {cedict_date}   jieba: {jieba}
  SPLITS  {n_splits:,} entries of jieba's dictionary that are read as their words, with each word's length: an entry
          CC-CEDICT doesn't list whose words hold grammar where grammar stands (吃了饭 is 吃 + 了 + 饭, 一碗 is 一 + 碗,
          电影吧 is 电影 + 吧), and the {n_units} counts CC-CEDICT lists that the Universal Dependencies Chinese
          treebanks cut after the number (一个 is 一 + 个). Names and doubled words stay whole.
  NOT_COUNTS  the {n_not_counts} words made only of numerals that are no number (a common CC-CEDICT word with a sense
          that counts nothing): {not_counts}. Every other numbers-only token is a number, never a word.
  FOLDS   the {n_folds:,} doubled forms of jieba's dictionary read as their word (开开心心 is 开心, 高高兴兴 is 高兴): the
          form's first and third characters make a word CC-CEDICT lists, and the form has no meaning of its own. The
          {n_own} kept whole for one: {own}.
  SOUNDS  the {n_sounds} sounds and laughs a longer run of their character is read as (哈哈哈哈哈 is 哈哈): {sounds}.
  INTERJECTIONS  the {n_interjections} words that are only said — interjections, laughs, a modal particle said alone
          (啊, 嗯, 哦, 呃, 哈哈): standing on their own (between marks, spaces or a line's edges) they are no word.
  MEASURE_NOUNS  {n_measure_nouns:,} entries of jieba's dictionary that are a measure word + a word (本书, 段时间):
          right after a number or 这 / 那 / 哪 / 几 / 每 / 某 the measure word is cut off (三本书 is 三 + 本 + 书).
  MEASURE_CHARS  the {n_measure_chars} measure words of one character — a CC-CEDICT classifier sense or jieba's
          measure tag (碗): one right after a number or a demonstrative is no part of a show's name or term (十九个钱's
          个钱, 一碗酒's 碗酒: app/names.py § Chinese).
  SURNAMES, GRAMMAR_CHARS, VERB_CHARS  what the guard on jieba's guessed names reads: the {n_surnames} characters
          CC-CEDICT gives a surname sense, and those jieba's tag table files as grammar or as verbs.

Derived from CC-CEDICT, the community Chinese–English dictionary published by MDBG (https://cc-cedict.org/wiki/),
licensed under the Creative Commons Attribution-ShareAlike 4.0 International License
(https://creativecommons.org/licenses/by-sa/4.0/); the counts read from the Universal Dependencies Chinese treebanks
GSDSimp, HK and CFL (CC BY-SA 4.0); the cut itself is jieba's (MIT). Changes: only headword spellings kept, filtered
and combined as scripts/build_cedict_data.py says. This table is shared under the same licence, CC BY-SA 4.0.

Stored compressed (zlib, as hexadecimal text) and decoded lazily: only a Chinese cut reads it.
"""

import zlib

REVISION = "{revision}"

_SPLITS = (
    "{splits_hex}"
)


def _lines(text):
    return zlib.decompress(bytes.fromhex(text)).decode("utf-8").split("\\n")


_FOLDS = (
    "{folds_hex}"
)

_MEASURE_NOUNS = (
    "{measure_nouns_hex}"
)

NOT_COUNTS = ({not_counts_tuple})

SOUNDS = ({sounds_tuple})

INTERJECTIONS = ({interjections_tuple})

SURNAMES = (
{surnames}
)

GRAMMAR_CHARS = (
{grammar_chars}
)

VERB_CHARS = (
{verb_chars}
)

MEASURE_CHARS = (
{measure_chars}
)


def splits():
    """{{jieba entry: the lengths of its words, in order}}."""
    table = {{}}
    for line in _lines(_SPLITS):
        token, _tab, cuts = line.partition("\\t")
        if token:
            table[token] = tuple(int(n) for n in cuts.split(","))
    return table


def measure_nouns():
    """The entries a measure word + a word, cut after the measure word right after a number or a demonstrative."""
    return frozenset(line for line in _lines(_MEASURE_NOUNS) if line)


def not_counts():
    """The words made only of numerals that are no number (frozen: small, written out above)."""
    return frozenset(NOT_COUNTS)


def folds():
    """The doubled forms (AABB) read as their word — the form's first and third characters."""
    return frozenset(line for line in _lines(_FOLDS) if line)


def sounds():
    """The sounds and laughs a longer run of their character is read as (frozen: small, written out above)."""
    return frozenset(SOUNDS)


def interjections():
    """The words only said: standing on their own, no word (frozen: small, written out above)."""
    return frozenset(INTERJECTIONS)


def surnames():
    """The characters CC-CEDICT gives a surname sense."""
    return frozenset(SURNAMES)


def grammar_chars():
    """The characters jieba's tag table files as grammar."""
    return frozenset(GRAMMAR_CHARS)


def verb_chars():
    """The characters jieba's tag table files as verbs."""
    return frozenset(VERB_CHARS)


def measure_chars():
    """The measure words of one character (a CC-CEDICT classifier sense, or jieba's measure tag)."""
    return frozenset(MEASURE_CHARS)
'''

if __name__ == "__main__":
    main()
