"""Flow vocabulary memory: word books, a daily plan and FSRS reviews, tied to the articles.

Everything a learner remembers is a row in next_cards: words from a word book, words and
expressions saved while reading, and imported lists share one FSRS queue (see fsrs.py).
Example sentences come from Flow's own narrated materials, so a word is reviewed inside a
real sentence and can be heard in it.
"""
import datetime
import hashlib
import json
import math
import os
import random
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path

import fsrs
import next_service as nx

BOOKS = {  # id -> (title, first rank, last rank, blurb); ranks are word-frequency ranks in the reference dictionary
    'core': ('基础词汇', 1, 2000, '最常用的词，读懂日常文章的地基'),
    'mid': ('进阶词汇', 2001, 5000, '读懂一般报刊、课本文章需要的常用词'),
    'high': ('高阶词汇', 5001, 8000, '读懂深度文章和学术入门材料的常见词'),
    'adv': ('精通词汇', 8001, 13000, '面向英语专业和高阶考试的较低频词'),
    'ext': ('拓展词汇', 13001, 20200, '更少见的词，适合继续扩充词汇量'),
}
EXAM_BOOKS = {  # id -> (title, blurb); word lists from ECDICT's exam tags, most frequent words first
    'cet4': ('四级词汇', '大学英语四级考试大纲词汇'),
    'cet6': ('六级词汇', '大学英语六级考试大纲词汇'),
    'ky': ('考研词汇', '全国硕士研究生招生考试英语大纲词汇'),
    'ielts': ('雅思词汇', 'IELTS 常考词汇'),
    'toefl': ('托福词汇', 'TOEFL 常考词汇'),
    'gre': ('GRE 词汇', 'GRE 常考词汇，难度最高'),
}
EXAM_GROUP = {'cet4': '大学英语', 'cet6': '大学英语', 'ky': '大学英语', 'ielts': '出国留学', 'toefl': '出国留学', 'gre': '出国留学'}
# The picker shows books under these headings, in this order; a data book's own group not listed here comes last.
GROUPS = ('按词频', '中学英语', '大学英语', '英语专业', '出国留学', '学术与职场')
# Data books (专四、专八、中考、高考…): flow/corpus_data/wordbooks*.json, read in file-name order, each
#   {"notice": "...", "books": {"tem4": {"title", "group", "blurb", "basis", "words": [norm, … in study order]}}}
# FLOW_WORDBOOKS (paths joined by os.pathsep) or WORDBOOK_FILES (a list, for tests) replaces the default files.
WORDBOOK_FILES = None
BOOK_ID = re.compile(r'[a-z][a-z0-9_-]{0,23}')
LEVEL_BOOK = {'A2': 'core', 'B1': 'mid', 'B2': 'high', 'C1': 'adv'}
# 「你在准备什么考试？」 at the top of the plan page: one tap picks that exam's book (「不考试」 picks suggested_book).
# A chip shows only when its book is in the registry (the data books can be missing).
EXAM_GOALS = (('中考', 'zk'), ('高考', 'gk'), ('四级', 'cet4'), ('六级', 'cet6'), ('考研', 'ky'), ('专四', 'tem4'),
              ('专八', 'tem8'), ('雅思', 'ielts'), ('托福', 'toefl'), ('GRE', 'gre'))
CORE_SKIP = 150  # "the", "be", "of"…: everyone knows them, and a flashcard of their dictionary entry helps no one
DAILY_NEW = (5, 10, 15, 20, 30, 50, 80, 100)  # suggested; any number from 1 to DAILY_MAX is accepted
DAILY_MAX = 200
MORE_MAX = 50  # one extra batch of new words today, on request
RETENTION = (0.8, 0.85, 0.9, 0.95)
MASTERED = 21  # days of stability from which an item counts as mastered
# What a day of word review costs, from 90 days simulated with the real FSRS and this file (ux-longterm-audit,
# 2026-11-24): a review card due today is answered about 1.2 times (a miss comes back the same day), a new word about
# 3 times (its first steps); an answer takes about 9.5 seconds until the learner has answers of their own. A month in,
# the reviews of a day are about this many times the daily new words, by target retention (days 26-31 of the runs).
ANSWERS_PER_REVIEW, ANSWERS_PER_NEW, ANSWER_SECONDS = 1.2, 3, 9.5
MONTH_REVIEWS_PER_NEW = {0.8: 4, 0.85: 4.5, 0.9: 6, 0.95: 8}
PAUSE_OVER = 3  # new words wait for a day while more reviews are due than this many times the daily new words
TEXT_REACH = 500  # how far ahead in the word book a word of today's texts is taken early
BATCH = 40  # one review session: the most urgent 40; the review page offers a place to stop after them
# r28 (section 3, the owner chose the recommended plan 2026-11-25): a day of words has a cap in minutes, the 单词 part of
# the day's plan (time_budget.budget(minutes)['words'], 语流 08: 5 → 3, 15 → 5, 30 → 9 …), or the plan's own 单词每天,
# at least what an exam date needs. Reviews most at risk first, then new words while time is left; at the cap the step
# is done and the rest waits (later). After a break (BACK_DAYS without a review) the most urgent BATCH first, the rest
# over SPREAD_DAYS days, no new words until caught up (r28 section 2's 回来模式 uses the same numbers).
BACK_DAYS, SPREAD_DAYS = 3, 5
WORD_MINUTES = (5, 8, 10, 15, 20, 30)  # the plan page's choices for 单词每天 (0: follow the day's plan)
# A finished book: the next one (r28 section 3). 六级 is followed by 考研, or 雅思 for a learner going abroad.
NEXT_BOOK = {'zk': 'gk', 'gk': 'cet4', 'cet4': 'cet6', 'cet6': 'ky', 'tem4': 'tem8', 'ielts': 'toefl', 'toefl': 'gre',
             'core': 'mid', 'mid': 'high', 'high': 'adv', 'adv': 'ext'}
ABROAD_NEXT = {'cet6': 'ielts'}
SOON_DAYS = 7  # the word page tells what comes next once the book's new words last this many days or fewer
SPELL_FROM, RECALL_FROM = 21, 3  # stability (days) at which reviews move to spelling / active recall
LEVEL_ORDER = {'A2': 0, 'B1': 1, 'B2': 2, 'C1': 3}
# Made-up words for the vocabulary test: saying you know them reveals guessing, which the estimate corrects for.
PSEUDO = ('plimsate', 'tranculate', 'fendrous', 'corvality', 'quindary', 'benestry', 'lorrimate', 'vospery',
          'chanderize', 'mispleen', 'drastonic', 'gorphical', 'stremble', 'pellucate', 'ambrosk', 'wendle')
WORD_AUDIO_DIR = Path(os.getenv('FLOW_AUDIO_DIR') or Path(__file__).resolve().parent / 'audio') / 'words'
ACCENTS = ('us', 'uk')
# 单词插图 (内测版 first, B2 2026-12-09): a picture per word, drawn before by AI and checked, kept out of git and beside
# the word audio (<FLOW_AUDIO_DIR>/words-img: index.tsv, 512/<word>.webp, thumb/<word>.webp; copied to the server by
# hand like the word sprites, the 内测版 reading 语流's folder). Only words in index.tsv show one (B2's checked list).
WORD_IMG_DIR = WORD_AUDIO_DIR.parent / 'words-img'
IMG_SIZES = ('512', 'thumb')
IMG_NAME = re.compile(r'[a-z][a-z-]{0,39}')
PIC_KINDS = ('word', 'phrase')  # cards that show a picture: words, and phrases of 2 to 6 words (ice cream, account for)
IMG_WHY = ('wrong', 'unclear', 'upsetting', 'other')  # 「这张图不合适」: 画的不是这个词 / 看不出画的是什么 / 让人不舒服 / 其他
IMG_FLAG_DAY = 30  # marks a learner can make in 24 hours


def reading_question_now(c, norm, extra, prompt):
    """The question of a reading mistake card (norm q:<pack>:<number>) as it is today, when only its wrong options
    were reworded since the card was made (a higher rev, content_v50.distractors_only); else None. The question as it
    was is the card's own: its prompt (the card text), options, answer and evidence, so any other change is caught."""
    import content_v50
    try:
        pack, i = norm[2:].rsplit(':', 1)
        i = int(i)
    except ValueError:
        return None
    row = c.execute('SELECT content FROM lab_packs WHERE id=?', (pack,)).fetchone()
    qs = (json.loads(row['content']).get('questions') or []) if row else []
    if not 0 <= i < len(qs) or qs[i].get('rev', 1) == extra.get('rev', 1):
        return None
    was = {**qs[i], 'prompt': prompt, 'options': extra.get('options'), 'answer': extra.get('answer'),
           'evidence': extra.get('evidence', ''), 'rev': extra.get('rev', 1)}
    return qs[i] if content_v50.distractors_only(was, qs[i]) else None


def pic_name(text):
    """The name a word's or a phrase's picture and animation go by: the file (512/<name>.webp), index.tsv, the URL, a
    learner's 「这张图不合适」 and the console's takedown. Lower case, a space or a slash a hyphen, an apostrophe dropped
    (A0 12-09; B7's pictures from the 11th set are named so): account for → account-for, his/her → his-her, o'clock →
    oclock, per capita → per-capita. A word's name is the word itself. 50-words.js picFile is the same rule
    (tests/test_word_images.py checks they agree, and that no two of the dictionary's entries get one name but ice
    cream and ice-cream, the same thing)."""
    return re.sub(r"['\u2019]", '', re.sub(r'[ /]', '-', str(text or '').lower()))


_PIC_ENTRY = {}


def pic_entry(name):
    """The dictionary entry a picture's name stands for (account-for → account for), for the console's line; the name
    itself when it is one."""
    d = nx.dictionary()
    if name in d:
        return name
    if _PIC_ENTRY.get('n') != len(d):
        _PIC_ENTRY.update(n=len(d), map={pic_name(k): k for k in d if pic_name(k) != k})
    return _PIC_ENTRY['map'].get(name, name)


def pic_entry_of(norm):
    """The dictionary entry a card's norm is, the one its picture was drawn for: the norm itself, or the entry it spells
    another way ('his her' is his/her, o'clock the dictionary's o''clock). None when the norm only folds onto another
    entry's name: an imported she'll is not shell, carry on is not carry-on, so neither shows their picture."""
    d = nx.dictionary()
    if not norm or norm in d:
        return norm or None
    k = pic_entry(pic_name(norm))
    return k if k in d and nx._norm(k.replace("''", "'")) == norm else None


_BOOK = None
_DATA = None
_EX = None
_ROOTS = None
_WA = {'mtime': None, 'index': {}}
_WI = {'mtime': None, 'index': {}}
_WAN = {}  # 单词动画 (word_anim_index): loaded once, it ships with the release
ROOT_CLASS = {'root': '词根', 'prefix': '前缀', 'noun-forming suffix': '名词后缀', 'adjective-forming suffix': '形容词后缀',
              'verb-forming suffix': '动词后缀', 'adverb-forming suffix': '副词后缀', 'adjective- and noun-forming suffix': '后缀'}
_ROOT_ZH = None
REMIND_HOURS = tuple(range(6, 24))


def schema(c):
    cols = {r[1] for r in c.execute('PRAGMA table_info(next_cards)')}
    fresh = 'stability' not in cols
    for name, decl in (('state', "TEXT NOT NULL DEFAULT 'new'"), ('step', 'INTEGER NOT NULL DEFAULT 0'), ('stability', 'REAL'),
                       ('difficulty', 'REAL'), ('source', "TEXT NOT NULL DEFAULT 'saved'"), ('rank', 'INTEGER'),
                       ('known', 'INTEGER NOT NULL DEFAULT 0')):
        if name not in cols:
            c.execute(f'ALTER TABLE next_cards ADD COLUMN {name} {decl}')
    if fresh:  # carry progress made under the old SM-2 scheduler over to FSRS
        for r in c.execute('SELECT id, interval, ease, reps FROM next_cards').fetchall():
            st = fsrs.from_sm2(r['interval'], r['ease'], r['reps'])
            c.execute('UPDATE next_cards SET state=?, stability=?, difficulty=? WHERE id=?', (st['state'], st['stability'], st['difficulty'], r['id']))
    rcols = {r[1] for r in c.execute('PRAGMA table_info(next_reviews)')}
    for name, decl in (('mode', 'TEXT'), ('ms', 'INTEGER'), ('elapsed', 'REAL'), ('stability', 'REAL'), ('pic', 'INTEGER'), ('pic_held', 'INTEGER'),
                       ('claim', 'TEXT'), ('view', 'TEXT')):
        if name not in rcols:
            c.execute(f'ALTER TABLE next_reviews ADD COLUMN {name} {decl}')
    # 撤销: the latest rating of each learner can be taken back for ten minutes (the card as it was, and that review)
    c.execute('CREATE TABLE IF NOT EXISTS next_undo(user_id INTEGER PRIMARY KEY, card INTEGER NOT NULL, review INTEGER NOT NULL, prior TEXT NOT NULL, created REAL NOT NULL)')
    c.executescript('''
-- Keep receipts even when a review is undone: a late offline retry must not reapply it.
CREATE TABLE IF NOT EXISTS next_review_operations(
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, operation_id TEXT NOT NULL,
 fingerprint TEXT NOT NULL, outcome TEXT, PRIMARY KEY(user_id, operation_id)) WITHOUT ROWID;
-- Includes bulk deletes (history, changed word plans). SQLite may reuse a deleted card's id.
CREATE TRIGGER IF NOT EXISTS next_card_clear_undo AFTER DELETE ON next_cards BEGIN
 DELETE FROM next_undo WHERE user_id=OLD.user_id AND card=OLD.id;
END;
CREATE TABLE IF NOT EXISTS next_vocab_plans(user_id INTEGER PRIMARY KEY REFERENCES users(id), book TEXT NOT NULL,
 daily_new INTEGER NOT NULL DEFAULT 10, retention REAL NOT NULL DEFAULT 0.9, estimate INTEGER, created REAL NOT NULL, updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS next_cards_source ON next_cards(user_id, source, created);
CREATE INDEX IF NOT EXISTS next_reviews_card ON next_reviews(card, created);
CREATE TABLE IF NOT EXISTS next_word_examples(norm TEXT PRIMARY KEY, sentence TEXT NOT NULL, translation TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS next_reminders(user_id INTEGER PRIMARY KEY REFERENCES users(id), enabled INTEGER NOT NULL DEFAULT 0,
 hour INTEGER NOT NULL DEFAULT 20, last_sent TEXT, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS vocab_extras_flags(user_id INTEGER NOT NULL REFERENCES users(id), extra_id INTEGER NOT NULL,
 created REAL NOT NULL, note TEXT NOT NULL DEFAULT '', PRIMARY KEY(user_id, extra_id));
CREATE TABLE IF NOT EXISTS vocab_image_flags(user_id INTEGER NOT NULL REFERENCES users(id), norm TEXT NOT NULL,
 created REAL NOT NULL, why TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', PRIMARY KEY(user_id, norm));
CREATE TABLE IF NOT EXISTS vocab_image_hidden(norm TEXT PRIMARY KEY, why TEXT NOT NULL DEFAULT '', by TEXT NOT NULL DEFAULT '', at REAL NOT NULL);''')
    if 'sense' not in {r[1] for r in c.execute('PRAGMA table_info(next_word_examples)')}:  # the meaning an AI example uses
        c.execute("ALTER TABLE next_word_examples ADD COLUMN sense TEXT NOT NULL DEFAULT ''")
    pcols = {r[1] for r in c.execute('PRAGMA table_info(next_vocab_plans)')}
    if 'skip_rank' not in pcols:
        c.execute('ALTER TABLE next_vocab_plans ADD COLUMN skip_rank INTEGER NOT NULL DEFAULT 0')
    if 'suggest' not in pcols:  # the book the vocabulary test recommended
        c.execute('ALTER TABLE next_vocab_plans ADD COLUMN suggest TEXT')
    if 'paused_on' not in pcols:  # the day new words were held back because too many reviews were due
        c.execute('ALTER TABLE next_vocab_plans ADD COLUMN paused_on TEXT')
    if 'word_minutes' not in pcols:  # 单词每天: the learner's own cap in minutes (0: the day's plan decides)
        c.execute('ALTER TABLE next_vocab_plans ADD COLUMN word_minutes INTEGER NOT NULL DEFAULT 0')
    rmcols = {r[1] for r in c.execute('PRAGMA table_info(next_reminders)')}
    if 'once_at' not in rmcols:  # 这次什么时候复习: the next reminder only, at a time the learner chose (then back to the hour)
        c.execute('ALTER TABLE next_reminders ADD COLUMN once_at REAL')
    if 'slot' not in rmcols:  # 提醒统一 (第一期 1e): 一般什么时候学 (SLOTS, or 'off') and 这个时候在哪 ('walk' / 'desk')
        c.execute('ALTER TABLE next_reminders ADD COLUMN slot TEXT')
        c.execute('ALTER TABLE next_reminders ADD COLUMN place TEXT')
    if 'last_mailed' not in rmcols:  # the day a reminder mail last went (last_sent is the day the hour was handled, mail or not)
        c.execute('ALTER TABLE next_reminders ADD COLUMN last_mailed TEXT')
    if 'catch_up' not in pcols:  # after a break: {"day": the first day, "total": reviews due then} until caught up
        c.execute('ALTER TABLE next_vocab_plans ADD COLUMN catch_up TEXT')
    if 'test_skip' not in pcols:  # what the test said may be skipped, kept so "skip known words" can be turned back on
        c.execute('ALTER TABLE next_vocab_plans ADD COLUMN test_skip INTEGER NOT NULL DEFAULT 0')
        c.execute('UPDATE next_vocab_plans SET test_skip=skip_rank')
    meets_schema(c)
    # review rows of deleted cards: unlink them (a new card may get the same id), keep them for statistics
    c.execute('UPDATE next_reviews SET card=-card WHERE card>0 AND NOT EXISTS (SELECT 1 FROM next_cards k WHERE k.id=next_reviews.card AND k.user_id=next_reviews.user_id)')
    c.commit()


# ---------- data ----------

def _warn(msg):
    print(f'word books: {msg}', file=sys.stderr, flush=True)


def wordbook_files():
    if WORDBOOK_FILES is not None:
        return [Path(f) for f in WORDBOOK_FILES]
    if os.getenv('FLOW_WORDBOOKS') is not None:
        return [Path(f) for f in os.environ['FLOW_WORDBOOKS'].split(os.pathsep) if f.strip()]
    return sorted((Path(__file__).resolve().parent / 'corpus_data').glob('wordbooks*.json'))


def _line(v, limit):
    return ' '.join(v.split())[:limit] if isinstance(v, str) else ''


def data_books():
    """Word books from the data files: id -> {title, group, blurb, basis, words, file}, in file order.

    A missing or broken file adds nothing; a book with a bad or taken id (a built-in book, or one from an earlier
    file) is left out. Words are checked against the dictionary in book_words(). Problems are logged, never raised."""
    global _DATA
    if _DATA is None:
        out = {}
        for f in wordbook_files():
            try:
                books = json.loads(f.read_text(encoding='utf-8'))['books']
                if not isinstance(books, dict):
                    raise ValueError('"books" is not an object')
            except FileNotFoundError:
                _warn(f'{f.name}: not found'); continue
            except (OSError, ValueError, KeyError, TypeError) as e:
                _warn(f'{f.name}: not used ({type(e).__name__}: {e})'); continue
            for bid, b in books.items():
                if not isinstance(bid, str) or not BOOK_ID.fullmatch(bid):
                    _warn(f'{f.name}: book id {bid!r} is not a short lower-case id, left out'); continue
                if bid in BOOKS or bid in EXAM_BOOKS or bid in out:
                    _warn(f"{f.name}: book id {bid!r} is already {'built in' if bid not in out else 'used by ' + out[bid]['file']}, left out"); continue
                if not isinstance(b, dict) or not _line(b.get('title'), 30) or not isinstance(b.get('words'), list):
                    _warn(f'{f.name}: {bid} has no title or no word list, left out'); continue
                words = [w.strip().lower() for w in b['words'] if isinstance(w, str) and w.strip()]
                out[bid] = {'title': _line(b['title'], 30), 'group': _line(b.get('group'), 12) or '其他词书', 'blurb': _line(b.get('blurb'), 80),
                            'basis': _line(b.get('basis'), 400), 'words': list(dict.fromkeys(words)), 'file': f.name}
        _DATA = out
    return _DATA


