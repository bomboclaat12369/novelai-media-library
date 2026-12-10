"""Metadata-first readers. Never persist CDN credentials or forward a site's session to another host."""
from datetime import date, datetime
from html.parser import HTMLParser
import re
import os
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

import download_instagram as ig

FB = 'https://www.famousboard.com'
TWIST = re.compile(r'https?://(?:www\.)?imagetwist\.com/([a-z0-9]{12})(?:/[^?#]*)?', re.I)
PHOTOS = {'jpg','jpeg','png','gif','webp','avif','bmp','tif','tiff'}
VIDEOS = {'mp4','mov','mkv','webm','m4v','avi'}


def source(url):
    if not isinstance(url,str) or not url.strip() or re.search(r'[\x00-\x20\\]',url.strip()):
        raise ValueError('Paste a profile or thread link.')
    url = url.strip()
    user = ig.account(url)
    if user:
        return 'Instagram',ig.profile(user)
    p = urlsplit(url)
    if p.scheme=='https':
        if p.netloc.lower() in ('picazor.com','www.picazor.com') and (match:=re.fullmatch(r'/[a-z]{2}/([A-Za-z0-9_.-]{1,64})/?',p.path)) and match[1] not in ('.','..'):
            return 'Picazor','https://picazor.com/en/'+match[1]
        if p.netloc.lower() in ('www.twpornstars.com','twpornstars.com') and re.fullmatch(r'/[A-Za-z0-9_]{1,30}/?',p.path):
            return 'TWPornstars','https://www.twpornstars.com'+p.path.rstrip('/')
        if p.netloc.lower()=='forums.socialmediagirls.com':
            from download_thread import thread_url
            return 'SocialMediaGirls',thread_url('https://forums.socialmediagirls.com'+re.sub(r'/page-\d+/?$','/',p.path))
        if p.netloc.lower() in ('x.com','www.x.com','twitter.com','www.twitter.com'):
            m = re.fullmatch(r'/(\w{1,15})(?:/media)?/?',p.path,re.ASCII)
            if m and m[1].lower() not in ('i','home','explore','search','messages','settings','intent'):
                return 'X','https://x.com/'+m[1].lower()
        if p.netloc.lower() in ('famousboard.com','www.famousboard.com'):
            m = re.fullmatch(r'(/threads/\d+-[a-zA-Z0-9._-]+)(?:/page\d+)?/?',p.path)
            if m:
                return 'FamousBoard',FB+m[1]
    raise ValueError('Source not saved. Workbench supports Instagram, X, Picazor and TWPornstars profiles, and FamousBoard and SocialMediaGirls threads.')


def x_row(line,user):
    fields = line.rstrip('\r\n').split('|')
    cursor,total=fields[8:] if len(fields)==10 else ('','')
    if len(fields)==10:
        fields=fields[:8]
    if len(fields)!=8 or fields[0]!='WB':
        raise ValueError('Incomplete X metadata.')
    _,owner,post,rt,num,day,ext,cdn = fields
    if owner.lower()!=user or rt!='0':
        return None
    if not re.fullmatch(r'\d{5,24}',post) or not re.fullmatch(r'[1-9]\d{0,3}',num) or ext not in PHOTOS | VIDEOS:
        raise ValueError('Invalid X post, position or extension.')
    return dict(post=post,date=date.fromisoformat(day).isoformat(),num=int(num),ext=ext,
                url=f'https://x.com/{user}/status/{post}',key=f'twitter{post}_0_{num}',cdn=cdn,
                name=f'{post}_{num}.{ext}',feed='media',
                cursor=cursor if cursor not in ('None','null') and re.fullmatch(r'[a-zA-Z0-9_./+=:-]{1,1500}',cursor) else None,
                profile_total=int(total) if re.fullmatch(r'[1-9]\d{0,8}',total) else None)


def x_feed(install,url,cursor=None):
    user = url.split('/')[-1]
    args = [str(install/'gallery-dl.exe'),'--no-input','--config-ignore','--cookies',str(install/'cookies-twitter.txt'),
            '-o','extractor.cookies-update=false','-o','cache.file=:memory:','-o','extractor.twitter.retweets=false',
            '-o','extractor.twitter.videos=true','--retries','0','--http-timeout','25','--print',
            'WB|{author[name]}|{tweet_id}|{retweet_id}|{num}|{date:%Y-%m-%d}|{extension}|{_url}|{_extr._cursor}|{user[media_count]}',url+'/media']
    if cursor:
        args[1:1]=['-o','extractor.twitter.cursor='+cursor]
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',
                          env=dict(os.environ,PYTHONUNBUFFERED='1')) as child:
        try:
            for line in child.stdout:
                if line.strip() and (row:=x_row(line,user)):
                    yield row
            if child.wait():
                raise ValueError('X listing stopped. Check the saved X session.')
        finally:
            if child.poll() is None:
                child.terminate()


