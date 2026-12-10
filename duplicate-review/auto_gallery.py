"""Follow the visible profile pagination in a dedicated browser, without exporting sign-in state."""
from pathlib import Path
import os
import re
import time
from urllib.parse import urlsplit

ROOT='https://www.twpornstars.com'


def tile(link,poster):
    post=re.fullmatch(r'/p/(\d+)',link)
    p=urlsplit(poster)
    if not post or p.netloc!='pbs.twimg.com' or p.scheme!='https':
        return None
    match=re.fullmatch(r'/media/([\w-]+)(?:\.(jpg|jpeg|webp|png)(?::\w+)?)?',p.path,re.ASCII)
    if match:
        from urllib.parse import parse_qs
        ext=match[2] or parse_qs(p.query).get('format',['jpg'])[0]
        if ext not in ('jpg','jpeg','webp','png'):
            return None
        cdn=f'https://pbs.twimg.com/media/{match[1]}?format={ext}&name=orig'
        key='twphoto:'+match[1]
    elif re.match(r'/(?:ext_tw_video_thumb|amplify_video_thumb|tweet_video_thumb)/',p.path):
        ext,cdn,key='mp4',None,'twvideo:'+post[1]
    else:
        return None
    # A gallery permalink identifies one item. It does not establish a tweet ID or a date.
    return dict(post=post[1],url=ROOT+link,key=key,num=1,date=None,ext=ext,cdn=cdn,name=post[1]+'.'+ext,
                poster=p.path if ext=='mp4' else None)


def read_page(page,url,selector,paused,note):
    response=None

    def on_response(received):
        nonlocal response
        if received.request.is_navigation_request() and received.frame==page.main_frame:
            response=received

    page.on('response',on_response)
    try:
        page.goto(url,wait_until='domcontentloaded',timeout=60000)
        deadline=time.monotonic()+180
        while not paused():
            if page.is_closed():
                raise ValueError('The Workbench Edge window closed before the gallery loaded.')
            if page.url.split('#')[0]==url and page.locator(selector).count():
                return True
            title=page.title().strip().lower()
            challenge=(response is not None and response.headers.get('cf-mitigated')=='challenge') or title.startswith('just a moment') or page.get_by_text(
                re.compile(r'^\s*(performing security verification|verify you are human|verifying you are human)[.!…\s]*$',re.I)
            ).count()>0
            if challenge:
                message='Verification required in Workbench Edge. If the prompt repeats, stop and retry later.'
            else:
                if response and response.status>=400 and page.url==response.url:
                    raise ValueError(f'TWPornstars returned HTTP {response.status} before the gallery loaded.')
                message='Waiting for the gallery to load in Workbench Edge.'
            if time.monotonic()>deadline:
                raise ValueError('TWPornstars verification did not complete in Workbench Edge.' if challenge
                                 else 'The profile opened, but no supported gallery media appeared in Workbench Edge.')
            note(message)
            page.wait_for_timeout(1500)
        return False
    finally:
        page.remove_listener('response',on_response)


def browse(context,url,mode,paused,note,start_page=1):
    page=context.pages[0] if context.pages else context.new_page()
    number=start_page
    seen=set()
    while not paused():
        target=url+(f'?page={number}' if number>1 else '')
        if not read_page(page,target,'.js-thumbs a.thumb__link img',paused,note):
            return
        actual,links=page.locator('.js-thumbs a.thumb__link').evaluate_all("""xs=>[location.href,xs.filter(a=>a.getBoundingClientRect().width && a.origin===location.origin)
            .map(a=>[a.pathname,a.querySelector('img')?.src || ''])]""")
        if actual.split('#')[0]!=target:
            raise ValueError('The gallery changed pages while reading the profile.')
        pages=page.locator('a[href]').evaluate_all("""xs=>xs.filter(a=>a.origin===location.origin &&
            a.pathname===location.pathname && /^\\?page=\\d+$/.test(a.search)).map(a=>Number(a.search.slice(6)))""")
        last=page.locator('a[href]').evaluate_all(r"""xs=>xs.find(a=>a.origin===location.origin &&
            a.pathname===location.pathname && /^\?page=\d+$/.test(a.search) &&
            (a.relList.contains('last') || /\blast\b/i.test(a.title+' '+a.getAttribute('aria-label')+' '+a.textContent)))?.search.slice(6)""")
        total=int(last) if last and last.isdigit() and len(last)<=7 else None
        rows=[tile(*link) for link in links]
        if not rows or any(r is None for r in rows):
            raise ValueError(f'Unrecognized media on gallery page {number}. Check the profile layout.')
        signature=tuple(r['post'] for r in rows)
        if signature in seen:
            raise ValueError('The gallery repeated a page. Check the profile before continuing.')
        seen.add(signature)
        note(f'Gallery page {number} · {len(rows)} items')
        for row in rows:
            if paused():
                return
            yield dict(row,page=number,pages=total or (number if not any(n>number for n in pages) else None))
        if number+1 not in pages:
            if any(n>number for n in pages):
                raise ValueError('The next gallery page was missing.')
            return
        number+=1


