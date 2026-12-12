"""随身听 (按场景学, phase 1): one lesson as one audio file, with its chapters (scenes/f4-mix.md in the design notes).

A lesson is played from a pocket with the screen locked, so it is one file: the pauses to recall are silence inside it
(a page's timer is not reliable in the background), and 「下一段」 is a jump to the next chapter's start.

How it is made, nothing decoded or re-encoded:
- Every source is AAC-LC, 24 kHz, mono: the word sprites (tools/gen_word_audio.py), the Kokoro narration, and the
  server voice once ffmpeg has turned its MP3 into AAC (tts_aac below). Their frames are copied out (word_clip's
  tables), silence is the encoder's own silent frame (00d00007, 4 bytes: found in every recording), and the frames are
  written as one MP4 (.m4a, moov first). MP4 rather than ADTS: its length and seek points are exact, so Safari's
  progress bar and a jump to a chapter land where they should.
- A cut keeps PAD seconds of the recording's own quiet before the sound and TAIL after it: the first and last frame of
  a cut decode without their neighbour (MDCT overlap), and that half-frame falls in quiet.
- Two layers, so new kinds of listening (dialogues, podcasts, stories, reciting) need no new mixing: a segment kind is
  a function in KINDS that turns the segment into atoms; atoms are word / sentence / tts / silence.

Files: the finished lesson is the learner's (it lists their words), so it is kept in the data folder
(data/listen/<user>/, which ops.backup skips) and served to them only, like a learner's own articles' voice. Kept for
KEEP_DAYS, then made again when asked for; deleted with the account (account_data.forget → forget).
Pieces the server voice made are kept for everyone under <audio>/tts/aac/<voice>/ (the folder the Flow process may
write on 香港); tts_service.prune (30 days) looks only at tts/<voice>/*.mp3, so these are never pruned.
"""
import datetime, hashlib, json, os, re, shutil, struct, subprocess, tempfile, threading, time
from pathlib import Path

import next_service as nx

RATE, SFI, AOT, CHANNELS = 24000, 6, 2, 1   # AAC-LC, 24 kHz, mono: every recording Flow has
FRAME = 1024                                # samples per AAC frame
SILENT = bytes.fromhex('00d00007')          # an AAC-LC mono frame of digital silence
PAD, TAIL = 0.12, 0.08                      # seconds of a recording's own quiet kept before and after a cut
KEEP_DAYS = 3                               # a finished lesson file; made again from its plan when asked for later
LESSON_DAYS = 7                             # a lesson's chapters, for 「听过」 sent late from an offline phone (B1)
RETRY = 600                                 # seconds before pieces that could not be made are tried again
LENGTHS = (10, 20)
ZH_VOICE = 'zh-xc'                          # the Chinese voice (tts_service.ZH_VOICES); the user picks after samples
AI_NOTE = '以下语音由 AI 合成'               # the lesson's first words (b7-cost.md §3)
NAME = re.compile(r'[0-9a-f]{32}\.(?:m4a|mp4)')  # .mp4 is the same file (as narration has both)
LESSON = re.compile(r'[0-9A-Za-z_-]{8,64}')

# seconds of silence in a word's script (b2-words.md §2): word → 0.6 → word → recall → 中文 → 0.5 → example → 0.5 → word
GAP_REPEAT, GAP_AFTER_ZH, GAP_AFTER_EXAMPLE, GAP_WORDS, GAP_CHAPTER = 0.6, 0.5, 0.5, 1.0, 1.5
GAP_SENTENCE = 0.4


class Missing(Exception):
    """A piece of audio this server does not have (and may not make now)."""


# ---------- frames ----------

def seconds(frames):
    return frames * FRAME / RATE


def silence(sec):
    return [SILENT] * max(0, round(sec * RATE / FRAME))


def _config_ok(aot, sfi, ch):
    return (aot, sfi, ch) == (AOT, SFI, CHANNELS)


def cut(path, start, end, pad=PAD, tail=TAIL):
    """Raw AAC frames of [start, end] seconds (presentation time) of an MP4 recording, with pad/tail of its own quiet."""
    import word_clip
    from bisect import bisect_right
    p = Path(path)
    buf, scale, offsets, sizes, starts, durs, prime, aot, sfi, ch = word_clip._tables(str(p), p.stat().st_mtime_ns)
    if not _config_ok(aot, sfi, ch) or scale != RATE:
        raise Missing('format')
    frame = lambda t: max(0, min(len(starts) - 1, bisect_right(starts, t) - 1))
    if not 0 <= start < end:
        raise Missing('timing')
    first, last = frame(prime + max(0.0, start - pad) * scale), frame(prime + (end + tail) * scale)
    return [buf[offsets[k]:offsets[k] + sizes[k]] for k in range(first, last + 1)]


def adts_frames(data):
    """Raw frames of an ADTS stream (what ffmpeg writes with -f adts); Missing when it is not AAC-LC 24 kHz mono."""
    out, i = [], 0
    while i + 7 <= len(data):
        if data[i] != 0xFF or data[i + 1] & 0xF0 != 0xF0:
            raise Missing('adts')
        aot, sfi, ch = (data[i + 2] >> 6) + 1, (data[i + 2] >> 2) & 15, ((data[i + 2] & 1) << 2) | (data[i + 3] >> 6)
        n = ((data[i + 3] & 3) << 11) | (data[i + 4] << 3) | (data[i + 5] >> 5)
        head = 7 if data[i + 1] & 1 else 9
        if not _config_ok(aot, sfi, ch) or n < head or i + n > len(data):
            raise Missing('adts')
        out.append(data[i + head:i + n])
        i += n
    if not out:
        raise Missing('adts')
    return out


# ---------- MP4 ----------

def _box(kind, *parts):
    body = b''.join(parts)
    return struct.pack('>I4s', 8 + len(body), kind) + body


def _full(kind, version, flags, *parts):
    return _box(kind, struct.pack('>I', (version << 24) | flags), *parts)


def _desc(tag, body):
    n = len(body)
    size = bytes([0x80 | (n >> 21) & 0x7F, 0x80 | (n >> 14) & 0x7F, 0x80 | (n >> 7) & 0x7F, n & 0x7F])
    return bytes([tag]) + size + body


