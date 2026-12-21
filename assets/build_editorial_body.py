"""Refresh the standalone profile body. Set GITHUB_TOKEN for exact annual totals."""
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

USER = 'S-PANDIYAN'
DAY = timedelta(days=1)
PAPER, PLUM, GOLD = '#D6DCE6', '#3F0F3B', '#F6B830'
LIGHT = '#FFF9F1'
OUTPUT = Path(__file__).with_name('editorial-body.svg')


def public(url):
    return subprocess.check_output(['curl', '-fsSL', '--compressed', '--max-time', '45', url])


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'td' and 'ContributionCalendar-day' in attrs.get('class', '').split():
            self.days[date.fromisoformat(attrs['data-date'])] = int(attrs['data-level'])


def repositories():
    headers = {'Accept': 'application/vnd.github+json'}
    if os.getenv('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']

    def account(path):
        with urlopen(Request(f'https://api.github.com/users/{USER}{path}', headers=headers), timeout=45) as response:
            return json.load(response)

    counts = Counter()
    total = account('')['public_repos']
    stars = forks = 0
    page = 1
    while True:
        repos = account(f'/repos?type=owner&per_page=100&page={page}')
        stars += sum(r['stargazers_count'] for r in repos)
        forks += sum(r['forks_count'] for r in repos)
        counts.update(r['language'] for r in repos if not r['fork'] and r['language'])
        if len(repos) < 100:
            break
        page += 1
    return (total, stars, forks), counts


