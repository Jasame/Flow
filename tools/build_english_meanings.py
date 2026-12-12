"""Build the optional English card glosses. No network access at runtime or build time.

Run python3 tools/build_english_meanings.py /path/to/wordnet.zip with WordNet 3.0 from
https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/wordnet.zip
Then run python3 tools/build_dictionary.py to package the index. The generated index includes the complete license from the source archive.
"""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / 'flow' / 'corpus_data'
SHA = 'cbda5ea6eef7f36a97a43d4a75f85e07fccbb4f23657d27b4ccbc93e2646ab59'
POS = {'1': 'n', '2': 'v', '3': 'adj', '4': 'adv', '5': 'adj'}
FILES = {'n': 'noun', 'v': 'verb', 'adj': 'adj', 'adv': 'adv'}

# Function words often have only an unrelated abbreviation in WordNet. Also keep
# the common learner sense first when the most frequent corpus use is specialised.
COMMON = {
    'the': 'art. used before a particular person or thing that the listener can identify',
    'a': 'art. one person or thing, without saying which one',
    'an': 'art. the form of a used before a vowel sound',
    'be': 'v. to exist, or to have a particular quality or identity',
    'and': 'conj. used to join words or ideas or to add something',
    'of': 'prep. belonging to, connected with, or forming part of',
    'in': 'prep. inside a place or within a period of time',
    'to': 'prep. towards a place or person, or up to a point in time',
    'have': 'v. to own, hold or experience something',
    'it': 'pron. used for a thing or situation already mentioned or understood',
    'i': 'pron. the person speaking or writing',
    'that': 'pron. a particular person or thing already mentioned or pointed out',
    'for': 'prep. intended to help someone or serve a purpose',
    'you': 'pron. the person or people being addressed',
    'he': 'pron. a male person already mentioned or understood',
    'with': 'prep. together with someone or using something',
    'on': 'prep. touching a surface or happening on a particular day',
    'do': 'v. to perform an action or complete a task',
    'say': 'v. to express something in words',
    'this': 'pron. the person or thing nearby or just mentioned',
    'they': 'pron. the people, things or person already mentioned',
    'at': 'prep. used to indicate a particular place or time',
    'but': 'conj. used to introduce a contrast or exception',
    'we': 'pron. the speaker and one or more other people',
    'his': 'det. belonging to a male person already mentioned',
    'from': 'prep. used to show where or when something starts',
    'not': 'adv. used to deny something or make a statement negative',
    'by': 'prep. near, no later than, or through the action of someone or something',
    'she': 'pron. a female person already mentioned or understood',
    'or': 'conj. used to present another possibility or choice',
    'as': 'conj. while something happens, or because something is true',
    'what': 'pron. used to ask for information about something',
    'go': 'v. to move or travel from one place to another',
    'their': 'det. belonging to them',
    'can': 'aux. to be able or allowed to do something',
    'who': 'pron. used to ask which person or people',
    'get': 'v. to obtain or receive something, or to become something',
    'if': 'conj. used to introduce a condition or an uncertain possibility',
    'would': 'aux. used for an imagined situation or a polite request',
    'her': 'pron. the female person affected by an action',
    'my': 'det. belonging to the speaker',
    'make': 'v. to create something or cause something to happen',
    'will': 'aux. used to express a future event, decision or intention',
    'one': 'num. the number before two, or a single person or thing',
    'which': 'pron. used to ask about a choice from a particular group',
    'them': 'pron. the people or things affected by an action',
    'me': 'pron. the speaker as the object of a verb or preposition',
    'our': 'det. belonging to the speaker and others',
    'your': 'det. belonging to the person or people being addressed',
    'its': 'det. belonging to a thing or animal already mentioned',
    'us': 'pron. the speaker and others as the object of a verb or preposition',
    "n''t": 'adv. a short form of not used after an auxiliary verb',
    'when': 'adv. at what time or on what occasion',
    'into': 'prep. moving from outside to inside, or changing to a new state',
    'him': 'pron. the male person affected by an action',
    'could': 'aux. used to express past ability, a possibility or a polite request',
    'than': 'conj. used to introduce the second part of a comparison',
    'how': 'adv. in what way or to what degree',
    'these': 'det. the plural of this, used for people or things nearby',
    'because': 'conj. used to introduce a reason',
    'those': 'det. the plural of that, used for people or things farther away',
    'may': 'aux. used to express possibility or give permission',
    'should': 'aux. used to express advice, duty or an expectation',
    'between': 'prep. in the space or time separating two things',
    'something': 'pron. a thing that is not named or known',
    'where': 'adv. in or to what place',
    'against': 'prep. opposing someone or something, or touching a surface',
    'during': 'prep. within a particular period of time',
    'without': 'prep. not having or not using something',
    'since': 'prep. from a particular time until now',
    'until': 'prep. up to a particular time or event',
    'among': 'prep. in the middle of a group or as part of it',
    'whether': 'conj. used to introduce alternatives or express uncertainty',
    'anything': 'pron. any thing, no matter what it is',
    'others': 'pron. additional or different people or things',
    'himself': 'pron. the same male person who performs the action',
    'although': 'conj. used to introduce a fact that makes another fact surprising',
    'toward': 'prep. in the direction of someone or something',
    'everything': 'pron. all things',
    'including': 'prep. having someone or something as part of a group',
    'someone': 'pron. a person who is not named or known',
    'else': 'adv. in addition to or different from what was mentioned',
    'themselves': 'pron. the same people or things that perform the action',
    'according': 'phr. according to means as stated by a particular person or source',
    'relationship': 'n. the way that people or things are connected',
    'whose': 'det. used to ask or show who owns something',
    'everyone': 'pron. every person',
    'itself': 'pron. the same thing or animal that performs the action',
    'anyone': 'pron. any person, no matter who',
    'myself': 'pron. the speaker as both the person acting and the person affected',
    'per': 'prep. for each unit of something',
    'upon': 'prep. a more formal word for on',
    'despite': 'prep. even though something happened or is true',
    'media': 'n. ways of sharing news or information with the public',
    'growth': 'n. an increase in size, number or strength',
    'herself': 'pron. the same female person who performs the action',
    'everybody': 'pron. every person',
    'yourself': 'pron. the person being addressed as both the person acting and the person affected',
    'theory': 'n. a set of ideas that explains how or why something happens',
    'maintain': 'v. to keep something in the same state or in good condition',
    'onto': 'prep. moving to a position on a surface',
    'whom': 'pron. used instead of who as the object of a verb or preposition',
    'gas': 'n. a substance like air that spreads out to fill its container',
    'nor': 'conj. used after a negative statement to introduce another negative idea',
    'some': 'det. an amount or number that is not specified',
    'now': 'adv. at the present time',
    'call': 'v. to give a name to someone or something, or to contact someone by phone',
    'out': 'adv. away from the inside of a place',
    'see': 'v. to notice with the eyes or to understand',
    'all': 'det. the whole amount or every member of a group',
    'many': 'det. a large number of people or things',
    'time': 'n. what is measured in seconds, minutes and hours, or a particular occasion',
    'about': 'prep. on the subject of something',
    'take': 'v. to pick something up, carry it away or accept it',
    'people': 'n. human beings considered as a group',
    'thing': 'n. an object, idea, action or event',
    'bank': 'n. a business that keeps and lends money, or the land beside a river',
    'table': 'n. a piece of furniture with a flat top, or information arranged in rows and columns',
    'university': 'n. a place where people study for degrees and do research',
    'college': 'n. a school for higher education or professional training',
    'study': 'v. to learn about a subject or examine it carefully\nn. the time spent learning or a piece of research',
    'class': 'n. a group of students taught together, a lesson, or a group of similar things',
    'work': 'v. to do a job or to operate correctly\nn. a job or task that needs effort',
    'water': 'n. the clear liquid in rivers and rain that people drink\nv. to give plants the liquid they need',
    'right': 'adj. correct, fair, or on the side opposite the left\nn. something you are allowed to do or have',
    'write': 'v. to form letters or words, or create a story or message',
    'mean': 'v. to express an idea or intend something\nadj. unkind or unwilling to share',
    'store': 'n. a shop or a supply kept for later\nv. to keep something for future use',
    'lucky': 'adj. having good fortune or a good result by chance',
    'worm': 'n. a small animal with a long soft body and no legs\nv. to move by twisting the body',
    'commentary': 'n. a spoken description of an event as it happens, or an explanation of a text or situation',
    'million': 'num. one thousand thousand (1,000,000)',
    'zero': 'num. the number 0, showing that there is none of something',
    'run': 'v. to move quickly on foot, or to manage a business or activity\nn. a period of running',
    'good': 'adj. of high quality, useful or pleasant\nn. something that helps or benefits someone',
    'big': 'adj. large in size, amount or importance',
    'like': 'v. to enjoy or be fond of someone or something\nprep. similar to',
    'abandon': 'v. to leave someone or something behind, or give up a plan',
    'apple': 'n. a round fruit with red, green or yellow skin and firm white flesh',
}