def gallery(directory,url,mode,paused,note,start_page=1):
    try:
        from playwright.sync_api import Error as BrowserError, sync_playwright
    except ImportError:
        raise ValueError('The gallery browser needs Playwright installed in Workbench.')
    try:
        with sync_playwright() as runtime:
            profile=Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MediaWorkbenchGallery'/'Edge'
            context=runtime.chromium.launch_persistent_context(str(profile),channel='msedge',
                headless=False,accept_downloads=False,permissions=[],
                args=['--no-first-run','--mute-audio','--autoplay-policy=user-gesture-required'])
            try:
                prevent_autoplay(context)
                for row in browse(context,url,mode,paused,note,start_page):
                    if row['ext']=='mp4' and mode=='both':
                        row['video_page']=lambda link=row['url'],poster=row['poster']: video_url(context,link,poster,paused,note)
                    yield row
            finally:
                context.close()
    except BrowserError as exc:
        message=str(exc).lower()
        network=re.search(r'net::(err_[a-z0-9_]+)',message)
        if network:
            detail='Workbench Edge could not load TWPornstars ('+network[1].upper()+').'
        elif 'closed' in message:
            detail='The Workbench Edge page or browser closed during the gallery check.'
        elif 'timeout' in message:
            detail='Workbench Edge timed out waiting for the gallery.'
        else:
            detail='Workbench Edge could not read the gallery ('+type(exc).__name__+').'
        raise ValueError(detail) from exc


def prevent_autoplay(context):
    # The grid supplies photo IDs directly. Do not open slideshow pages for pictures.
    context.add_init_script("""(()=>{
        if(location.origin!=='https://www.twpornstars.com')return;
        document.addEventListener('play', e=>{if(e.target instanceof HTMLMediaElement){
            e.target.muted=true;e.target.pause();
        }},true);
        const off=()=>{
            const next=document.getElementById('autoplay_next_video_control');
            if(next?.checked)next.click();
        };
        document.addEventListener('DOMContentLoaded',off);
        new MutationObserver(off).observe(document,{childList:true,subtree:true});
    })()""")


def checked_mp4(url,actual,poster,link):
    if actual.split('#')[0]!=url:
        raise ValueError('The gallery moved to a different post before playback.')
    media=urlsplit(link)
    if media.scheme!='https' or media.netloc!='video.twimg.com' or not media.path.endswith('.mp4'):
        return None
    match=re.match(r'/(amplify_video|ext_tw_video)_thumb/(\d+)/',poster)
    if match and not media.path.startswith('/'+match[1]+'/'+match[2]+'/'):
        raise ValueError('The video ID did not match the gallery thumbnail.')
    if poster.startswith('/tweet_video_thumb/') and Path(poster).stem!=Path(media.path).stem:
        raise ValueError('The clip did not match its thumbnail.')
    return link


def video_url(context,url,poster,paused,note):
    page=context.new_page()
    try:
        # Resolve the source without streaming a second copy in the browser.
        page.route('**/*',lambda route:route.abort() if route.request.resource_type=='media' else route.fallback())
        if read_page(page,url,'video',paused,note):
            for _ in range(10):
                actual,links=page.locator('video').first.evaluate("""v=>[location.href,
                    [v.currentSrc,v.src,...Array.from(v.querySelectorAll('source'),s=>s.src)].filter(Boolean)]""")
                for link in links:
                    if checked_mp4(url,actual,poster,link):
                        return link
                if paused():
                    break
                page.wait_for_timeout(500)
        raise ValueError('The gallery did not expose an original MP4.')
    finally:
        page.close()