def _esds(bitrate):
    asc = ((AOT << 11) | (SFI << 7) | (CHANNELS << 3)).to_bytes(2, 'big')
    dec = struct.pack('>BB', 0x40, 0x15) + (1536).to_bytes(3, 'big') + struct.pack('>II', bitrate, bitrate) + _desc(5, asc)
    return _full(b'esds', 0, 0, _desc(3, struct.pack('>HB', 1, 0) + _desc(4, dec) + _desc(6, b'\x02')))


def _ilst_aigc(value):
    """iTunes-style free-form tag ----:com.apple.iTunes:AIGC = the same AIGC JSON the MP3s carry (aigc_label)."""
    item = _box(b'----', _full(b'mean', 0, 0, b'com.apple.iTunes'), _full(b'name', 0, 0, b'AIGC'),
                _box(b'data', struct.pack('>II', 1, 0), value))
    hdlr = _full(b'hdlr', 0, 0, b'\0' * 4, b'mdir', b'appl', b'\0' * 9)
    return _box(b'udta', _full(b'meta', 0, 0, hdlr, _box(b'ilst', item)))


def mp4(frames, label=None, chunk=48):
    """One-track MP4 (moov first) of raw AAC-LC 24 kHz mono frames; label: an AIGC value (bytes) for the file's tags."""
    n = len(frames)
    if not n:
        raise ValueError('no audio')
    sizes = [len(f) for f in frames]
    duration = n * FRAME
    bitrate = int(sum(sizes) * 8 / max(seconds(n), 0.001))
    groups = [(k, min(chunk, n - k)) for k in range(0, n, chunk)]
    stsc = [(1, groups[0][1])]
    if len(groups) > 1 and groups[-1][1] != groups[0][1]:
        stsc.append((len(groups), groups[-1][1]))
    entry = _box(b'mp4a', b'\0' * 6, struct.pack('>HHH4sHHHHI', 1, 0, 0, b'\0' * 4, CHANNELS, 16, 0, 0, RATE << 16), _esds(bitrate))

    def moov(offset):
        stco = struct.pack('>I', len(groups)) + b''.join(struct.pack('>I', offset + _starts[k]) for k, _ in groups)
        stbl = _box(b'stbl',
                    _full(b'stsd', 0, 0, struct.pack('>I', 1), entry),
                    _full(b'stts', 0, 0, struct.pack('>III', 1, n, FRAME)),
                    _full(b'stsc', 0, 0, struct.pack('>I', len(stsc)), *(struct.pack('>III', a, b, 1) for a, b in stsc)),
                    _full(b'stsz', 0, 0, struct.pack('>II', 0, n), struct.pack(f'>{n}I', *sizes)),
                    _full(b'stco', 0, 0, stco))
        minf = _box(b'minf', _full(b'smhd', 0, 0, b'\0' * 4),
                    _box(b'dinf', _full(b'dref', 0, 0, struct.pack('>I', 1), _full(b'url ', 0, 1))), stbl)
        mdia = _box(b'mdia', _full(b'mdhd', 0, 0, struct.pack('>IIIIHH', 0, 0, RATE, duration, 0x55C4, 0)),
                    _full(b'hdlr', 0, 0, b'\0' * 4, b'soun', b'\0' * 12, b'Flow\0'), minf)
        matrix = struct.pack('>9I', 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
        tkhd = _full(b'tkhd', 0, 3, struct.pack('>IIIII', 0, 0, 1, 0, duration), b'\0' * 8, struct.pack('>HHHH', 0, 0, 0x0100, 0), matrix, b'\0' * 8)
        mvhd = _full(b'mvhd', 0, 0, struct.pack('>IIII', 0, 0, RATE, duration), struct.pack('>IH', 0x10000, 0x0100), b'\0' * 10, matrix, b'\0' * 24, struct.pack('>I', 2))
        return _box(b'moov', mvhd, _box(b'trak', tkhd, mdia), *([_ilst_aigc(label)] if label else []))

    _starts, at = {}, 0
    for k, size in enumerate(sizes):
        if k % chunk == 0:
            _starts[k] = at
        at += size
    ftyp = _box(b'ftyp', b'M4A ', struct.pack('>I', 0), b'M4A isomiso2mp41')
    head = len(ftyp) + len(moov(0)) + 8  # stco entries are 32-bit, so the moov's size does not depend on the offsets
    return ftyp + moov(head) + struct.pack('>I4s', 8 + sum(sizes), b'mdat') + b''.join(frames)


# ---------- pieces ----------

def _accent(voice):
    return 'uk' if str(voice).startswith('uk') else 'us'


def word_frames(norm, voice):
    """A word's pronunciation from its sprite (the learner's accent, else the other one)."""
    import vocab_service as vs
    found = vs.word_audio(norm or '')
    for accent in (_accent(voice), 'us', 'uk'):
        if accent in found:
            sprite, start, end = found[accent][:3]
            f = vs.word_audio_file(accent, sprite)
            if f and f.is_file():
                return cut(f, start, end)
    raise Missing('word')


SLOW = {0.75: 's075', 0.6: 's060'}  # the slow narration (Kokoro, read slowly; B3): <audio>/s075/<voice>/<id>.m4a and .json


def _narration(voice, pack, ext, speed=1):
    if speed == 1:
        return nx.audio_file(voice, pack, ext)
    if SLOW.get(speed) and voice in nx.VOICES and nx.NARRATION_ID.fullmatch(pack or '') and ext in ('m4a', 'json'):
        rel = f'{SLOW[speed]}/{voice}/{pack}.{ext}'
        return __import__('media').path(rel, nx.AUDIO_DIR / rel)  # from R2 too once it is listed there
    return None


def _voices(pack, speed=1):
    if speed == 1:
        return nx.audio_index()[0].get(pack) or []
    try:
        f = __import__('media').path('index-slow.json', nx.AUDIO_DIR / 'index-slow.json')
        return json.loads(f.read_text()).get(pack, {}).get(SLOW.get(speed), []) if f else []
    except (OSError, ValueError, AttributeError):
        return []


def _timings(voice, pack, speed=1):
    f = _narration(voice, pack, 'json', speed)
    if not f:
        raise Missing('narration')
    return json.loads(f.read_text())


def sentence_count(voice, pack, speed=1):
    """How many sentences a material's narration has (in this voice, else another that has it); 0 when none here."""
    index = _voices(pack, speed)
    for v in [voice] + [x for x in index if x != voice]:
        if v in index:
            try:
                return len(_timings(v, pack, speed)['sentences'])
            except (Missing, OSError, ValueError, KeyError, TypeError):
                continue
    return 0


def sentence_text(pack, i):
    """The words of sentence i of a narrated material (for the page to show), or None."""
    try:
        found = __import__('vocab_service').examples_index()[1].get(pack)
        return found[1][i] if found else None
    except (IndexError, TypeError, KeyError):
        return None


def sentence_frames(voice, pack, i, j=None, speed=1, words=None):
    """Sentence i (to j) of a material's narration in this voice (at this speed), else in another voice that has it.
    words=n: only the first n words of sentence i (from the narration's word timings; 背课文 「接下句」)."""
    index = _voices(pack, speed)
    for v in [voice] + [x for x in index if x != voice]:
        if v not in index:
            continue
        try:
            sents = _timings(v, pack, speed)['sentences']
            a, b = sents[i], sents[i if j is None else j]
            end = b['e'] if not words else a['w'][min(int(words), len(a['w'])) - 1][2]
            f = _narration(v, pack, 'm4a', speed)
            if f and f.is_file():
                return cut(f, a['s'], end, pad=0.1, tail=0.15 if not words else 0.08)
        except (Missing, OSError, ValueError, KeyError, IndexError, TypeError):
            continue
    raise Missing('narration')


def aac_dir():
    import tts_service
    return tts_service.directory() / 'aac'


def ffmpeg():
    return os.getenv('FLOW_FFMPEG', '').strip() or shutil.which('ffmpeg') or ''


def transcode(mp3):
    """MP3 bytes → ADTS AAC-LC 24 kHz mono (what every recording here is). Needs ffmpeg (香港: 6.1.1, 2026-12-01)."""
    exe = ffmpeg()
    if not exe:
        raise Missing('ffmpeg')
    r = subprocess.run([exe, '-hide_banner', '-loglevel', 'error', '-f', 'mp3', '-i', 'pipe:0', '-vn', '-ac', '1', '-ar', str(RATE),
                        '-c:a', 'aac', '-profile:a', 'aac_low', '-b:a', '32k', '-f', 'adts', 'pipe:1'],
                       input=mp3, capture_output=True, timeout=60)
    if r.returncode or not r.stdout:
        raise Missing('transcode')
    adts_frames(r.stdout)  # checks it
    return r.stdout


def tts_file(text, voice):
    import tts_service
    return aac_dir() / voice / (tts_service.name_of(text, voice)[:-4] + '.aac')


def _zh(voice):
    return str(voice).startswith('zh')


def tts_frames(text, voice):
    """A sentence in the server voice, from the AAC kept for everyone; Missing when it has not been made."""
    f = tts_file(tts_service_norm(text), voice)
    try:
        return adts_frames(f.read_bytes())
    except (OSError, Missing):
        raise Missing('zh' if _zh(voice) else 'tts')


def tts_service_norm(text):
    return __import__('tts_service').norm(text)


def make_tts(c, who, text, voice):
    """Make (or find) a sentence's AAC: the server voice's MP3 (tts_service.ensure: caps, costs, the AI label), then
    ffmpeg. Raises Missing when it cannot be had now (cap, gateway, no ffmpeg, folder)."""
    import tts_service
    text = tts_service.norm(text)
    f = tts_file(text, voice)
    if f.is_file():
        return False
    if voice not in tts_service.VOICES and voice not in getattr(tts_service, 'ZH_VOICES', {}):
        raise Missing('voice')  # ensure() would say it in another voice instead
    try:
        _, made = tts_service.ensure(c, who, text, voice)
        mp3 = tts_service.directory() / voice / tts_service.name_of(text, voice)
        data = transcode(mp3.read_bytes())
        f.parent.mkdir(parents=True, exist_ok=True)
        tts_service._store(f, data)
    except Missing:
        raise
    except Exception as e:  # noqa: BLE001  (caps, gateway, folder, ffmpeg's time limit, the database): left out for now
        raise Missing(type(e).__name__)
    return made


# ---------- a learner's own articles (imports): their voice is theirs only ----------
# D2 (2026-12-02, scenes/f4-imports-privacy.md): no text goes to the voice service beyond what importing already sends
# (tts_service.start_pack); the AAC copy is made on this server (ffmpeg) and kept next to the learner's own MP3s
# (data/tts-own/<id>/aac/<voice>/), for them only, 60 days, and goes with the article (forget_pack) or the account
# (tts_service.forget removes the whole folder). A lesson's chapters keep which article and which sentence, never its
# words. Not for an account under 14 whose guardian has not agreed (privacy_service.needs_guardian).
OWN_DAYS = 60          # an own sentence's AAC, as its MP3 (tts_service.prune)
OWN_WORDS = 180        # about 1½ minutes of an article in a lesson
OWN_RECENT = 14        # days: an article imported or studied this recently


def own_file(uid, text, voice):
    import tts_service
    return tts_service.own_dir(uid) / 'aac' / voice / (tts_service.name_of(tts_service.norm(text), voice)[:-4] + '.aac')


def own_frames(uid, text, voice):
    try:
        return adts_frames(own_file(uid, text, voice).read_bytes())
    except (OSError, Missing):
        raise Missing('own')


def make_own(c, uid, text, voice, pack=None):
    """A sentence of the learner's own article as AAC for them only: its MP3 as importing makes it (tts_service.ensure
    with own=True: the import caps), then ffmpeg here. Missing when it cannot be had now. Checked against the article
    first: one deleted meanwhile (or with the account) is never sent or made again."""
    import tts_service
    text = tts_service.norm(text)
    if voice not in tts_service.VOICES:
        raise Missing('voice')
    article = _own_article(c, uid, pack)
    if not article or text not in (tts_service.norm(x) for x in nx.sentences(article[0])):
        raise Missing('gone')
    f = own_file(uid, text, voice)
    if f.is_file():
        return False
    try:
        _, made = tts_service.ensure(c, uid, text, voice, own=True, version=article[1])
        data = transcode((tts_service.own_dir(uid) / voice / tts_service.name_of(text, voice)).read_bytes())
        tts_service.store_for_pack(c, uid, article[1], f, data)
    except Missing:
        raise
    except Exception as e:  # noqa: BLE001  (caps, gateway, folder, ffmpeg): this sentence is left out for now
        raise Missing(type(e).__name__)
    return made


def _own_body(c, uid, pack):
    article = _own_article(c, uid, pack)
    return article[0] if article else None


def _own_article(c, uid, pack):
    """The words of the learner's own article (an import of theirs), or None."""
    row = c.execute("SELECT content, created FROM lab_packs WHERE id=? AND owner=? AND origin='import'", (str(pack or ''), uid)).fetchone()
    try:
        return (str(json.loads(row[0]).get('body') or ''), (pack, row[1])) if row else None
    except ValueError:
        return None


def forget_pack(uid, pack, body=''):
    """An import deleted (import_service.delete): the lessons and day's pins that name it, every lesson file of the
    learner's (a rebuilt lesson leaves its older file behind, which may hold the article too; they are made again on
    the next request), and its sentences' AAC copies go now, not after their days."""
    import tts_service
    d = folder(uid)
    for f in list(d.glob('lesson-*.json')) + list(d.glob('today-*.json')):
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        out = data.get('out') if 'out' in data or 'plan' in data else data
        segs = ((data.get('plan') or {}).get('segments') or []) if isinstance(data.get('plan'), dict) else []
        items = [i for ch in ((out or {}).get('chapters') or []) for i in ch.get('items') or []]
        if any(isinstance(x, dict) and x.get('pack') == pack for x in segs + items):
            try:
                f.unlink()
            except OSError:
                pass
    for f in d.glob('*.m4a'):
        try:
            f.unlink()
        except OSError:
            pass
    for sent in nx.sentences(body or ''):
        for v in tts_service.VOICES:
            try:
                own_file(uid, sent, v).unlink()
            except OSError:
                pass


def own_segment(c, uid, now=None):
    """The 「你导入的文章」 part of today's lesson, or None: the article imported or studied most recently (within
    OWN_RECENT days), about OWN_WORDS of it, a different stretch each day. Only which article and which sentences: the
    words are read from the article when the lesson is made."""
    user = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    try:
        if not user or __import__('privacy_service').needs_guardian(dict(user)):
            return None
    except Exception:  # noqa: BLE001
        return None
    now = now or time.time()
    rows = c.execute("SELECT p.id, p.content, p.created, (SELECT MAX(g.created) FROM next_progress g WHERE g.user_id=? AND g.pack=p.id) "
                     "AS used FROM lab_packs p WHERE p.owner=? AND p.origin='import'", (uid, uid)).fetchall()
    rows = sorted(rows, key=lambda r: -max(r['created'] or 0, r['used'] or 0))
    for r in rows:
        if max(r['created'] or 0, r['used'] or 0) < now - OWN_RECENT * 86400:
            break
        try:
            sents = nx.sentences(str(json.loads(r['content']).get('body') or ''))
        except ValueError:
            continue
        parts, part, n = [], [], 0
        for i, sent in enumerate(sents):
            if not LETTERS_RE.search(sent):
                continue
            part.append(i); n += len(sent.split())
            if n >= OWN_WORDS:
                parts.append(part); part, n = [], 0
        if part:
            if parts and n < OWN_WORDS // 3:  # a short tail goes with the stretch before it
                parts[-1] += part
            else:
                parts.append(part)
        if parts:
            day = datetime.datetime.fromtimestamp(now, nx.TZ).date().toordinal()  # the learner's day (Beijing)
            return {'kind': 'own', 'title': '你导入的文章', 'pack': r['id'], 'sentences': parts[day % len(parts)]}
    return None


LETTERS_RE = re.compile(r'[A-Za-z]{2}')


def kind_own(c, uid, seg, voice):
    """你导入的文章: its sentences one by one in the learner's voice. Entries carry no words (D2)."""
    body = _own_body(c, uid, seg.get('pack'))
    user = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
    try:
        if body is None or not user or __import__('privacy_service').needs_guardian(dict(user)):
            return []  # (checked again: a pinned plan from before a change)
    except Exception:  # noqa: BLE001
        return []
    sents = nx.sentences(body)
    voice = seg.get('voice') or voice
    out = []
    for i in seg.get('sentences') or []:
        if isinstance(i, int) and 0 <= i < len(sents):
            out.append(({'pack': seg['pack'], 'i': i, 'own': True}, [('own', sents[i], voice, uid, seg['pack']), ('silence', GAP_SENTENCE)]))
    return out


# ---------- segments → atoms ----------
# An atom: ('word', norm, voice?) · ('sentence', pack, i, j, speed?, voice?, words?) · ('tts', text, voice) · ('silence', seconds)
# · ('opt', [atoms]): all of them, or nothing when one is missing (an example: the word is played without it).
# Each segment kind gives [(item or None, [atoms])]: an item is a chapter's entry (a word, a sentence, a line).

def _norm(c, uid, item):
    if item.get('norm'):
        return item['norm']
    r = c.execute('SELECT norm FROM next_cards WHERE id=? AND user_id=?', (item.get('card'), uid)).fetchone() if item.get('card') else None
    return r['norm'] if r else nx.WORD.findall(str(item.get('text') or '').lower())[0] if nx.WORD.findall(str(item.get('text') or '')) else ''


def _word_entry(c, uid, item):
    return {'word': item.get('text'), 'card': item.get('card'), 'zh': item.get('zh'), 'zh_ai': bool(item.get('zh_ai'))}  # the page marks it AI生成


def _pause(item):
    return item.get('pause') if isinstance(item.get('pause'), (int, float)) else 3


def kind_words(c, uid, seg, base):
    """单词 第 N 组: the full script of each word (b2-words.md §2)."""
    out = []
    for item in seg.get('items') or []:
        voice = item.get('voice') or seg.get('voice') or base
        w = ('word', _norm(c, uid, item), voice)
        atoms = [w, ('silence', GAP_REPEAT), w, ('silence', _pause(item)), ('tts', item.get('zh') or '', ZH_VOICE)]
        ex = item.get('example') or None
        if ex and ex.get('pack') is not None and ex.get('i') is not None:
            atoms.append(('opt', [('silence', GAP_AFTER_ZH), ('sentence', ex['pack'], int(ex['i']), None, 1, voice)]))
        elif ex and ex.get('text'):
            atoms.append(('opt', [('silence', GAP_AFTER_ZH), ('tts', ex['text'], voice)]))
        atoms += [('silence', GAP_AFTER_EXAMPLE), w, ('silence', GAP_WORDS)]
        out.append((_word_entry(c, uid, item), atoms))
    return out


def kind_review(c, uid, seg, base):
    """快过 / 总过: word → recall → 中文."""
    out = []
    for item in seg.get('items') or []:
        voice = item.get('voice') or seg.get('voice') or base
        out.append((_word_entry(c, uid, item), [('word', _norm(c, uid, item), voice), ('silence', _pause(item)),
                                                  ('tts', item.get('zh') or '', ZH_VOICE), ('silence', GAP_WORDS)]))
    return out


def kind_listen(c, uid, seg, voice):
    """精听: a material's narration sentence by sentence, once at each speed in turn ({pack, speed: [0.75, 1]}: slow
    first, then as written). A speed without its recording here is left out."""
    pack, voice = seg.get('pack'), seg.get('voice') or voice
    out = []
    for speed in seg.get('speed') or [1]:
        out += [({'pack': pack, 'i': i, 'speed': speed, 'text': sentence_text(pack, i)},
                 [('sentence', pack, i, None, speed, voice), ('silence', GAP_SENTENCE)]) for i in range(sentence_count(voice, pack, speed))]
    return out


def kind_lines(c, uid, seg, voice):
    """对话、播客、故事: lines in one or more voices, [{voice?, text, speaker?, pause?}] (a Chinese line: voice zh-xc)."""
    out = []
    for k, line in enumerate(seg.get('items') or []):
        v = line.get('voice') or voice
        out.append(({'line': k, 'speaker': line.get('speaker')}, [('tts', line.get('text') or '', v), ('silence', line.get('pause') or GAP_SENTENCE)]))
    return out


# ---------- 背课文 (the recite coach, recite.py; F2): its listening levels, played from a pocket ----------
# A paragraph climbs six levels (recite.LEVELS); four have a 「只听」 form here (F2, recite-coach/plan.md §2.3, §5.2):
#   listen   听熟:   the paragraph sentence by sentence
#   shadow   跟说:   each sentence, then room to say it after the voice
#   next     接下句: the first words of each sentence (3, a short one 2), room to say the rest, then the whole sentence
#   full     整段背: room to say the whole paragraph, then the paragraph as written
# Room to speak: the words at about 130 a minute (recite.seconds_needed's rate) × 1.2, plus a second.
# Built-in texts only for now: their narration has word timings. A pasted text (one voice file per sentence, no
# timings) waits for its own step. Only 「听过」 is kept: a listen never moves a paragraph up (no next_recite_tries).
RECITE_MODES = {'listen': '听熟', 'shadow': '跟说', 'next': '接下句', 'full': '整段背'}
LEVEL_MODE = {1: 'listen', 2: 'shadow', 3: 'next', 4: 'next', 5: 'next', 6: 'full'}
PLAIN = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?[,.;!?]?")  # a word the narration's timings count as one word (gen_audio WORD)


def room(text):
    """Seconds of silence for the learner to say `text`."""
    n = len(__import__('recite').words(text or ''))
    return round(n / 130 * 60 * 1.2 + 1, 1)


def first_words(text):
    """How many words 「接下句」 says of a sentence (3; 2 of a short one), or 0 when it cannot be cut safely: the narration's
    word timings are estimates that skip numbers, split hyphenated words and leave out a speaker's label, so a cut is
    made only where the words up to it are plain ones and nothing earlier in the sentence is a number or a label."""
    tokens = str(text or '').split()
    n = 0 if len(tokens) <= 3 else 2 if len(tokens) <= 6 else 3
    if not n or any(ch.isdigit() for ch in ' '.join(tokens[:n + 1])) or not all(PLAIN.fullmatch(t) for t in tokens[:n + 1]):
        return 0
    return n


def kind_recite(c, uid, seg, voice):
    """背课文: {pack, mode, sentences: [{i, text}]} (recite_segment makes it from the learner's text)."""
    pack, mode = seg.get('pack'), seg.get('mode') if seg.get('mode') in RECITE_MODES else 'listen'
    voice = seg.get('voice') or voice
    sents = [s for s in seg.get('sentences') or [] if isinstance(s, dict) and isinstance(s.get('i'), int)]
    entry = lambda s: {'pack': pack, 'i': s['i'], 'text': s.get('text')}
    say = lambda s: ('sentence', pack, s['i'], None, 1, voice)
    out = []
    if mode == 'full' and sents:
        # room to say the paragraph first; not counted as listening (no pack), and dropped with its chapter when the
        # paragraph itself cannot be played (render: a chapter of gaps only)
        out.append(({'gap': True}, [('silence', room(' '.join(s.get('text') or '' for s in sents)))]))
    for s in sents:
        text = s.get('text') or ''
        n = first_words(text) if mode == 'next' else 0
        if n:
            rest = ' '.join(text.split()[n:])
            atoms = [('opt', [('sentence', pack, s['i'], None, 1, voice, n), ('silence', room(rest))]), say(s), ('silence', 1.0)]
        elif mode in ('shadow', 'next'):  # 接下句 of a sentence too short or too hard to cut: say it after the voice
            atoms = [say(s), ('silence', room(text))]
        else:
            atoms = [say(s), ('silence', GAP_SENTENCE)]
        out.append((entry(s), atoms))
    return out


def _paragraph(states):
    """(paragraph, level) to play, in recite.recommend's order: a started paragraph that is due (lowest level first),
    then one not started, then any other below the top; past every level (not yet 背过): a due one, as 整段背."""
    import recite
    order = [k for k, p in enumerate(states) if p['started'] and p['due'] and p['level'] < recite.TOP]
    order.sort(key=lambda k: (states[k]['level'], k))
    order += [k for k, p in enumerate(states) if not p['started']][:1]
    order += sorted((k for k, p in enumerate(states) if p['started'] and not p['due'] and p['level'] < recite.TOP),
                    key=lambda k: (states[k]['level'], k))
    order += [k for k, p in enumerate(states) if p['level'] >= recite.TOP and p['due']]
    return (order[0], states[order[0]]['level']) if order else (None, None)


def recite_segment(c, uid, voice='us-f'):
    """The 背课文 part of today's lesson, or None: of the learner's texts being learnt (not 背过, not put away, its day not
    passed), in recite's own order (the nearest day first), the first that is a narrated built-in text whose narration
    still matches it sentence for sentence; its paragraph that needs work most, at its level's listening form."""
    try:
        import recite
        rows = c.execute('SELECT * FROM next_recite WHERE user_id=? AND archived IS NULL AND learnt IS NULL', (uid,)).fetchall()
        live = []
        for r in rows:
            s = recite._summary(c, r)
            if s and not s.get('archived') and not s.get('learnt'):
                live.append((s, r))
        live.sort(key=lambda x: recite._nearest(x[0]))
    except Exception:  # noqa: BLE001  (no recite tables, a text whose article is gone: no 背课文 part today)
        return None
    for _, row in live:
        try:
            content, _ = recite._body(c, uid, row['pack'])
            body = str((content or {}).get('body') or '')
            n = sentence_count(voice, row['pack'])
            if not n or n != len(nx.sentences(body)):  # not narrated (an import, a paste), or edited since it was
                continue
            paras = recite.layout(body)
            k, level = _paragraph(recite._states(c, row, len(paras)))
        except Exception:  # noqa: BLE001
            continue
        if k is None:
            continue
        mode = LEVEL_MODE.get(level, 'listen')
        return {'kind': 'recite', 'title': f'背课文 · 第 {k + 1} 段 · {RECITE_MODES[mode]}', 'pack': row['pack'], 'para': k,
                'mode': mode, 'sentences': [{'i': x['i'], 'text': x['text']} for x in paras[k]['sentences']]}
    return None


KINDS = {'words': kind_words, 'review': kind_review, 'listen': kind_listen, 'lines': kind_lines, 'recite': kind_recite, 'own': kind_own}


def atoms_of(c, uid, plan, voice, intro=True):
    """[(chapter head, [(entry, atoms)])] for a lesson plan (listen_words.plan's shape); unknown kinds are skipped."""
    out = []
    if intro:
        out.append(({'kind': 'intro', 'title': '开始'}, [(None, [('tts', AI_NOTE, ZH_VOICE), ('silence', 0.8)])]))
    for seg in plan.get('segments') or []:
        fn = KINDS.get(seg.get('kind'))
        if fn:
            out.append(({'kind': seg['kind'], 'title': seg.get('title') or ''}, fn(c, uid, seg, voice)))
    return out


def _flat(atoms):
    for a in atoms:
        if a[0] == 'opt':
            yield from _flat(a[1])
        else:
            yield a


def tts_needed(chapters):
    return list(dict.fromkeys((a[1], a[2]) for _, entries in chapters for _, atoms in entries for a in _flat(atoms) if a[0] == 'tts' and a[1]))


def own_needed(chapters):
    return list(dict.fromkeys((a[1], a[2], a[3], a[4]) for _, entries in chapters for _, atoms in entries for a in _flat(atoms) if a[0] == 'own' and a[1]))


def render(chapters, voice):
    """(frames, chapters out, left out). An entry whose audio is missing (a word without its sound or its Chinese) is
    left out of the lesson everywhere it comes (a word cannot be recalled without its meaning)."""
    def piece(a):
        if a[0] == 'opt':
            try:
                return [f for x in a[1] for f in piece(x)]
            except Missing:
                return []
        if a[0] == 'silence':
            return silence(a[1])
        if a[0] == 'word':
            return word_frames(a[1], a[2] if len(a) > 2 else voice)
        if a[0] == 'sentence':
            return sentence_frames(a[5] if len(a) > 5 else voice, a[1], a[2], a[3], a[4] if len(a) > 4 else 1, a[6] if len(a) > 6 else None)
        if a[0] == 'tts':
            if not a[1]:
                raise Missing('zh' if _zh(a[2]) else 'text')
            return tts_frames(a[1], a[2])
        if a[0] == 'own':
            return own_frames(a[3], a[1], a[2])
        raise Missing(a[0])

    built, bad = [], {}
    for head, entries in chapters:
        done = []
        for entry, atoms in entries:
            key = (entry or {}).get('card') or (entry or {}).get('word')
            try:
                done.append((entry, [f for a in atoms for f in piece(a)]))
            except Missing as e:
                if key is not None:
                    bad.setdefault(key, (entry, str(e)))
                done.append((entry, None))
        built.append((head, done))
    frames, out = [], []
    for head, done in built:
        keep = [(e, f) for e, f in done if f is not None and ((e or {}).get('card') or (e or {}).get('word')) not in bad]
        if not keep or all((e or {}).get('gap') for e, _ in keep):  # nothing but room to speak: no chapter
            continue
        if out:
            frames += silence(GAP_CHAPTER)
        start, items = len(frames), []
        for entry, f in keep:
            a = len(frames)
            frames += f
            if entry:
                items.append({'start': round(seconds(a), 3), 'end': round(seconds(len(frames)), 3), **{k: v for k, v in entry.items() if v is not None}})
        out.append({**head, 'start': round(seconds(start), 3), 'end': round(seconds(len(frames)), 3), 'items': items})
    left = [{'card': e.get('card'), 'text': e.get('word'), 'why': 'no_zh' if why == 'zh' else 'no_audio'} for e, why in bad.values()]
    return frames, out, left


# ---------- the learner's lessons ----------

def folder(uid):
    return Path(__import__('console_ops').data_dir()) / 'listen' / str(int(uid))


def forget(uid):
    """注销账号: the learner's lessons go with the account."""
    if uid:
        shutil.rmtree(folder(uid), ignore_errors=True)


def prune(uid, now=None):
    """Lesson files after KEEP_DAYS, chapters (lesson-*.json) after LESSON_DAYS, a day's pin after two days."""
    now = now or time.time()
    days = lambda f: LESSON_DAYS if f.name.startswith('lesson-') else 2 if f.name.startswith('today-') else KEEP_DAYS
    d = folder(uid)
    for f in d.glob('*'):
        try:
            if f.stat().st_mtime < now - days(f) * 86400:
                f.unlink()
        except OSError:
            pass
    try:
        d.rmdir()  # only when empty
    except OSError:
        pass


_SWEPT = {'at': 0.0}


def sweep(now=None):
    """Every learner's old lessons (at most once an hour, from any lesson request): a learner who stops listening
    keeps nothing past KEEP_DAYS / LESSON_DAYS. Also forgets pieces that were being made over an hour ago."""
    now = now or time.time()
    if now - _SWEPT['at'] < 3600:
        return
    _SWEPT['at'] = now
    base = Path(__import__('console_ops').data_dir()) / 'listen'
    for d in base.glob('*'):
        if d.name.isdigit():
            prune(int(d.name), now)
    for f in (Path(__import__('console_ops').data_dir()) / 'tts-own').glob('*/aac/*/*.aac'):
        try:
            if f.stat().st_mtime < now - OWN_DAYS * 86400:
                f.unlink()
        except OSError:
            pass
    with _GUARD:
        for k in [k for k, v in _MAKING.items() if now - v['at'] > 3600]:
            _MAKING.pop(k, None)


def audio_file(uid, name):
    """The learner's lesson file for /audio/listen/<name> (.m4a or .mp4), or None (a lesson, or a script of listen_texts)."""
    if not uid or not NAME.fullmatch(name or ''):
        return None
    f = folder(uid) / (name[:-4] + '.m4a')
    if not f.is_file():
        f = folder(uid) / 'pt' / f.name  # 为你写的听力 (listen_texts): kept 7 days, apart from prune's 3
    return f if f.is_file() else None


def _write(f, data):
    f.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=f.parent, prefix='.' + f.name + '.')
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
        os.replace(tmp, f)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build(c, uid, plan, voice, intro=True):
    """The finished lesson for a plan: {lesson, audio, duration, size, minutes, words, chapters, left_out, ai}."""
    chapters = atoms_of(c, uid, plan, voice, intro)
    frames, out, left = render(chapters, voice)
    left = (plan.get('left_out') or []) + left
    if intro and not (out and out[0]['kind'] == 'intro'):
        raise Missing('intro')  # never a lesson without its spoken AI notice
    if not frames or len(out) <= int(bool(intro)):
        return {'lesson': None, 'chapters': [], 'left_out': left, 'why': 'no_words'}
    key = hashlib.sha256(json.dumps([voice, out], sort_keys=True).encode() + b''.join(frames)).hexdigest()[:32]
    name = key + '.m4a'
    f = folder(uid) / name
    if not f.is_file():
        label = __import__('aigc_label').value('flow-listen-' + key[:16])
        _write(f, mp4(frames, label))
    else:
        os.utime(f)
    words = len({i.get('card') for ch in out for i in ch['items'] if i.get('card')})
    return {'lesson': plan.get('lesson'), 'audio': '/audio/listen/' + name, 'duration': round(seconds(len(frames)), 3),
            'size': f.stat().st_size, 'minutes': plan.get('minutes'), 'words': words, 'chapters': out, 'left_out': left, 'ai': True,
            'expires': int(time.time()) + KEEP_DAYS * 86400}