def book_words():
    """book id -> [(rank, word)]: plain lower-case words that have a Chinese meaning (rank: frequency rank).

    Frequency books use the reference list only (so their contents never shift); exam books use ECDICT's tags; both
    are in frequency order. Data books keep their file's study order, without the words the dictionary lacks; a data
    book left with no word is not offered at all."""
    global _BOOK
    if _BOOK is None:
        d = nx.dictionary()
        out = {k: [] for k in (*BOOKS, *EXAM_BOOKS)}
        for norm, e in d.items():
            if not re.fullmatch(r'[a-z]+(?:-[a-z]+)*', norm) or len(norm) < 2 or not e['meaning'] or e['word'][:1].isupper():
                continue
            if e.get('ref', True):
                for k, (_, lo, hi, _) in BOOKS.items():
                    if lo <= e['rank'] <= hi:
                        out[k].append((e['rank'], norm))
                        break
            for t in e.get('tags') or ():
                if t in EXAM_BOOKS:
                    out[t].append((e['rank'], norm))
        for v in out.values():
            v.sort()
        for bid, b in data_books().items():
            ok = [(d[w].get('rank') or 99999, w) for w in b['words'] if re.fullmatch(r'[a-z]+(?:-[a-z]+)*', w) and (d.get(w) or {}).get('meaning')]
            if len(ok) < len(b['words']):
                kept = {w for _, w in ok}
                gone = [w for w in b['words'] if w not in kept]
                _warn(f"{b['file']}: {bid} skips {len(gone)} of {len(b['words'])} words not in the dictionary or without a meaning, e.g. {gone[:5]}")
            if ok:
                out[bid] = ok
            else:
                _warn(f"{b['file']}: {bid} has no usable word, not offered")
        _BOOK = out
    return _BOOK


def book_title(book):
    if book in BOOKS or book in EXAM_BOOKS:
        return (BOOKS.get(book) or EXAM_BOOKS.get(book))[0]
    return (data_books().get(book) or {}).get('title') or '词书'


def registry():
    """Every word book a learner can choose, grouped in GROUPS order (books keep their order inside a group):
    [{id, kind (freq | exam | data), title, group, blurb, count, size (= count), range (freq), basis (data)}]."""
    bw = book_words()
    items = ([{'id': k, 'kind': 'freq', 'title': v[0], 'group': '按词频', 'blurb': v[3], 'range': f'{v[1]}–{v[2]}'} for k, v in BOOKS.items()]
             + [{'id': k, 'kind': 'exam', 'title': v[0], 'group': EXAM_GROUP.get(k, '其他词书'), 'blurb': v[1]} for k, v in EXAM_BOOKS.items()]
             + [{'id': k, 'kind': 'data', 'title': b['title'], 'group': b['group'], 'blurb': b['blurb'], 'basis': b['basis']}
                for k, b in data_books().items() if k in bw])
    for b in items:
        b['count'] = b['size'] = len(bw[b['id']])
    order = list(GROUPS) + list(dict.fromkeys(b['group'] for b in items if b['group'] not in GROUPS))
    return sorted(items, key=lambda b: order.index(b['group']))


def book_groups(books):
    """The group headings, in order, that have at least one book."""
    return list(dict.fromkeys(b['group'] for b in books))


def examples_index():
    """(lemma -> [(material id, sentence index, form used)], material id -> (material, sentences)) over the narrated corpus."""
    global _EX
    if _EX is None:
        from content_v50 import v5_materials
        idx, mats = {}, {}
        for p in v5_materials():
            sents = nx.sentences(p['body'])
            mats[p['id']] = (p, sents)
            for i, s in enumerate(sents):
                forms = {}
                for w in nx.WORD.findall(s):
                    hit = nx.lookup(w)
                    if hit:
                        forms.setdefault(hit['lemma'], w)
                for lm, form in forms.items():
                    idx.setdefault(lm, []).append((p['id'], i, form))
        _EX = (idx, mats)
    return _EX


def examples(norm, level='B1', limit=2, skip=''):
    """Sentences from Flow's materials that use this word, closest to the learner's level and short ones first."""
    idx, mats = examples_index()
    want = LEVEL_ORDER.get(level, 1)
    scored = []
    for pid, i, form in idx.get(norm, []):
        p, sents = mats[pid]
        s = sents[i]
        if skip and s.strip() == skip.strip():
            continue
        scored.append((abs(LEVEL_ORDER.get(nx.cefr(p), 1) - want), abs(len(s) - 90), pid, i, s, p['title'], form))
    scored.sort()
    index, version = nx.audio_index()
    out, seen = [], set()
    for _, _, pid, i, s, title, form in scored:
        if pid in seen:  # one sentence per material, so examples show different situations
            continue
        seen.add(pid)
        # form: the word as it appears in the sentence (for gaps and highlighting)
        # audio: the narration version to request (0 = no recording, read it with the browser voice)
        out.append({'pack': pid, 'i': i, 'text': s, 'form': form, 'title': title, 'audio': version if index.get(pid) else 0})
        if len(out) >= limit:
            break
    return out


def roots(norm):
    """词根词缀 from ECDICT's word-root list: [{'part', 'meaning', 'kind'}]."""
    global _ROOTS, _ROOT_ZH
    if _ROOTS is None:
        base = Path(__file__).resolve().parent / 'corpus_data'
        try:
            _ROOTS = json.loads((base / 'wordroots-flow.json').read_text(encoding='utf-8'))['words']
        except OSError:
            _ROOTS = {}
        try:
            _ROOT_ZH = json.loads((base / 'wordroots-zh.json').read_text(encoding='utf-8'))['glosses']
        except (OSError, ValueError, KeyError):
            _ROOT_ZH = {}
    clean = lambda part: re.sub(r'(?<=[a-z-])\d', '', part)
    return [{'part': clean(r), 'meaning': _ROOT_ZH.get(m, m), 'kind': ROOT_CLASS.get(k, '后缀' if 'suffix' in k else '词缀')} for r, m, k in _ROOTS.get(norm, [])]


_TILE = {}


def tile_roots(norm):
    """The roots on a word's square in the word list (50-words.js rowTile), e.g. ['per', 'spect']: B7's word-extras,
    checked roots only (corpus_data/word-tile-roots.json, tools/build_tile_roots.py; the owner 12-09, 方案 A). [] for a
    word without: its square shows its first two letters."""
    if 'words' not in _TILE:
        try:
            _TILE['words'] = json.loads((Path(__file__).resolve().parent / 'corpus_data' / 'word-tile-roots.json')
                                        .read_text(encoding='utf-8')).get('words') or {}
        except (OSError, ValueError, AttributeError):
            _TILE['words'] = {}
    return list(_TILE['words'].get(norm) or [])


def brief_meaning(meaning, k=3):
    """The first part of speech and its first few senses ("n. 音高, 程度, 坡度"): enough to recognise a word while reading."""
    first = (meaning or '').split('；')[0]
    pos, sep, rest = first.partition('. ')
    if not sep or len(pos) > 6:
        pos, rest = '', first
    senses = [x.strip() for x in rest.split(', ') if x.strip()][:k]
    return ((pos + '. ') if pos else '') + ', '.join(senses)


# An example sentence is written for the word, not for whoever opens the card first (it is cached for everyone): its
# other words must be easier than the word itself, so a learner sees at once what it means. Words of the school and
# basic books get A2 sentences, 四级 words B1, everything else B2.
EXAMPLE_LEVELS = (('A2', ('core', 'zk', 'mid', 'gk')), ('B1', ('cet4',)))
_EXAMPLE_LEVEL = None


def example_level(word):
    global _EXAMPLE_LEVEL
    if _EXAMPLE_LEVEL is None:
        lv = {}
        for level, books in reversed(EXAMPLE_LEVELS):  # the easiest book a word is in wins
            for b in books:
                for _, w in book_words().get(b, ()):
                    lv[w] = level
        _EXAMPLE_LEVEL = lv
    return _EXAMPLE_LEVEL.get(word, 'B2')


def first_sense(meaning):
    """The first gloss of a dictionary meaning: 「n. 老鼠, 胆小羞怯的人, 鼠标；vi. 捕鼠」 -> 「老鼠」."""
    head = re.split(r'[；;]', meaning or '', maxsplit=1)[0]
    head = re.sub(r'^\s*(?:[a-z]+\.\s*)+', '', head)
    return re.split(r'[,，、]', head, maxsplit=1)[0].strip(' （）()')


def short_meaning(meaning, n=2):
    """First parts of speech of a dictionary meaning, for compact lists; cut at a gloss boundary, never mid-gloss."""
    s = '；'.join(meaning.split('；')[:n])
    if len(s) > 60:
        s = s[:60]
        cut = max(s.rfind(', '), s.rfind('；'))
        s = s[:cut] if cut > 20 else s
    return s.rstrip(' ,，；;')


EXAMPLE_SPLIT = re.compile(r"^([^\u4e00-\u9fff]+?[.?!])\s*([\u4e00-\u9fff].*)?$")


def extra_examples(c, norm):
    """When Flow's materials never use a word: the reference list's own example, else an AI example cached site-wide."""
    out = []
    m = EXAMPLE_SPLIT.match((nx.dictionary().get(norm) or {}).get('example') or '')
    if m and re.search(r'(?<![A-Za-z])' + re.escape(norm[:max(3, len(norm) - 2)]), m.group(1), re.I):
        out.append({'pack': None, 'i': None, 'text': m.group(1).strip(), 'form': norm, 'title': '词典例句', 'zh': (m.group(2) or '').strip(), 'audio': 0})
    if c is not None and not out:
        r = c.execute('SELECT sentence, translation FROM next_word_examples WHERE norm=?', (norm,)).fetchone()
        if r:
            out.append({'pack': None, 'i': None, 'text': r['sentence'], 'form': norm, 'title': 'AI 例句', 'zh': r['translation'], 'audio': 0, 'ai': True})
    return out


def word_audio(norm):
    """{accent: [sprite, start, end]} for a word's pre-generated pronunciation (tools/gen_word_audio.py)."""
    f = __import__('media').path('words/index.json', WORD_AUDIO_DIR / 'index.json')  # kept in step with R2 when in use
    try:
        m = f.stat().st_mtime
    except (OSError, AttributeError):
        return {}
    if _WA['mtime'] != m:
        _WA['index'], _WA['mtime'] = json.loads(f.read_text()), m
    return {a: _WA['index'][a][norm] for a in ACCENTS if norm in _WA['index'].get(a, {})}


def word_audio_file(accent, sprite):
    if accent not in ACCENTS or not re.fullmatch(r'[wxpb]\d{3}', sprite or ''):
        return None
    return __import__('media').path(f'words/{accent}/{sprite}.m4a', WORD_AUDIO_DIR / accent / f'{sprite}.m4a')


def images_on():
    """单词插图 is on for both sites (语流 since r43, the owner 12-09 「今晚一起上」). FLOW_WORD_IMAGES=off turns the
    pictures, the list thumbnails and 「这张图不合适」 off on a site without a release (the server env)."""
    return os.getenv('FLOW_WORD_IMAGES', '').strip().lower() not in ('off', '0', 'no')


_MORE = {}
_MORE_LOCK = threading.Lock()


def more_on():
    """词根 · 搭配 · 反义词 on the back of a word card (B7's checked word-extras): the 内测版 only until the owner says (A0
    12-09). FLOW_WORD_MORE=on / off on the server turns it on or off for a site without a release."""
    v = os.getenv('FLOW_WORD_MORE', '').strip().lower()
    if v in ('off', '0', 'no'):
        return False
    return v in ('on', '1', 'yes') or os.getenv('FLOW_CHANNEL', '').strip().lower() == 'beta'


def word_more(norm):
    """A word's roots (pieces, a line on how they make the word, words of the same root), collocations with an example,
    and antonyms: {'roots': [{'part', 'zh'}], 'story', 'cognates': [{'en', 'zh'}], 'colloc': [{'en', 'zh', 'ex', 'ex_zh'}],
    'ant': [{'en', 'zh'}]}, only the parts it has; None for a word without or when off. corpus_data/word-more.tsv
    (tools/build_word_more.py, ~9 MB) is never loaded whole: the first call notes where each line starts, each call then
    reads its one line."""
    if not more_on() or not isinstance(norm, str) or not IMG_NAME.fullmatch(norm):
        return None
    path = Path(__file__).resolve().parent / 'corpus_data' / 'word-more.tsv'
    try:
        st = path.stat()
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    if _MORE.get('stamp') != stamp:  # first call, or a release put a new file in its place
        with _MORE_LOCK:
            if _MORE.get('stamp') != stamp:
                at = {}
                try:
                    with path.open('rb') as f:
                        pos = 0
                        for line in f:
                            tab = line.find(b'\t')
                            if tab > 0:
                                at[line[:tab].decode('ascii', 'replace')] = pos
                            pos += len(line)
                except OSError:
                    at = {}
                _MORE['at'], _MORE['stamp'] = at, stamp
    pos = _MORE['at'].get(norm)
    if pos is None:
        return None
    try:
        with path.open('rb') as f:
            f.seek(pos)
            w, _, js = f.readline().partition(b'\t')
        if w != norm.encode('ascii'):  # not this word's line (the file changed under us): nothing rather than another's
            return None
        e = json.loads(js)
    except (OSError, ValueError, IndexError):
        return None
    if not isinstance(e, dict):
        return None
    pair = lambda xs, a, b: [{a: x[0], b: x[1]} for x in xs or [] if isinstance(x, list) and len(x) >= 2 and x[0]]
    out = {}
    if e.get('r'):
        out['roots'] = pair(e['r'], 'part', 'zh')
        if e.get('rs'):
            out['story'] = e['rs']
        if e.get('rc'):
            out['cognates'] = pair(e['rc'], 'en', 'zh')
    if e.get('c'):
        out['colloc'] = [dict(zip(('en', 'zh', 'ex', 'ex_zh'), x)) for x in e['c'] if isinstance(x, list) and len(x) == 4 and x[0]]
    if e.get('a'):
        out['ant'] = pair(e['a'], 'en', 'zh')
    return {k: v for k, v in out.items() if v} or None


def anim_on():
    """单词动画 (B7's SVGs, corpus_data/word-anim.json): with 单词插图 on, the 内测版 only until the owner says (the owner
    12-09 「放进内测版试」). FLOW_WORD_ANIM=on / off on the server turns it on or off for a site without a release."""
    v = os.getenv('FLOW_WORD_ANIM', '').strip().lower()
    if v in ('off', '0', 'no') or not images_on():
        return False
    return v in ('on', '1', 'yes') or os.getenv('FLOW_CHANNEL', '').strip().lower() == 'beta'


def word_anim_index():
    """{word: (version, svg)} from corpus_data/word-anim.json (tools/build_word_anim.py); the version (a short hash of
    the drawing) goes in the URL, so a changed one is fetched again."""
    if 'index' not in _WAN:
        try:
            words = json.loads((Path(__file__).resolve().parent / 'corpus_data' / 'word-anim.json').read_text(encoding='utf-8')).get('words') or {}
        except (OSError, ValueError, AttributeError):
            words = {}
        _WAN['index'] = {w: (hashlib.sha256(svg.encode()).hexdigest()[:10], svg) for w, svg in words.items()
                         if IMG_NAME.fullmatch(w) and isinstance(svg, str) and svg.startswith('<svg')}
    return _WAN['index']


def shown_media(norm):
    """(version, kind) of what a word card shows on its back: 'anim' when the word has an animation (it comes first),
    else 'img' for its picture; None when neither."""
    name = pic_name(norm)
    a = word_anim_index().get(name) if anim_on() else None
    if a:
        return a[0], 'anim'
    v = image_index().get(name) if images_on() else None
    return (v, 'img') if v else None


def image_index():
    """{word: version} from words-img/index.tsv (word<TAB>a short hash of the 512 file; the hash goes in the URL, so a
    redrawn picture is fetched again). Read again when the file changes."""
    f = WORD_IMG_DIR / 'index.tsv'
    try:
        m = f.stat().st_mtime
    except OSError:
        return {}
    if _WI['mtime'] != m:
        try:
            text = f.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):  # unreadable or caught half-copied: keep the last good one, never a 500
            return _WI.get('index') or {}
        idx = {}
        for line in text.splitlines():
            p = line.split('\t')
            if len(p) >= 2 and IMG_NAME.fullmatch(p[0]) and re.fullmatch(r'[0-9a-f]{6,16}', p[1].strip()):
                idx[p[0]] = p[1].strip()
        _WI['index'], _WI['mtime'] = idx, m
    return _WI['index']


def _img_hidden(c, norm):
    return c is not None and bool(c.execute('SELECT 1 FROM vocab_image_hidden WHERE norm=?', (norm,)).fetchone())


def word_image(c, r, meaning):
    """{w, v, k} when this word card shows a picture (k 'img') or an animation (k 'anim', it comes first): on, the word in the index, the card showing the dictionary's meaning
    (the picture was checked against it: a card saved with a meaning of its own may mean another sense), not taken down
    in the console, not marked 「这张图不合适」 by this learner. None otherwise."""
    if r['kind'] not in PIC_KINDS or not images_on():
        return None
    norm = r['norm'] or ''
    key = pic_entry_of(norm)
    if not key or not shown_media(norm):
        return None
    # a book's or an imported word card shows the dictionary's meaning (card_out puts it in); any other card only when
    # its own meaning is the dictionary's — an imported phrase keeps the meaning it came with
    if not (r['kind'] == 'word' and r['source'] in ('book', 'import')):
        if ' '.join((nx.dictionary()[key]['meaning'] or '').split()) != ' '.join((meaning or '').split()):
            return None
    return word_media(c, r['user_id'], norm)


# 有图 / 无图对照 (the user 12-15 「全部按推荐」, via A0; handoff-1215/B2.md 第 8 节问题 2): a comparison of 效果对比
# (experiments.py) within each learner: a share of their words goes without the picture everywhere (the card's back, the
# list's square, its details, 查词, 随身听), the rest keeps it, so a learner's words with and without one are compared
# with each other. Who takes part, from when to when, the key and the switch are experiments' alone (arms ('within',):
# one group, its row says when); so under 14, no age on record, a teacher, 「参加效果对比」 off, or after its end: every
# picture. Which words: a hash of the account and the picture's name under the same key, so a word stays out on every
# device. Only words new to the learner (G1's review of #916): one rated before the start keeps its picture, as they have
# seen it with one. Off until EXPERIMENTS lists PIC_HOLDOUT, with 'share' (10 %, G1), start, end and version, in a change
# of its own. Each rating of a participant says what its back showed, whether the pair was left out, what they chose
# before turning it and whether the card was 简洁 or 详细 (next_reviews.pic, pic_held, claim, view): the result is the
# first review on a later day (G1). Nothing is kept for anyone else.
PIC_HOLDOUT = 'pic-holdout'
PIC_SHARE_MAX = 10
CLAIMS, VIEWS = ('know', 'fuzzy', 'forgot'), ('simple', 'detailed')


def _rated_before(c, uid, norm, t):
    return c.execute("SELECT 1 FROM next_reviews r JOIN next_cards k ON k.id=r.card WHERE k.user_id=? AND k.norm=? AND r.user_id=? "
                     "AND r.created<? AND r.rating IN ('again','hard','good','easy') LIMIT 1", (uid, norm, uid, t)).fetchone() is not None


def pic_pair(c, uid, norm):
    """1: this learner's picture of this word is left out in the comparison; 0: it is in it, with its picture; None: not
    in the comparison (not taking part, or a word they had rated before it began). Reads only: word_media and the
    rating's transaction use it."""
    import experiments as ex
    exp = ex.running(PIC_HOLDOUT)
    if not exp or not uid or not norm or c is None or not ex.taking_part(c, uid, PIC_HOLDOUT) or _rated_before(c, uid, norm, exp['start']):
        return None
    key = f"{os.environ.get('FLOW_EXPERIMENT_SALT', '').strip()}\x1f{PIC_HOLDOUT}\x1f{exp['version']}\x1f{uid}\x1f{pic_name(norm)}"
    return int(int(hashlib.sha256(key.encode()).hexdigest(), 16) % 100 < min(int(exp.get('share') or 0), PIC_SHARE_MAX))


