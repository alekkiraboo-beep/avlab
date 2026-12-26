"""База, доступы, события, уведомления."""
import os, re, json, time, sqlite3, secrets, hashlib, queue, threading, html, smtplib, ssl, urllib.request, urllib.parse
from datetime import datetime, timedelta
from email.message import EmailMessage
from html.parser import HTMLParser
from markupsafe import Markup, escape
from flask import g, has_app_context
from werkzeug.security import generate_password_hash, check_password_hash
from schema import ENT, SETTINGS, BLOCKS, HOME, ROLES, PERMS, defaults
import seed

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('AVLAB_DATA', os.path.join(BASE, 'data'))
UP = os.path.join(DATA, 'uploads'); BAK = os.path.join(DATA, 'backups'); DBF = os.path.join(DATA, 'avlab.db')
for p in (DATA, UP, BAK): os.makedirs(p, exist_ok=True)

JSON_T = ('list', 'tags', 'users', 'json'); INT_T = ('number', 'money', 'bool', 'ref', 'user')

def now(): return datetime.now().strftime('%Y-%m-%dT%H:%M:%S')

def connect():
    c = sqlite3.connect(DBF, timeout=15, isolation_level=None); c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA synchronous=NORMAL'); c.execute('PRAGMA busy_timeout=15000')
    return c

_local = threading.local()
def db():
    if has_app_context():
        if 'db' not in g: g.db = connect()
        return g.db
    if not getattr(_local, 'db', None): _local.db = connect()
    return _local.db

def q(sql, *a): return [dict(r) for r in db().execute(sql, a).fetchall()]
def q1(sql, *a):
    r = db().execute(sql, a).fetchone(); return dict(r) if r else None
def val(sql, *a):
    r = db().execute(sql, a).fetchone(); return r[0] if r else None
def ex(sql, *a): return db().execute(sql, a).lastrowid

TABLES = '''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, login TEXT UNIQUE COLLATE NOCASE, pass TEXT, name TEXT DEFAULT '', role TEXT DEFAULT 'worker', email TEXT DEFAULT '', phone TEXT DEFAULT '', post TEXT DEFAULT '', avatar TEXT DEFAULT '', tg TEXT DEFAULT '', active INTEGER DEFAULT 1, seen TEXT DEFAULT '', created TEXT);
CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, user_id INTEGER, ip TEXT, ua TEXT, created TEXT, last TEXT);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS timeline(id INTEGER PRIMARY KEY, ent TEXT, eid INTEGER, user_id INTEGER, kind TEXT, text TEXT, created TEXT);
CREATE INDEX IF NOT EXISTS i_tl ON timeline(ent,eid);
CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS notif(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT, text TEXT, link TEXT, seen INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, user_id INTEGER, act TEXT, ent TEXT, eid INTEGER, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS trash(id INTEGER PRIMARY KEY, ent TEXT, title TEXT, data TEXT, user_id INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY, block_id INTEGER, data TEXT, user_id INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS media(id INTEGER PRIMARY KEY, url TEXT, name TEXT, size INTEGER, w INTEGER, h INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, day TEXT, hour INTEGER, vid TEXT, path TEXT, src TEXT, device TEXT);
CREATE INDEX IF NOT EXISTS i_vis ON visits(day);
'''

def init_db():
    c = db(); c.executescript(TABLES)
    for n, e in ENT.items():
        c.execute(f'CREATE TABLE IF NOT EXISTS {n}(id INTEGER PRIMARY KEY, created TEXT, updated TEXT)')
        have = {r['name'] for r in q(f'PRAGMA table_info({n})')}
        for x in e['fields']:
            if x['k'] not in have: c.execute(f"ALTER TABLE {n} ADD COLUMN {x['k']} {'INTEGER DEFAULT 0' if x['t'] in INT_T else 'TEXT'}")
        if e.get('sortable') and 'sort' not in have and not any(x['k'] == 'sort' for x in e['fields']): c.execute(f'ALTER TABLE {n} ADD COLUMN sort INTEGER DEFAULT 0')
    if not val('SELECT COUNT(*) FROM pages'):
        ex('BEGIN')
        home = insert('pages', dict(title='Главная', slug='', published=1, system='home'))
        insert('pages', dict(title='Политика конфиденциальности', slug='privacy', body=seed.PRIVACY, system='doc'))
        insert('pages', dict(title='Согласие на обработку персональных данных', slug='consent', body=seed.CONSENT, system='doc', noindex=1))
        for i, t in enumerate(HOME): insert('blocks', dict(page_id=home, type=t, title=BLOCKS[t]['label'], enabled=1, data=defaults(BLOCKS[t]['fields']), sort=i))
        for n, rows in (('services', seed.SERVICES), ('team', seed.TEAM), ('reviews', seed.REVIEWS), ('posts', seed.POSTS)):
            for i, r in enumerate(rows): insert(n, dict(r, sort=i, published=1, **({'date': now()[:10]} if n == 'posts' else {})))
        for i, (n, col, k) in enumerate(seed.STAGES): insert('stages', dict(name=n, color=col, kind=k, sort=i))
        put_setting('roles', ROLES); put_setting('secret', secrets.token_hex(16)); put_setting('indexnow', secrets.token_hex(16))
        ex('COMMIT')

