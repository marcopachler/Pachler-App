"""Fetch only public RSS/Atom headline metadata for noncommercial dashboard."""
import concurrent.futures, datetime as dt, email.utils, json, pathlib, re, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from html import unescape
FEEDS={
 'Salzkammergut':[('salzi.at','https://www.salzi.at/feed/')],
 'Österreich':[('ORF Österreich','https://rss.orf.at/oesterreich.xml')],
 'International':[('Tagesschau','https://www.tagesschau.de/ausland/index~rss2.xml')],
 'Sport':[('ORF Sport','https://rss.orf.at/sport.xml')],
 'Wirtschaft':[('Tagesschau Wirtschaft','https://www.tagesschau.de/wirtschaft/index~rss2.xml')],
 'Technologie & KI':[('heise online','https://www.heise.de/rss/heise-atom.xml')],
}
def local(tag):return tag.rsplit('}',1)[-1]
def child(elem, names):return next((x for x in elem if local(x.tag) in names),None)
def text(el):return ''.join(el.itertext()).strip() if el is not None else ''
def date(s):
    try:
        d=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
    except (ValueError,TypeError):
        try:d=email.utils.parsedate_to_datetime(s)
        except (ValueError,TypeError):return None
    if not d or d.tzinfo is None:return None
    return d.astimezone(dt.timezone.utc).isoformat()
def parse(payload, source, base):
    root=ET.fromstring(payload)
    if local(root.tag) not in ('rss','RDF','feed'):raise ValueError('Kein RSS/Atom-Feed')
    result=[]
    for item in root.iter():
        if local(item.tag) not in ('item','entry'):continue
        title=' '.join(unescape(text(child(item,{'title'}))).split())
        links=[x for x in item if local(x.tag)=='link']
        url=next((x.get('href') or text(x) for x in links if x.get('rel','alternate')=='alternate' and (x.get('href') or text(x))), '')
        if not url:continue
        url=urllib.parse.urljoin(base,url)
        if not title or urllib.parse.urlsplit(url).scheme not in ('https','http'):continue
        stamp=date(text(child(item,{'published','pubDate','date','updated'})))
        result.append({'title':title[:400],'url':url,'source':source,'date':stamp})
    return result

def fetch(source,url):
    req=urllib.request.Request(url,headers={'User-Agent':'MeinSalzkammergut/5.0 (personal noncommercial RSS reader)','Accept':'application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9'})
    with urllib.request.urlopen(req,timeout=18) as res:
        payload=res.read(2_000_001)
        if len(payload)>2_000_000:raise ValueError('Feed zu groß')
        return parse(payload,source,res.url)
def category(pair):
    name,feeds=pair;items=[];errors=[]
    for source,url in feeds:
        try:items.extend(fetch(source,url))
        except Exception as e:errors.append(source);print(f'{source}: {type(e).__name__}: {e}',flush=True)
    seen=set();unique=[]
    for item in sorted(items,key=lambda i:i['date'] or '',reverse=True):
        if item['url'] in seen:continue
        seen.add(item['url']);unique.append(item)
    return {'name':name,'items':unique[:5],'errors':errors}
def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:categories=list(pool.map(category,FEEDS.items()))
    output={'generated':dt.datetime.now(dt.timezone.utc).isoformat(),'categories':categories}
    target=pathlib.Path('news.json');target.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Schlagzeilen:',sum(len(c['items']) for c in categories))
if __name__=='__main__':main()