def word_media(c, uid, norm):
    """{w, v, k} for a word's picture or animation as this learner sees it: on, the word in the index, not taken down in
    the console, not marked 「这张图不合适」 by this learner (uid; none for a guest). None otherwise. A word card's back
    (word_image, which first checks the card shows the dictionary's meaning) and 查词 (lookup_more)."""
    if not images_on() or not isinstance(norm, str) or not norm:
        return None
    m = shown_media(norm)
    if not m:
        return None
    name = pic_name(norm)  # hidden and marked by its picture's name (account-for), as the page sends it back
    if pic_pair(c, uid, norm):  # 有图 / 无图对照: this pair is the one without
        return None
    if c is not None and c.execute('SELECT 1 FROM vocab_image_hidden WHERE norm=? UNION ALL '
                                   'SELECT 1 FROM vocab_image_flags WHERE user_id=? AND norm=? LIMIT 1',
                                   (name, uid or 0, name)).fetchone():
        return None
    media = {'w': name, 'v': m[0], 'k': m[1]}
    if m[1] == 'anim':
        version = image_index().get(name)
        if version:
            media['img_v'] = version
    return media


def lookup_more(c, uid, lemma, held=False):
    """What 查词 adds to a dictionary entry so it shows what a word card's back shows (A0 12-09): image (its picture or
    animation, not while the meaning is being checked: the picture was checked against it), roots (the dictionary's),
    more (词根 · 搭配 · 反义词, where word_more is on), extras (the checked AI 常用搭配和近义词, less this learner's
    「这条不对」); signed in, image_marked and marked too, for 放回. Only the keys that have something."""
    out = {}
    if not held:
        nx.add_english(out, lemma)
    img = None if held else word_media(c, uid, lemma)
    if img:
        out['image'] = img
    rs = roots(lemma)
    if rs:
        out['roots'] = rs
    m = word_more(lemma)
    if m:
        out['more'] = m
    xs = extras(c, uid or 0, lemma)
    if xs:
        out['extras'] = xs
    if uid and uid > 0:
        im = image_marked(c, uid, lemma)
        if im:
            out['image_marked'] = im
        mk = marked_extras(c, uid, lemma)
        if mk:
            out['marked'] = mk
    return out


def word_image_file(size, name, c=None):
    """The file for /img/words/<size>/<word>.webp: on, a listed word, not taken down (c given); None otherwise."""
    if not images_on() or size not in IMG_SIZES or not isinstance(name, str) or not IMG_NAME.fullmatch(name):
        return None
    if name not in image_index() or _img_hidden(c, name):
        return None
    f = WORD_IMG_DIR / size / f'{name}.webp'
    return f if f.is_file() else None


def word_anim_svg(name, c=None, still=False):
    """The drawing for /img/words-anim/<word>.svg: on, a listed word, not taken down (c given); None otherwise. still:
    stopped on the drawing as it stands, the frame that tells the word (the list's small one)."""
    if not anim_on() or not isinstance(name, str) or not IMG_NAME.fullmatch(name) or _img_hidden(c, name):
        return None
    a = word_anim_index().get(name)
    if not a:
        return None
    return a[1].replace('</style>', '*{animation:none !important}</style>', 1) if still else a[1]


def flag_image(c, uid, data):
    """「这张图不合适」: the picture is not shown to this learner again (放回 in the word's details); the console counts the
    marks so a picture can be taken down for everyone. A note is optional (no name shown to the admins)."""
    if not images_on():
        return {'error': '接口不存在'}, 404
    norm, why = data.get('w'), data.get('why')
    norm = pic_name(norm) if isinstance(norm, str) else None  # the picture's name; a phrase as typed gives the same
    if not norm or not IMG_NAME.fullmatch(norm) or why not in IMG_WHY:
        return {'error': '参数不正确'}, 400
    if not shown_media(norm):
        return {'error': '这张图已经没有了'}, 404
    now = time.time()
    if c.execute('SELECT COUNT(*) FROM vocab_image_flags WHERE user_id=? AND created>=? AND norm<>?',
                 (uid, now - 86400, norm)).fetchone()[0] >= IMG_FLAG_DAY:
        return {'error': '今天标得太多了，明天再来吧'}, 429
    c.execute('INSERT INTO vocab_image_flags(user_id, norm, created, why, note) VALUES(?,?,?,?,?) '
              'ON CONFLICT(user_id, norm) DO UPDATE SET created=excluded.created, why=excluded.why, note=excluded.note',
              (uid, norm, now, why, _flag_note(data.get('note'))))
    c.commit()
    return {'ok': True}, 200


def unflag_image(c, uid, data):
    """放回: the learner's mark taken back (the row goes, note and all)."""
    norm = data.get('w')
    norm = pic_name(norm) if isinstance(norm, str) else None
    if not norm or not IMG_NAME.fullmatch(norm):
        return {'error': '参数不正确'}, 400
    c.execute('DELETE FROM vocab_image_flags WHERE user_id=? AND norm=?', (uid, norm))
    c.commit()
    return {'ok': True}, 200


def image_marked(c, uid, norm):
    """{w, v} when this learner marked the word's picture 「这张图不合适」, else None: the word's details offer 放回, which
    takes the mark away, even after the picture was taken down for everyone or left the index (v is '' then)."""
    if not images_on() or not pic_entry_of(norm):  # a norm that only folds onto another word's name: not its picture
        return None
    name = pic_name(norm)
    if not c.execute('SELECT 1 FROM vocab_image_flags WHERE user_id=? AND norm=?', (uid, name)).fetchone():
        return None
    m = shown_media(name)
    return {'w': name, 'v': m[0] if m else '', 'k': m[1] if m else 'img'}


def image_reports(c, since=None, limit=200):
    """The console's list (管理员): pictures learners marked, most learners first, with the reasons counted and the last 5
    notes (no names); taken-down ones included, so they can go back."""
    since = float(since or 0)
    rows = c.execute('SELECT norm, COUNT(DISTINCT user_id), MAX(created) FROM vocab_image_flags WHERE created>=? GROUP BY norm '
                     'ORDER BY COUNT(DISTINCT user_id) DESC, MAX(created) DESC LIMIT ?', (since, int(limit))).fetchall()
    hidden = {r[0]: r[1:] for r in c.execute('SELECT norm, why, by, at FROM vocab_image_hidden')}
    out = []
    for norm, users, last in rows:
        why = dict(c.execute('SELECT why, COUNT(*) FROM vocab_image_flags WHERE norm=? AND created>=? GROUP BY why', (norm, since)).fetchall())
        notes = [r[0] for r in c.execute("SELECT note FROM vocab_image_flags WHERE norm=? AND created>=? AND TRIM(note)<>'' "
                                         'ORDER BY created DESC LIMIT 5', (norm, since))]
        h = hidden.get(norm)
        m = shown_media(norm)
        out.append({'norm': norm, 'v': m[0] if m else '', 'kind': m[1] if m else '', 'users': users, 'last': last, 'why': why, 'notes': notes,
                    'hidden': bool(h), 'hidden_why': h[0] if h else '', 'meaning': (nx.dictionary().get(pic_entry(norm)) or {}).get('meaning', '')[:80]})
    return out


def image_take_down(c, norm, why, by):
    """下架 for everyone (the file stays; the index and the files are B7's). Returns False when already down."""
    if _img_hidden(c, norm):
        return False
    c.execute('INSERT INTO vocab_image_hidden(norm, why, by, at) VALUES(?,?,?,?)', (norm, str(why).strip()[:120], str(by)[:40], time.time()))
    c.commit()
    return True


def image_put_back(c, norm):
    n = c.execute('DELETE FROM vocab_image_hidden WHERE norm=?', (norm,)).rowcount
    c.commit()
    return bool(n)


# ---------- helpers ----------

def _day_start(now=None):
    d = datetime.datetime.fromtimestamp(now or time.time(), nx.TZ)
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def plan(c, uid):
    r = c.execute('SELECT * FROM next_vocab_plans WHERE user_id=?', (uid,)).fetchone()
    return dict(r) if r else None


def _retention(c, uid):
    p = plan(c, uid)
    return p['retention'] if p else 0.9


def recall_now(r, now=None):
    if r['state'] == 'new' or not r['stability'] or not r['last']:
        return None
    return fsrs.retrievability(r['stability'], ((now or time.time()) - r['last']) / fsrs.DAY)


def mode(r):
    """How to review this item now: recognise (see the word), recall (meaning + gapped sentence), spell (hear and type).
    Mistakes are reviewed in their own way: fix (rewrite the corrected phrase), question (answer again), sound (say it)."""
    if r['kind'] in ('fix', 'question', 'sound'):
        return r['kind']
    if r['kind'] != 'word':
        return 'cloze' if r['context'] and r['text'].lower() in r['context'].lower() else 'recall'
    s = r['stability'] or 0
    if r['state'] != 'review' or s < RECALL_FROM:
        return 'recognize'
    return 'spell' if s >= SPELL_FROM else 'recall'


def card_from(c, r, cache=None):
    """练习记录 (practice-history/api.md 第 4 节): the practice a mistake card came from, {id, label, title, at}, for the
    line 「来自 11月6日 · 口语情景：在咖啡店点单 ›」 on its back and in 错题本; None when it cannot be found or was deleted.
    B7's history_service.source_of finds the record (the rid in extra; an older card by pack, kind and the corrections
    of a record made just before it). Until that module is here, and if it fails, no line: a review never stops for it.
    cache: one dict for a page of cards (the pack titles looked up once)."""
    if c is None or r['source'] != 'mistake':
        return None
    try:
        hist = __import__('history_service')
    except ImportError:
        return None
    try:
        src = hist.source_of(c, r['user_id'], r, cache)
    except Exception:  # noqa: BLE001 - the card is shown without the line
        return None
    return {k: src[k] for k in ('id', 'label', 'title', 'at')} if src and src.get('id') else None


def new_context(r, again):
    """错题换语境再考 (内测版): from its second review on, a correction is asked with a new sentence on the same rule
    (extra.again, written at night): {kind: 'zh' (say it in English) | 'cloze' (fill the ___), prompt, answer}. None for
    the first review, with the switch off, or when what is stored cannot be asked: then the old sentence, as before."""
    if r['kind'] != 'fix' or not r['reps'] or not nx.phase1() or not isinstance(again, dict):
        return None
    kind, prompt, answer = again.get('kind'), again.get('prompt'), again.get('answer')
    if kind not in ('zh', 'cloze') or not all(isinstance(x, str) and x.strip() and len(x) <= 300 for x in (prompt, answer)):
        return None
    if kind == 'cloze' and len(re.findall(r'_{3,}', prompt)) != 1:  # one gap: there is one box to fill it
        return None
    return {'kind': kind, 'prompt': prompt.strip(), 'answer': answer.strip()}


_GLOSSES = {}  # pack: (when read, its own glosses by word: 本篇词汇, expressions, notes); kept GLOSS_KEEP seconds
GLOSS_KEEP = 600


def pack_glosses(c, pack):
    """{word or phrase, lower case: [its meanings]} from one text's own glosses, all written by AI (in an import too)."""
    if not pack or c is None:
        return {}
    now = time.time()
    hit = _GLOSSES.get(pack)
    g = hit[1] if hit and now - hit[0] < GLOSS_KEEP else None
    if g is None:
        g = {}
        row = c.execute('SELECT content FROM lab_packs WHERE id=?', (pack,)).fetchone()
        try:
            m = json.loads(row[0]) if row else {}
            for x in (m.get('vocabulary') or []) + (m.get('expressions') or []) + ((m.get('variant') or {}).get('notes') or []):
                t, mean = (x.get('term') or x.get('text') or '').strip().lower(), (x.get('meaning') or '').strip()
                if t and mean:
                    for k in {t, _base(t)}:  # the gloss may be on a form of the word (cancels → cancel)
                        g.setdefault(k, []).append(mean)
        except (ValueError, AttributeError, TypeError):
            g = {}
        if len(_GLOSSES) >= 512:
            _GLOSSES.clear()
        _GLOSSES[pack] = (now, g)
    return g


def meaning_ai(r, shown, c=None):
    """How much of the meaning shown for this card AI wrote, counted from its start: 0 none, else a number of characters
    (all of it, or just the text's gloss that a word saved from reading puts before the dictionary's senses).
    The dictionary's meaning (swapped in for a book word) is not AI's. AI's: a meaning saved marked so (查词's
    「让 AI 解释」, a text's gloss, AI feedback), a pattern kept from AI 讲解, a correction's reason, a pronunciation
    note the model wrote (the fixed sound tips are not), and, on a card saved before the mark was kept, a meaning that
    still starts with its text's own gloss for that word (one the learner changed since does not)."""
    meaning = (r['meaning'] or '').strip()
    if not meaning or shown != r['meaning']:
        return 0
    try:
        extra = json.loads(r['extra'] or '{}') if 'extra' in r.keys() else {}
        extra = extra if isinstance(extra, dict) else {}
    except (ValueError, TypeError):
        extra = {}
    whole = len(r['meaning'])
    if r['source'] == 'mistake':
        return whole if r['kind'] == 'fix' or (r['kind'] == 'sound' and (bool(r['context']) or bool(extra.get('ai_note')))) else 0
    flagged = bool(extra.get('ai_meaning'))
    if r['kind'] != 'word' and meaning.startswith('句型｜例：'):  # a pattern kept from AI 讲解, its example AI's
        return whole
    # a meaning that starts with its text's own gloss: that gloss is AI's; what follows a 「；」 is the dictionary's
    # (a word saved from reading), a note after 「｜」 the text's own
    g = pack_glosses(c, r['pack'])
    for name in {(r['text'] or '').strip().lower(), r['norm'] or ''} if g else ():
        for m in g.get(name, []):
            if meaning.startswith(m):
                rest = meaning[len(m):]
                return len(m) if rest.startswith(('；', ';')) and rest.strip('；; ') else whole
    return whole if flagged else 0


def _base(t):
    if ' ' in t:
        return t
    try:
        e = __import__('word_lookup').base_of(t)
    except Exception:  # noqa: BLE001 — a look-up failure only means no match
        return t
    return (e or {}).get('lemma') or t


def card_out(r, now=None, level=None, rich=False, c=None):
    out = {k: r[k] for k in ('id', 'text', 'meaning', 'context', 'pack', 'kind', 'created', 'due', 'reps', 'lapses', 'state',
                             'stability', 'difficulty', 'last', 'source', 'known')}
    rv = recall_now(r, now)
    out['recall'] = None if rv is None else round(rv, 3)
    out['mastered'] = bool(r['known'] or (r['stability'] or 0) >= MASTERED)
    if r['kind'] == 'word' and r['source'] in ('book', 'import'):
        entry = nx.dictionary().get(r['norm'])
        if entry and entry['meaning']:
            out['meaning'] = entry['meaning'][:300]
    held = r['kind'] == 'word' and nx.held_copy(r['norm'], out['meaning'])
    if held:  # 释义核对中 (nx.meanings_held): the dictionary's text for this word is not shown until checked
        out['meaning'], out['meaning_held'] = '', True
    n = meaning_ai(r, out['meaning'], c)
    out['meaning_ai'] = len(out['meaning'][:n].encode('utf-16-le')) // 2  # the page marks that part AI生成 (counted as a page counts)
    if r['kind'] == 'word' and not n and nx.dict_copy(r['norm'], out['meaning']):
        out['meaning_dict'] = True  # the dictionary's meaning: the card offers 「这条不对」 on it (释义准确率)
        nx.add_english(out, r['norm'])  # never substitute a dictionary gloss for a learner's note or AI explanation
    if r['kind'] in PIC_KINDS and not held:  # 单词插图: the back of the card and the word list's small picture (a phrase's too)
        out['image'] = word_image(c, r, out['meaning'])
        tr = tile_roots(r['norm'])
        if tr:
            out['tile_roots'] = tr  # the list's square of text (rowTile); left out while empty
    if rich:
        entry = nx.dictionary().get(r['norm']) if r['kind'] == 'word' else None
        out['phonetic'] = entry['phonetic'] if entry else ''
        out['mode'] = mode(r)
        # three: 简洁 shows the first two, 详细 all three (words-modes-plan.md)
        out['examples'] = examples(r['norm'], level or 'B1', 3, r['context']) if r['kind'] == 'word' else []
        if r['kind'] == 'word' and not out['examples']:
            out['examples'] = extra_examples(c, r['norm'])
        out['audio'] = word_audio(r['norm']) if r['kind'] == 'word' else {}
        out['roots'] = roots(r['norm']) if r['kind'] == 'word' else []
        # 详细 (words-modes-plan.md): what the back can add from data at hand, nothing of it on the front but tags and rank
        if r['kind'] == 'word':
            out['tags'] = list(entry['tags']) if entry else []
            out['collins'] = entry['collins'] if entry else 0
            out['rank'] = entry['rank'] if entry else 0
            out['confuse'] = __import__('word_links').group_of(r['norm'])[:1]
            # 常用搭配和近义词 (第 4 步, AI 生成): B7's checked rows, less those this learner marked 「这条不对」
            out['extras'] = extras(c, r['user_id'], r['norm'])
            more = word_more(r['norm'])  # 词根 · 搭配 · 反义词 (the 内测版): the back of the card and the word's details
            if more:
                out['more'] = more
        if r['source'] == 'mistake':
            out['extra'] = json.loads(r['extra'] or '{}') if 'extra' in r.keys() else {}
            fresh = new_context(r, out['extra'].pop('again', None))
            if fresh:
                out['again'] = fresh
            src = card_from(c, r)
            if src:
                out['from'] = src
            norm = r['norm'] or ''
            if r['kind'] == 'question' and norm.startswith('q:') and c is not None:
                out['passage'] = nx.excerpt(c, r['pack'], out['extra'].get('evidence') or r['meaning'] or '')
                now = reading_question_now(c, norm, out['extra'], r['text'])
                if now:  # its wrong options were reworded since (5.11): the card shows today's, and says the question changed
                    out['extra'].update(options=now['options'], rev=now.get('rev', 1)); out['updated'] = True
            elif r['kind'] == 'question' and norm.startswith('xq:') and out['extra'].get('passage'):
                out['passage'] = out['extra']['passage']  # 题型专练 (exam_sprint._mistake): its part of the text, kept on the card
            elif r['kind'] == 'question' and norm.startswith('wq:'):
                # starting with the question after the one that was missed, so review never repeats the miss first
                out['variant'] = __import__('word_links').variant(norm[3:], out['extra'].get('item', -1) + 1 + (r['reps'] or 0))
            elif r['kind'] == 'question' and norm.startswith('gq:') and c is not None and r['node']:
                out['variant'] = __import__('grammar_bank').variant(c, r['node'], int(norm[3:]) if norm[3:].isdigit() else -1, r['reps'] or 0,
                                                                        r['user_id'] if 'user_id' in r.keys() else None, r['last'])
            out['skill'] = r['skill'] if 'skill' in r.keys() else None
            node = r['node'] if 'node' in r.keys() else None
            out['node'] = {'id': node, 'title': nx.nodes_meta(c).get(node, {}).get('title', node)} if node and c is not None else None
            if r['kind'] == 'sound':
                out['audio'] = word_audio(r['norm'][6:]) if r['norm'].startswith('sound:') else {}
    return out


def _level(c, uid):
    return (nx.profile(c, uid) or {}).get('level') or 'B1'


# ---------- daily queue ----------

def _coming(book, have, skip):
    """The book's words the learner does not have yet, in the book's order."""
    return [(rank, w) for rank, w in book_words()[book] if w not in have and not (skip and rank <= skip)]


def _verb_form(w, d):
    """A headword that looks like a verb's -ing or -ed form (saying, competing): in a text it is usually the verb, with
    another meaning than the card's, so it is not taken early."""
    for end in ('ing', 'ed'):
        stem = w[:-len(end)]
        if w.endswith(end) and len(stem) > 1:
            if stem in d or stem + 'e' in d or (len(stem) > 2 and stem[-1] == stem[-2] and stem[:-1] in d):
                return True
    return False