# ---------- записи ----------
def fields(n): return {x['k']: x for x in ENT[n]['fields']}

def clean(n, d, partial=False):
    out = {}
    for k, x in fields(n).items():
        if k not in d:
            if not partial: out[k] = x['d']
            else: continue
        else: out[k] = coerce(x, d[k])
    return out

def coerce(x, v):
    t = x['t']
    if t in INT_T:
        try: return int(float(str(v if v not in (None, '') else 0).replace(' ', '').replace('\xa0', '').replace(',', '.')))
        except ValueError: return 0
    if t == 'rich': return sanitize(str(v or ''))
    if t == 'list': return [{f['k']: coerce(f, i.get(f['k'], f['d'])) for f in x['fields']} for i in (v or []) if isinstance(i, dict)]
    if t in ('tags', 'users'): return list(v or []) if isinstance(v, list) else []
    if t == 'json': return v if v is not None else {}
    return str(v if v is not None else '')[:200000]

def enc(d): return {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in d.items()}

def dec(n, r):
    if not r: return None
    for k, x in fields(n).items():
        if x['t'] in JSON_T:
            try: r[k] = json.loads(r[k]) if r[k] else ({} if x['t'] == 'json' else [])
            except Exception: r[k] = []
        elif r.get(k) is None: r[k] = x['d']
    return r

def insert(n, d):
    e = enc(clean(n, d)); e['created'] = e['updated'] = now()
    if 'sort' in d: e['sort'] = d['sort']
    elif ENT[n].get('sortable'): e['sort'] = (val(f'SELECT MAX(sort) FROM {n}') or 0) + 1
    return ex(f"INSERT INTO {n}({','.join(e)}) VALUES({','.join('?' * len(e))})", *e.values())

def update(n, i, d):
    e = enc(clean(n, d, True))
    if 'sort' in d and ENT[n].get('sortable'): e['sort'] = int(d['sort'])
    if not e: return
    e['updated'] = now()
    ex(f"UPDATE {n} SET {','.join(k + '=?' for k in e)} WHERE id=?", *e.values(), i)

def get(n, i): return dec(n, q1(f'SELECT * FROM {n} WHERE id=?', i))
def rows(n, where='1', *a, order=None): return [dec(n, r) for r in q(f"SELECT * FROM {n} WHERE {where} ORDER BY {order or ENT[n].get('order') or ('sort,id' if ENT[n].get('sortable') else 'id DESC')}", *a)]

def slugify(s):
    m = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя', 'a b v g d e e zh z i y k l m n o p r s t u f h c ch sh sch _ y _ e yu ya'.replace('_', '').split(' ')))
    s = ''.join(m.get(c, c) for c in s.lower())
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:80] or secrets.token_hex(3)

# ---------- настройки ----------
def setting(k, d=None):
    v = val('SELECT v FROM settings WHERE k=?', k); return json.loads(v) if v else d
def put_setting(k, v): ex('INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v', k, json.dumps(v, ensure_ascii=False))
def conf(k): 
    d = defaults(SETTINGS[k]['fields']); d.update(setting('s_' + k, {})); return d
def all_conf(): return {k: conf(k) for k in SETTINGS}
def apply_tz():
    os.environ['TZ'] = conf('company')['tz'] or 'Europe/Moscow'; time.tzset()