# ---------- GET /api/next/listen-session ----------
_MAKING, _GUARD = {}, threading.Lock()   # (uid, lesson) → {'ready', 'total', 'done', 'failed', 'at'}
_WORKERS = threading.BoundedSemaphore(2)  # lessons whose pieces are being made at once (gateway calls, ffmpeg)


def _pin(uid, minutes):
    return folder(uid) / f'today-{int(minutes)}.json'


def _day():
    return datetime.datetime.now(nx.TZ).date().isoformat()


def _today(uid, minutes):
    """Today's pinned lesson of this length: {'day', 'plan', 'out'?}. The plan is fixed on 「开始」 and given again
    all day (a review done since does not change it); ?next=1 asks for a new one."""
    try:
        d = json.loads(_pin(uid, minutes).read_text())
    except (OSError, ValueError):
        return None
    return d if d.get('day') == _day() and isinstance(d.get('plan'), dict) else None


def _make_missing(uid, key, needs):
    """Make the server-voice pieces a lesson still needs, one by one (a thread: the page asks again meanwhile)."""
    state = _MAKING[key]
    try:
        with _WORKERS:
            c = __import__('tts_service').CONNECT()
            try:
                for kind, text, v, pack in needs:
                    try:
                        if kind == 'own':
                            make_own(c, uid, text, v, pack)
                        else:
                            make_tts(c, uid, text, v)
                    except Exception:  # noqa: BLE001  (Missing and anything else: this piece only)
                        state['failed'] += 1
                    state['ready'] += 1
            finally:
                c.close()
    except Exception:  # noqa: BLE001  (no connection: the next request renders what there is, and tries again later)
        state['failed'] = max(1, state['failed'])
    finally:
        state['done'] = True