def contributions(start, end, token):
    if not token:
        parser = CalendarParser()
        parser.feed(public(f'https://github.com/users/{USER}/contributions').decode())
        return parser.days, None
    query = '''query($user:String!, $from:DateTime!, $to:DateTime!) {
      user(login:$user) { contributionsCollection(from:$from,to:$to) {
        totalCommitContributions
        contributionCalendar { weeks { contributionDays { date contributionLevel } } }
      } }
    }'''
    args = {'user': USER, 'from': f'{start}T00:00:00Z', 'to': f'{end}T23:59:59Z'}
    request = Request('https://api.github.com/graphql', json.dumps({'query': query, 'variables': args}).encode(),
                      {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
    with urlopen(request, timeout=45) as response:
        result = json.load(response)
    if result.get('errors'):
        raise ValueError('GitHub contributions query failed')
    c = result['data']['user']['contributionsCollection']
    levels = ['NONE', 'FIRST_QUARTILE', 'SECOND_QUARTILE', 'THIRD_QUARTILE', 'FOURTH_QUARTILE']
    days = {date.fromisoformat(d['date']): levels.index(d['contributionLevel'])
            for w in c['contributionCalendar']['weeks'] for d in w['contributionDays']}
    return days, c['totalCommitContributions']


def render(start, end, days, commits, totals, langs):
    svg = ET.Element('svg', xmlns='http://www.w3.org/2000/svg', width='1024', height='482',
                     viewBox='0 0 1024 482', role='img', **{'aria-labelledby': 'title desc'})
    ET.SubElement(svg, 'title', id='title').text = 'Pandiyan S | GitHub Stats'
    ET.SubElement(svg, 'desc', id='desc').text = (f'GitHub contribution year: {start} to {end}. '
        'Languages ranked by primary language across owned public non-fork repositories.')

    def rect(x, y, w, h, fill, **extra):
        return ET.SubElement(svg, 'rect', x=str(x), y=str(y), width=str(w), height=str(h), fill=fill, **extra)

    def text(x, y, label, size, color=PLUM, italic=False, **extra):
        ET.SubElement(svg, 'text', x=str(x), y=str(y), fill=color, **{'font-size': str(size),
            'font-family': 'Georgia, serif' if italic else 'Arial, Helvetica, sans-serif',
            'font-style': 'italic' if italic else 'normal', **extra}).text = label

    ET.SubElement(svg, 'style').text = '''
@media (prefers-reduced-motion: no-preference) {
  @keyframes reveal { from { opacity: 0 } }
  .day { animation: reveal 360ms ease-out var(--delay) 1 backwards }
}'''
    rect(0, 0, 1024, 482, PAPER)
    text(12, 32, 'GitHub Stats', 28, italic=True)
    text(1012, 30, f'{start:%d %b %Y}  /  {end:%d %b %Y}', 17, **{'text-anchor': 'end'})
    rect(0, 48, 1024, 210, PLUM, rx='4')
    heading = {'letter-spacing': '1', 'font-weight': 'bold'}
    text(16, 74, '01   /   CONTRIBUTION CALENDAR', 17, GOLD, **heading)
    text(1008, 74, '@' + USER, 17, LIGHT, **{'text-anchor': 'end'})
    for row, label in enumerate(('Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat')):
        text(12, 122+row*17, label, 16, LIGHT)
    first = start - DAY*((start.weekday()+1) % 7)
    current = longest = run = 0
    for i in range((end-start).days+1):
        d = start+i*DAY
        col, row = divmod((d-first).days, 7)
        x = 56+18*col
        if d.day == 1 or (d == start and (d+14*DAY).month == d.month):
            text(min(x, 982), 101, d.strftime('%b'), 16, LIGHT)
        level = days.get(d)
        run = run+1 if level else 0
        longest = max(longest, run)
        if d < end or level:  # Today can still receive a contribution.
            current = run
        cell = rect(x, 109+row*17, 15, 15, GOLD if level else PAPER, rx='2',
                    **{'class': 'day', 'style': f'--delay:{col*9}ms'},
                    opacity='.09' if level is None else ['.22', '.42', '.62', '.82', '1'][level])
        ET.SubElement(cell, 'title').text = f'{d}: ' + ('unavailable' if level is None else f'activity level {level}/4')
    if days:
        text(868, 247, 'Less', 16, LIGHT, **{'text-anchor': 'end'})
        for i, opacity in enumerate(['.22', '.42', '.62', '.82', '1']):
            rect(878+i*18, 234, 14, 14, GOLD if i else PAPER, rx='2', opacity=opacity)
        text(973, 247, 'More', 16, LIGHT)
    else:
        text(16, 247, 'Calendar unavailable', 16, LIGHT)

    for x, width, title in [(12, 308, '02   /   PUBLIC TOTALS'), (328, 268, '03   /   STREAKS'),
                            (604, 408, '04   /   TOP LANGUAGES')]:
        rect(x, 270, width, 200, PAPER, stroke=PLUM, rx='4')
        text(x+16, 298, title, 17, **heading)

    for i, (label, value) in enumerate(zip(('Public repos', 'Stars', 'Forks', 'Year commits'), (*totals, commits))):
        y = 336+i*37
        text(28, y, label, 18)
        text(304, y, 'Unavailable' if value is None else f'{value:,}', 17 if value is None else 22,
             **{'text-anchor': 'end'})
        if i < 3:
            rect(28, y+10, 276, 1, PLUM, opacity='.2')
    for i, (label, value) in enumerate([('Current', current), ('Longest in window', longest)]):
        y = 332+i*78
        text(344, y, label, 18)
        text(344, y+32, ('Unavailable' if not days else f'{value} day' + ('' if value == 1 else 's')),
             20 if not days else 27, italic=True)

    if langs:
        ranked = sorted(langs.items(), key=lambda item: (-item[1], item[0]))
        slices = ranked[:4]
        if len(ranked) > 4:
            slices.append(('Other', sum(n for _, n in ranked[4:])))
        total = sum(langs.values())
        offset = 0
        for i, ((label, count), color) in enumerate(zip(slices, (PLUM, '#A66C29', '#596E96', '#926385', '#62766A'))):
            pct = 100*count/total
            ET.SubElement(svg, 'circle', cx='672', cy='376', r='39', fill='none', stroke=color,
                          pathLength='100', transform='rotate(-90 672 376)', **{'stroke-width': '13',
                          'stroke-dasharray': f'{pct:.6f} {100-pct:.6f}', 'stroke-dashoffset': f'{-offset:.6f}'})
            offset += pct
            y = 331+i*23
            rect(742, y-10, 10, 10, color)
            text(760, y, label, 17)
            text(996, y, f'{pct:.1f}%', 17, **{'text-anchor': 'end'})
    else:
        text(620, 376, 'Unavailable' if langs is None else 'No classified repositories', 17)
    text(620, 453, 'By classified non-fork repo count', 16)
    ET.indent(svg)
    return ET.tostring(svg, encoding='unicode') + '\n'


def main():
    end = datetime.now(timezone.utc).date()
    start = end-364*DAY
    token = os.getenv('GITHUB_TOKEN')
    try:
        totals, langs = repositories()
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        if token:
            raise
        print(exc, file=sys.stderr)
        totals, langs = (None, None, None), None
    try:
        days, commits = contributions(start, end, token)
        if any(days.get(start+i*DAY) not in range(5) for i in range(365)):
            raise ValueError('Incomplete contribution calendar')
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError) as exc:
        if token:
            raise  # Do not replace a good scheduled snapshot on transient failure.
        print(exc, file=sys.stderr)
        days, commits = {}, None
    OUTPUT.write_text(render(start, end, days, commits, totals, langs), encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