# ---------- безопасный HTML ----------
TAGS = {'p', 'h2', 'h3', 'h4', 'ul', 'ol', 'li', 'a', 'b', 'strong', 'i', 'em', 'u', 's', 'br', 'img', 'blockquote', 'hr', 'table', 'thead', 'tbody', 'tr', 'td', 'th', 'figure', 'div', 'span', 'code', 'pre'}
def safe_url(u):
    u = (u or '').strip()
    return u if re.match(r'^(https?:|mailto:|tel:|tg:|/|#|\?)', u, re.I) else ('' if re.match(r'^[a-z][a-z0-9+.\-]*:', re.sub(r'[\x00-\x20]', '', u), re.I) else u)
class _San(HTMLParser):
    def __init__(s): super().__init__(); s.o = []; s.skip = 0; s.st = []
    def handle_starttag(s, t, at):
        if t in ('script', 'style', 'iframe', 'object', 'svg', 'template'): s.skip += t in ('script', 'style', 'object', 'svg', 'template', 'iframe'); return
        if s.skip or t not in TAGS: return
        a = ''
        for k, v in at:
            if k in ('href', 'src') and safe_url(v): a += f' {k}="{html.escape(safe_url(v))}"'
            elif k in ('alt', 'id', 'title') : a += f' {k}="{html.escape(v or "")}"'
            elif k == 'target' and v == '_blank': a += ' target="_blank" rel="noopener"'
        s.o.append(f'<{t}{a}>')
        if t not in ('br', 'img', 'hr'): s.st.append(t)
    def handle_endtag(s, t):
        if t in ('script', 'style', 'object', 'svg', 'template', 'iframe'): s.skip = max(0, s.skip - 1); return
        if t in s.st:
            while s.st:
                x = s.st.pop(); s.o.append(f'</{x}>')
                if x == t: break
    def handle_data(s, d):
        if not s.skip: s.o.append(html.escape(d, quote=False))
def sanitize(h):
    p = _San(); p.feed(h); p.close()
    return ''.join(p.o) + ''.join(f'</{x}>' for x in reversed(p.st))

_prep = re.compile(r'(?<![\w-])(в|во|к|ко|с|со|о|об|у|и|а|я|но|да|на|за|по|из|от|до|не|ни|для|под|при|без|или|как|что) (?=\S)', re.I)
class ES(str):
    '''Строка, которая помнит, из какого поля она взята (режим разработки).'''
    p = ''
def wrap(v, p):
    if isinstance(v, Markup): return v
    if isinstance(v, str): e = ES(v); e.p = p; return e
    if isinstance(v, list): return [wrap(x, f'{p}.{i}') for i, x in enumerate(v)]
    if isinstance(v, dict): return {k: wrap(x, f'{p}.{k}') for k, x in v.items()}
    return v
def wrapd(d, p): return {k: wrap(v, f'{p}:{k}') for k, v in d.items()}

def typo(s):
    if isinstance(s, ES) and s: return Markup('<av-e data-e="{}" data-r="{}">{}</av-e>').format(s.p, str(s), typo(str(s)))
    s = _prep.sub(lambda m: m.group(1) + '\xa0', _prep.sub(lambda m: m.group(1) + '\xa0', str(s or '')))
    return Markup(str(escape(s.replace(' — ', '\xa0— '))).replace('\n', ' <br>'))

# ---------- пользователи ----------
def perms_of(u):
    if u['role'] in ('owner', 'admin'): return [p[0] for p in PERMS]
    r = next((r for r in setting('roles', ROLES) if r['key'] == u['role']), None)
    return r['perms'] if r else []
def users_with(p): return [u['id'] for u in q('SELECT * FROM users WHERE active=1') if p in perms_of(u)]

def make_session(uid, ip, ua):
    t = secrets.token_urlsafe(32)
    ex('INSERT INTO sessions VALUES(?,?,?,?,?,?)', hashlib.sha256(t.encode()).hexdigest(), uid, ip, ua[:200], now(), now())
    return t