def session(c, uid, query, wait=False):
    """GET /api/next/listen-session?minutes=10|20[&next=1] (按场景学 phase 1, the 内测版 only), or ?lesson=pt-… (listen_texts)."""
    if not nx.phase1():
        return nx.PHASE1_OFF
    if not uid:
        return {'error': '登录后才能用随身听'}, 401
    if (query.get('lesson') or [''])[0]:  # 为你写的听力 (listen_texts): pt-<uid>-<YYYYMMDD>, the learner's own only
        return __import__('listen_texts').session(c, uid, query['lesson'][0], wait)
    try:
        minutes = int((query.get('minutes') or ['10'])[0])
    except ValueError:
        minutes = 0
    if minutes not in LENGTHS:
        return {'error': '时长只能是 10 或 20 分钟'}, 400
    sweep()
    pinned = None if (query.get('next') or [''])[0] == '1' else _today(uid, minutes)
    out = (pinned or {}).get('out')
    if out and audio_file(uid, str(out.get('audio', '')).rsplit('/', 1)[-1]):
        return out, 200
    voice = (nx.profile(c, uid) or {}).get('voice') or 'us-f'
    plan = (pinned or {}).get('plan')
    if plan is None:
        try:
            plan = __import__('listen_words').plan(c, uid, minutes)
        except ImportError:
            return {'error': '随身听还没准备好'}, 503
        # after the words: the learner's own article (a stretch of it), then the text being learnt at its level
        parts = [x for x in (own_segment(c, uid), recite_segment(c, uid, voice)) if x]
        if parts:
            plan = {**plan, 'segments': list(plan.get('segments') or []) + parts}
        _write(_pin(uid, minutes), json.dumps({'day': _day(), 'plan': plan}).encode())
    if not plan.get('segments'):
        return {'lesson': None, 'chapters': [], 'left_out': plan.get('left_out') or [], 'why': 'no_words'}, 200
    chapters = atoms_of(c, uid, plan, voice)
    needs = [('tts', t, v, None) for t, v in tts_needed(chapters) if not tts_file(tts_service_norm(t), v).is_file()]
    needs += [('own', t, v, pack) for t, v, who, pack in own_needed(chapters) if who == uid and not own_file(uid, t, v).is_file()]
    key = (uid, plan.get('lesson'))
    state = _MAKING.get(key)
    if needs:
        with _GUARD:
            state = _MAKING.get(key)
            if state and state['done'] and time.time() - state['at'] > RETRY:
                state = None  # what failed a while ago is tried again
            started = state is None
            if started:
                state = _MAKING[key] = {'ready': 0, 'total': len(needs), 'done': False, 'failed': 0, 'at': time.time()}
                t = threading.Thread(target=_make_missing, args=(uid, key, needs), daemon=True)
                t.start()
        if started and wait:
            t.join()
        if started or not state['done']:  # the page asks again in a moment; what could not be made is left out then
            return {'lesson': plan.get('lesson'), 'status': 'preparing', 'ready': state['ready'], 'total': state['total'],
                    'again': f'/api/next/listen-session?minutes={minutes}'}, 202  # without next=1: the same lesson
    try:
        out = build(c, uid, plan, voice)
    except Missing:
        return {'error': '随身听的声音暂时准备不好，过一会儿再试', 'code': 'voice'}, 503
    complete = not needs
    if complete:
        _MAKING.pop(key, None)
    if out.get('audio'):
        if complete:  # a lesson with pieces left out for a passing failure is not kept for the day: tried again later
            _write(_pin(uid, minutes), json.dumps({'day': _day(), 'plan': plan, 'out': out}).encode())
        if LESSON.fullmatch(str(out.get('lesson') or '')):
            _write(folder(uid) / f"lesson-{out['lesson']}.json", json.dumps(out).encode())
        for seg in plan.get('segments') or []:  # an own article deleted while this lesson was made: it goes now
            if seg.get('kind') == 'own' and _own_body(c, uid, seg.get('pack')) is None:
                forget_pack(uid, seg.get('pack'))
                return {'error': '这篇文章已经删掉了，再取一次', 'code': 'again'}, 409
    return out, 200