def _read_today_first(c, uid, ahead, need):
    """The coming words with those in today's recommended texts first (today's text, then the next two), so a new word
    is met in reading the same day; the rest keep the book's order. Only the next TEXT_REACH words are looked at, so
    the book's order still holds on the whole."""
    try:
        texts = nx.home(c, uid, picks_only=True)
        idx = examples_index()[0]
    except Exception:  # noqa: BLE001 - the day's words never depend on the recommendations working
        return ahead
    place = {pid: k for k, pid in enumerate(texts)}
    d = nx.dictionary()

    def first_text(item):
        w = item[1]
        if _verb_form(w, d):
            return len(place)
        # only where the text writes it small: "Mrs Carter" is not the word cart, "Lena Brooks" not brook
        return min((place[pid] for pid, _, form in idx.get(w, ()) if pid in place and form[:1].islower()), default=len(place))
    reach = max(TEXT_REACH, need)
    return sorted(ahead[:reach], key=first_text) + ahead[reach:]  # a stable sort: book order within each text


def introduce(c, uid, now=None):
    """Top up today's new words from the learner's word book, without piling up unstudied ones."""
    p = plan(c, uid)
    if not p or p['book'] not in book_words():
        return 0
    now = now or time.time()
    today_new = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND source='book' AND created>=?", (uid, _day_start(now))).fetchone()[0]
    waiting = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND source='book' AND state='new' AND known=0", (uid,)).fetchone()[0]
    need = min(p['daily_new'] - today_new, p['daily_new'] - waiting)
    if need <= 0:
        return 0
    # Reviews piled up (a break, too many new words a day): no new words today, so the day stays doable; the word page
    # says why. Once held back, the rest of the day stays without them, even after the reviews are done.
    day = nx._day(now)
    if p.get('paused_on') == day:
        return 0
    if _reviews_due(c, uid, now) > p['daily_new'] * PAUSE_OVER:
        c.execute('UPDATE next_vocab_plans SET paused_on=? WHERE user_id=?', (day, uid))
        c.commit()
        return 0
    cap = word_cap(c, uid, now, p)
    if cap is not None:  # only as many as fit in the time the reviews leave today; none while catching up
        need = min(need, share(c, uid, now, cap, p)['new_room'])
        if need <= 0:
            return 0
    have = {r[0] for r in c.execute('SELECT norm FROM next_cards WHERE user_id=?', (uid,))}
    d = nx.dictionary()
    skip = _skip_below(p['book'], p.get('skip_rank'))
    # Two requests at once (今日 open twice, the app and the page): both read `have` before either wrote. OR IGNORE
    # lets the second pass over a word the first just added (b38, 2026-11-25: a 500 on UNIQUE(user_id, norm)), and such
    # a word still counts toward today's, so the second does not go on to add a second day's worth.
    added = tried = 0
    for rank, w in _read_today_first(c, uid, _coming(p['book'], have, skip), need):
        e = d[w]
        added += c.execute('INSERT OR IGNORE INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,source,rank) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                           (uid, e['word'], w, e['meaning'][:300], '', None, 'word', now, now, 'new', 'book', rank)).rowcount
        tried += 1
        if tried >= need:
            break
    c.commit()
    return added


TAG_BOOKS = ('zk', 'gk', 'cet4', 'cet6', 'ky', 'tem4', 'tem8', 'ielts', 'toefl', 'gre')  # the 详细 front's exam tags (60-review.js TAGS)


def _goal_tag(c, uid):
    """The exam the learner studies for, as a tag: the plan's book when it is an exam's (考试词书 first), else the exam in
    the profile (考试冲刺); None without one."""
    p = plan(c, uid)
    if p and p.get('book') in TAG_BOOKS:
        return p['book']
    exam = (nx.profile(c, uid) or {}).get('exam')
    book = (__import__('exam_service').EXAMS.get(exam) or {}).get('book') if exam else None
    return book if book in TAG_BOOKS else None


def _goal_first(c, uid, items):
    """A2 5.6 (0039): the 详细 front shows the first three exam tags of a word, so the learner's own exam could fall off
    (dairy: 四级 · 六级 · 考研, its 雅思 fifth). Theirs goes first; 专四 and 专八 are not ECDICT tags, so a word of those
    books gets the tag from the book itself."""
    goal = _goal_tag(c, uid)
    if not goal:
        return items
    inbook = None
    for it in items:
        tags = it.get('tags')
        if tags is None or it.get('kind') != 'word':
            continue
        if goal in tags:
            it['tags'] = [goal] + [t for t in tags if t != goal]
        elif goal in ('tem4', 'tem8'):
            if inbook is None:
                inbook = {w for _, w in book_words().get(goal, ())}
            if (it.get('text') or '').lower() in inbook:
                it['tags'] = [goal] + list(tags)
    return items


def _given(c, uid, cards):
    """The round's cards, its grammar retry questions noted as given out (event_service.issue, the 内测版)."""
    gb = __import__('grammar_bank')
    __import__('event_service').issue(c, uid, 'review-retry', [gb.keys(x['variant']['id']) for x in cards
                                                               if x.get('variant') and x['variant'].get('kind') != 'word'])  # 'word': word_links.variant
    return cards


def queue(c, uid, limit=BATCH, more=False, part='words'):
    """Today's session: items most at risk of being forgotten first, then ones still in learning steps, then new words.
    Under a cap (word_cap), only today's share; more=True (继续复习, 再学 10 个): everything due, as before r28.
    part='other': 其他复习 (练习 → 复习): mistakes, sentences and patterns, everything due, no cap and no new words."""
    now = time.time()
    if __import__('experiments').running(PIC_HOLDOUT):  # 有图 / 无图对照: its group row (one group), written here, not in a rating
        __import__('experiments').arm(c, uid, PIC_HOLDOUT, now)
    if part == 'other':
        rows = c.execute('SELECT * FROM next_cards WHERE user_id=? AND known=0 AND ' + OTHER + ' AND ' + DUE_TODAY, (uid, _day_start(now) + fsrs.DAY, now)).fetchall()
        reviews = sorted((r for r in rows if r['state'] == 'review'), key=lambda r: recall_now(r, now) or 0)
        rest = sorted((r for r in rows if r['state'] != 'review'), key=lambda r: r['due'])
        level = _level(c, uid)
        __import__('card_evidence').issued(c, uid, (reviews + rest)[:limit], mode, now)  # G1 batch 3: the round given (内测版)
        return {'items': _given(c, uid, [card_out(r, now, level, rich=True, c=c) for r in (reviews + rest)[:limit]]), **other_view(c, uid, now), 'more': bool(more),
                'veteran': _veteran(c, uid), 'part': 'other'}
    introduce(c, uid, now)
    rows = c.execute('SELECT * FROM next_cards WHERE user_id=? AND known=0 AND ' + WORDS + ' AND ' + DUE_TODAY, (uid, _day_start(now) + fsrs.DAY, now)).fetchall()
    reviews = sorted((r for r in rows if r['state'] == 'review'), key=lambda r: recall_now(r, now) or 0)
    steps = sorted((r for r in rows if r['state'] in ('learning', 'relearning')), key=lambda r: r['due'])
    new = sorted((r for r in rows if r['state'] == 'new'), key=lambda r: (r['source'] == 'book', r['rank'] or 0, r['created']))
    level = _level(c, uid)
    cap = None if more else word_cap(c, uid, now)
    if cap is None:
        picked = (reviews + steps + new)[:limit]
        __import__('card_evidence').issued(c, uid, picked, mode, now)
        return {'items': _given(c, uid, _goal_first(c, uid, [card_out(r, now, level, rich=True, c=c) for r in picked])), **counts(c, uid, now), 'more': bool(more), 'veteran': _veteran(c, uid)}
    n = counts(c, uid, now, cap)
    picked = ((reviews + steps)[:n['due']] + new[:n['new']])[:limit]
    __import__('card_evidence').issued(c, uid, picked, mode, now)
    return {'items': _given(c, uid, _goal_first(c, uid, [card_out(r, now, level, rich=True, c=c) for r in picked])), **n, 'more': False, 'veteran': _veteran(c, uid)}


KNOW_MOVED = datetime.datetime(2026, 11, 26, tzinfo=nx.TZ).timestamp()  # 「认识」 moved to the right (60-review.js)


def _veteran(c, uid):
    """Reviewed before 「认识」 moved to the right: the review page says so once."""
    return bool(c.execute('SELECT 1 FROM next_reviews WHERE user_id=? AND created<? LIMIT 1', (uid, KNOW_MOVED)).fetchone())


# Due today: a review card from midnight on (a card reviewed last night is not due again only this evening, so a plan
# done in the morning stays done); a card in its learning steps (minutes apart) and a new word from the moment they are.
DUE_TODAY = "((state='review' AND due<?) OR (state!='review' AND due<=?))"

# 单词 and 其他复习 (the owner, 2026-11-25: 「单词复习不要和其他的东西混在一起」; review-split-plan.md): a word or a
# phrase, from a word book, a list or saved while reading, is 单词; a mistake (理解、语法、辨析、改错、发音), a saved
# sentence or a sentence pattern is 其他复习, reviewed from 练习 → 复习. One table, one forgetting curve, two queues.
# A line kept from 「这句话用英语怎么说」 (kind 'unit', say_service) is in neither: it has questions and a page of its own.
_NOT_WORDS = "(COALESCE(source,'')='mistake' OR kind NOT IN ('word','phrase') OR meaning LIKE '句型｜例：%')"
OTHER = "(kind!='unit' AND " + _NOT_WORDS + ')'
ONE_A_LINE = "NOT (kind='unit' AND norm LIKE 'u:recall:%')"  # it has a row for each ability: where things are counted or listed, once
WORDS = 'NOT ' + _NOT_WORDS
OTHER_SECONDS = 25  # a mistake or a pattern takes longer than a word, until this learner's own pace is known


def part_sql(part):
    return OTHER if part == 'other' else WORDS


def is_other(r):
    return r['kind'] != 'unit' and ((r['source'] or '') == 'mistake' or r['kind'] not in ('word', 'phrase') or (r['meaning'] or '').startswith('句型｜例：'))


def _reviews_due(c, uid, now, part='words'):
    return c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND known=0 AND state!='new' AND " + part_sql(part) + ' AND ' + DUE_TODAY,
                     (uid, _day_start(now) + fsrs.DAY, now)).fetchone()[0]


def answer_seconds(c, uid, now=None, part='words'):
    """This learner's own seconds per answer, words or 其他复习 apart: the mean of their last 300 answers in 30 days
    (an answer over a minute is someone who looked away, and is left out); ANSWER_SECONDS (OTHER_SECONDS) until 30."""
    now = now or time.time()
    ms = [r[0] for r in c.execute('SELECT ms FROM next_reviews WHERE user_id=? AND created>? AND ms BETWEEN 1000 AND 60000 AND ' + CARD_REVIEW + ' '
                                  'AND card ' + _card_in(part) + ' '
                                  'ORDER BY created DESC LIMIT 300', (uid, now - 30 * fsrs.DAY, uid))]
    return round(sum(ms) / len(ms) / 1000, 1) if len(ms) >= 30 else (OTHER_SECONDS if part == 'other' else ANSWER_SECONDS)


def _card_in(part):
    """next_reviews.card of a part: 其他复习's cards, or anything else (a word, or a card since deleted: card=-id)."""
    return ('IN' if part == 'other' else 'NOT IN') + ' (SELECT id FROM next_cards WHERE user_id=? AND ' + OTHER + ')'


def _answers_today(c, uid, now, part='words'):
    return c.execute('SELECT COUNT(*) FROM next_reviews WHERE user_id=? AND created>=? AND ' + CARD_REVIEW + ' AND card ' + _card_in(part),
                     (uid, _day_start(now), uid)).fetchone()[0]


def other_view(c, uid, now=None):
    """其他复习's counts in the shape the review page reads for words (due, new …), new always 0."""
    o = other_counts(c, uid, now)
    return {'due': o['due'], 'new': 0, 'done_today': o['done_today'], 'minutes': o['minutes'], 'new_paused': False, 'batch': BATCH,
            'later': 0, 'catch_up': None, 'cap': None}


def counts_for(c, uid, r, now=None):
    """After answering (or taking back) card r: the counts of its own queue."""
    return other_view(c, uid, now) if is_other(r) else counts(c, uid, now)


def other_counts(c, uid, now=None):
    """其他复习 today (练习 → 复习, 今日's 「还有时间的话」): mistakes, sentences and patterns due, new ones (a mistake
    is due the moment it is made) included; minutes at this learner's pace for them."""
    now = now or time.time()
    due = c.execute('SELECT COUNT(*) FROM next_cards WHERE user_id=? AND known=0 AND ' + OTHER + ' AND ' + DUE_TODAY,
                    (uid, _day_start(now) + fsrs.DAY, now)).fetchone()[0]
    mistakes = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND known=0 AND COALESCE(source,'')='mistake' AND " + DUE_TODAY,
                         (uid, _day_start(now) + fsrs.DAY, now)).fetchone()[0]  # 错题本's own count (the patterns are 其他 too)
    return {'due': due, 'mistakes': mistakes, 'minutes': max(1, round(due * answer_seconds(c, uid, now, 'other') / 60)) if due else 0,
            'done_today': _answers_today(c, uid, now, 'other')}


def minutes_for(reviews, new, seconds):
    """Minutes for a day of words: the answers it takes (a review about 1.2, a new word about 3) at this pace."""
    return max(1, round((reviews * ANSWERS_PER_REVIEW + new * ANSWERS_PER_NEW) * seconds / 60))


def counts(c, uid, now=None, cap=None):
    """Today's words: reviews due, new words, minutes. With cap (minutes; r28: 今日's 单词 step passes
    time_budget.budget(…)['words']): today's share only, what is left of it (due, new, minutes), and beyond it later
    (reviews that wait for the coming days) and catch_up ({left, days} after a break, else None). The cap used is the
    plan's own 单词每天 when the learner set one, and at least what an exam date needs (word_cap)."""
    now = now or time.time()
    p = plan(c, uid)
    done = _answers_today(c, uid, now)
    paused = bool(p and p.get('paused_on') == nx._day(now))
    if cap is not None:
        cap = word_cap(c, uid, now, p, default=cap)
    if cap is not None and p:
        s = share(c, uid, now, cap, p)
        return {'due': s['due'], 'new': s['new'], 'done_today': done, 'minutes': s['minutes'], 'new_paused': paused, 'batch': BATCH,
                'later': s['later'], 'catch_up': s['catch_up'], 'cap': cap}
    due = _reviews_due(c, uid, now)
    new = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND known=0 AND state='new' AND " + WORDS + " AND due<=?", (uid, now)).fetchone()[0]
    return {'due': due, 'new': new, 'done_today': done, 'minutes': minutes_for(due, new, answer_seconds(c, uid, now)),
            'new_paused': paused, 'batch': BATCH, 'later': 0, 'catch_up': None, 'cap': None}


# ---------- a day of words in minutes (r28 section 3) ----------

def _per_new(retention):
    """Answers a day each daily new word costs a month in: its own first steps and its share of the reviews."""
    return ANSWERS_PER_NEW + MONTH_REVIEWS_PER_NEW.get(retention, 6) * ANSWERS_PER_REVIEW


def word_cap(c, uid, now=None, p=None, default=None):
    """Minutes a day for words, or None (no cap: everything due, as before r28). The plan's own 单词每天 when set; else
    default (the caller's budget) or the day's plan budget (time_budget, r28 section 1) for the learner's daily minutes;
    at least what an exam date needs (exam_minutes)."""
    p = p if p is not None else plan(c, uid)
    if not p:
        return None
    cap = p.get('word_minutes') or default
    if not cap:
        try:
            import time_budget
        except ImportError:  # the day's plan does not budget its steps yet (before 语流 08's time-box)
            return None
        prof = nx.profile(c, uid) or {}
        if not prof.get('minutes'):
            return None
        cap = time_budget.budget(prof['minutes'], exam=prof.get('goal') == 'exam')['words']
    return max(int(cap), exam_minutes(c, uid, p, now))


def exam_minutes(c, uid, p, now=None):
    """Minutes a day the words need to finish the exam's book in time (考试冲刺: need new words a day), or 0. A need
    past what a day can hold (more than EASY_MAX new words: the sprint page says so and suggests EASY_MAX) counts as
    EASY_MAX: a few weeks before the exam with most of the book left asked for hundreds of minutes a day (单词每天 475
    分钟, B9's audit 2026-11-26)."""
    try:
        es = __import__('exam_sprint')
        cd = es.countdown(c, uid, now)
    except Exception:  # noqa: BLE001 - no exam, no date: no floor
        return 0
    if not cd or not cd.get('need') or cd.get('plan_book') != cd.get('book'):
        return 0
    return math.ceil(min(cd['need'], es.EASY_MAX) * _per_new(p['retention']) * answer_seconds(c, uid, now) / 60)