def build(archive, words):
    # index.sense supplies sense order and usage counts. Offsets are local to each part of speech.
    senses = defaultdict(list)
    for line in archive.read('wordnet/index.sense').decode().splitlines():
        key, offset, rank, count = line.split()
        term, code = key.split('%', 1)
        term = term.replace('_', ' ')
        if term in words and rank == '1':
            senses[term].append((POS[code[0]], offset, int(count)))
    glosses = {}
    for pos, name in FILES.items():
        for line in archive.read('wordnet/data.' + name).decode().splitlines():
            if not line[:1].isdigit():
                continue
            # No example quotations, partial definitions or dangling references.
            gloss = line.split('|', 1)[1].strip().split('; "')[0].strip()
            if 3 <= len(gloss) <= 180 and '"' not in gloss and not gloss.startswith('(trademark'):
                glosses[pos, line[:8]] = gloss
    out = {}
    for term, row in words.items():
        if term in COMMON:
            out[term] = COMMON[term]
            continue
        tags = re.findall(r'\b(n|v[ti]?|a|adj|adv|prep|aux|art|pron|conj|num)\.', row[2])
        tags = [{'vt': 'v', 'vi': 'v', 'a': 'adj', 'num': 'n'}.get(t, t) for t in tags]
        choices = []
        for pos, offset, count in senses.get(term, []):
            gloss = glosses.get((pos, offset))
            if not gloss or (tags and pos not in tags):
                continue
            choices.append((tags.index(pos) if tags else 0, -count, pos + '. ' + gloss))
        if choices:
            out[term] = '\n'.join(x[2] for x in sorted(choices)[:2])
    return out


if __name__ == '__main__':
    src = Path(sys.argv[1])
    if hashlib.sha256(src.read_bytes()).hexdigest() != SHA:
        raise SystemExit('Expected the WordNet 3.0 archive listed in the script.')
    words = json.loads((ROOT / 'dictionary-flow.json').read_text(encoding='utf-8'))['words']
    with ZipFile(src) as archive:
        data = {'notice': 'WordNet 3.0 subset with Flow edits. Built by tools/build_english_meanings.py.',
                'license': archive.read('wordnet/LICENSE').decode(), 'words': build(archive, words)}
    (Path(__file__).with_name('english-meanings.json')).write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + '\n', encoding='utf-8')
    print(len(data['words']), 'of', len(words), 'headwords')
