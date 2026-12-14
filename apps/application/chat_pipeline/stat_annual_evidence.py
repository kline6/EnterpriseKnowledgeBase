"""Same-clause crop totals and year-on-year changes in national annual statistical bulletins."""
import re
import unicodedata
from decimal import Decimal
from typing import NamedTuple


# Keep this route narrow: a calendar-year bulletin and a named agricultural
# metric. Monthly releases, arbitrary units and cross-source calculations are not equivalent.
_CROPS = r'粮食|夏粮|秋粮|早稻|谷物|稻谷|小麦|玉米|大豆|棉花|油料|糖料'
_REPORT = r'(?:中华人民共和国|全国)?(?P<year>[12]\d{3})年度?(?:国民经济和社会发展)?统计公报'
_HEADING = re.compile(r'#{0,6}(?:国家统计局[:|]?)?' + _REPORT + r'(?:\[\d+\])?(?:\(\d{4}-\d{2}-\d{2}\))?')
_QUESTION = re.compile(
    r'(?:请问)?(?:根据|据|按照|按)?(?:国家统计局(?:发布的)?)?' + _REPORT
    + r'(?:中|显示)?(?P<integer>的?整数口径)?[,:]?(?:全国)?(?:全年|这一年)?(?:全国)?'
      r'(?P<total>[^,;?。]{1,32})[,;?。](?P<change>.{1,64})'
)
_TOTAL = re.compile(rf'({_CROPS})(?:的?总?产量[是为有]?|(?:总共|共)?收获?了?)多少(?:万吨)?')
_HARVEST = re.compile(rf'(?:总共|共)?收获?了?多少({_CROPS}|粮)')
_DIFFERENCE = re.compile(r'(?:比|较)(?:上年|上一年|去年|前一年)(多|少|增加|减少|增产|减产)收?了?多少(?:万吨)?')
_PERCENT = re.compile(r'(?:同比|比上年|较上年)(?:是?增产还是减产[,;?]?)?幅度[是有]?(?:多大|多少)')
_UP = {'多', '增加', '增产', '增长', '上升', '增幅'}
_NUMBER = r'[0-9]+(?:\.[0-9]+)?'
_CLAIM = re.compile(
    rf'(?:其中[:,]?)?(?:[12]\d{{3}}年度?)?(?:全国)?(?:全年)?(?:全国)?(?P<crop>{_CROPS})'
    rf'(?:总?产量|收获)[为是:]?(?P<total>{_NUMBER})万吨,'
    rf'(?:(?:同比|[比较]上一?年)(?P<direction>增加|减少|多|少|增产|减产)(?P<delta>{_NUMBER})万吨(?:,|$))?'
    r'(?:(?:同比|[比较]上一?年)?(?P<rate_direction>增产|减产|增长|下降|上升|降低|增幅|降幅)'
    rf'(?P<rate>{_NUMBER})%)?'
)


class _Request(NamedTuple):
    year: str
    crop: str
    integer: bool
    direction: str | None  # None requests a signed percentage, not an absolute change.


def _parse(text):
    match = _QUESTION.fullmatch(text)
    if not match:
        return None
    total = _TOTAL.fullmatch(match['total']) or _HARVEST.fullmatch(match['total'])
    change = re.sub(r'[,;?。](?:两项|二者)均?用万吨$', '', match['change'])
    delta = _DIFFERENCE.fullmatch(change)
    if not total or not (delta or _PERCENT.fullmatch(change)):
        return None
    crop = '粮食' if total[1] == '粮' else total[1]
    return _Request(match['year'], crop, bool(match['integer']), delta[1] if delta else None)


def _clean(text):
    text = re.sub(r'https?://\S+', '[url]', unicodedata.normalize('NFKC', text), flags=re.I)
    return re.sub(r'[^\S\n]+', '', text).strip()


def _claims(request, title, content):
    # The report's year, not its publication date, must identify the period.
    # A Markdown heading may be in the paragraph instead of the title.
    heading, body = _clean(title), _clean(content)
    if not heading:
        heading, _, body = body.partition('\n')
    report = _HEADING.fullmatch(heading)
    if not report or report['year'] != request.year:
        return
    years = re.findall(r'(?<!\d)([12]\d{3})年(?!\d{1,2}月)', body)
    if any(year != request.year for year in years):
        return
    for clause in re.split(r'[。;\n]', body):
        claim = _CLAIM.fullmatch(clause)
        if claim and claim['crop'] == request.crop:
            yield claim


def _consistent(seen, claim):
    # Compare numeric values and both signs across all eligible statements.
    # A percentage and an absolute change cannot point in opposite directions.
    for key in ('total', 'delta', 'rate', 'direction', 'rate_direction'):
        value = claim[key]
        if value is None:
            continue
        if key.endswith('direction'):
            key, value = 'up', value in _UP
        else:
            value = Decimal(value)
        if seen.setdefault(key, value) != value:
            return False
    return True


def annual_rows(query, rows, char_limit):
    """None delegates outside this scope. [] abstains on unresolved annual two-slot questions."""
    text = re.sub(r'[呢吗][。?]?' + '$', '', _clean(query)).rstrip('。?')
    if ('统计公报' not in text or not (_TOTAL.search(text) or _HARVEST.search(text))
            or not re.search(r'同比|较|比|增产|减产|多收|少收', text)):
        return None
    request = _parse(text)
    if not request:
        return []
    selected, seen = [], {}
    for row in rows:
        if row.get('is_active') is False:
            continue
        title, content = row.get('title') or '', row.get('content') or ''
        room = char_limit - len(title) - 1
        if room <= 0:
            continue
        if len(content) > room:
            if row.get('hit_handling_method') == 'directly_return':
                continue
            # Do not turn a clipped range, caveat or unit into an exact figure.
            end = max(content.rfind(mark, 0, room) for mark in '。；;\n') + 1
            content = content[:end]
        for claim in _claims(request, title, content):
            if not _consistent(seen, claim):
                return []
            # Seen facts only veto conflicts. Never combine two partial claims.
            if selected or not claim['delta' if request.direction else 'rate']:
                continue
            if request.integer and ('.' in claim['total'] or '.' in (claim['delta'] or '')):
                continue
            if request.direction and (request.direction in _UP) != (claim['direction'] in _UP):
                continue
            selected = [{**row, 'title': title, 'content': content}]
    return selected