class Board(HTMLParser):
    """Read post bodies, excluding quotes, signatures, menus, avatars and metadata thumbnails."""
    def __init__(self,url):
        super().__init__()
        self.url = url
        self.post = self.day = None
        self.depth = self.quote = self.position = self.count = 0
        self.rows = []
        self.posts = []
        self.total_pages = None
        self.next = self.read_date = False
        self.unsupported = 0

    def handle_starttag(self,tag,attrs):
        attrs = dict(attrs)
        ident = attrs.get('id') or ''
        if tag=='li' and (m:=re.fullmatch(r'post_(\d+)',ident)):
            self.post,self.day,self.position = m[1],None,0
            self.posts.append(self.post)
            self.depth = self.quote = 0
            self.count += 1
        if tag=='a' and attrs.get('rel')=='next':
            self.next = True
        if tag=='a' and (attrs.get('title') or '').lower().startswith('last page'):
            href=(attrs.get('href') or '').split('?')[0].rstrip('/')
            if (m:=re.search(r'/page([1-9]\d{0,6})$',href)) and href[:m.start()].lstrip('/') in (self.url,self.url[len(FB):].lstrip('/')):
                self.total_pages=int(m[1])
        if tag=='span' and attrs.get('class')=='date':
            self.read_date = True
        if tag=='div':
            if self.depth:
                self.depth += 1
            elif self.post and ident=='post_message_'+self.post:
                self.depth = 1
        if not self.depth:
            return
        if tag=='blockquote' and 'postcontent' not in (attrs.get('class') or '').split():
            self.quote += 1
        if tag!='a' or self.quote:
            return
        href=(attrs.get('href') or '').strip()
        m=TWIST.fullmatch(href.split('?')[0].split('#')[0])
        if m:
            self.position += 1
            key='imagetwist'+m[1]
            self.rows.append(dict(post=self.post,date=self.day,num=self.position,key=key,
                url=self.url+'#post'+self.post,link='https://imagetwist.com/'+m[1],
                name=href.split('?')[0].split('/')[-1] or key,ext='jpg'))
        elif href.startswith(('http://','https://')) and not href.startswith(FB+'/'):
            self.unsupported += 1

    def handle_data(self,data):
        if not self.depth and (match:=re.fullmatch(r'Page [\d,]+ of ([\d,]+)',data.strip())):
            number=match[1].replace(',','')
            if number.isdigit() and len(number)<=7:
                self.total_pages=int(number)
        if self.read_date:
            self.read_date = False
            try:
                self.day=datetime.strptime(re.sub(r'(?<=\d)(st|nd|rd|th)\b','',data.strip().rstrip(',')),'%B %d, %Y').date().isoformat()
            except ValueError:
                pass

    def handle_endtag(self,tag):
        if tag=='div' and self.depth:
            self.depth -= 1
        if tag=='blockquote' and self.quote:
            self.quote -= 1


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def request(url,hosts):
    parts=urlsplit(url)
    if parts.scheme!='https' or parts.netloc.lower() not in hosts:
        raise ValueError('The media host did not match this source.')
    return build_opener(NoRedirect).open(Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=30)


def board_page(url,page):
    with request(url+(f'/page{page}' if page>1 else ''),{'www.famousboard.com'}) as response:
        raw=response.read(8_000_001)
    if len(raw)>8_000_000:
        raise ValueError('FamousBoard page too large.')
    parsed=Board(url)
    parsed.feed(raw.decode('utf-8','replace'))
    if not parsed.count:
        raise ValueError('FamousBoard did not return a readable thread.')
    return parsed


class GalleryTransferError(ValueError):
    """A short diagnostic suitable for the post's failure report."""


def transfer(row, folder, install):
    if 'cyberdrop_state' in row:
        from auto_cyberdrop import transfer as cyberdrop_transfer
        return cyberdrop_transfer(row, folder)
    token = ''
    if 'link' in row:
        time.sleep(.5)
        token = row['key'].removeprefix('imagetwist')
        url = row['link']
    else:
        url = row['video_page']() if 'video_page' in row else row['cdn']
    python = install / '.gallery-dl-patched/Scripts/python.exe'
    helper = Path(__file__).with_name('gallery_transfer.py')
    if not python.is_file():
        raise GalleryTransferError('Workbench gallery-dl runtime is missing')
    result = subprocess.run(
        [str(python), '-B', str(helper), str(folder.resolve())],
        input=json.dumps([url, token]), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        encoding='utf-8', errors='replace')
    if result.returncode:
        reason = result.stdout.strip()
        if not re.fullmatch(r'HTTP [45]\d\d|gallery-dl (?:did not save a complete file|could not complete this transfer)', reason):
            reason = 'gallery-dl transfer failed'
        raise GalleryTransferError(reason)
    files = list(folder.glob('media.*'))
    if len(files) != 1 or files[0].suffix == '.part':
        raise GalleryTransferError('gallery-dl did not save a complete file')
    return files[0]
