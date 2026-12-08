#!/usr/bin/env python3
"""Put the implicit AI-generation label (隐式标识, aigc_label.mp4) into narration recordings made before it existed.

    python3 tools/label_narration_audio.py <audio dir>                          # dry run (the default): count only
    python3 tools/label_narration_audio.py <audio dir> --dry-run                # the same, said out loud
    python3 tools/label_narration_audio.py <audio dir> --write --backup <dir>   # label them; originals copied first

<audio dir> is FLOW_AUDIO_DIR (or the master copy ~/Flow-media/tts/audio): <voice>/<id>.m4a for the 1x narration and
s075/<voice>/<id>.m4a, s060/<voice>/<id>.m4a for the slow ones. ProduceID is flow-pack-<id>, or flow-pack-<s075|s060>-<id>
(tools/gen_audio.produce_id, which labels every new recording the same way). Timing .json files are not touched, and
neither are the audio frames. A file that already has the label is skipped; one whose boxes cannot be read safely is
left as it is and named. --write needs --backup: every file is copied there (same relative path) before it is
replaced atomically, so `cp -a <backup>/. <audio dir>/` undoes it.

On a server this changes files both sites serve and that phones and the R2 copy keep: a server change, run by A1 once
A0 or the owner has said yes, as the site's user (www), with the R2 copy pushed again after it.
"""
import os, re, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'flow'))
import aigc_label  # noqa: E402

VOICES = ('us-f', 'us-m', 'uk-f', 'uk-m')
SLOW = ('s075', 's060')
ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')


def produce_id(pid, slow=''):
    return f'flow-pack-{slow}-{pid}' if slow else f'flow-pack-{pid}'


def files(root):
    """(path, ProduceID) of every narration m4a under root, 1x first."""
    for slow in ('',) + SLOW:
        for v in VOICES:
            for f in sorted((root / slow / v if slow else root / v).glob('*.m4a')):
                if ID.fullmatch(f.stem):
                    yield f, produce_id(f.stem, slow)


def main(argv):
    if not argv or argv[0].startswith('-'):
        sys.exit(__doc__)
    root, write = Path(argv[0]), '--write' in argv
    backup = Path(argv[argv.index('--backup') + 1]) if '--backup' in argv and argv.index('--backup') + 1 < len(argv) else None
    if write and backup is None:
        sys.exit('--write needs --backup <dir>')
    done = skipped = bad = 0
    for f, pid in files(root):
        data = f.read_bytes()
        if aigc_label.read_mp4(data) is not None:
            skipped += 1
            continue
        out = aigc_label.mp4(data, pid)
        if out == data:
            bad += 1
            print('left as it is (boxes not read safely):', f)
            continue
        if write:
            keep = backup / f.relative_to(root)
            keep.parent.mkdir(parents=True, exist_ok=True)
            if not keep.exists():
                shutil.copy2(f, keep)
            tmp = f.with_suffix('.m4a.tmp')
            tmp.write_bytes(out)
            os.replace(tmp, f)
        done += 1
    print(f'{"labelled" if write else "to label"}: {done}, already labelled: {skipped}, left as they are: {bad}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