# ---------- 听了哪几段、多少秒 (for the 「听过」 record, relisten_service) ----------

def lesson(uid, lesson_id):
    if not LESSON.fullmatch(str(lesson_id or '')):
        return None
    try:
        d = json.loads((folder(uid) / f'lesson-{lesson_id}.json').read_text())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get('chapters'), list) else None


MOST_HEARD = 100


def heard(c, uid, lesson_id, played, share=0.6):
    """What a learner heard of a lesson, from the stretches the page says it played since the lesson began
    ([[start, end], ...] in seconds of the file, overlaps allowed: they are merged, so sending them again counts
    nothing twice): [{kind: 'words', card, count, seconds} | {kind: 'listen', pack, count, seconds}], one per card or
    material, at most MOST_HEARD. count: the entries of that card or material played for at least `share` of their
    length (a word comes three times in a lesson); seconds: whole seconds played inside them.
    None when there is no such lesson of this learner's (kept LESSON_DAYS), so the caller can say 404."""
    out_lesson = lesson(uid, lesson_id)
    if not out_lesson:
        return None
    raw = []
    for p in played if isinstance(played, list) else []:
        try:
            a, b = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        a, b = max(0.0, a), min(b, float(out_lesson.get('duration') or 0) + 1)
        if a < b:
            raw.append((a, b))
    spans = []
    for a, b in sorted(raw):
        if spans and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    found = {}
    for ch in out_lesson['chapters']:
        for it in ch['items']:
            length = it['end'] - it['start']
            got = sum(max(0.0, min(b, it['end']) - max(a, it['start'])) for a, b in spans)
            if got <= 0 or length <= 0:
                continue
            # a learner's own article: counted as one 'own' row without its id (nothing of an import is kept there);
            # a sentence of a script written for the learner (listen_texts): each due word in it ('cards')
            keys = [('words', k) for k in it['cards']] if it.get('cards') else [
                ('words', it['card']) if it.get('card') else ('own', None) if it.get('own') else ('listen', it['pack']) if it.get('pack') else None]
            for key in keys:
                if not key:
                    continue
                row = found.setdefault(key, {'kind': key[0], **({} if key[0] == 'own' else {'card' if key[0] == 'words' else 'pack': key[1]}),
                                             'count': 0, 'seconds': 0.0})
                row['count'] += int(min(got, length) >= share * length)
                row['seconds'] += min(got, length)
    return [{**r, 'seconds': int(round(r['seconds']))} for r in found.values()][:MOST_HEARD]
