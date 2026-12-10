"""One native Cyberdrop operation. Workbench owns archive decisions and final storage."""
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit

from auto_gallery import ROOT, tile, checked_mp4


def profile_page(soup, url, number, selectors):
    if not soup.select_one(selectors.TITLE):
        raise ValueError('Cyberdrop did not find a gallery heading.')
    rows = []
    for link in soup.select(selectors.THUMBS):
        image = link.select_one('img')
        href = urlsplit(urljoin(url, link.get('href', '')))
        row = tile(href.path, image.get('data-src') or image.get('src', '')) if image and href.netloc == urlsplit(ROOT).netloc else None
        if not row:
            raise ValueError('An unrecognized gallery item needs review.')
        rows.append(row)
    if not rows:
        raise ValueError('Cyberdrop did not list any gallery items.')
    profile = url.split('?')[0]
    page_numbers = set()
    for link in soup.select('a[href]'):
        target = urljoin(url, link['href'])
        match = re.fullmatch(re.escape(profile) + r'\?page=(\d+)', target)
        if match:
            page_numbers.add(int(match[1]))
    arrow = soup.select_one(selectors.NEXT_PAGE)
    next_url = profile + '?page=' + str(number + 1)
    if arrow and urljoin(url, arrow.get('href','')) != next_url:
        raise ValueError('Cyberdrop found an unexpected next-page link.')
    if any(n > number for n in page_numbers) and number + 1 not in page_numbers:
        raise ValueError('The next gallery page is missing.')
    return dict(rows=rows, more=number + 1 in page_numbers or bool(arrow))


def main():
    from cyberdrop_dl.__main__ import run_cdl
    from cyberdrop_dl.crawlers.twpornstars import Selector, TwPornstarsCrawler
    from cyberdrop_dl.url_objects import AbsoluteHttpURL

    operation, url, output, receipt, page, evidence = sys.argv[1:]
    result = Path(receipt)
    def publish(report):
        result.write_text(json.dumps(report), encoding='utf-8')

    if operation == 'list':
        async def collect(crawler, item):
            pages = crawler.web_pager(AbsoluteHttpURL(url))
            try:
                soup = await anext(pages)
                try:
                    report = profile_page(soup, url, int(page), Selector)
                except ValueError as error:
                    publish({'error':str(error)})
                else:
                    publish(report)
            finally:
                await pages.aclose()
        TwPornstarsCrawler.collection = collect
    else:
        native_handle = TwPornstarsCrawler.handle_file
        async def checked_handle(crawler, media_url, item, *args, **kwargs):
            try:
                if operation == 'video':
                    valid = checked_mp4(url, str(item.url), evidence, str(media_url))
                else:
                    row = tile(urlsplit(url).path, str(media_url))
                    valid = str(item.url) == url and row and row['key'] == evidence
                if not valid:
                    raise ValueError('Cyberdrop resolved a different media item from the gallery listing.')
            except ValueError as error:
                publish({'error':str(error)})
                return
            await native_handle(crawler, media_url, item, *args, **kwargs)
        TwPornstarsCrawler.handle_file = checked_handle
    history = Path.cwd()/'history.db'
    history.touch(exist_ok=True)
    args = ['download', url, '--ui', 'disabled', '--no-update-check', '--no-sort',
            '--no-audio', '--no-non-media', '--database-file', str(history), '--download-folder', output]
    if operation != 'list':
        # Workbench dispatches a single missing item after checking its archive and local files.
        args.extend(['--ignore-history', '--ignore-hashes', '--videos' if operation=='video' else '--no-videos',
                     '--images' if operation=='photo' else '--no-images'])
    code = run_cdl(args)
    if operation != 'list' and not result.exists() and not code and any(p.is_file() and p.stat().st_size and
            p.suffix.lower() in ('.mp4','.jpg','.png','.jpeg','.webp') for p in Path(output).rglob('*')):
        publish({'downloaded':True})
    return code


if __name__ == '__main__':
    sys.exit(main())