def session_user(t):
    if not t: return None
    h = hashlib.sha256(t.encode()).hexdigest()
    s = q1('SELECT * FROM sessions WHERE hash=?', h)
    if not s: return None
    if s['last'] < (datetime.now() - timedelta(days=30)).isoformat(): ex('DELETE FROM sessions WHERE hash=?', h); return None
    if s['last'] < (datetime.now() - timedelta(minutes=2)).isoformat():
        ex('UPDATE sessions SET last=? WHERE hash=?', now(), h); ex('UPDATE users SET seen=? WHERE id=?', now(), s['user_id'])
    u = q1('SELECT * FROM users WHERE id=? AND active=1', s['user_id'])
    if u: u['perms'] = perms_of(u); u['sid'] = h
    return u

# ---------- события в реальном времени ----------
class Hub:
    def __init__(s): s.q = {}; s.l = threading.Lock()
    def add(s, uid):
        x = queue.Queue(200)
        with s.l: s.q[x] = uid
        return x
    def rm(s, x):
        with s.l: s.q.pop(x, None)
    def online(s): 
        with s.l: return sorted(set(s.q.values()))
    def send(s, ev, uids=None, **d):
        m = json.dumps(dict(ev=ev, **d), ensure_ascii=False)
        with s.l: t = [x for x, u in s.q.items() if uids is None or u in uids]
        for x in t:
            try: x.put_nowait(m)
            except queue.Full: pass
hub = Hub()

def notify(uids, title, text='', link='', by=0):
    for u in set(uids) - {by, 0, None}:
        ex('INSERT INTO notif(user_id,title,text,link,created) VALUES(?,?,?,?,?)', u, title, text, link, now())
        hub.send('notif', [u], title=title, text=text, link=link)

def log(u, act, ent='', eid=0, text=''): ex('INSERT INTO audit(user_id,act,ent,eid,text,created) VALUES(?,?,?,?,?,?)', u, act, ent, eid, text[:300], now())
def tl(ent, eid, uid, kind, text):
    ex('INSERT INTO timeline(ent,eid,user_id,kind,text,created) VALUES(?,?,?,?,?,?)', ent, eid, uid, kind, text, now())

def bg(fn, *a):
    def run():
        try: fn(*a)
        except Exception as e: print('bg', fn.__name__, type(e).__name__, flush=True)
    threading.Thread(target=run, daemon=True).start()

def post(url, data):
    with urllib.request.urlopen(url, urllib.parse.urlencode(data).encode(), timeout=12) as r: return json.loads(r.read() or b'{}')
def send_tg(text, chat=None):
    c = conf('notify')
    if not c['tg_token']: return False
    for x in str(chat or c['tg_chat']).split(','):
        if x.strip(): post(f"{c['tg_api'].rstrip('/')}/bot{c['tg_token']}/sendMessage", dict(chat_id=x.strip(), text=text))
    return True
def send_vk(text):
    c = conf('notify')
    if not (c['vk_token'] and c['vk_peer']): return False
    r = post('https://api.vk.com/method/messages.send', dict(peer_id=c['vk_peer'], message=text, random_id=secrets.randbelow(2**31), access_token=c['vk_token'], v='5.199'))
    if 'error' in r: raise RuntimeError(r['error'].get('error_msg', 'VK'))
    return True
def send_mail(subj, text):
    c = conf('notify')
    if not (c['email_to'] and c['smtp_host'] and c['smtp_user']): return False
    m = EmailMessage(); m['Subject'] = subj.replace('\n', ' '); m['From'] = c['smtp_user']; m['To'] = c['email_to']; m.set_content(text)
    if c['smtp_port'] == 465: s = smtplib.SMTP_SSL(c['smtp_host'], 465, timeout=15, context=ssl.create_default_context())
    else: s = smtplib.SMTP(c['smtp_host'], c['smtp_port'] or 587, timeout=15); s.starttls(context=ssl.create_default_context())
    with s: s.login(c['smtp_user'], c['smtp_pass']); s.send_message(m)
    return True
def broadcast(title, text):
    bg(send_tg, f'{title}\n\n{text}'); bg(send_vk, f'{title}\n\n{text}'); bg(send_mail, title, text)

def backup():
    f = os.path.join(BAK, datetime.now().strftime('avlab-%Y%m%d-%H%M%S.db'))
    d = sqlite3.connect(f); connect_ = connect(); connect_.backup(d); d.close(); connect_.close()
    for old in sorted(os.listdir(BAK))[:-14]: os.remove(os.path.join(BAK, old))
    return f