def fit_new(cap, retention, seconds):
    """New words a day that a cap of minutes keeps up with, a month in (their reviews included); at least 1."""
    return max(1, int(cap * 60 / seconds // _per_new(retention)))


def share(c, uid, now, cap, p=None):
    """Today's share of the words under a cap of minutes: the reviews most at risk first, then new words, as many as
    the time allows (answers: a review about 1.2, a new word about 3, at this learner's pace). What was answered today
    counts against the cap, so the share shrinks as the learner goes and is used up at the cap.
    {due, new: what is left of the share; minutes; later: reviews beyond it; new_room: new words that would still fit
    (introduce); catch_up: {left, days} while catching up after a break, else None}."""
    p = p if p is not None else plan(c, uid)
    sec = answer_seconds(c, uid, now)
    answers = _answers_today(c, uid, now)
    due = _reviews_due(c, uid, now)
    waiting = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND known=0 AND state='new' AND " + WORDS + " AND due<=?", (uid, now)).fetchone()[0]
    budget = cap * 60 / sec
    back = _catch_up(c, uid, p, now, due, budget)
    if back:
        budget = max(budget, back['cards'] * ANSWERS_PER_REVIEW)
    left = max(0.0, budget - answers)
    reviews = min(due, int(left // ANSWERS_PER_REVIEW + 1e-9))
    room = int((left - reviews * ANSWERS_PER_REVIEW) // ANSWERS_PER_NEW + 1e-9)
    new = 0 if back else min(waiting, room)
    later = due - reviews
    catch = None
    if back:
        catch = {'left': due, 'days': (1 if reviews else 0) + math.ceil(later / back['per_day'])}
    return {'due': reviews, 'new': new, 'minutes': minutes_for(reviews, new, sec) if reviews + new else 0, 'later': later,
            'new_room': 0 if back else max(0, room - new), 'catch_up': catch}


def _catch_up(c, uid, p, now, due, budget):
    """After a break (BACK_DAYS days in a row without a review) with more due than a day's cap holds: the first day the BATCH
    most at risk, then the rest over SPREAD_DAYS days, no new words meanwhile. Kept in the plan (catch_up) from the
    first day; over once a day's cap holds what is due (or after SPREAD_DAYS + 2 days). None when not catching up."""
    if not p:
        return None
    day = nx._day(now)
    try:
        st = json.loads(p.get('catch_up') or 'null')
    except ValueError:
        st = None
    holds = int(budget // ANSWERS_PER_REVIEW + 1e-9)
    if not st:
        last = c.execute('SELECT MAX(created) FROM next_reviews WHERE user_id=? AND created<? AND ' + CARD_REVIEW, (uid, _day_start(now))).fetchone()[0]
        # BACK_DAYS whole days without a review in between: the last one 4 days before today or earlier, as 今日's
        # 回来那天 (r28 section 2, 语流 08) counts the days without study (a day is 23-25 hours around a clock change)
        if not last or due <= holds or (_day_start(now) - _day_start(last)) / fsrs.DAY < BACK_DAYS + 0.5:
            return None
        st = {'day': day, 'total': due}
        c.execute('UPDATE next_vocab_plans SET catch_up=? WHERE user_id=?', (json.dumps(st), uid))
        c.commit()
        p['catch_up'] = json.dumps(st)
    k = (datetime.date.fromisoformat(day) - datetime.date.fromisoformat(st['day'])).days
    per_day = max(1, holds, math.ceil(max(0, st['total'] - BATCH) / SPREAD_DAYS))
    if (k > 0 and due <= holds) or k > SPREAD_DAYS + 1 or due == 0:
        c.execute('UPDATE next_vocab_plans SET catch_up=NULL WHERE user_id=?', (uid,))
        c.commit()
        p['catch_up'] = None
        return None
    return {'cards': max(holds, BATCH if k == 0 else per_day), 'per_day': per_day}


def next_book(c, uid, book):
    """The book that follows a finished one (NEXT_BOOK; 雅思 after 六级 for a learner going abroad), or None."""
    if (nx.profile(c, uid) or {}).get('goal') == 'abroad' and book in ABROAD_NEXT:
        return ABROAD_NEXT[book]
    nxt = NEXT_BOOK.get(book)
    return nxt if nxt in book_words() else None


def _rating_fingerprint(card, data):
    payload = [card, data.get('rating'), data.get('at'), data.get('mode'), data.get('ms')]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _valid_review_id(op):
    return isinstance(op, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', op)


def rate(c, uid, data):
    rating = data.get('rating')
    if not isinstance(rating, str) or rating not in fsrs.GRADES:
        return {'error': '评分不正确'}, 400
    op = data.get('operation_id')
    if 'operation_id' in data and not _valid_review_id(op):
        return {'error': '评分标识不正确'}, 400
    try:
        card = int(data.get('id'))
    except (TypeError, ValueError, OverflowError):
        return {'error': '记录不存在'}, 404
    if not 0 < card < 2 ** 63:
        return {'error': '记录不存在'}, 404
    if op:
        fingerprint = _rating_fingerprint(card, data)
    # Lock before reading the schedule or looking for a receipt. Two tabs may flush the same answer.
    with c:
        if not c.in_transaction:
            c.execute('BEGIN IMMEDIATE')
        replay = c.execute('SELECT fingerprint, outcome FROM next_review_operations WHERE user_id=? AND operation_id=?',
                           (uid, op)).fetchone() if op else None
        if replay and replay['fingerprint'] != fingerprint:
            return {'error': '评分标识已用于其他作答'}, 409
        r = c.execute("SELECT * FROM next_cards WHERE id=? AND user_id=? AND kind!='unit'", (card, uid)).fetchone()  # a kept line is judged by the server (say_service)
        if not r:
            return ({'ok': True, 'replayed': True}, 200) if replay else ({'error': '记录不存在'}, 404)
        # A queue written by a page older than 2026-12-12 has no operation_id. Its answer carries the time it was given
        # (at), and the same answer sent again after a lost reply has the same time: the review booked then is this one
        # (A2 2026-12-15: it was booked twice). Two different answers to one card never share a time to the second.
        at = data.get('at')
        if not op and not replay and isinstance(at, (int, float)) and not isinstance(at, bool) and \
                c.execute('SELECT 1 FROM next_reviews WHERE user_id=? AND card=? AND created=? LIMIT 1', (uid, card, float(at))).fetchone():
            replay = {'outcome': None}
        if replay:
            r2, outcome = r, replay['outcome']
        else:
            r2, outcome = _apply_rating(c, uid, data, r)
            if op:
                c.execute('INSERT INTO next_review_operations(user_id,operation_id,fingerprint,outcome) VALUES(?,?,?,?)',
                          (uid, op, fingerprint, outcome))
    # The schedule uses the time of the answer. Counts and recall on screen belong to the day of sync.
    now = time.time()
    out = card_out(r2, now, c=c)
    if not replay and out.get('meaning_dict'):
        __import__('word_lookup').count(c, 'shown-card')
    return {'card': out, 'outcome': outcome, 'replayed': bool(replay), **counts_for(c, uid, r2, now)}, 200


def _apply_rating(c, uid, data, r):
    rating = data['rating']
    now = time.time()
    # 单词一根线 7.1 第 6、7 条: an answer on the cards is the stronger evidence — a scoring from a listening text or a
    # dialogue today is taken back first (an offline answer synced late included), then this answer is applied
    if _has_table(c, 'next_meets') and c.execute('SELECT 1 FROM next_meets WHERE user_id=? AND card=? AND counted=1 AND at>=? LIMIT 1',
                                                  (uid, r['id'], _day_start(now))).fetchone():
        _take_back(c, uid, r['id'], _day_start(now))
        r = c.execute('SELECT * FROM next_cards WHERE id=?', (r['id'],)).fetchone()
    # reviews done offline are synced later with the time they happened (补交): the same window as listening reports and
    # a listening step (relisten_service.LATE_DAYS, 7 days; a phone clock up to AHEAD fast is now). FSRS needs the real
    # gap since the last review: booked at arrival, a five-day-old 「认识」 would read as five days more remembered than
    # it was, and the next interval would come out too long; booked at its time, the card is where it would be had the
    # page been online (due already if that time has passed). Its day is the day it was answered (progress_service
    # study days), as a listening report's. Older, ahead of the clock, or older than the card's last review (another
    # device answered it since): booked now — the answer still counts and the card moves on, only its time is not trusted.
    # The page says when it sent the rating too (sent, by the same clock), so a phone a day slow or fast books it right
    # (next_service._answered_at, as 理解题). Not for one without an operation_id (a page from before 2026-12-12): sent
    # twice, it is known by its time (rate), which must come out the same.
    when, late = nx._answered_at(data if data.get('operation_id') else {'at': data.get('at')})
    if when >= (r['last'] or 0):
        now = when  # late: not its own time, the time it came
    else:
        late = when < now - 60
    m = data.get('mode') if data.get('mode') in ('recognize', 'recall', 'spell', 'cloze') else None
    ms = data.get('ms') if isinstance(data.get('ms'), int) and 0 <= data.get('ms') < 3600000 else None
    elapsed = (now - r['last']) / fsrs.DAY if r['last'] else None
    n = fsrs.review(dict(r), rating, now, _retention(c, uid))
    known, outcome = r['known'], _lifecycle(c, uid, r, rating, n, now)
    if outcome in ('passed', 'reread'):
        known = 1  # done with: it leaves the review queue (the same mistake made again brings it back)
    c.execute('UPDATE next_cards SET state=?, step=?, stability=?, difficulty=?, last=?, due=?, lapses=?, interval=?, reps=reps+1, known=? WHERE id=?',
              (n['state'], n['step'], n['stability'], n['difficulty'], n['last'], n['due'], n['lapses'], n['interval'], known, r['id']))
    # 有图 / 无图对照 (隐私和数据「效果对比」: kept only for who takes part): what the back showed (the page's word: 1 a
    # picture, 0 none; older pages say nothing) and whether this pair was left out (a word with a picture)
    pic = held = claim = view = None
    if r['kind'] in PIC_KINDS and __import__('experiments').taking_part(c, uid, PIC_HOLDOUT):
        pic = data.get('pic') if data.get('pic') in (0, 1) and not isinstance(data.get('pic'), bool) else None
        held = pic_pair(c, uid, r['norm']) if shown_media(r['norm']) else None
        claim = data.get('claim') if data.get('claim') in CLAIMS and m != 'spell' else None  # before turning the card
        view = data.get('view') if data.get('view') in VIEWS else None
    rid = c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode,ms,elapsed,stability,pic,pic_held,claim,view) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (uid, r['id'], rating, now, m, ms, elapsed, n['stability'], pic, held, claim, view)).lastrowid
    __import__('card_evidence').answered(c, uid, r, data, rating, now, rid, mode(r), late=late)  # G1 batch 3 (内测版)
    after = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (r['id'], uid)).fetchone()
    prior = {k: r[k] for k in UNDO_FIELDS}
    prior['operation_id'] = data.get('operation_id')
    prior['after'] = {k: after[k] for k in UNDO_FIELDS}
    c.execute('INSERT OR REPLACE INTO next_undo VALUES(?,?,?,?,?)', (uid, r['id'], rid, json.dumps(prior), time.time()))
    return after, outcome


UNDO_FIELDS = ('state', 'step', 'stability', 'difficulty', 'last', 'due', 'lapses', 'interval', 'reps', 'known')
UNDO_SECONDS = 600


def undo(c, uid, data):
    """Take back the learner's latest rating (a slip of the finger): the card as it was, that review gone. Only the
    latest, only within ten minutes, only for the card named."""
    pending = data.get('cancel_pending') is True
    op = data.get('operation_id')
    # A superseded pending undo is final. The outbox retries 409, but drops 422 with a notice.
    stale = {'error': '这一张已经不能撤销了'}, 422 if pending else 409
    try:
        card = int(data.get('id') or 0)
    except (TypeError, ValueError, OverflowError):
        return stale
    with c:
        if not c.in_transaction:
            c.execute('BEGIN IMMEDIATE')
        if pending:
            # Another tab may already have read the queued rating. Whichever request acquires the
            # write lock first, the cancellation must survive a lost response or a later flush.
            if not _valid_review_id(op) or not 0 < card < 2 ** 63 or data.get('rating') not in ('again', 'hard', 'good', 'easy'):
                return stale
            fp = _rating_fingerprint(card, data)
            receipt = c.execute('SELECT fingerprint, outcome FROM next_review_operations WHERE user_id=? AND operation_id=?',
                                (uid, op)).fetchone()
            if not receipt:
                if not c.execute('SELECT 1 FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone():
                    return stale
                c.execute("INSERT INTO next_review_operations(user_id,operation_id,fingerprint,outcome) VALUES(?,?,?,'cancelled')",
                          (uid, op, fp))
                return {'cancelled': True}, 200
            if receipt['fingerprint'] != fp:
                return stale
            if receipt['outcome'] == 'cancelled':
                return {'cancelled': True}, 200
        u = c.execute('SELECT * FROM next_undo WHERE user_id=?', (uid,)).fetchone()
        now = time.time()
        if not pending and _valid_review_id(op):
            # The same undo sent again after a lost reply: it was done under this number, and nothing is written now (the
            # first answer's card and review are gone, the evidence taken back, the showing counted back once). The card is
            # as it is: a card rated again since (another number) keeps its new rating. A page that sends the rating too
            # (the queued undo does) must send the one this number was given; the page's plain undo carries the card only.
            # 2026-12-15, Q1: the second try said it could no longer be undone.
            done = c.execute("SELECT fingerprint FROM next_review_operations WHERE user_id=? AND operation_id=? AND outcome='cancelled'",
                             (uid, op)).fetchone()
            again = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone()
            if done and again and (data.get('rating') is None or done['fingerprint'] == _rating_fingerprint(card, data)) \
                    and (not u or u['card'] != card or json.loads(u['prior']).get('operation_id') != op):
                return {'card': card_out(again, now, c=c), **counts_for(c, uid, again, now)}, 200
        if not u or u['card'] != card or now - u['created'] > UNDO_SECONDS:
            return stale
        prior = json.loads(u['prior'])
        # Pre-upgrade snapshots lack the post-rating state. Fail closed rather than restore over another review.
        current = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone()
        if (not current or prior.get('operation_id') != data.get('operation_id')
                or prior.get('after') != {k: current[k] for k in UNDO_FIELDS}):
            return stale
        if not c.execute('DELETE FROM next_reviews WHERE id=? AND user_id=? AND card=?', (u['review'], uid, card)).rowcount:
            return stale
        __import__('card_evidence').taken_back(c, uid, card, prior.get('operation_id'), u['review'])  # its evidence row too
        c.execute('UPDATE next_cards SET ' + ', '.join(f'{k}=?' for k in UNDO_FIELDS) + ' WHERE id=? AND user_id=?',
                  (*[prior[k] for k in UNDO_FIELDS], card, uid))
        c.execute('DELETE FROM next_undo WHERE user_id=?', (uid,))
        if op:
            c.execute("UPDATE next_review_operations SET outcome='cancelled' WHERE user_id=? AND operation_id=?", (uid, op))
        r3 = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone()
    out = card_out(r3, now, c=c)
    if out.get('meaning_dict'):  # the rating taken back: its showing too
        __import__('word_lookup').count(c, 'shown-card', n=-1)
    return {'card': out, **counts_for(c, uid, r3, now)}, 200


MISSES_A_DAY = 2  # a card missed this many times today waits for tomorrow: a review session always ends


def _lifecycle(c, uid, r, rating, n, now):
    """Each kind of item has its own way out, so nothing goes round in circles (changes n in place).

    - any card: missed a second time today -> tomorrow, not again in a few minutes;
    - a reading question got wrong: redone once with its passage; right -> passed (it leaves the queue); wrong
      again -> put down with a pointer back to the text (re-reading helps, drilling the same question does not);
    - a grammar question got wrong: reviewed on a different question of the same point each time; two right in
      a row -> passed (the point's own spaced re-checks take over).
    Returns what happened: None, 'tomorrow', 'later', 'passed', 'reread' or 'once-more'."""
    norm = r['norm'] or ''
    misses = c.execute("SELECT COUNT(*) FROM next_reviews WHERE user_id=? AND card=? AND rating='again' AND created>=?",
                       (uid, r['id'], _day_start(now))).fetchone()[0] + (rating == 'again')
    if r['source'] == 'mistake' and r['kind'] == 'question' and norm.startswith(('q:', 'xq:')):  # xq: 题型专练's items
        if rating != 'again':
            return 'passed'
        if c.execute("SELECT COUNT(*) FROM next_reviews WHERE user_id=? AND card=? AND rating='again'", (uid, r['id'])).fetchone()[0]:
            return 'reread'
        n.update(state='review', due=now + 2 * fsrs.DAY)  # once more, the day after tomorrow, with the passage
        return 'later'
    if r['source'] == 'mistake' and r['kind'] == 'question' and norm.startswith(('gq:', 'wq:')) and rating != 'again':
        last = c.execute('SELECT rating FROM next_reviews WHERE user_id=? AND card=? ORDER BY id DESC LIMIT 1', (uid, r['id'])).fetchone()
        return 'passed' if last and last[0] in ('good', 'easy') else 'once-more'
    if rating == 'again' and misses >= MISSES_A_DAY:
        n['due'] = max(n['due'], _day_start(now) + fsrs.DAY + 4 * 3600)  # tomorrow morning
        return 'tomorrow'
    return None


def more_new(c, uid, data):
    """Learn more new words today than the plan says: one extra batch now, on top of today's (the plan is unchanged)."""
    n = data.get('n', 10)
    if type(n) is not int or not 1 <= n <= MORE_MAX:
        return {'error': f'一次可以多学 1–{MORE_MAX} 个'}, 400
    p = plan(c, uid)
    if not p or p['book'] not in book_words():
        return {'error': '先选一本词书'}, 400
    waiting = c.execute("SELECT COUNT(*) FROM next_cards WHERE user_id=? AND source='book' AND state='new' AND known=0", (uid,)).fetchone()[0]
    if waiting >= DAILY_MAX:
        return {'error': f'已经有 {waiting} 个新词没学，先学完它们吧'}, 400
    now = time.time()
    have = {r[0] for r in c.execute('SELECT norm FROM next_cards WHERE user_id=?', (uid,))}
    d = nx.dictionary()
    skip = _skip_below(p['book'], p.get('skip_rank'))
    added = tried = 0
    for rank, w in _read_today_first(c, uid, _coming(p['book'], have, skip), n):
        e = d[w]
        # as in introduce: another request may have just added this word (a double tap); it is not added twice
        added += c.execute('INSERT OR IGNORE INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,source,rank) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                           (uid, e['word'], w, e['meaning'][:300], '', None, 'word', now, now, 'new', 'book', rank)).rowcount
        tried += 1
        if tried >= n:
            break
    c.commit()
    return {'added': added, **counts(c, uid, now)}, 200


def set_known(c, uid, data):
    known = 1 if data.get('known', True) else 0
    n = c.execute("UPDATE next_cards SET known=? WHERE id=? AND user_id=? AND kind!='unit'", (known, int(data['id']), uid)).rowcount
    if known and n:
        c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode) VALUES(?,?,?,?,?)', (uid, int(data['id']), 'known', time.time(), 'known'))
    else:  # 太简单 taken back (撤销, within seconds): its 'known' row goes too, so the day's count is as before
        c.execute("DELETE FROM next_reviews WHERE id=(SELECT id FROM next_reviews WHERE user_id=? AND card=? AND rating='known' AND created>? ORDER BY id DESC LIMIT 1)",
                  (uid, int(data['id']), time.time() - 3600))
    c.commit()
    return ({'ok': True, **counts(c, uid)}, 200) if n else ({'error': '记录不存在'}, 404)


def met_in_reading(c, uid, word):
    """Looking a word up while reading means it was not remembered: bring its next review forward to now."""
    hit = nx.lookup(word)
    if not uid or not hit:
        return None
    r = c.execute("SELECT * FROM next_cards WHERE user_id=? AND norm=? AND known=0 AND state='review'", (uid, hit['lemma'])).fetchone()
    if not r:
        return None
    now = time.time()
    if r['due'] > now and (now - (r['last'] or 0)) > 3600:
        c.execute('UPDATE next_cards SET due=? WHERE id=?', (now, r['id']))
        c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode) VALUES(?,?,?,?,?)', (uid, r['id'], 'lookup', now, 'reading'))
        c.commit()
        return {'id': r['id'], 'moved': True}
    return {'id': r['id'], 'moved': False}


def mine_in_text(c, uid, text):
    """The learner's words (being learned, not yet mastered) that appear in a text, for highlighting while reading."""
    if not uid:
        return []
    rows = c.execute("SELECT id, norm FROM next_cards WHERE user_id=? AND kind='word' AND known=0 AND (stability IS NULL OR stability<?)",
                     (uid, MASTERED)).fetchall()
    if not rows:
        return []
    want = {r['norm']: r['id'] for r in rows}
    found = {}
    for w in set(nx.WORD.findall(text)):
        hit = nx.lookup(w)
        if hit and hit['lemma'] in want:
            found[w.lower()] = want[hit['lemma']]
    return [{'form': k, 'id': v} for k, v in found.items()]


# ---------- plan, stats, test, import ----------

def _skip_below(book, skip_rank):
    """Frequency rank up to which a plan leaves a book's words out: the everyday words of the first frequency book;
    in exam and data books, the bands the vocabulary test showed as known (skip_rank); other frequency books are
    chosen by level and skip nothing."""
    if book == 'core':
        return CORE_SKIP
    return 0 if book in BOOKS else (skip_rank or 0)


def drop_skipped(c, uid):
    """Words the plan skips now (a vocabulary test, or 跳过已认识的 turned back on) that it had already put in the queue
    but that were never studied: taken out, as a change of book takes the old book's out, so the easy ones do not still
    come up today (a learner, 12-09: 「有些超简单的可以不用再出现」). Words already studied stay in the reviews (each can
    go with 太简单). The number taken out."""
    p = plan(c, uid)
    skip = _skip_below(p['book'], p.get('skip_rank')) if p else 0
    if not skip:
        return 0
    gone = [r[0] for r in c.execute("SELECT id FROM next_cards WHERE user_id=? AND source='book' AND state='new' AND reps=0 "
                                     'AND known=0 AND rank IS NOT NULL AND rank<=?', (uid, skip))]
    for cid in gone:
        c.execute('UPDATE next_reviews SET card=-card WHERE card=? AND user_id=?', (cid, uid))
        c.execute('DELETE FROM next_cards WHERE id=?', (cid,))
    drop_meets(c, uid, gone)
    return len(gone)


def _skipped(book, skip_rank, force=False):
    """How many words a plan leaves out (see _skip_below)."""
    skip = _skip_below(book, skip_rank)
    return sum(1 for r, _ in book_words().get(book, ()) if r <= skip) if skip else 0


def book_progress(c, uid, book, p=None, rows=None):
    """{started, size, skipped} of a word book for this learner, as 单词 shows it (已学 started / size − skipped);
    None for a book that is not there. 已学: reviewed at least once, or marked known. skipped: the everyday words the
    plan leaves out, only for the book the plan is on. p, rows: the plan and the word cards, when already read."""
    if book not in book_words():
        return None
    p = plan(c, uid) if p is None else p
    if rows is None:
        rows = c.execute('SELECT state, known, norm FROM next_cards WHERE user_id=? AND ' + WORDS, (uid,)).fetchall()
    words = book_words()[book]
    studied = {r['norm'] for r in rows if r['state'] != 'new' or r['known']}
    skip = (p.get('skip_rank') or 0) if p and p['book'] == book else 0
    return {'started': sum(1 for _, w in words if w in studied), 'size': len(words),
            'skipped': _skipped(book, skip)}


def overview(c, uid):
    now = time.time()
    p = plan(c, uid)
    rows = c.execute('SELECT state, stability, due, known, source, kind, last, norm FROM next_cards WHERE user_id=? AND ' + WORDS, (uid,)).fetchall()  # words only
    mastered = sum(1 for r in rows if r['known'] or (r['stability'] or 0) >= MASTERED)
    learning = sum(1 for r in rows if not r['known'] and r['state'] != 'new' and (r['stability'] or 0) < MASTERED)
    start = _day_start(now)
    forecast = [0] * 7
    for r in rows:
        if r['known'] or r['state'] == 'new':
            continue
        k = int(max(0, r['due'] - start) // fsrs.DAY)
        if k < 7:
            forecast[k] += 1
    days = {}
    for (t,) in c.execute('SELECT created FROM next_reviews WHERE user_id=? AND created>? AND ' + CARD_REVIEW, (uid, start - 34 * fsrs.DAY)):
        d = nx._day(t)
        days[d] = days.get(d, 0) + 1
    calendar = [{'day': nx._day(start - i * fsrs.DAY + 3600), 'n': days.get(nx._day(start - i * fsrs.DAY + 3600), 0)} for i in range(34, -1, -1)]
    book = None
    skip_rank = (p.get('skip_rank') or 0) if p else 0
    if p and p['book'] in book_words():
        words = book_words()[p['book']]
        got = book_progress(c, uid, p['book'], p, rows)
        started, skipped = got['started'], got['skipped']
        left = max(0, len(words) - started - skipped)
        cap = word_cap(c, uid, now, p)
        pace = min(p['daily_new'], fit_new(cap, p['retention'], answer_seconds(c, uid, now))) if cap else p['daily_new']
        days_left = math.ceil(left / max(1, pace)) if left else 0
        book = {'id': p['book'], 'title': book_title(p['book']), 'size': len(words), 'started': started, 'skipped': skipped,
                'left': left, 'pace': pace, 'days': days_left, 'soon': bool(left) and days_left <= SOON_DAYS, 'done': not left,
                'finish': nx._day(now + days_left * fsrs.DAY) if left else None, 'next': None, 'exam_first': False}
        if book['soon'] or book['done']:  # what comes next, and how many of its words are new to this learner
            nb = next_book(c, uid, p['book'])
            if nb:
                have = {r['norm'] for r in rows}
                book['next'] = {'id': nb, 'title': book_title(nb), 'new': sum(1 for _, w in book_words()[nb] if w not in have)}
            cd = None
            try:
                cd = __import__('exam_sprint').countdown(c, uid, now)
            except Exception:  # noqa: BLE001
                cd = None
            # an exam still ahead on this book: review until the exam first, the next book after it
            book['exam_first'] = bool(cd and cd.get('book') == p['book'] and (cd.get('days') or 0) > 0)
    test = None if p else last_test(c, uid)  # no plan yet: a test taken already, for the plan page's skip box
    books = registry()
    for b in books:  # how many words a plan would skip in each book, for the estimate on the plan page
        b['skippable'] = _skipped(b['id'], ((p.get('test_skip') or skip_rank) if p else (test or {}).get('skip_rank')) or 0, force=True)
    ids = {b['id'] for b in books}
    return {'today': nx._day(now),  # today in China, where exam days are counted (the device may be a day off)
            'plan': p, 'test': test, 'book': book, 'books': books, 'groups': book_groups(books), 'daily_new_options': list(DAILY_NEW), 'retention_options': list(RETENTION),
            'exam_goals': [{'title': t, 'book': b, 'exam': b in __import__('exam_service').EXAMS} for t, b in EXAM_GOALS if b in ids],
            # no plan yet: the book of the learner's exam (考试冲刺) comes first, then the one the vocabulary test suggested, then the level's
            'suggested_book': (None if p else ((nx.profile(c, uid) or {}).get('exam') if (nx.profile(c, uid) or {}).get('exam') in book_words() else None))
                              or (p.get('suggest') if p and p.get('suggest') in book_words() else None) or LEVEL_BOOK.get(_level(c, uid), 'mid'), 'mastered': mastered, 'learning': learning, 'total': len(rows),
            'forecast': forecast, 'calendar': calendar, 'reminder': reminder(c, uid), 'other': other_counts(c, uid, now),  # 其他复习, 练习 → 复习
            # the plan page's 「一个月后每天大约要复习…」 uses the same numbers as the day's estimate
            'load': {'answer_seconds': answer_seconds(c, uid, now), 'per_review': ANSWERS_PER_REVIEW, 'per_new': ANSWERS_PER_NEW,
                     'month_reviews_per_new': {str(k): v for k, v in MONTH_REVIEWS_PER_NEW.items()}},
            # 单词每天 (r28): the choices, and the cap the day's plan gives when the learner sets none
            'word_minutes_options': list(WORD_MINUTES), 'word_auto': word_cap(c, uid, now, {**p, 'word_minutes': 0}) if p else None,
            # and the floor an exam date puts under any choice (word_cap): the plan page's 「按单词每天 N 分钟」 and its days use it
            'word_floor': exam_minutes(c, uid, p, now) if p else 0,
            **counts(c, uid, now, cap=word_cap(c, uid, now, p))}


TEST_DAYS = 90  # an older vocabulary test is not applied to a new plan


def last_test(c, uid):
    """The learner's latest vocabulary test of the last TEST_DAYS, {estimate, skip_rank, suggest}, or None. The radar keeps
    every test (ability_radar.record), so it is there before any plan is. A test from before what it skips was kept with
    it counts as none: 先测 3 分钟 is offered again rather than a plan that skips nothing and says it is tested."""
    try:
        r = c.execute("SELECT detail FROM next_assess WHERE user_id=? AND skill='vocab' AND created>=? ORDER BY created DESC, id DESC LIMIT 1",
                      (uid, time.time() - TEST_DAYS * 86400)).fetchone()
        d = json.loads(r[0] or '{}') if r else None
    except (sqlite3.Error, ValueError):  # the radar's table not there yet
        return None
    if not isinstance(d, dict) or type(d.get('estimate')) is not int:
        return None
    skip = d.get('skip_rank')
    if type(skip) is not int or skip < 0:
        return None
    return {'estimate': d['estimate'], 'skip_rank': skip,
            'suggest': d.get('suggest') if d.get('suggest') in book_words() else None}


def save_plan(c, uid, data):
    book = data.get('book')
    if not isinstance(book, str) or book not in book_words():  # built-in books, and the data books that have words
        return {'error': '请选择词书'}, 400
    daily = data.get('daily_new', 10)
    retention = data.get('retention', 0.9)
    if type(daily) is not int or not 1 <= daily <= DAILY_MAX or retention not in RETENTION:
        return {'error': f'每天新词可以是 1–{DAILY_MAX} 个；记住率请从选项里选'}, 400
    old = plan(c, uid)
    minutes = data.get('word_minutes', (old or {}).get('word_minutes') or 0)
    if type(minutes) is not int or minutes not in (0, *WORD_MINUTES):
        return {'error': '单词每天的分钟数请从选项里选'}, 400
    now = time.time()
    if old and old['book'] != book:
        # Words the old book put into today's queue but that were never studied make way for the new book's words.
        gone = [r[0] for r in c.execute("SELECT id FROM next_cards WHERE user_id=? AND source='book' AND state='new' AND reps=0 AND known=0", (uid,))]
        for cid in gone:
            c.execute('UPDATE next_reviews SET card=-card WHERE card=? AND user_id=?', (cid, uid))
            c.execute('DELETE FROM next_cards WHERE id=?', (cid,))
        drop_meets(c, uid, gone)
    c.execute('''INSERT INTO next_vocab_plans(user_id,book,daily_new,retention,created,updated) VALUES(?,?,?,?,?,?)
                 ON CONFLICT(user_id) DO UPDATE SET book=excluded.book, daily_new=excluded.daily_new, retention=excluded.retention, updated=excluded.updated''',
              (uid, book, daily, retention, now, now))
    c.execute('UPDATE next_vocab_plans SET word_minutes=? WHERE user_id=?', (minutes, uid))
    t = None if old else last_test(c, uid)
    if t:  # the first plan, after a test: its result, and the words it showed as known skipped unless asked not to
        c.execute('UPDATE next_vocab_plans SET estimate=?, test_skip=?, skip_rank=?, suggest=COALESCE(suggest, ?) WHERE user_id=?',
                  (t['estimate'], t['skip_rank'], t['skip_rank'], t['suggest'], uid))
    if data.get('skip_known') is False:
        c.execute('UPDATE next_vocab_plans SET skip_rank=0 WHERE user_id=?', (uid,))
    elif data.get('skip_known') is True:
        c.execute('UPDATE next_vocab_plans SET skip_rank=test_skip WHERE user_id=?', (uid,))
    drop_skipped(c, uid)
    c.commit()
    return overview(c, uid), 200


BEYOND = 20200  # the frequency books end here; the test's last band samples rarer exam words


def beyond_words():
    """GRE words rarer than the frequency books: the vocabulary test's hardest band."""
    return [w for r, w in book_words()['gre'] if r > BEYOND]


def test_items(seed=None):
    """About 46 words: 8 sampled from each book band plus 6 made-up words, shuffled."""
    rng = random.Random(seed)
    real = nx.dictionary()
    items = []
    for k in BOOKS:
        words = book_words()[k]
        items += [w for _, w in rng.sample(words, min(8, len(words)))]
    deep = beyond_words()
    items += rng.sample(deep, min(8, len(deep)))
    fakes = [w for w in PSEUDO if w not in real]
    items += rng.sample(fakes, min(6, len(fakes)))
    rng.shuffle(items)
    return {'items': items}


def score_test(c, uid, data):
    answers = data.get('answers')
    if not isinstance(answers, dict) or not 10 <= len(answers) <= 80:
        return {'error': '测试结果不完整'}, 400
    real = nx.dictionary()
    band_of = {w: k for k in BOOKS for _, w in book_words()[k]}
    deep = beyond_words()
    band_of.update({w: 'beyond' for w in deep if w not in band_of})
    per = {k: [0, 0] for k in (*BOOKS, 'beyond')}
    fake = [0, 0]
    for w, yes in answers.items():
        if not isinstance(yes, bool):
            return {'error': '测试结果不完整'}, 400
        w = str(w).lower()[:40]
        if w in PSEUDO and w not in real:
            fake[0] += bool(yes); fake[1] += 1
        elif w in band_of:
            per[band_of[w]][0] += bool(yes); per[band_of[w]][1] += 1
    if not fake[1] or not any(n for _, n in per.values()):
        return {'error': '测试结果不完整'}, 400
    ar = __import__('ability_radar')
    fa = fake[0] / fake[1]
    guessing = fa > ar.FAKE_MAX
    # With every real word claimed, (1 - fa) / (1 - fa) still gives full marks.
    # Keep the all-yes response shape for older clients, but never apply an invalid test.
    sizes = {**{k: len(book_words()[k]) for k in BOOKS}, 'beyond': len(deep)}
    known = {}
    for k, (y, n) in per.items():
        p = y / n if n else 0
        known[k] = max(0.0, (p - fa) / (1 - fa)) if not guessing else 0.0  # correct only reliable tests
    estimate = int(round(sum(known[k] * sizes[k] for k in sizes), -2))
    suggest = next((k for k in BOOKS if known[k] < 0.8), None)
    # Past the frequency books: GRE when the rare band is already half known, otherwise the last frequency book.
    ceiling = suggest is None and known['beyond'] >= 0.5
    suggest = suggest or ('gre' if ceiling else 'ext')
    skip_rank = 0
    for k, (_, lo, hi, _) in BOOKS.items():  # exam books skip every band below the first one not reliably known
        if known[k] < 0.85:
            break
        skip_rank = hi
    if uid and not guessing:
        c.execute('UPDATE next_vocab_plans SET estimate=?, skip_rank=?, test_skip=?, suggest=?, updated=? WHERE user_id=?',
                  (estimate, skip_rank, skip_rank, suggest, time.time(), uid))
        drop_skipped(c, uid)
        c.commit()
        # kept with the result: a test taken before any word book is chosen is applied when one is (save_plan)
        # A completed test can estimate zero. Outside tests zero still means missing practice data.
        idx = 0.0 if estimate == 0 else ar.vocab_index(estimate)
        ar.record(c, uid, 'vocab', idx, {'estimate': estimate, 'skip_rank': skip_rank, 'suggest': suggest,
                  # 内测版: [known, asked] of each list and of the made-up words, and how long each list was that day: the
                  # range of the size is worked out from these (G1-rules §6.3). Counts only, never which words
                  **({'per': per, 'fake': fake, 'sizes': sizes} if nx.phase1() else {})})
    return {'estimate': estimate, 'suggest': suggest, 'bands': {k: round(v, 2) for k, v in known.items()}, 'ceiling': ceiling,
            'titles': {**{b['id']: b['title'] for b in registry()}, 'beyond': '超纲难词'},
            'guessing': guessing, 'skip_rank': skip_rank}, 200


def import_words(c, uid, data):
    raw = data.get('text')
    if not isinstance(raw, str) or len(raw) > 20000:
        return {'error': '内容太长了，一次最多导入约 500 个词'}, 400
    items = [x.strip() for x in re.split(r'[\n,，;；\t]+', raw) if x.strip()]
    items = [x for x in items if re.fullmatch(r"[A-Za-z][A-Za-z' -]{0,58}", x)][:500]
    if not items:
        return {'error': '没有识别到英文单词或短语，请每行一个'}, 400
    now = time.time()
    added = skipped = 0
    for x in items:
        norm = nx._norm(x)
        if c.execute('SELECT 1 FROM next_cards WHERE user_id=? AND norm=?', (uid, norm)).fetchone():
            skipped += 1
            continue
        words = len(nx.WORD.findall(x))
        hit = nx.lookup(x) if words == 1 else None
        text = hit['word'] if hit and hit['lemma'] == norm else x
        n = c.execute('INSERT OR IGNORE INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,source,rank) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      (uid, text, norm, hit['meaning'][:300] if hit else '', '', None, 'word' if words == 1 else 'phrase', now, now, 'new', 'import',
                       hit['rank'] if hit else None)).rowcount  # added meanwhile by another request: skipped, not a 500
        added += n; skipped += 1 - n
    c.commit()
    return {'added': added, 'skipped': skipped}, 200


def _has_extras(c):
    return c is not None and bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vocab_extras'").fetchone())


def extras(c, uid, norm):
    """A word's AI 常用搭配和近义词 (word_extras.shown: checked, not taken down), less the ones this learner marked
    「这条不对」: [{id, kind ('colloc' | 'near'), en, zh, diff}]."""
    if not _has_extras(c):
        return []
    mine = {r[0] for r in c.execute('SELECT extra_id FROM vocab_extras_flags WHERE user_id=?', (uid,))}
    return [x for x in __import__('word_extras').shown(c, norm) if x['id'] not in mine]


def marked_extras(c, uid, norm):
    """The items of this word the learner marked 「这条不对」 (the word's detail lists them, each with 放回)."""
    if not _has_extras(c):
        return []
    return [dict(zip(('id', 'kind', 'en', 'zh', 'note'), r)) for r in c.execute(
        'SELECT e.id, e.kind, e.en, e.zh, f.note FROM vocab_extras_flags f JOIN vocab_extras e ON e.id=f.extra_id '
        'WHERE f.user_id=? AND e.norm=? ORDER BY f.created', (uid, norm))]


def _flag_note(v):
    """A learner's note on 「这条不对」: text only, no control characters, trimmed, 100 at most (B6, 2026-11-26)."""
    if not isinstance(v, str):
        return ''
    return re.sub(r'[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]', '', v).strip()[:100]


def flag_extra(c, uid, data):
    """「这条不对」: hidden for this learner from now on; B6's console counts it (word_extras.reported) for B7's weekly look.
    Marking it again keeps one row with the latest time and note."""
    try:
        xid = int(data.get('id'))
    except (TypeError, ValueError):
        return {'error': '参数不正确'}, 400
    if not _has_extras(c) or not c.execute('SELECT 1 FROM vocab_extras WHERE id=?', (xid,)).fetchone():
        return {'error': '这一条已经没有了'}, 404
    c.execute('INSERT INTO vocab_extras_flags(user_id, extra_id, created, note) VALUES(?,?,?,?) '
              'ON CONFLICT(user_id, extra_id) DO UPDATE SET created=excluded.created, note=excluded.note',
              (uid, xid, time.time(), _flag_note(data.get('note'))))
    c.commit()
    return {'ok': True}, 200


def unflag_extra(c, uid, data):
    """放回: the learner's mark taken back (the row goes, note and all)."""
    try:
        xid = int(data.get('id'))
    except (TypeError, ValueError):
        return {'error': '参数不正确'}, 400
    c.execute('DELETE FROM vocab_extras_flags WHERE user_id=? AND extra_id=?', (uid, xid))
    c.commit()
    return {'ok': True}, 200


def detail(c, uid, cid):
    r = c.execute("SELECT * FROM next_cards WHERE id=? AND user_id=? AND kind!='unit'", (cid, uid)).fetchone()
    if not r:
        return {'error': '记录不存在'}, 404
    hist = [dict(h) for h in c.execute('SELECT rating, created, mode FROM next_reviews WHERE card=? AND user_id=? ORDER BY created', (cid, uid))]
    return {'card': card_out(r, level=_level(c, uid), rich=True, c=c), 'history': hist, 'retention': _retention(c, uid),
            'marked': marked_extras(c, uid, r['norm']) if r['kind'] == 'word' else [],
            'image_marked': image_marked(c, uid, r['norm']) if r['kind'] in PIC_KINDS else None}, 200


# ---------- reading: words before and after ----------

def preread(c, uid, hard, limit=5):
    """Words to glance at before reading: above the learner's level, most useful first, not already being learned."""
    have = {r[0] for r in c.execute('SELECT norm FROM next_cards WHERE user_id=?', (uid,))} if uid else set()
    d = nx.dictionary()
    out, seen = [], set()
    for form, info in sorted(hard.items(), key=lambda kv: kv[1]['rank']):
        hit = nx.lookup(form)
        if not hit or hit['lemma'] in seen or hit['lemma'] in have or not re.fullmatch(r'[a-z]+(?:-[a-z]+)*', hit['lemma']):
            continue
        seen.add(hit['lemma'])
        e = d.get(hit['lemma']) or {}
        out.append({'word': hit['lemma'], 'form': form, 'phonetic': e.get('phonetic', ''), 'meaning': brief_meaning(e.get('meaning', '')),
                    'audio': word_audio(hit['lemma'])})
        if len(out) >= limit:
            break
    return out


def add_many(c, uid, data):
    """Add several words from one material at once (the pre-reading list, or the words looked up while reading)."""
    items = data.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 30:
        return {'error': '一次最多加 30 个词'}, 400
    pack = data.get('pack') if isinstance(data.get('pack'), str) and len(data['pack']) <= 80 else None
    min_rank = data.get('min_rank') if isinstance(data.get('min_rank'), int) else 0  # dictation: skip words everyone knows
    d = nx.dictionary()
    now = time.time()
    added = skipped = 0
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get('word'), str):
            continue
        word = it['word'].strip()[:40]
        hit = nx.lookup(word) if nx.WORD.fullmatch(word) else None
        if not hit:
            skipped += 1
            continue
        norm = hit['lemma']
        sentence = it.get('sentence') if isinstance(it.get('sentence'), str) else ''
        sentence = ' '.join(sentence.split())[:600]
        if c.execute('SELECT 1 FROM next_cards WHERE user_id=? AND norm=?', (uid, norm)).fetchone():
            skipped += 1
            continue
        e = d.get(norm) or {}
        if min_rank and (e.get('rank') or 99999) < min_rank:
            skipped += 1
            continue
        n = c.execute('INSERT OR IGNORE INTO next_cards(user_id,text,norm,meaning,context,pack,kind,created,due,state,source,rank) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      (uid, e.get('word', norm), norm, (e.get('meaning') or '')[:300], sentence, pack, 'word', now, now, 'new', 'saved', e.get('rank'))).rowcount
        added += n; skipped += 1 - n  # added meanwhile by another request (a double tap): skipped, not a 500
    c.commit()
    return {'added': added, 'skipped': skipped, **counts(c, uid, now)}, 200


# 2026-11-25, the owner: examples must not mock or stereotype (one AI example said 「那个疯子整天自言自语」 for mad);
# fill_examples.py --review finds the ones written before this line and has them written again
FAIR = ('内容要友善、不带偏见：不嘲笑、不贬低任何人，避开对疾病、残障、精神状况、种族、民族、国籍、性别、地域（城乡、某地的人）'
        '的刻板印象，比如不写「疯子」「哑巴」，不写某国人或某地人都怎样、女人只该做家务；写到这些话题时用中性、尊重的说法。')


def example_messages(words, level=None):
    """The chat messages that ask for one example sentence (and its translation) per word; shared by the learner's
    request (ai_examples) and the batch that writes them ahead of time (fill_examples.py). The level is the easiest of
    the words' own (example_level), unless given."""
    d = nx.dictionary()
    level = level or min((example_level(w) for w in words), default='B1')
    system = ('你是英语词典编辑，给中国学生写例句。为每个单词写一个自然、常用、贴近生活的英文例句（10–20 词，' + level +
              ' 学习者能读懂）：句子里其他的词都要比这个单词简单，让学生一眼就看懂它的意思。'
              '优先用词书给的第一个义项；只有第一个义项明显是生僻用法时才换别的义项。' + FAIR + '给出准确的中文翻译。只输出 JSON。')
    user = ('单词（附中文义项，括号里是第一个义项）：\n' +
            '\n'.join(f'{w}：{short_meaning(d[w]["meaning"])}（第一个义项：{first_sense(d[w]["meaning"])}）' for w in words) +
            '\n\n输出 JSON：{"examples":[{"word":"单词原形","sense":"例句用的义项（中文，照抄上面的一个义项）",'
            '"sentence":"英文例句（必须包含这个词或它的变形）","translation":"中文翻译"}]}')
    return [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]


def example_results(raw, words):
    """{word: {sentence, translation}} from the model's JSON: only sentences that really use the word (or a form of it)."""
    from lab_service import text as clean_text
    out = {}
    for e in (raw.get('examples') if isinstance(raw, dict) else None) or []:
        if not isinstance(e, dict) or e.get('word') not in words or not isinstance(e.get('sentence'), str):
            continue
        sent = clean_text(e['sentence'], 8, 240)
        lemmas = {(nx.lookup(t) or {}).get('lemma') for t in nx.WORD.findall(sent)}
        if e['word'] in lemmas or e['word'] in sent.lower():
            out[e['word']] = {'sentence': sent, 'translation': clean_text(e.get('translation') or '', 0, 240),
                              'sense': clean_text(e.get('sense') or '', 0, 40) if isinstance(e.get('sense'), str) else ''}
    return out


def save_examples(c, made, now=None):
    now = now or time.time()
    for w, e in made.items():
        c.execute('INSERT OR IGNORE INTO next_word_examples(norm,sentence,translation,created,sense) VALUES(?,?,?,?,?)',
                  (w, e['sentence'], e['translation'], now, e.get('sense') or ''))
    c.commit()


def needs_example(c, w):
    """No sentence from Flow's texts, no dictionary example and no AI example cached yet."""
    return not examples(w) and not extra_examples(c, w)


def ai_examples(c, uid, data):
    """One AI call writes example sentences for up to 8 words that no material uses; cached for everyone."""
    from lab_service import run_job
    from chat_service import request_model
    words = [w for w in (data.get('words') or []) if isinstance(w, str) and re.fullmatch(r'[a-z]+(?:-[a-z]+)*', w)][:8]
    d = nx.dictionary()
    # The same request sent again after a lost reply: its examples are saved now, so no word "needs one" any more. The
    # words it was asked for are those that still need one plus those this job wrote; its stored result comes back
    # (run_job: same number and same words, no second call; other words, 409). 2026-12-15, Q1: the second try was empty.
    row = c.execute("SELECT result FROM lab_jobs WHERE user_id=? AND request_id=? AND kind='next-examples' AND status='complete'",
                    (uid, str(data.get('request_id', '')))).fetchone()
    try:
        wrote = json.loads(row['result']) if row and row['result'] else {}
    except ValueError:
        wrote = {}
    wrote = wrote if isinstance(wrote, dict) else {}
    words = [w for w in dict.fromkeys(words) if w in d and (needs_example(c, w) or w in wrote)]
    if not words:
        if row:  # a finished request under this number, asked for other words
            return {'error': '请求标识已用于其他内容', 'code': 'request_reused'}, 409
        return {'examples': {}}, 200

    def convert(raw):
        out = example_results(raw, words)
        if not out:
            raise ValueError('no usable examples')
        return out

    result, status = run_job(c, uid, str(data.get('request_id', '')), 'next-examples', 'vocab', 'vocabulary', {'words': words},
                             lambda: request_model(example_messages(words)), convert)  # by the words' level, not the learner's
    if status != 200:
        return result, status
    # only the words: an English page's result also says 'lang': 'en' (ai_lang.mark), which is no word (B2 2026-12-15: a TypeError after the charge)
    written = {w: e for w, e in result['result'].items() if w in words}
    save_examples(c, written)
    made = {w: [{'pack': None, 'i': None, 'text': e['sentence'], 'form': w, 'title': 'AI 例句', 'zh': e['translation'], 'audio': 0, 'ai': True}]
            for w, e in written.items()}
    return {'examples': made, 'remaining': result.get('remaining')}, 200


def record_use(c, uid, uses, now=None, commit=True):
    """A studied word used in writing: used correctly counts as a successful review, misused brings it back today."""
    now = now or time.time()
    for u in uses:
        r = c.execute("SELECT * FROM next_cards WHERE user_id=? AND norm=? AND kind='word'", (uid, u['word'])).fetchone()
        if not r:
            continue
        if u['ok']:
            if r['state'] == 'review' and now - (r['last'] or 0) > 12 * 3600:
                n = fsrs.review(dict(r), 'good', now, _retention(c, uid))
                c.execute('UPDATE next_cards SET state=?, step=?, stability=?, difficulty=?, last=?, due=?, lapses=?, interval=?, reps=reps+1 WHERE id=?',
                          (n['state'], n['step'], n['stability'], n['difficulty'], n['last'], n['due'], n['lapses'], n['interval'], r['id']))
            c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode) VALUES(?,?,?,?,?)', (uid, r['id'], 'used', now, 'writing'))
        else:
            if r['due'] > now:
                c.execute('UPDATE next_cards SET due=? WHERE id=?', (now, r['id']))
            c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode) VALUES(?,?,?,?,?)', (uid, r['id'], 'misused', now, 'writing'))
    if commit:
        c.commit()


# ---------- 遇见 (单词一根线; word-thread/b2-design.md 第一节和第七节) ----------
# A word met outside the cards — heard in 随身听's personal listening text (B7), said in a dialogue (B3) — is noted in
# next_meets every time; it moves the word's schedule only when it is real evidence that it was recalled, only for a
# card due today and on time, at most once a day, and never twice running from listening:
#   heard_ok  the learner ticked 「听懂了」 after hearing it (played at least twice): like 'hard', its difficulty kept
#   used      said and used right in a dialogue (B3): like 'good', as writing's record_use
#   misheard  ticked 「没听懂」: due now, nothing else changes (as met_in_reading); a scoring of today is taken back
#   heard_seen / misused / met: noted only
# next_reviews gets a row only when the schedule moved (rating 'heard' / 'used', mode listening / speaking /
# dialog-typed); those rows are not card reviews (CARD_REVIEW): no part of the day's minutes, catch-up or counts.

# nor are the questions on a kept line (unit-…, say_service): they make a day studied, not a word reviewed.
NOT_UNIT = "COALESCE(mode,'') NOT LIKE 'unit-%'"  # alone: for the counts that go by the rating and take in the cards met while reading or listening
CARD_REVIEW = "COALESCE(mode,'') NOT IN ('listening','speaking','dialog-typed','mine') AND " + NOT_UNIT
MEET_EVENTS = ('heard_ok', 'heard_seen', 'misheard', 'used', 'misused', 'met')
MEET_LINES = ('words', 'expression', 'listening', 'task')
MEET_MODES = ('listening', 'speaking', 'dialog-typed', 'writing', 'reading', 'review', 'fast')
ON_TIME = 1.2  # a card heard more than 1.2 × its interval after its last review is too late for 'hard' to be right
USED_GAP = 12 * 3600  # as record_use
HEARD_TIMES = 2  # a target word is in a text 2-3 times: heard at least twice (each played to 60%, listen_mix.heard)


def meets_schema(c):
    # 个人听力稿 (B7's table, word-thread/b7-design.md 4.5; created here because next_meets refers to it and SQLite
    # will not write a row that refers to a table not there; B7 adds columns with ALTER)
    c.executescript('''
CREATE TABLE IF NOT EXISTS next_listen_texts(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), day TEXT NOT NULL,
 level TEXT, topic TEXT, title TEXT, text TEXT, words TEXT NOT NULL DEFAULT '[]', model TEXT, tries INTEGER, checks TEXT,
 voice TEXT, audio TEXT, status TEXT NOT NULL DEFAULT 'written', created REAL NOT NULL);
CREATE INDEX IF NOT EXISTS next_listen_texts_user ON next_listen_texts(user_id, day);
CREATE TABLE IF NOT EXISTS next_meets(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 line TEXT NOT NULL, kind TEXT NOT NULL, card INTEGER REFERENCES next_cards(id) ON DELETE CASCADE, key TEXT,
 event TEXT NOT NULL, mode TEXT, job INTEGER REFERENCES lab_jobs(id) ON DELETE CASCADE,
 lesson TEXT REFERENCES next_listen_texts(id) ON DELETE CASCADE, counted INTEGER NOT NULL DEFAULT 0, src TEXT,
 prior TEXT, at REAL NOT NULL, UNIQUE(user_id, card, event, src));
CREATE INDEX IF NOT EXISTS next_meets_user ON next_meets(user_id, at);
CREATE INDEX IF NOT EXISTS next_meets_card ON next_meets(card);''')


def listen_scoring():
    """'hard': 听懂了 moves the schedule; 'log': noted only. FLOW_ENCOUNTER_LISTEN on the server; the 内测版 only by
    default (b2-design.md 1.5: the console's check may turn it to log)."""
    v = os.getenv('FLOW_ENCOUNTER_LISTEN', '').strip().lower()
    if v in ('hard', 'log'):
        return v
    return 'hard' if os.getenv('FLOW_CHANNEL', '').strip().lower() == 'beta' else 'log'


def _due_today(r, now):
    return r['state'] == 'review' and (r['due'] or 0) < _day_start(now) + fsrs.DAY


def _on_time(r, now):
    return bool(r['last'] and r['interval']) and (now - r['last']) / fsrs.DAY <= ON_TIME * r['interval']


def _moved_today(r, now):
    return bool(r['last']) and r['last'] >= _day_start(now)


def _last_from_listening(c, uid, r):
    """The card's last move came from listening: its latest next_reviews row (kept as long as the account; next_meets
    goes at 180 days) is a 'heard' one."""
    m = c.execute('SELECT rating FROM next_reviews WHERE user_id=? AND card=? ORDER BY created DESC, id DESC LIMIT 1', (uid, r['id'])).fetchone()
    return bool(m) and m['rating'] == 'heard'


def _share_ids(c, uid, now):
    """The cards a listening text or a dialogue may score today: None (any) without a cap; else the reviews today's cap
    holds (share()'s due, most at risk first, as the review page takes them) and none while catching up after a break:
    the rest wait for the cards, not for a listening text."""
    p = plan(c, uid)
    cap = word_cap(c, uid, now, p) if p else None
    if cap is None:
        return None
    s = share(c, uid, now, cap, p)
    if s['catch_up']:
        return set()
    rows = c.execute("SELECT * FROM next_cards WHERE user_id=? AND known=0 AND state!='new' AND " + WORDS + ' AND ' + DUE_TODAY,
                     (uid, _day_start(now) + fsrs.DAY, now)).fetchall()
    rows.sort(key=lambda x: (recall_now(x, now) or 0.0, x['id']))
    return {x['id'] for x in rows[:s['due']]}


def _in_share(c, uid, r, now):
    ids = _share_ids(c, uid, now)
    return ids is None or r['id'] in ids


def due_for_encounter(c, uid, n=8, now=None):
    """Words for a personal listening text (B7) or a dialogue (B3): [{card, text, meaning, kind}], at most n, the
    least likely to be recalled first — word cards in review, due today and on time, not moved today, within today's
    share. Only these can be scored when met (encounter); the text records them by card id, never by spelling."""
    now = now or time.time()
    rows = c.execute("SELECT * FROM next_cards WHERE user_id=? AND known=0 AND kind='word' AND state='review' AND due<? AND " + WORDS,
                     (uid, _day_start(now) + fsrs.DAY)).fetchall()
    rows = [r for r in rows if _on_time(r, now) and not _moved_today(r, now)]
    rows.sort(key=lambda x: (recall_now(x, now) or 0.0, x['id']))
    ids = _share_ids(c, uid, now) if rows else None
    rows = [r for r in rows if ids is None or r['id'] in ids][:max(0, int(n))]
    return [{'card': r['id'], 'text': r['text'], 'meaning': brief_meaning(r['meaning']), 'kind': r['kind']} for r in rows]


def _take_back(c, uid, card, since):
    """A scoring from listening or a dialogue today, then evidence against it (没听懂, a card answered 'again'): the
    card as it was, its next_reviews row gone, the note kept as not counted (b2-design.md 7.1 第 6 条)."""
    for m in c.execute('SELECT * FROM next_meets WHERE user_id=? AND card=? AND counted=1 AND at>=? ORDER BY at DESC, id DESC',
                       (uid, card, since)).fetchall():
        try:
            prior = json.loads(m['prior'] or 'null')
        except ValueError:
            prior = None
        now_last = c.execute('SELECT last FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone()
        moved = not now_last or abs((now_last[0] or 0) - (m['at'] or 0)) > 1e-6  # answered on the cards since: that stands
        if not moved and isinstance(prior, dict) and all(k in prior for k in UNDO_FIELDS):
            c.execute('UPDATE next_cards SET ' + ', '.join(f'{k}=?' for k in UNDO_FIELDS) + ' WHERE id=? AND user_id=?',
                      (*[prior[k] for k in UNDO_FIELDS], card, uid))
        c.execute("DELETE FROM next_reviews WHERE user_id=? AND card=? AND created=? AND mode IN ('listening','speaking','dialog-typed')",
                  (uid, card, m['at']))
        c.execute('UPDATE next_meets SET counted=0, prior=NULL WHERE id=?', (m['id'],))


def encounter(c, uid, card, event, now=None, src=None, mode=None, line=None, job=None, lesson=None, commit=True):
    """Note one meeting of a word card (next_meets) and move its schedule when it counts (see above). The same
    (card, event, src) again is noted once and counted once. {event, changed} — changed: the schedule moved; None
    when there is no such card of this learner's or the event is not one of MEET_EVENTS."""
    now = now or time.time()
    if event not in MEET_EVENTS:
        return None
    r = c.execute('SELECT * FROM next_cards WHERE id=? AND user_id=?', (card, uid)).fetchone()
    if not r:
        return None
    mode = mode if mode in MEET_MODES else ('listening' if event in ('heard_ok', 'heard_seen', 'misheard') else 'speaking')
    line = line if line in MEET_LINES else ('listening' if mode == 'listening' else 'words')
    ins = c.execute('INSERT OR IGNORE INTO next_meets(user_id,line,kind,card,event,mode,job,lesson,counted,src,at) VALUES(?,?,?,?,?,?,?,?,0,?,?)',
                    (uid, line, r['kind'], r['id'], event, mode, job, lesson, src, now))
    if ins.rowcount != 1:
        return {'event': event, 'changed': False}
    mid, changed = ins.lastrowid, False
    if event == 'misheard':
        _take_back(c, uid, r['id'], _day_start(now))
        r = c.execute('SELECT * FROM next_cards WHERE id=?', (r['id'],)).fetchone()
        if r['state'] != 'new' and not r['known'] and (r['due'] or 0) > now:
            c.execute('UPDATE next_cards SET due=? WHERE id=?', (now, r['id']))
    elif event in ('heard_ok', 'used') and r['kind'] == 'word' and not r['known'] and _due_today(r, now) and not _moved_today(r, now):
        if event == 'heard_ok':
            ok = listen_scoring() == 'hard' and _on_time(r, now) and not _last_from_listening(c, uid, r) and _in_share(c, uid, r, now)
            grade, rating = 'hard', 'heard'
        else:
            ok = now - (r['last'] or 0) > USED_GAP
            grade, rating = 'good', 'used'
        if ok:
            n = fsrs.review(dict(r), grade, now, _retention(c, uid))
            if grade == 'hard':
                n['difficulty'] = r['difficulty']  # 7.1 第 2 条: a weak sign; harder cards would make every later gap shorter
            c.execute('UPDATE next_cards SET state=?, step=?, stability=?, difficulty=?, last=?, due=?, lapses=?, interval=?, reps=reps+1 WHERE id=?',
                      (n['state'], n['step'], n['stability'], n['difficulty'], n['last'], n['due'], n['lapses'], n['interval'], r['id']))
            c.execute('INSERT INTO next_reviews(user_id,card,rating,created,mode,elapsed,stability) VALUES(?,?,?,?,?,?,?)',
                      (uid, r['id'], rating, now, mode, (now - r['last']) / fsrs.DAY if r['last'] else None, n['stability']))
            c.execute('UPDATE next_meets SET counted=1, prior=? WHERE id=?', (json.dumps({k: r[k] for k in UNDO_FIELDS}), mid))
            changed = True
    if commit:
        c.commit()
    return {'event': event, 'changed': changed}


def drop_meets(c, uid, cards):
    """The notes of cards being deleted (not left to the connection's foreign keys: the codebase's rule)."""
    ids = [int(x) for x in cards]
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        c.execute('DELETE FROM next_meets WHERE user_id=? AND card IN (%s)' % ','.join('?' * len(part)), (uid, *part))


def meets_prune(c, now=None):
    """Once a day (ai_routes.tick): notes older than ai_quota.JOB_KEEP_DAYS go (D2); the levels they built stay."""
    days = getattr(__import__('ai_quota'), 'JOB_KEEP_DAYS', 180)
    n = c.execute('DELETE FROM next_meets WHERE at<?', ((now or time.time()) - days * 86400,)).rowcount
    c.commit()
    return n


def words_check(c, uid, data, now=None):
    """POST /api/next/listen/words-check {lesson, ok: [card], missed: [card]} after a personal listening text: ok the
    words ticked 「听懂了」, missed 「没听懂」, the rest neither. Only the text's own words (B7's next_listen_texts.words),
    each card once; 听懂了 on a word played fewer than HEARD_TIMES times (next_heard) is noted as heard_seen.
    {words: [{card, event, changed}]}; 404 when the text is not this learner's. No AI."""
    now = now or time.time()
    lesson, ok, missed = data.get('lesson'), data.get('ok', []), data.get('missed', [])
    if not isinstance(lesson, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}', lesson):
        return {'error': '记录格式不正确'}, 400
    if not all(isinstance(x, list) and len(x) <= 50 and all(type(i) is int and 0 < i < 2 ** 62 for i in x) for x in (ok, missed)):
        return {'error': '记录格式不正确'}, 400
    t = c.execute('SELECT words, day FROM next_listen_texts WHERE id=? AND user_id=?', (lesson, uid)).fetchone()
    if not t:
        return {'error': '没有这篇听力'}, 404
    today = nx._day(now)
    if t['day'] not in (today, nx._day(now - fsrs.DAY)):  # yesterday's too: heard late at night, ticked after midnight
        return {'error': '这篇听力已经过期了'}, 409
    try:
        words = json.loads(t['words'] or '[]')
    except ValueError:
        words = []
    cards = [w.get('card') for w in words if isinstance(w, dict) and type(w.get('card')) is int]
    plays = {int(r[0]): r[1] for r in c.execute("SELECT ref, SUM(count) FROM next_heard WHERE user_id=? AND lesson=? AND kind='words' AND day=? GROUP BY ref",
                                                (uid, lesson, today)) if str(r[0]).isdigit()} if _has_table(c, 'next_heard') else {}
    out, src = [], 'lesson:' + lesson
    for card in dict.fromkeys(cards):
        if card in missed:
            event = 'misheard'
        elif card in ok and plays.get(card, 0) >= HEARD_TIMES:
            event = 'heard_ok'
        else:
            event = 'heard_seen'
        res = encounter(c, uid, card, event, now, src=src, mode='listening', line='listening', lesson=lesson, commit=False)
        if res:
            out.append({'card': card, **res})
    c.commit()
    return {'words': out}, 200


def _has_table(c, name):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


# ---------- reminders ----------

def reminder(c, uid, now=None):
    """The reminder: every day at hour (enabled: by mail), and once (这次什么时候复习): the next one only, at a time
    the learner chose for today or tomorrow, a timestamp, or None."""
    now = now or time.time()
    r = c.execute('SELECT enabled, hour, last_sent, once_at FROM next_reminders WHERE user_id=?', (uid,)).fetchone()
    cols = {x[1] for x in c.execute('PRAGMA table_info(users)')}
    email = c.execute('SELECT email FROM users WHERE id=?', (uid,)).fetchone() if 'email' in cols else None
    once = r['once_at'] if r and r['once_at'] and r['once_at'] > now else None
    return {'enabled': bool(r and r['enabled']), 'hour': r['hour'] if r else 20, 'has_email': bool(email and email[0]), 'once': once}


ONCE_AHEAD = (5 * 60, 2 * fsrs.DAY)  # 这次什么时候复习: from 5 minutes to 2 days ahead (today or tomorrow)


def set_once(c, uid, data, now=None):
    """这次什么时候复习 (a trial student, 2026-11-25: not everyone is free at the same hour every day): the next reminder
    at a time the learner chose (at: seconds; None clears it). It replaces the daily one until then; the mail goes at
    that time if there are words to review and none went that day; then the reminder is back to every day at its hour."""
    now = now or time.time()
    at = data.get('at')
    if at is not None:
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not now + ONCE_AHEAD[0] - 60 <= at <= now + ONCE_AHEAD[1]:
            return {'error': '请选今天或明天的一个时间'}, 400
        at = float(int(at // 60 * 60))  # to the minute
    c.execute('INSERT INTO next_reminders(user_id,enabled,hour,updated,once_at) VALUES(?,0,20,?,?) '
              'ON CONFLICT(user_id) DO UPDATE SET once_at=excluded.once_at, updated=excluded.updated', (uid, now, at))
    c.commit()
    return reminder(c, uid, now), 200


def set_reminder(c, uid, data):
    hour = data.get('hour', 20)
    if hour not in REMIND_HOURS:
        return {'error': '提醒时间不正确'}, 400
    enabled = bool(data.get('enabled'))
    if enabled and not reminder(c, uid)['has_email']:
        return {'error': '先在账号设置里绑定邮箱，才能收到提醒邮件；也可以用「加到手机日历」'}, 400
    c.execute('INSERT INTO next_reminders(user_id,enabled,hour,updated) VALUES(?,?,?,?) '
              'ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled, hour=excluded.hour, updated=excluded.updated',
              (uid, int(enabled), hour, time.time()))
    c.commit()
    return reminder(c, uid), 200


def send_reminders(c, now=None, send=None):
    """Called every few minutes: email learners whose reminder hour has come and who have reviews or new words waiting."""
    import os
    now = now or time.time()
    local = datetime.datetime.fromtimestamp(now, nx.TZ)
    today = local.date().isoformat()
    origin = os.getenv('FLOW_PUBLIC_URL', 'https://flowlang.cn').rstrip('/')
    import mail_layout
    if send is None:
        from account_service import mail as send
    if 'email' not in {x[1] for x in c.execute('PRAGMA table_info(users)')}:
        return 0
    # 这次什么时候复习: a time the learner chose comes instead of the daily hour until then; at that time the mail goes
    # (if there are words, and none went that day), and the time is cleared; long past (the server was down): cleared only
    paused = ' AND u.storage_no IS NULL' if 'storage_no' in {x[1] for x in c.execute('PRAGMA table_info(users)')} else ''  # no mail to a paused account (privacy_service)
    once = c.execute("SELECT r.user_id, u.email, u.username, r.last_sent, r.once_at FROM next_reminders r JOIN users u ON u.id=r.user_id "
                     "WHERE r.once_at IS NOT NULL AND r.once_at<=?" + paused, (now,)).fetchall()
    for r in once:
        c.execute('UPDATE next_reminders SET once_at=NULL WHERE user_id=?', (r['user_id'],))
    c.commit()
    once = [r for r in once if r['email'] and now - r['once_at'] < 2 * 3600 and (r['last_sent'] or '') < today]
    rows = c.execute("SELECT r.user_id, u.email, u.username FROM next_reminders r JOIN users u ON u.id=r.user_id "
                     "WHERE r.enabled=1 AND r.hour=? AND (r.last_sent IS NULL OR r.last_sent<?) AND r.once_at IS NULL AND u.email IS NOT NULL AND u.email!=''" + paused,
                     (local.hour, today)).fetchall()
    sent = 0
    weekly = __import__('progress_service').mailed_today
    chosen = {r['user_id'] for r in once}
    for r in once + [x for x in rows if x['user_id'] not in chosen]:
        if nx.phase1() and r['user_id'] not in chosen:  # 提醒统一 (第一期 1e): the day's reminder says today's plan
            c.execute('UPDATE next_reminders SET last_sent=? WHERE user_id=?', (today, r['user_id'])); c.commit()
            try:
                got = plan_mail(c, r['user_id'], now)
            except Exception as exc:  # one learner's plan must not stop the others' mail
                print('plan reminder failed:', type(exc).__name__, flush=True); continue
            if not got or weekly(c, r['user_id'], now):
                continue
            subject, lines, url = got
            text, page = mail_layout.message([f"{r['username']}，你好：", *lines], button=('打开今天的计划', f'{origin}/?from=remind&k=plan{url}'),
                                             foot=[('什么时候提醒、要不要邮件，在「我的 → 提醒和每周邮件」里改', f'{origin}/#/me')])
            try:
                send(r['email'], subject, text, html=page); sent += 1
                c.execute('UPDATE next_reminders SET last_mailed=? WHERE user_id=?', (today, r['user_id'])); c.commit()
            except Exception:
                pass
            continue
        introduce(c, r['user_id'], now)
        n = counts(c, r['user_id'], now)
        if r['user_id'] in chosen and not n['due'] and not n['new']:
            continue  # nothing to review at the chosen time: the day's own hour may still find some
        c.execute('UPDATE next_reminders SET last_sent=? WHERE user_id=?', (today, r['user_id']))
        c.commit()
        if not n['due'] and not n['new'] or weekly(c, r['user_id'], now):  # Sunday evening: the weekly mail said it already
            continue
        if n['due'] + n['new'] > BATCH:  # piled up: the first 40 is a session that can be done, not the whole heap
            first = minutes_for(min(n['due'], BATCH), max(0, BATCH - n['due']), answer_seconds(c, r['user_id'], now))
            say = f"先复习最要紧的 {BATCH} 个，大约 {first} 分钟。最容易忘的排在前面，做完这些今天就可以停，剩下的之后几天接着来。"
            subject = f"语流 · 先复习最要紧的 {BATCH} 个，约 {first} 分钟"
        else:
            say = (f"今天有 {n['due']} 个单词该复习了" + (f"，还有 {n['new']} 个新词" if n['new'] else '') +
                   f"，大约 {n['minutes']} 分钟。记忆曲线到点了，现在复习效果最好。")
            subject = f"语流 · 今天有 {n['due'] + n['new']} 个单词等你"
        # 其他复习 (练习 → 复习) is counted apart; a line in the same mail when some are due, never a mail of its own
        od = other_counts(c, r['user_id'], now)['due']
        if od:
            say += f"另有 {od} 道错题和句型到期，在「练习 → 复习」里。"
        # the one look of every mail 语流 sends (mail_layout, 「A 简洁卡片」): plain text and HTML with the same words
        # ?from=remind&k=…: the visits a reminder brought back are counted per day and kind, no one's name (语流 B1 / B6)
        k = 'once' if r['user_id'] in chosen else 'review'
        text, page = mail_layout.message([f"{r['username']}，你好：", say], button=('去复习', f'{origin}/?from=remind&k={k}#/review'),
                                         foot=[('不想再收到提醒，可以在「单词 → 调整计划」里关掉', f'{origin}/#/vocab/plan')])
        try:
            send(r['email'], subject, text, html=page)
            sent += 1
            # one date, overwritten: whether a reminder went that day, for the day's counts of who came back (语流 B1)
            c.execute('UPDATE next_reminders SET last_mailed=? WHERE user_id=?', (today, r['user_id'])); c.commit()
        except Exception:
            pass  # a mail outage must not stop the loop; tomorrow is another try
    return sent


# ---------- 提醒统一 (路径 × 场景 第一期 1e, the 内测版 only: nx.phase1; shared notes scenes/b5-reminders.md) ----------
# One place for the reminder: when the learner usually studies (a part of the day, Beijing time: [from, to) and the hour
# it starts at), where they are then, the mail, the calendar and the app's own notification. What it says is today's
# plan, not only the words; in the part of the day of a learner who is out then, 今日 opens on 随身听 (scene_default).
SLOTS = {'morning': (6, 10, 7), 'noon': (11, 14, 12), 'evening': (17, 21, 19), 'night': (21, 24, 22)}
PLACES = ('walk', 'desk')
QUIET_DAYS = 3  # this many days without study: once a week only (the weekday last studied), and no pressing words


def _remind_row(c, uid):
    return c.execute('SELECT slot, place, hour, enabled, updated FROM next_reminders WHERE user_id=?', (uid,)).fetchone()


def scene_default(c, uid, now=None):
    """'listen' in the learner's own part of the day when they said they are out then; None otherwise (B1's 2c)."""
    r = _remind_row(c, uid)
    if not r or r['place'] != 'walk' or r['slot'] not in SLOTS:
        return None
    a, b, _ = SLOTS[r['slot']]
    return 'listen' if a <= datetime.datetime.fromtimestamp(now or time.time(), nx.TZ).hour < b else None


def remind_today(c, uid, now=None, home=None):
    """What a reminder would say now: {title, body, url} from today's plan, None when its 必做 are all done."""
    home = home or nx.home(c, uid)
    plan = home.get('path') or {}
    left = [s for s in plan.get('steps') or [] if s.get('group') == 'must' and not s.get('done')]
    if not left:
        return None
    r = _remind_row(c, uid)
    walk = bool(r and r['place'] == 'walk')
    mins = plan.get('left_minutes') or sum(s.get('minutes') or 0 for s in left)
    names = [s['title'].split(' · ')[0] for s in left]
    ear = [s for s in left if s.get('listen') is not None]
    if walk and ear:  # the minutes of what can be heard only
        return {'title': f"语流 · 路上听一听，约 {sum(s.get('minutes') or 0 for s in ear) or mins} 分钟",
                'body': '今天能听的：' + '、'.join(s['title'].split(' · ')[0] for s in ear[:3]) + '。', 'url': '#/walk'}
    return {'title': f'语流 · 今天的计划，约 {mins} 分钟', 'body': f'还有 {len(left)} 项：' + '、'.join(names[:3]) + ('等' if len(names) > 3 else '') + '。', 'url': '#/'}


def remind(c, uid, now=None):
    """我的 → 提醒 (one screen) and the apps' notification: the settings and what a reminder says now."""
    if not nx.phase1():
        return nx.PHASE1_OFF
    base, r = reminder(c, uid, now), _remind_row(c, uid)
    return {'slot': r['slot'] if r else None, 'place': r['place'] if r else None, 'hour': base['hour'], 'mail': base['enabled'],
            'has_email': base['has_email'], 'once': base['once'], 'slots': {k: list(v) for k, v in SLOTS.items()},
            'today': remind_today(c, uid, now)}, 200


def set_remind(c, uid, data, now=None):
    """{slot, hour, place, mail}: each only when sent. A part of the day sets the hour to its own (SLOTS) unless an hour in
    it is sent too; 不用提醒 ('off') turns the mail off."""
    if not nx.phase1():
        return nx.PHASE1_OFF
    now = now or time.time()
    r = _remind_row(c, uid)
    slot = data['slot'] if 'slot' in data else (r['slot'] if r else None)
    place = data['place'] if 'place' in data else (r['place'] if r else None)
    if slot is not None and not isinstance(slot, str) or place is not None and not isinstance(place, str):
        return {'error': '提醒的时段或地点不正确'}, 400
    hour = data['hour'] if 'hour' in data else (r['hour'] if r else 20)
    if 'hour' not in data and slot in SLOTS and ('slot' in data or not SLOTS[slot][0] <= hour < SLOTS[slot][1]):
        hour = SLOTS[slot][2]  # a new part of the day, or an hour set elsewhere (单词 → 调整计划) outside it: the part's own
    mail = bool(data['mail']) if 'mail' in data else bool(r and r['enabled'])
    if slot is not None and slot != 'off' and slot not in SLOTS or place is not None and place not in PLACES:
        return {'error': '提醒的时段或地点不正确'}, 400
    if isinstance(hour, bool) or hour not in REMIND_HOURS or slot in SLOTS and not SLOTS[slot][0] <= hour < SLOTS[slot][1]:
        return {'error': '提醒时间不正确'}, 400
    if slot == 'off':
        mail = False
    if mail and not reminder(c, uid)['has_email']:
        return {'error': '先在账号设置里绑定邮箱，才能收到提醒邮件；也可以用「加到手机日历」'}, 400
    c.execute('INSERT INTO next_reminders(user_id,enabled,hour,updated,slot,place) VALUES(?,?,?,?,?,?) '
              'ON CONFLICT(user_id) DO UPDATE SET enabled=excluded.enabled, hour=excluded.hour, updated=excluded.updated, '
              'slot=excluded.slot, place=excluded.place', (uid, int(mail), hour, now, slot, place))
    c.commit()
    return remind(c, uid, now)


def plan_mail(c, uid, now):
    """The 内测版's daily mail: today's plan (remind_today), or None: nothing left today, 不用提醒, or a quiet spell
    (QUIET_DAYS without study) on a day other than the weekday last studied. Returns (subject, lines, url)."""
    r = _remind_row(c, uid)
    if r and r['slot'] == 'off':
        return None
    today = datetime.datetime.fromtimestamp(now, nx.TZ).date()
    days = __import__('progress_service').study_days(c, uid)
    # the last day studied; never yet: the day the reminder was set (a quiet spell counts from there too)
    last = max(days) if days else (datetime.datetime.fromtimestamp(r['updated'], nx.TZ).date() if r else today)
    quiet = (today - last).days >= QUIET_DAYS
    if quiet and today.weekday() != last.weekday():
        return None
    t = remind_today(c, uid, now)
    if not t:
        return None
    if quiet:  # no pressing: what is there, when they like
        return '语流 · 想回来的时候，从这里开始', ['好久不见。今天的计划已经排好了，不用补以前的，从第一项开始就行。', t['body']], t['url']
    return t['title'], [t['body'] + ('路上听完，回到桌前再做剩下的。' if t['url'] == '#/walk' else '做完一项打一个勾，今天就算学过。')], t['url']


def ics(hour, kind='vocab', minutes=10, at=None):
    """A daily calendar event as a reminder that works on any phone, with no app or email needed.
    kind 'vocab' is the word review alone; 'plan' is the whole daily plan (words, today's material, grammar re-checks).
    at (seconds, 这次什么时候复习): one event at that time instead, the daily one unchanged."""
    import os
    hour = hour if hour in REMIND_HOURS else 20
    minutes = minutes if minutes in nx.MINUTES else 10  # every 每天学习时长 of 我的 (语流 20: 45 and 60 came out as 10)
    origin = os.getenv('FLOW_PUBLIC_URL', 'https://flowlang.cn').rstrip('/')
    start = datetime.datetime.now(nx.TZ).replace(hour=hour, minute=0, second=0, microsecond=0)
    if at:
        start = datetime.datetime.fromtimestamp(at, nx.TZ)
    utc = start.astimezone(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    if kind == 'plan':
        uid, length, summary, url = f'flow-plan-{hour}', minutes, f'语流：今天的学习（约 {minutes} 分钟）', f'{origin}/#/'
        desc, alarm = f'打开今天的计划：到期的单词、今天这篇材料、该复习的语法点，按顺序做完就好。{url}', '语流：今天的学习'
    else:
        uid, length, summary, url = f'flow-vocab-{hour}', 10, '语流：背单词（约 10 分钟）', f'{origin}/#/review'
        desc, alarm = f'按遗忘曲线复习今天到期的单词：{url}', '语流：该复习单词了'
    if at:  # one event: its own UID, no repeat
        uid, summary = f'flow-vocab-once-{int(at)}', '语流：复习单词（约 10 分钟）'
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Flow//daily reminder//ZH', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'BEGIN:VEVENT',
             f'UID:{uid}@flow', f'DTSTAMP:{stamp}', f'DTSTART:{utc}', f'DURATION:PT{length}M', *([] if at else ['RRULE:FREQ=DAILY']),
             f'SUMMARY:{summary}', f'URL:{url}', f'DESCRIPTION:{desc}',
             'BEGIN:VALARM', 'ACTION:DISPLAY', f'DESCRIPTION:{alarm}', 'TRIGGER:PT0M', 'END:VALARM', 'END:VEVENT', 'END:VCALENDAR']
    return '\r\n'.join(_fold(x) for x in lines) + '\r\n'


def _fold(line, limit=75):
    """RFC 5545 line folding: at most 75 octets per line, continuation lines start with a space, never inside a character."""
    out, cur = [], ''
    for ch in line:
        if len((cur + ch).encode()) > (limit if not out else limit - 1):
            out.append(cur); cur = ''
        cur += ch
    out.append(cur)
    return '\r\n '.join(out)


# ---------- routing ----------

def get(c, uid, path, q):
    one = lambda k, d='': (q.get(k) or [d])[0]
    if path == '/api/next/vocab/test':
        return test_items(), 200
    if not uid:
        return ({'error': '请先登录'}, 401) if path.startswith('/api/next/vocab') else None
    if path == '/api/next/vocab':
        return overview(c, uid), 200
    if path == '/api/next/vocab/card':
        return detail(c, uid, int(one('id', '0') or 0))
    if path == '/api/next/review':
        return queue(c, uid, more=one('more') == '1', part='other' if one('part') == 'other' else 'words'), 200
    return None


def post_public(c, uid, path, data):
    if path == '/api/next/vocab/test':
        return score_test(c, uid, data)
    return None


def post(c, uid, path, data):
    if path == '/api/next/vocab/plan':
        return save_plan(c, uid, data)
    if path == '/api/next/vocab/add':
        return add_many(c, uid, data)
    if path == '/api/next/vocab/examples':
        return ai_examples(c, uid, data)
    if path == '/api/next/vocab/reminder':
        return set_reminder(c, uid, data)
    if path == '/api/next/vocab/reminder/once':
        return set_once(c, uid, data)
    if path == '/api/next/remind':  # 提醒统一 (第一期 1e, the 内测版 only)
        return set_remind(c, uid, data)
    if path == '/api/next/vocab/import':
        return import_words(c, uid, data)
    if path == '/api/next/vocab/known':
        return set_known(c, uid, data)
    if path == '/api/next/vocab/extra-flag':
        return flag_extra(c, uid, data)
    if path == '/api/next/vocab/extra-unflag':
        return unflag_extra(c, uid, data)
    if path == '/api/next/vocab/image-flag':
        return flag_image(c, uid, data)
    if path == '/api/next/vocab/image-unflag':
        return unflag_image(c, uid, data)
    if path == '/api/next/vocab/more':
        return more_new(c, uid, data)
    if path == '/api/next/review':
        return rate(c, uid, data)
    if path == '/api/next/review/undo':
        return undo(c, uid, data)
    return None
