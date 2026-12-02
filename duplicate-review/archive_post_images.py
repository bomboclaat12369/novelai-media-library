"""Locate the images embedded in a forum post without transferring its media."""
import base64
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit


def image_kind(url):
    if re.fullmatch(r'https://t\d+\.pixhost\.(?:cc|to|org)/thumbs/\d+/\d+_[^/?#\\\s]+\.(?:jpe?g|png|webp)', url, re.I):
        return 'thumbnail'
    if re.fullmatch(r'https://media\.imagepond\.net/media/(?:images|thumbnails)/[^/?#\\\s]+\.(?:jpe?g|png|webp)', url, re.I):
        return 'thumbnail' if '/thumbnails/' in url else 'source'
    return None


class PostImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = ''
        self.items = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.link = attrs.get('href') or ''
            if self.link.startswith('/goto/link-confirmation?'):
                try:
                    value = parse_qs(urlsplit(self.link).query)['url'][0]
                    self.link = base64.urlsafe_b64decode(value + '='*(-len(value)%4)).decode()
                except (ValueError, KeyError):
                    self.link = ''
        elif tag == 'img':
            url = attrs.get('data-src') or attrs.get('data-url') or attrs.get('src') or ''
            kind = image_kind(url)
            if not kind:
                return
            if 'pixhost.' in urlsplit(url).hostname:
                key = 'pixhost' + url.rsplit('/',1)[1].split('_',1)[0]
            else:
                match = re.fullmatch(r'https://(?:www\.)?imagepond\.net/(?:i|img|image|video)/([A-Za-z0-9_-]+)/?',self.link)
                if not match:
                    return
                key = 'imagepond' + match[1]
            self.items.setdefault(key, dict(url=url,kind=kind,order=len(self.items)+1))

    def handle_endtag(self, tag):
        if tag == 'a':
            self.link = ''


def lookup(post_id):
    from gallery_dl import config, extractor
    from download_post import configure_gallery_logging
    if not re.fullmatch(r'\d+',post_id):
        raise ValueError('Invalid post')
    configure_gallery_logging()
    config.set(('cache',),'file',':memory:')
    config.set(('extractor','socialmediagirlsforum'),'cookies',str(Path.home()/'Desktop/SMG/cookies.txt'))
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
    print(json.dumps(lookup(sys.argv[1])))
