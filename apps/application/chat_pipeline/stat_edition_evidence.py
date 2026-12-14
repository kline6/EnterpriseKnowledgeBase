"""Same-edition evidence for national grain output and yield, not a general date parser."""
import re
import unicodedata
from datetime import date
from decimal import Decimal


_DAY = r'(?:[12]\d{3}年\d{1,2}月\d{1,2}日|[12]\d{3}-\d{1,2}-\d{1,2})'
_CROP = r'(?:夏粮|秋粮|早稻|粮食|小麦|玉米|稻谷|大豆)'
_SCOPE = rf'(?P<topic>{_CROP})(?:产量(?:数据)?的?)?'
_QUESTION = re.compile(
    rf'(?:请问)?(?:按|根据|据)?(?P<day>{_DAY})的?(?:{_SCOPE})?公告'
    r'(?:给出的|公布的|(?:表(?P<table>[1-9]\d?))?(?:修正后?的?)?(?:口径)?)?,?'
    rf'(?:全国)?(?P<crop>{_CROP})(?:全国)?的?'
    r'(?:总产量[和及与、,](?:每公顷产量|单产|单位面积产量)(?:分别|各)?(?:为|是)?(?:多少)?'
    r'|共收多少万吨[、,和]每公顷多少公斤)'
    r'(?:[?。,]?请?保留[一二三123]位小数|\((?:保留)?[一二三123]位小数\))?[?。]?'
)
_HEADING = re.compile(
    rf'(?:#{{1,6}})?(?:国家统计局关于)?(?:(?P<year>[12]\d{{3}})年)?{_SCOPE}公告'
    rf'(?P<day>{_DAY})(?:表(?P<table>[1-9]\d?))?'
)
_VALUE = r'\d+(?:\.\d+)?'
_PAIR = re.compile(
    rf'(?:(?P<year>[12]\d{{3}})年)?全国(?P<crop>{_CROP})总产量[为:]?(?P<total>{_VALUE})万吨[,、;]'
    rf'(?:每公顷产量?[为:]?(?P<per>{_VALUE})公斤|(?:单产|单位面积产量)[为:]?(?P<unit>{_VALUE})公斤/公顷)。?'
)
_SOURCE = re.compile(r'(?:原始)?来源[：:]\s*https?://\S+', re.I)


def _normal(text):
    # Do not join separate numbers into a date or a measurement.
    text = ' '.join(unicodedata.normalize('NFKC', text).split())
    return re.sub(r'(?<!\d) | (?!\d)', '', text).replace('夏收粮食', '夏粮').replace('秋收粮食', '秋粮')


def _day(raw):
    try:
        return date(*map(int, re.findall(r'\d+', raw)))
    except ValueError:
        return None


def _evidence(request, edition, title, content):
    # A compact card has one heading and one complete national statement. Neither
    # filenames, metadata, URLs nor unrelated clauses can fill missing fields.
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if lines and _SOURCE.fullmatch(lines[-1]):
        lines.pop()
    if not title and len(lines) == 2:
        title = lines.pop(0)
    heading = _HEADING.fullmatch(_normal(title))
    if not heading or _day(heading['day']) != edition or len(lines) != 1:
        return None
    if request['topic'] and heading['topic'] != request['topic']:
        return None
    if heading['topic'] not in ('粮食', request['crop']):
        return None
    # An explicit table locator must be visible in this same dated heading.
    if request['table'] and request['table'] != heading['table']:
        return None
    pair = _PAIR.fullmatch(_normal(lines[0]))
    if not pair or pair['crop'] != request['crop']:
        return None
    if any(item['year'] and int(item['year']) != edition.year for item in (heading, pair)):
        return None
    # Formatting precision is not a disagreement; retain original text for citation.
    return Decimal(pair['total']), Decimal(pair['per'] or pair['unit'])


def stat_edition_rows(query, rows, char_limit):
    """None leaves other intents alone; [] refuses unsupported or conflicting pairs."""
    text = _normal(query)
    if not ('公告' in text and re.search(_DAY, text) and re.search(_CROP, text)
            and re.search('总产量|共收', text) and re.search('单产|每公顷|单位面积产量', text)):
        return None
    request = _QUESTION.fullmatch(text)
    if not request or not (edition := _day(request['day'])):
        return []

    selected, values = [], None
    for row in rows:
        title, content = row.get('title') or '', row.get('content') or ''
        size = len(title) + 1 + len(content)
        if row.get('is_active') is False or size > char_limit:
            continue  # A clipped statement or source cannot certify both metrics.
        pair = _evidence(request, edition, title, content)
        if not pair:
            continue
        if values is not None and pair != values:
            return []
        values = pair
        selected.append({**row, 'title': title, 'content': content})
        char_limit -= size
    return selected
