"""Locate the images embedded in a forum post without transferring its media."""
import base64
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from collections import defaultdict
from urllib.parse import parse_qs, unquote, urlsplit
from download_intake import IMAGEPOND_NAME, jpeg_alias


def imagepond_key(url):
    match = re.fullmatch(r'https://(?:www\.)?imagepond\.net/(?:i|img|image|video)/([A-Za-z0-9_-]+)/?',url)
    return 'imagepond'+match[1] if match else None


def agrees_with_filename(key, name):
    title = IMAGEPOND_NAME.fullmatch(Path(name).stem)
    if not title:
        return False
    prefix = re.sub('[-_]+','-',title[1].lower()).strip('-')
    slug = key.removeprefix('imagepond').lower()
    return bool(prefix and (slug == prefix or re.fullmatch(re.escape(prefix)+'-[a-z0-9]{8}',slug)
                            or len(title[1]) >= 48 and slug.startswith(prefix)))


def image_kind(url):
    if re.fullmatch(r'https://t\d+\.pixhost\.(?:cc|to|org)/thumbs/\d+/\d+_[^/?#\\\s]+\.(?:jpe?g|png|webp)', url, re.I):
        return 'thumbnail'
    if re.fullmatch(r'https://media\.imagepond\.net/media/(?:images|thumbnails)/[^/?#\\\s]+\.(?:jpe?g|png|webp)', url, re.I):
        return 'thumbnail' if '/thumbnails/' in url else 'source'
    return None


def forum_link_target(url):
    if not url.startswith(('/goto/link-confirmation?', 'https://forums.socialmediagirls.com/goto/link-confirmation?')):
        return url
    try:
        encoded, = parse_qs(urlsplit(url).query)['url']
        value = base64.b64decode(encoded + '='*(-len(encoded)%4), altchars=b'-_', validate=True).decode()
        parsed = urlsplit(value)
        if parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password and not parsed.port:
            return value
    except (ValueError, KeyError):
        pass
    return url


class PostImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = ''
        self.items = {}
        self.originals = defaultdict(set)
        self.name_owners = defaultdict(set)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.link = forum_link_target(attrs.get('href') or '')
        elif tag == 'img':
            url = attrs.get('data-src') or attrs.get('data-url') or attrs.get('src') or ''
            kind = image_kind(url)
            if not kind:
                return
            if 'pixhost.' in urlsplit(url).hostname:
                key = 'pixhost' + url.rsplit('/',1)[1].split('_',1)[0]
            else:
                key = imagepond_key(self.link)
                if not key:
                    return
                if kind == 'source':
                    name = unquote(urlsplit(url).path.rsplit('/',1)[-1])
                    if Path(name).name == name:
                        self.name_owners[jpeg_alias(name)].add(key)
                        if agrees_with_filename(key,name):
                            self.originals[key].add((name,url))
            self.items.setdefault(key, dict(url=url,kind=kind,order=len(self.items)+1))

    def original(self,key):
        candidates = self.originals.get(key,())
        if len(candidates)==1:
            name,url = next(iter(candidates))
            if self.name_owners[jpeg_alias(name)] == {key}:
                return name,url
        return None,None

    def handle_endtag(self, tag):
        if tag == 'a':
            self.link = ''


def lookup(post_id, cookies):
    from gallery_dl import config, extractor
    from download_post import configure_gallery_logging
    if not re.fullmatch(r'\d+',post_id):
        raise ValueError('Invalid post')
    configure_gallery_logging()
    config.set(('cache',),'file',':memory:')
    config.set(('extractor','socialmediagirlsforum'),'cookies',str(cookies))
    for name,value in [('cookies-update',False),('timeout',12),('retries',0)]:
        config.set(('extractor',),name,value)
    ext = extractor.find('https://forums.socialmediagirls.com/posts/'+post_id+'/')
    ext.initialize()
    post = next(iter(ext.posts()))
    if str(post['id']) != post_id:
        raise ValueError('Different source post')
    parser = PostImages()
    parser.feed(ext._remove_quotes(post['content']))
    return parser.items


if __name__ == '__main__':
    print(json.dumps(lookup(sys.argv[1],sys.argv[2])))
