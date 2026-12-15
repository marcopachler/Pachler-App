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
# Gemeinde Gosau: public document metadata only, never copy PDF content.
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
BASE='https://www.gosau.ooe.gv.at'
NOTICE_URL=BASE+'/Gemeindeamt/Amtstafel/Kundmachungen'
PROTOCOL_URL=BASE+'/Politik/Gemeinderats-Sitzungsprotokolle'

def clean(s):return ' '.join(s.split())
def official_url(base,href):
    url=urllib.parse.urljoin(base,href)
    u=urllib.parse.urlsplit(url)
    return url if u.scheme=='https' and u.hostname in ('www.gosau.ooe.gv.at','gosau.ooe.gv.at') and not u.username and not u.password else None
class MunicipalHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.links=[];self.rows=[];self.row=None;self.cell=None;self.anchor=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='tr':self.row={'cells':[],'links':[]};self.cell=None
        elif tag in ('td','th') and self.row is not None:
            self.cell=[];self.row['cells'].append(self.cell)
        elif tag=='a':self.anchor={'href':a.get('href') or '', 'text':[], 'title':a.get('title') or ''}
        elif tag in ('br','p','div') and self.cell is not None:self.cell.append(' ')
    def handle_data(self,data):
        if self.anchor is not None:self.anchor['text'].append(data)
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.anchor is not None:
            link=dict(self.anchor);link['text']=clean(''.join(link['text'])) or clean(link['title']);self.links.append(link)
            if self.row is not None:self.row['links'].append(link)
            self.anchor=None
        elif tag in ('td','th'):self.cell=None
        elif tag=='tr' and self.row is not None:
            self.row['cells']=[clean(''.join(c)) for c in self.row['cells']];self.rows.append(self.row);self.row=self.cell=None

def municipal_page(url):
    req=urllib.request.Request(url,headers={'User-Agent':'MeinSalzkammergut/5.2 (public municipal document index)','Accept':'text/html,application/xhtml+xml'})
    with urllib.request.urlopen(req,timeout=18) as res:
        if not official_url(url,res.url):raise ValueError('Unerwartete Weiterleitung')
        payload=res.read(3_000_001)
        if len(payload)>3_000_000:raise ValueError('HTML zu groß')
        parser=MunicipalHTML();parser.feed(payload.decode(res.headers.get_content_charset() or 'utf-8',errors='replace'));parser.close();return parser,res.url

def doc_id(url):
    u=urllib.parse.urlsplit(url);q=urllib.parse.parse_qs(u.query)
    return 'file:'+q['fileid'][0] if q.get('fileid') else url.split('#')[0]
def date_in(s):
    for pat,order in [(r'(?<!\d)(20\d{2})[-_.](\d{1,2})[-_.](\d{1,2})(?!\d)',(0,1,2)),(r'(?<!\d)(\d{1,2})[.](\d{1,2})[.](20\d{2})(?!\d)',(2,1,0))]:
        m=re.search(pat,s)
        if m:
            vals=list(map(int,m.groups()))
            try:return dt.date(*(vals[i] for i in order)).isoformat()
            except ValueError:pass
    return None

def parse_notices(page,base):
    result=[];seen=set();found_header=False
    for row in page.rows:
        cells=row['cells']
        if len(cells)>=3 and 'amtstafel' in cells[0].lower() and 'datum' in cells[1].lower() and 'kategor' in cells[2].lower():found_header=True;continue
        if len(cells)<3:continue
        category=cells[2];dates=cells[1]
        if not re.search(r'kundmachung|allgemeines|sprechtage|diverses',category,re.I):continue
        for link in row['links']:
            url=official_url(base,link['href']);title=link['text']
            if not url or not title or title.lower() in ('details','mehr','download'):continue
            if not found_header and not (date_in(dates) or 'getdocument' in url.lower()):continue
            ident=doc_id(url)
            if ident in seen:continue
            seen.add(ident);result.append({'id':ident,'title':title,'url':url,'date':dates,'category':category,'sortDate':date_in(dates)})
    if not result:raise ValueError('Keine Amtstafel-Einträge erkannt; Quelle oder Seitenstruktur prüfen')
    return sorted(result,key=lambda r:r['sortDate'] or '',reverse=True)

def protocol_documents(page,base):
    out=[];seen=set()
    for link in page.links:
        url=official_url(base,link['href']);title=link['text'];stamp=date_in(title)
        if not url or not stamp or not re.search(r'\bpdf\b|\.pdf',title,re.I):continue
        if not re.search(r'GR[\s_-]*Sitzung|Gemeinderat|Protokoll',title,re.I):continue
        ident=doc_id(url)
        if ident in seen:continue
        seen.add(ident);out.append({'id':ident,'title':re.sub(r'\s+herunterladen\s*$','',title,flags=re.I),'url':url,'date':stamp,'page':base})
    return out

def protocols():
    now=dt.datetime.now(ZoneInfo('Europe/Vienna')).year
    overview,base=municipal_page(PROTOCOL_URL)
    yearlinks={int(l['text']):official_url(base,l['href']) for l in overview.links if re.fullmatch(r'20\d{2}',l['text']) and official_url(base,l['href'])}
    years=sorted(set([now,now-1]+[y for y in yearlinks if y<=now]),reverse=True)[:3]
    errors=[];docs=[]
    for year in years:
        # Prefer the discovered archive link; current year is tried even before it appears in the archive index.
        urls=[yearlinks.get(year),BASE+f'/Gemeinderatsprotokolle_{year}']
        yeardocs=[];accessible=False;visited=set()
        for url in dict.fromkeys(u for u in urls if u):
            try:
                page,base=municipal_page(url);accessible=True;visited.add(base)
                yeardocs.extend(protocol_documents(page,base))
                for link in page.links:
                    if re.fullmatch(r'Gemeinderatsprotokolle\s+'+str(year),link['text'],re.I):
                        target=official_url(base,link['href'])
                        if target and target not in visited:
                            visited.add(target);sub,subbase=municipal_page(target);yeardocs.extend(protocol_documents(sub,subbase))
                if yeardocs:break
            except Exception as e:print(f'Gosau Protokolle {year}: {e}',flush=True)
        if not accessible:errors.append(str(year))
        docs.extend(yeardocs)
        if yeardocs:break
    if not docs:raise ValueError('Keine datierten PDF-Sitzungsprotokolle erkannt')
    return {'latest':max(docs,key=lambda d:d['date']),'warnings':errors}

def municipal():
    out={'checked':dt.datetime.now(dt.timezone.utc).isoformat(),'notices':{'items':[],'error':None},'protocol':{'latest':None,'error':None}}
    try:
        p,b=municipal_page(NOTICE_URL);out['notices']['items']=parse_notices(p,b)
    except Exception as e:
        out['notices']['error']='Amtstafel derzeit nicht abrufbar oder nicht auswertbar.';print('Gosau Amtstafel:',e,flush=True)
    try:out['protocol'].update(protocols())
    except Exception as e:
        out['protocol']['error']='Sitzungsprotokolle derzeit nicht abrufbar oder nicht auswertbar.';print('Gosau Protokolle:',e,flush=True)
    return out


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:categories=list(pool.map(category,FEEDS.items()))
    output={'generated':dt.datetime.now(dt.timezone.utc).isoformat(),'categories':categories,'gosau':municipal()}
    target=pathlib.Path('news.json');target.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Schlagzeilen:',sum(len(c['items']) for c in categories))
if __name__=='__main__':main()
