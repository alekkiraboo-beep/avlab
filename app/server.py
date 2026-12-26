"""AV LAB: сайт, админка и CRM."""
import io, csv, zipfile, tempfile, shutil
from collections import defaultdict
from flask import Flask, request, render_template, jsonify, redirect, Response, send_from_directory, abort, send_file, stream_with_context
import core
from core import *

V = open(os.path.join(BASE, 'VERSION')).read().strip() if os.path.exists(os.path.join(BASE, 'VERSION')) else '1'
app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 256 * 1024 * 1024
app.json.ensure_ascii = False; app.json.sort_keys = False
app.jinja_env.filters['t'] = typo
def _ei(d, m='', w=0):
    p, pm = getattr(d, 'p', ''), getattr(m, 'p', '')
    return Markup(' data-ei="{}" data-em="{}" data-w="{}"').format(p or pm, pm, w) if p or pm else ''
app.jinja_env.filters['ei'] = _ei
app.jinja_env.filters['el'] = lambda s: Markup(' data-el="{}" data-lv="{}"').format(s.p, str(s)) if getattr(s, 'p', '') else ''
app.jinja_env.filters['er'] = lambda s: Markup(' data-er="{}"').format(s.p) if getattr(s, 'p', '') else ''
init_db(); apply_tz()
if __name__ != '__main__' or os.environ.get('AVLAB_DEV'): pass

class Err(Exception):
    def __init__(s, m, c=400): s.m = m; s.c = c
@app.errorhandler(Err)
def _err(e): return jsonify(error=e.m), e.c
@app.errorhandler(413)
def _big(e): return jsonify(error='Файл слишком большой'), 413
@app.errorhandler(500)
def _500(e):
    if request.path.startswith('/api/'): return jsonify(error='Ошибка на сервере. Действие не выполнено'), 500
    return 'Ошибка на сервере', 500
@app.teardown_appcontext
def _close(e):
    d = g.pop('db', None)
    if d: d.close()

def ip(): return request.headers.get('X-Real-IP') or request.remote_addr or ''
_hits = defaultdict(list); _hl = threading.Lock()
def limit(key, n, sec):
    t = time.time()
    with _hl:
        if len(_hits) > 20000: _hits.clear()
        h = _hits[key] = [x for x in _hits[key] if x > t - sec]
        if len(h) >= n: return False
        h.append(t); return True

# ================= доступ =================
OPEN = {'/api/login', '/api/lead', '/api/t'}
@app.before_request
def _auth():
    g.u = None
    p = request.path
    if p.startswith('/api/') and p not in OPEN:
        g.u = session_user(request.cookies.get('avs'))
        if not g.u: raise Err('Войдите в систему', 401)
        if request.method != 'GET' and request.headers.get('X-AV') != '1': raise Err('Запрос отклонён', 403)
    elif p == '/api/login' and request.headers.get('X-AV') != '1': raise Err('Запрос отклонён', 403)
def can(p): return p in g.u['perms']
def need(p):
    if not can(p): raise Err('Недостаточно прав', 403)
def body():
    b = request.get_json(silent=True)
    if not isinstance(b, dict): raise Err('Пустой запрос')
    return b

@app.post('/api/login')
def login():
    b = body(); l = str(b.get('login', '')).strip()
    if not limit('login' + ip(), 10, 600) or not limit('login' + l.lower(), 15, 600): raise Err('Слишком много попыток. Подождите 10 минут', 429)
    u = q1('SELECT * FROM users WHERE login=? AND active=1', l)
    ok = check_password_hash(u['pass'] if u else generate_password_hash('x'), str(b.get('password', '')))
    if not u or not ok: raise Err('Неверный логин или пароль', 401)
    t = make_session(u['id'], ip(), request.headers.get('User-Agent', '')); log(u['id'], 'Вход')
    r = jsonify(ok=1)
    r.set_cookie('avs', t, max_age=30 * 86400, httponly=True, samesite='Lax', secure=request.headers.get('X-Forwarded-Proto') == 'https')
    return r
@app.post('/api/logout')
def logout():
    ex('DELETE FROM sessions WHERE hash=?', g.u['sid']); r = jsonify(ok=1); r.delete_cookie('avs'); return r

def pub_user(u): return {k: u[k] for k in ('id', 'name', 'role', 'post', 'avatar', 'active', 'seen')}
def my():
    u = g.u; return {k: u[k] for k in ('id', 'login', 'name', 'role', 'email', 'phone', 'post', 'avatar', 'tg', 'perms')}
@app.get('/api/boot')
def boot():
    return jsonify(brief=globals().get('BRIEF', []), me=my(), v=V, users=[pub_user(u) for u in q('SELECT * FROM users ORDER BY name')], ent=ENT, blocks=BLOCKS, perms=PERMS, roles=setting('roles'),
        sets={k: s for k, s in SETTINGS.items() if can(s.get('perm', 'settings'))}, brand=conf('brand'), company=conf('company')['name'], refs=refs(), online=hub.online(),
        unread=val('SELECT COUNT(*) FROM notif WHERE user_id=? AND seen=0', g.u['id']), ai=AI.ready(), dlg=val("SELECT COUNT(*) FROM dialogs WHERE status IN('wait','human') AND unread>0") if can('dialogs') else 0)
def refs():
    r = {'stages': [dict(id=s['id'], t=s['name'], color=s['color'], kind=s['kind']) for s in rows('stages')]}
    r['clients'] = [dict(id=c['id'], t=c['name'] + (f" · {c['phone']}" if c['phone'] else '')) for c in q('SELECT id,name,phone FROM clients ORDER BY name')] if can('clients') or can('deals') else []
    r['projects'] = [dict(id=c['id'], t=c['title']) for c in visible('projects')] if can('projects') or can('finance') else []
    return r
@app.get('/api/refs')
def api_refs(): return jsonify(refs())

@app.put('/api/me')
def me_put():
    b = body(); d = {k: str(b[k])[:200] for k in ('name', 'email', 'phone', 'avatar', 'tg') if k in b}
    if not d.get('name', 'x').strip(): raise Err('Укажите имя')
    for k, v in d.items(): ex(f'UPDATE users SET {k}=? WHERE id=?', v, g.u['id'])
    hub.send('users'); return jsonify(ok=1)
@app.post('/api/me/password')
def me_pass():
    b = body(); u = q1('SELECT pass FROM users WHERE id=?', g.u['id'])
    if not check_password_hash(u['pass'], str(b.get('old', ''))): raise Err('Текущий пароль неверный')
    if len(str(b.get('new', ''))) < 8: raise Err('Новый пароль — минимум 8 символов')
    ex('UPDATE users SET pass=? WHERE id=?', generate_password_hash(b['new']), g.u['id']); ex('DELETE FROM sessions WHERE user_id=? AND hash<>?', g.u['id'], g.u['sid'])
    log(g.u['id'], 'Сменил пароль'); return jsonify(ok=1)
@app.route('/api/me/sessions', methods=['GET', 'DELETE'])
def me_sess():
    if request.method == 'DELETE': ex('DELETE FROM sessions WHERE user_id=? AND hash<>?', g.u['id'], g.u['sid'])
    return jsonify([dict(ip=s['ip'], ua=s['ua'], last=s['last'], cur=s['hash'] == g.u['sid']) for s in q('SELECT * FROM sessions WHERE user_id=? ORDER BY last DESC', g.u['id'])])

# ================= универсальные разделы =================
def ok_row(n, r, uid, perms):
    if n == 'deals' and 'deals_all' not in perms: return not r['manager_id'] or r['manager_id'] == uid
    if n == 'tasks' and 'tasks_all' not in perms: return uid in (r['assignee_id'], r['author_id'])
    if n == 'projects' and 'projects_all' not in perms: return r['manager_id'] == uid or uid in (r['members'] or [])
    return True
def visible(n): return [r for r in rows(n) if ok_row(n, r, g.u['id'], g.u['perms'])]
def ent(n, w=False):
    e = ENT.get(n)
    if not e: raise Err('Раздел не найден', 404)
    if not can(e['w' if w else 'r']): raise Err('Недостаточно прав', 403)
    return e
def row(n, i):
    r = get(n, i)
    if not r or not ok_row(n, r, g.u['id'], g.u['perms']): raise Err('Запись не найдена', 404)
    return r
def strip_row(n, r):
    if n == 'projects' and not can('projects_all'): r.pop('budget', None)
    return r

@app.get('/api/e/<n>')
def e_list(n):
    ent(n); rs = visible(n)
    for k, v in request.args.items():
        if k in fields(n): rs = [r for r in rs if str(r[k]) == v]
    if n == 'projects':
        st = defaultdict(lambda: [0, 0])
        for t in q('SELECT project_id,status,COUNT(*) c FROM tasks GROUP BY 1,2'): st[t['project_id']][1] += t['c']; st[t['project_id']][0] += t['c'] if t['status'] == 'done' else 0
        for r in rs: r['_done'], r['_all'] = st[r['id']]
    return jsonify([strip_row(n, r) for r in rs])
@app.get('/api/e/<n>/<int:i>')
def e_get(n, i):
    ent(n); r = strip_row(n, row(n, i))
    if n == 'clients':
        r['_deals'] = [d for d in visible('deals') if d['client_id'] == i] if can('deals') else []
        r['_projects'] = [strip_row('projects', d) for d in visible('projects') if d['client_id'] == i] if can('projects') else []
    return jsonify(r)

def prepare(n, d, old=None):
    for x in ENT[n]['fields']:
        if x.get('req') and (not old or x['k'] in d) and not str(d.get(x['k'], '') or '').strip(): raise Err(f"Заполните поле «{x['l']}»")
    if 'slug' in fields(n) and ('slug' in d or not old):
        if (old or {}).get('system') in ('home', 'doc'): d['slug'] = old['slug']
        else:
            s = base = slugify(d.get('slug') or d.get('title', '')); k = 2
            taken = {'uslugi', 'blog', 'raboty', 'admin', 'api', 'assets', 'uploads', 'thanks', 'result'} if n == 'pages' else set()
            while s in taken or val(f'SELECT id FROM {n} WHERE slug=? AND id<>?', s, old['id'] if old else 0): s = f'{base}-{k}'; k += 1
            d['slug'] = s
    if n == 'blocks':
        t = old['type'] if old else d.get('type')
        if t not in BLOCKS: raise Err('Неизвестный блок')
        d['type'] = t
        if 'data' in d:
            if not isinstance(d['data'], dict): raise Err('Неверные данные')
            if t == 'html' and not can('settings'): raise Err('Блок с кодом может менять только администратор', 403)
            d['data'] = clean_block(t, d['data'])
        if 'anchor' in d: d['anchor'] = re.sub(r'[^\w-]', '', d['anchor'])
    if n == 'redirects' and 'dst' in d and not re.match(r'^(/(?!/)|https?://)', d['dst']): raise Err('Адрес «Куда» должен начинаться с / или https://')
    if n == 'pages': d.pop('system', None)
def clean_block(t, data): return {x['k']: coerce(x, data.get(x['k'], x['d'])) for x in BLOCKS[t]['fields']}

def changed(n, i=0):
    hub.send('change', ent=n, id=i, by=g.u['id'] if getattr(g, 'u', None) else 0)
    if n in ('clients', 'projects', 'stages'): hub.send('refs')
    if ENT[n].get('site'): site_changed()
_ping = {'t': 0}
def site_changed(path=None):
    s = conf('seo')
    if not s['indexnow'] or s['closed'] or time.time() - _ping['t'] < 60: return
    _ping['t'] = time.time(); o = origin(); key = setting('indexnow')
    if '127.0.0.1' in o or 'localhost' in o: return
    bg(lambda: urllib.request.urlopen('https://yandex.com/indexnow?' + urllib.parse.urlencode(dict(url=o + '/', key=key)), timeout=10))

def label(n, i):
    r = get(n, i); return str(r.get(ENT[n]['title']) or '') if r else ''
def after(n, i, old, d):
    uid = g.u['id']; new = get(n, i); nm = g.u['name']
    if n == 'tasks':
        if new['assignee_id'] and (not old or old['assignee_id'] != new['assignee_id']): notify([new['assignee_id']], 'Новая задача', new['title'], f'#/tasks/{i}', uid)
        if old and old['status'] != new['status']:
            ex('UPDATE tasks SET done_at=? WHERE id=?', now() if new['status'] == 'done' else '', i)
            tl('tasks', i, uid, 'log', f"Статус: {dict(STATUS)[new['status']]}")
            if new['status'] in ('done', 'review'): notify([new['author_id']], 'Задача выполнена' if new['status'] == 'done' else 'Задача на проверке', new['title'], f'#/tasks/{i}', uid)
        if old and old['due'] != new['due']: ex("UPDATE tasks SET reminded='' WHERE id=?", i)
    if n == 'deals':
        if old and old['next_at'] != new['next_at']: ex("UPDATE deals SET reminded='' WHERE id=?", i)
        if new['manager_id'] and (not old or old['manager_id'] != new['manager_id']): notify([new['manager_id']], 'Вам назначена сделка', new['title'], f'#/deals/{i}', uid)
        if old and old['stage_id'] != new['stage_id']:
            s = get('stages', new['stage_id'])
            if s:
                tl('deals', i, uid, 'log', f"Этап: {s['name']}"); ex('UPDATE deals SET closed=? WHERE id=?', now() if s['kind'] != 'open' else '', i)
                if s['kind'] == 'won' and not val('SELECT id FROM projects WHERE deal_id=?', i):
                    p = insert('projects', dict(title=new['title'], client_id=new['client_id'], manager_id=new['manager_id'] or uid, deal_id=i, budget=new['amount'], description=new['message']))
                    tl('deals', i, uid, 'log', 'Создан проект'); changed('projects', p); notify(users_with('projects_all'), 'Сделка выиграна', new['title'], f'#/projects/{p}', uid)
    if n == 'projects':
        was = set(old['members'] if old else []) | {old['manager_id'] if old else 0}
        notify((set(new['members']) | {new['manager_id']}) - was, 'Вас добавили в проект', new['title'], f'#/projects/{i}', uid)
    if n == 'blocks' and old and 'data' in d and old['data'] != new['data']:
        ex('INSERT INTO revisions(block_id,data,user_id,created) VALUES(?,?,?,?)', i, json.dumps(old['data'], ensure_ascii=False), uid, now())
        ex('DELETE FROM revisions WHERE block_id=? AND id NOT IN (SELECT id FROM revisions WHERE block_id=? ORDER BY id DESC LIMIT 30)', i, i)
from schema import STATUS_TASK as STATUS

@app.post('/api/e/<n>')
def e_post(n):
    ent(n, True); d = body(); uid = g.u['id']; prepare(n, d)
    for k in ('reminded', 'closed', 'done_at'): d.pop(k, None)
    if n == 'tasks':
        d['author_id'] = uid; d.setdefault('assignee_id', uid)
        if d.get('project_id'): row('projects', int(d['project_id'])) if can('projects') else None
    if n == 'deals':
        if not d.get('stage_id'): d['stage_id'] = val('SELECT id FROM stages ORDER BY sort,id LIMIT 1')
        if not can('deals_all'): d['manager_id'] = uid
        if d.get('phone') and not d.get('client_id'): d['client_id'] = client_for(d)
    if n == 'finance' and not d.get('date'): d['date'] = now()[:10]
    if n == 'blocks' and 'data' not in d: d['data'] = defaults(BLOCKS[d['type']]['fields'])
    i = insert(n, d); after(n, i, None, d); log(uid, 'Создал', n, i, label(n, i))
    if n in ('deals', 'projects', 'tasks', 'clients'): tl(n, i, uid, 'log', 'Запись создана')
    changed(n, i); return jsonify(get(n, i))
@app.put('/api/e/<n>/<int:i>')
def e_put(n, i):
    old = None
    if n == 'tasks': ent(n)
    else: ent(n, True)
    old = row(n, i); d = body()
    for k in ('author_id', 'reminded', 'closed', 'done_at', 'deal_id'): d.pop(k, None)
    prepare(n, d, old); update(n, i, d)
    after(n, i, old, d)
    if set(d) - {'sort'}: log(g.u['id'], 'Изменил', n, i, label(n, i))
    changed(n, i); return jsonify(get(n, i))
@app.delete('/api/e/<n>/<int:i>')
def e_del(n, i):
    e = ent(n, True); r = row(n, i)
    if e.get('rm') and not can(e['rm']): raise Err('Недостаточно прав', 403)
    if n == 'tasks' and not can('tasks_all') and r['author_id'] != g.u['id']: raise Err('Удалить задачу может её автор', 403)
    if r.get('system'): raise Err('Эту страницу удалить нельзя')
    if n == 'stages':
        if val('SELECT COUNT(*) FROM deals WHERE stage_id=?', i): raise Err('Сначала перенесите сделки из этого этапа')
        if val('SELECT COUNT(*) FROM stages') < 3: raise Err('Нужно минимум два этапа')
    ex('INSERT INTO trash(ent,title,data,user_id,created) VALUES(?,?,?,?,?)', n, str(r.get(e['title']) or ''), json.dumps(r, ensure_ascii=False), g.u['id'], now())
    ex(f'DELETE FROM {n} WHERE id=?', i); log(g.u['id'], 'Удалил', n, i, str(r.get(e['title']) or '')); changed(n, i); return jsonify(ok=1)
@app.post('/api/e/<n>/reorder')
def e_sort(n):
    ent(n, True)
    if not (ENT[n].get('sortable') or 'sort' in fields(n)): raise Err('Нельзя сортировать')
    for k, i in enumerate(body().get('ids', [])):
        if ok_row(n, get(n, int(i)) or dict(manager_id=-1, assignee_id=-1, author_id=-1, members=[]), g.u['id'], g.u['perms']): ex(f'UPDATE {n} SET sort=? WHERE id=?', k, int(i))
    changed(n); return jsonify(ok=1)

@app.route('/api/tl/<n>/<int:i>', methods=['GET', 'POST'])
def api_tl(n, i):
    ent(n); r = row(n, i)
    if request.method == 'POST':
        t = str(body().get('text', '')).strip()[:5000]
        if not t: raise Err('Напишите комментарий')
        tl(n, i, g.u['id'], 'note', t); hub.send('tl', ent=n, id=i)
        who = [r.get('manager_id'), r.get('assignee_id'), r.get('author_id'), *(r.get('members') or [])]
        notify(who, f"Комментарий: {r.get('title') or r.get('name')}", f"{g.u['name']}: {t[:120]}", f'#/{n}/{i}', g.u['id'])
    return jsonify(q('SELECT * FROM timeline WHERE ent=? AND eid=? ORDER BY id DESC LIMIT 200', n, i))

# ---------- версии блоков и предпросмотр ----------
@app.get('/api/revisions/<int:b>')
def revs(b):
    need('content'); return jsonify([dict(r, data=json.loads(r['data'])) for r in q('SELECT * FROM revisions WHERE block_id=? ORDER BY id DESC', b)])
_drafts = {}
@app.post('/api/preview')
def api_preview():
    need('content'); b = body(); t = b.get('type')
    if t not in BLOCKS or not isinstance(b.get('data'), dict): raise Err('Неверные данные')
    if len(_drafts) > 200: _drafts.clear()
    data = clean_block(t, b['data'])
    if t == 'html' and not can('settings'): data = {'html': ''}
    _drafts[g.u['sid']] = {int(b['id']): data}; return jsonify(ok=1)

# ---------- правка прямо на сайте ----------
@app.post('/api/x')
def x_edit():
    need('content'); b = body()
    try: src, i, path = str(b.get('p', '')).split(':', 2)
    except ValueError: raise Err('Неверный адрес поля')
    if src == 's':
        if i not in SETTINGS: raise Err('Раздел не найден', 404)
        need(SETTINGS[i].get('perm', 'settings')); obj = conf(i); fs = SETTINGS[i]['fields']
    elif src == 'b':
        r = row('blocks', int(i)); fs = BLOCKS[r['type']]['fields']; obj = {**defaults(fs), **(r['data'] or {})}
        if r['type'] == 'html': need('settings')
    else:
        if not ent(src, True).get('site') or src == 'blocks': raise Err('Раздел не найден', 404)
        r = row(src, int(i)); obj = r; fs = ENT[src]['fields']
    parts = path.split('.'); cur, k = obj, parts[0]
    try:
        fl = next(x for x in fs if x['k'] == k and not x.get('hide')); cur[k]
        for s in parts[1:]:
            cur = cur[k]; k = int(s) if isinstance(cur, list) else s
            if k.__class__ is int and k < 0: raise IndexError
            if k.__class__ is str: fl = next(x for x in fl['fields'] if x['k'] == k)
            cur[k]
    except (StopIteration, KeyError, IndexError, ValueError, TypeError): raise Err('Страница устарела. Обновите её и повторите')
    op = b.get('op', 'set'); old = cur[k]; new = None
    if op == 'set':
        if isinstance(cur, list) or fl['t'] == 'list': raise Err('Неверное поле')
        if 'was' in b and str(old) != str(b['was']): raise Err('Это поле уже изменили. Обновите страницу')
        new = cur[k] = coerce(fl, b.get('v'))
        if fl.get('req') and not str(new).strip(): raise Err('Это поле нельзя оставить пустым')
    else:
        if not isinstance(cur, list) or fl.get('fixed'): raise Err('Этот элемент нельзя переставить')
        if 'was' in b and json.dumps(old, ensure_ascii=False, sort_keys=True).find(str(b['was'])[:40].replace('"', '').split('\n')[0]) < 0: raise Err('Список уже изменили. Обновите страницу')
        if op == 'del': cur.pop(k)
        elif op == 'dup':
            if fl.get('max') and len(cur) >= fl['max']: raise Err(f"Максимум элементов: {fl['max']}")
            cur.insert(k + 1, json.loads(json.dumps(old)))
        elif op in ('up', 'down'):
            n = k + (1 if op == 'down' else -1)
            if not 0 <= n < len(cur): raise Err('Дальше двигать некуда')
            cur[k], cur[n] = cur[n], cur[k]
        else: raise Err('Неизвестное действие')
    if src == 's':
        put_setting('s_' + i, obj); log(g.u['id'], 'Изменил настройки', '', 0, SETTINGS[i]['label']); apply_tz(); hub.send('settings'); site_changed()
    else:
        n = 'blocks' if src == 'b' else src; before = row(n, int(i)); d = {'data': obj} if src == 'b' else {parts[0]: obj[parts[0]]}
        prepare(n, d, before); update(n, int(i), d); after(n, int(i), before, d); log(g.u['id'], 'Изменил на сайте', n, int(i), label(n, int(i))); changed(n, int(i))
    return jsonify(old=old if op == 'set' else None, v=new, html=str(typo(new)) if isinstance(new, str) else '')

# ================= медиа =================
EXT = {'jpg', 'jpeg', 'png', 'webp', 'gif', 'svg', 'avif', 'ico', 'mp4', 'webm', 'pdf', 'doc', 'docx', 'xls', 'xlsx', 'zip'}
@app.route('/api/media', methods=['GET', 'POST'])
def media():
    if request.method == 'GET': return jsonify(q('SELECT * FROM media ORDER BY id DESC') if can('content') else [])
    out = []
    for fl in request.files.getlist('f'):
        name = os.path.basename(fl.filename or 'file'); stem, _, ext = name.rpartition('.'); ext = ext.lower()
        if ext not in EXT: raise Err(f'Формат .{ext} не поддерживается')
        if not can('content') and ext not in ('jpg', 'jpeg', 'png', 'webp'): raise Err('Можно загружать только картинки', 403)
        data = fl.read()
        if ext == 'svg' and re.search(rb'<script|\son\w+\s*=|javascript:|<foreignobject|<!entity', data, re.I): raise Err('В SVG найден код — такой файл загрузить нельзя')
        w = h = 0
        if ext in ('jpg', 'jpeg', 'png', 'webp'):
            try:
                from PIL import Image, ImageOps
                im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))); w, h = im.size
                if len(data) > 250000 or max(w, h) > 2440 or ext in ('jpg', 'jpeg', 'png'):
                    if im.mode not in ('RGB', 'RGBA'): im = im.convert('RGBA' if 'transparency' in im.info or im.mode == 'LA' else 'RGB')
                    im.thumbnail((2440, 2440)); o = io.BytesIO(); im.save(o, 'WEBP', quality=86, method=4)
                    if o.tell() < len(data) or max(w, h) > 2440: data = o.getvalue(); ext = 'webp'
                    w, h = im.size
            except ImportError: pass
            except Exception: raise Err('Картинка повреждена или не читается')
        fn = f'{slugify(stem)[:40]}-{secrets.token_hex(4)}.{ext}'
        with open(os.path.join(UP, fn), 'wb') as fh: fh.write(data)
        i = ex('INSERT INTO media(url,name,size,w,h,created) VALUES(?,?,?,?,?,?)', '/uploads/' + fn, name, len(data), w, h, now())
        out.append(q1('SELECT * FROM media WHERE id=?', i))
    hub.send('change', ent='media', id=0, by=g.u['id']); return jsonify(out)
@app.delete('/api/media/<int:i>')
def media_del(i):
    need('content'); m = q1('SELECT * FROM media WHERE id=?', i)
    if not m: raise Err('Файл не найден', 404)
    used = [f"{ENT[n]['label']}: {r.get(ENT[n]['title']) or ''}" for n in ENT if ENT[n].get('site') for r in rows(n) if m['url'] in json.dumps(r, ensure_ascii=False)]
    if m['url'] in json.dumps(all_conf(), ensure_ascii=False): used.append('Настройки')
    if used and not request.args.get('force'): return jsonify(used=used), 409
    try: os.remove(os.path.join(UP, os.path.basename(m['url'])))
    except OSError: pass
    ex('DELETE FROM media WHERE id=?', i); hub.send('change', ent='media', id=0, by=g.u['id']); return jsonify(ok=1)

# ================= настройки =================
HIDE = '••••••••'
@app.route('/api/settings', methods=['GET', 'PUT'])
def settings():
    al = [k for k, s in SETTINGS.items() if can(s.get('perm', 'settings'))]
    if not al: raise Err('Недостаточно прав', 403)
    if request.method == 'PUT':
        for k, v in body().items():
            if k not in al or not isinstance(v, dict): raise Err('Недостаточно прав', 403)
            old = conf(k); v = {a: old.get(a, '') if c == HIDE else c for a, c in v.items()}
            put_setting('s_' + k, {x['k']: coerce(x, v.get(x['k'], x['d'])) for x in SETTINGS[k]['fields']}); log(g.u['id'], 'Изменил настройки', '', 0, SETTINGS[k]['label'])
        apply_tz(); hub.send('settings'); site_changed()
    return jsonify({k: {a: HIDE if c and a in {x['k'] for x in SETTINGS[k]['fields'] if x['t'] == 'password'} else c for a, c in conf(k).items()} for k in al})
@app.post('/api/test/<ch>')
def test(ch):
    need('settings')
    try: r = {'tg': lambda: send_tg('Проверка: уведомления AV LAB работают'), 'vk': lambda: send_vk('Проверка: уведомления AV LAB работают'), 'mail': lambda: send_mail('Проверка уведомлений AV LAB', 'Письма с заявками будут приходить сюда.')}[ch]()
    except Exception as e: raise Err(f'Не отправилось: {type(e).__name__}. Проверьте данные' + (' или адрес API — сервер может не доставать до Telegram' if ch == 'tg' else ''))
    if not r: raise Err('Сначала заполните поля и сохраните')
    return jsonify(ok=1)
@app.put('/api/roles')
def roles():
    if g.u['role'] != 'owner': raise Err('Роли меняет только владелец', 403)
    ok = {p[0] for p in PERMS}; rs = []
    for r in body().get('roles', []):
        if str(r.get('name', '')).strip(): rs.append(dict(key=re.sub(r'\W', '', r.get('key', '')) or slugify(r['name']), name=r['name'][:60], perms=[p for p in r.get('perms', []) if p in ok]))
    if not any(r['key'] == 'admin' for r in rs): raise Err('Роль администратора удалить нельзя')
    if any(r['key'] == 'owner' for r in rs): raise Err('Имя роли занято')
    put_setting('roles', rs); log(g.u['id'], 'Изменил роли'); hub.send('settings'); return jsonify(ok=1)

# ================= сотрудники =================
def role_ok(r):
    if r in ('owner', 'admin') and g.u['role'] != 'owner': raise Err('Эту роль назначает только владелец', 403)
    if r != 'owner' and r not in [x['key'] for x in setting('roles')]: raise Err('Роль не найдена')
    if g.u['role'] != 'owner':
        extra = set(next(x for x in setting('roles') if x['key'] == r)['perms']) - set(g.u['perms'])
        if extra: raise Err('Нельзя выдать права, которых нет у вас', 403)
@app.route('/api/users', methods=['GET', 'POST'])
def users():
    need('users')
    if request.method == 'POST':
        b = body(); l = str(b.get('login', '')).strip(); p = str(b.get('password', ''))
        if not re.fullmatch(r'[\w.@-]{3,60}', l): raise Err('Логин: от 3 символов — буквы, цифры, точка, @')
        if len(p) < 8: raise Err('Пароль — минимум 8 символов')
        if not str(b.get('name', '')).strip(): raise Err('Укажите имя')
        if val('SELECT id FROM users WHERE login=?', l): raise Err('Такой логин уже есть')
        role_ok(b.get('role'))
        i = ex('INSERT INTO users(login,pass,name,role,post,email,phone,tg,created) VALUES(?,?,?,?,?,?,?,?,?)', l, generate_password_hash(p), b['name'], b['role'], b.get('post', ''), b.get('email', ''), b.get('phone', ''), b.get('tg', ''), now())
        log(g.u['id'], 'Добавил сотрудника', 'users', i, b['name']); hub.send('users')
    us = q('SELECT id,login,name,role,email,phone,post,avatar,tg,active,seen FROM users ORDER BY active DESC,name')
    for u in us: u['open'] = val("SELECT COUNT(*) FROM tasks WHERE assignee_id=? AND status<>'done'", u['id']); u['done'] = val("SELECT COUNT(*) FROM tasks WHERE assignee_id=? AND status='done'", u['id']); u['deals'] = val("SELECT COUNT(*) FROM deals d JOIN stages s ON s.id=d.stage_id WHERE manager_id=? AND s.kind='open'", u['id'])
    return jsonify(us)
@app.put('/api/users/<int:i>')
def user_put(i):
    need('users'); u = q1('SELECT * FROM users WHERE id=?', i); b = body()
    if not u: raise Err('Сотрудник не найден', 404)
    if u['role'] in ('owner', 'admin') and g.u['role'] != 'owner' and i != g.u['id']: raise Err('Изменять администраторов может только владелец', 403)
    if g.u['role'] != 'owner' and set(perms_of(u)) - set(g.u['perms']): raise Err('У сотрудника больше прав, чем у вас', 403)
    if 'role' in b and b['role'] != u['role']:
        if i == g.u['id']: raise Err('Свою роль изменить нельзя')
        role_ok(b['role'])
    if 'active' in b and not b['active'] and i == g.u['id']: raise Err('Нельзя отключить себя')
    if b.get('password'):
        if len(b['password']) < 8: raise Err('Пароль — минимум 8 символов')
        ex('UPDATE users SET pass=? WHERE id=?', generate_password_hash(b['password']), i); ex('DELETE FROM sessions WHERE user_id=? AND hash<>?', i, g.u['sid'])
    for k in ('name', 'role', 'post', 'email', 'phone', 'tg', 'avatar'):
        if k in b: ex(f'UPDATE users SET {k}=? WHERE id=?', str(b[k])[:200], i)
    if 'active' in b:
        ex('UPDATE users SET active=? WHERE id=?', 1 if b['active'] else 0, i)
        if not b['active']: ex('DELETE FROM sessions WHERE user_id=?', i)
    log(g.u['id'], 'Изменил сотрудника', 'users', i, u['name']); hub.send('users'); return jsonify(ok=1)

# ================= чат, уведомления, поиск =================
@app.route('/api/chat', methods=['GET', 'POST'])
def chat():
    need('chat')
    if request.method == 'POST':
        t = str(body().get('text', '')).strip()[:4000]
        if not t: raise Err('Напишите сообщение')
        ex('INSERT INTO chat(user_id,text,created) VALUES(?,?,?)', g.u['id'], t, now()); hub.send('chat', users_with('chat'), by=g.u['id'], text=t[:100])
    return jsonify(q('SELECT * FROM (SELECT * FROM chat ORDER BY id DESC LIMIT 200) ORDER BY id'))
@app.route('/api/notif', methods=['GET', 'POST'])
def notif():
    if request.method == 'POST': ex('UPDATE notif SET seen=1 WHERE user_id=?', g.u['id'])
    return jsonify(q('SELECT * FROM notif WHERE user_id=? ORDER BY id DESC LIMIT 50', g.u['id']))
@app.get('/api/search')
def search():
    s = request.args.get('q', '').lower().strip(); out = []
    if len(s) < 2: return jsonify([])
    for n in ('deals', 'clients', 'projects', 'tasks', 'services', 'posts', 'pages'):
        if can(ENT[n]['r']):
            for r in visible(n):
                if s in ' '.join(str(r.get(k) or '') for k in ('title', 'name', 'phone', 'email', 'company', 'message')).lower(): out.append(dict(ent=n, id=r['id'], t=r.get('title') or r.get('name'), s=ENT[n]['one']))
    return jsonify(out[:30])
@app.get('/api/audit')
def audit():
    need('audit'); return jsonify(log=q('SELECT * FROM audit ORDER BY id DESC LIMIT 300'), trash=q('SELECT id,ent,title,user_id,created FROM trash ORDER BY id DESC LIMIT 100'))
@app.post('/api/trash/<int:i>')
def untrash(i):
    need('audit'); t = q1('SELECT * FROM trash WHERE id=?', i)
    if not t: raise Err('Запись не найдена', 404)
    n = t['ent']; ent(n, True); d = json.loads(t['data'])
    if n == 'blocks' and d.get('type') == 'html': need('settings')
    cols = {r['name'] for r in q(f'PRAGMA table_info({n})')}; e = enc({k: v for k, v in d.items() if k in cols})
    if get(n, d['id']): e.pop('id')
    ex(f"INSERT INTO {n}({','.join(e)}) VALUES({','.join('?' * len(e))})", *e.values()); ex('DELETE FROM trash WHERE id=?', i); log(g.u['id'], 'Восстановил', n, d['id'], t['title']); changed(n); return jsonify(ok=1)

@app.get('/api/stream')
def stream():
    uid = g.u['id']; x = hub.add(uid); hub.send('online', ids=hub.online()); _close(None)
    def gen():
        try:
            yield 'retry: 3000\n\n'
            while True:
                try: yield f'data: {x.get(timeout=20)}\n\n'
                except queue.Empty: yield ': ok\n\n'
        finally: hub.rm(x); hub.send('online', ids=hub.online())
    return Response(gen(), mimetype='text/event-stream', headers={'X-Accel-Buffering': 'no', 'Cache-Control': 'no-store'})

# ================= статистика =================
def days(n): return [(datetime.now() - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(n - 1, -1, -1)]
_live = {}
def live(): 
    t = time.time() - 70
    return sum(1 for x in list(_live.values()) if x > t)
@app.get('/api/dash')
def dash():
    d = now()[:10]; m = d[:7]; u = g.u['id']; out = dict(live=live())
    if can('stats'): out['visits'] = val('SELECT COUNT(DISTINCT vid) FROM visits WHERE day=?', d); out['visits_y'] = val('SELECT COUNT(DISTINCT vid) FROM visits WHERE day=?', days(2)[0]); out['chart'] = chart(14)
    if can('deals'):
        ds = visible('deals'); st = rows('stages'); kind = {s['id']: s['kind'] for s in st}
        out.update(leads_today=sum(r['created'][:10] == d for r in ds), leads_month=sum(r['created'][:7] == m for r in ds), won=sum(r['amount'] for r in ds if kind.get(r['stage_id']) == 'won' and (r['closed'] or r['created'])[:7] == m), pipe=sum(r['amount'] for r in ds if kind.get(r['stage_id']) == 'open'),
            funnel=[dict(id=s['id'], name=s['name'], color=s['color'], n=sum(r['stage_id'] == s['id'] for r in ds), sum=sum(r['amount'] for r in ds if r['stage_id'] == s['id'])) for s in st], recent=ds[:6], overdue=[r for r in ds if r['next_at'] and r['next_at'][:16] < now()[:16] and kind.get(r['stage_id']) == 'open'][:6])
    if can('deals'): out['radar'] = radar(ds, kind)
    if can('finance'): out['income'] = val("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind='in' AND status='paid' AND date LIKE ?", m + '%'); out['spend'] = val("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind='out' AND status='paid' AND date LIKE ?", m + '%')
    out['tasks'] = [dec('tasks', r) for r in q("SELECT * FROM tasks WHERE assignee_id=? AND status<>'done' ORDER BY CASE WHEN due='' OR due IS NULL THEN 1 ELSE 0 END,due LIMIT 8", u)]
    out['done_week'] = val('SELECT COUNT(*) FROM tasks WHERE assignee_id=? AND done_at>=?', u, days(7)[0])
    if g.u['role'] in ('owner', 'admin'): out['todo'] = checklist()
    return jsonify(out)
def radar(ds, kind):
    '''Кому нужно внимание прямо сейчас — без нейросети, мгновенно.'''
    act = {r['eid']: r['c'] for r in q("SELECT eid,MAX(created) c FROM timeline WHERE ent='deals' GROUP BY eid")}; touched = {r['eid'] for r in q("SELECT DISTINCT eid FROM timeline WHERE ent='deals' AND user_id>0")}
    t = now(); sla = (datetime.now() - timedelta(minutes=conf('crm')['sla'] or 30)).strftime('%Y-%m-%dT%H:%M:%S'); old = (datetime.now() - timedelta(days=3)).strftime('%Y-%m-%dT%H:%M:%S'); out = []
    for d in ds:
        if kind.get(d['stage_id']) != 'open': continue
        la = max(act.get(d['id'], ''), d['created']); w, why = 0, ''
        if d['id'] not in touched and d['source'] in ('site', 'quiz', 'chat', 'ads') and d['created'] < sla: w, why = 100, 'С новой заявкой ещё не связались'
        elif d['next_at'] and d['next_at'][:16] < t[:16]: w, why = 80, 'Контакт просрочен: ' + d['next_at'][8:10] + '.' + d['next_at'][5:7] + ' ' + d['next_at'][11:16]
        elif la < old: w, why = 60, f"Без движения {(datetime.now() - datetime.fromisoformat(la)).days} дн."
        elif not d['next_at']: w, why = 30, 'Не назначен следующий контакт'
        if w: out.append(dict(id=d['id'], name=d['name'] or d['title'], title=d['title'], amount=d['amount'], why=why, w=w + min(15, d['amount'] / 10000) + (20 if (d['ai'] or {}).get('score') == 'hot' else 0), score=(d['ai'] or {}).get('score', '')))
    return sorted(out, key=lambda x: -x['w'])[:7]
def checklist():
    c, n, f = conf('company'), conf('notify'), conf('footer'); o = []
    def add(ok, t, l): o.append(dict(ok=bool(ok), t=t, l=l))
    add('000 000' not in c['phone'], 'Укажите настоящий телефон', '#/settings/company'); add('000000000' not in c['legal'], 'Заполните ИНН и реквизиты в подвале', '#/settings/company')
    add(n['tg_token'] or n['vk_token'] or (n['email_to'] and n['smtp_user']), 'Включите уведомления о заявках', '#/settings/notify'); add(any(s['link'] for s in f['socials']), 'Добавьте ссылки на соцсети', '#/settings/footer')
    add(not val("SELECT id FROM team WHERE published=1 AND (first='Имя' OR last='Фамилия')"), 'Замените заглушки в команде', '#/team'); add(not val("SELECT id FROM reviews WHERE published=1 AND name LIKE 'Видеоотзыв клиента%'"), 'Замените заглушки отзывов или скройте их', '#/reviews')
    add(not val("SELECT id FROM posts WHERE published=1 AND COALESCE(body,'')=''"), 'Напишите тексты статей или скройте их', '#/posts'); add(conf('seo')['metrika'], 'Подключите Яндекс Метрику', '#/settings/seo'); add(conf('seo')['ywm'], 'Добавьте сайт в Яндекс Вебмастер', '#/settings/seo')
    return o
def chart(n):
    ds = days(n); v = {r['day']: r for r in q('SELECT day,COUNT(DISTINCT vid) u,COUNT(*) p FROM visits WHERE day>=? GROUP BY day', ds[0])}; l = {r['d']: r['c'] for r in q("SELECT substr(created,1,10) d,COUNT(*) c FROM deals WHERE created>=? AND source IN('site','quiz') GROUP BY 1", ds[0])}
    return [dict(d=d, u=v.get(d, {}).get('u', 0), p=v.get(d, {}).get('p', 0), l=l.get(d, 0)) for d in ds]
@app.get('/api/stats')
def stats():
    need('stats'); n = max(1, min(365, request.args.get('days', 30, int))); s = days(n)[0]; p0 = days(n * 2)[0]
    grp = lambda k: q(f'SELECT {k} k,COUNT(DISTINCT vid) n FROM visits WHERE day>=? GROUP BY 1 ORDER BY 2 DESC LIMIT 12', s)
    D = [d for d in rows('deals') if d['created'] >= s]; st = {x['id']: x for x in rows('stages')}; names = {u['id']: u['name'] for u in q('SELECT id,name FROM users')}
    man = {}
    for d in D:
        x = man.setdefault(d['manager_id'], dict(name=names.get(d['manager_id'], 'Без ответственного'), n=0, won=0, sum=0)); x['n'] += 1
        if st.get(d['stage_id'], {}).get('kind') == 'won': x['won'] += 1; x['sum'] += d['amount']
    cnt = lambda k: sorted([dict(k=a, n=b) for a, b in __import__('collections').Counter(k(d) or 'не указано' for d in D).items()], key=lambda x: -x['n'])[:10]
    src = dict(next(f for f in ENT['deals']['fields'] if f['k'] == 'source')['o'])
    return jsonify(chart=chart(n), live=live(), src=grp('src'), pages=grp('path'), device=grp('device'), hours=q('SELECT hour k,COUNT(*) n FROM visits WHERE day>=? GROUP BY 1', s), uniq=val('SELECT COUNT(DISTINCT vid) FROM visits WHERE day>=?', s), uniq0=val('SELECT COUNT(DISTINCT vid) FROM visits WHERE day>=? AND day<?', p0, s), views=val('SELECT COUNT(*) FROM visits WHERE day>=?', s),
        leads=sum(d['source'] in ('site', 'quiz') for d in D), deals=len(D), won=sum(x['won'] for x in man.values()), sum=sum(x['sum'] for x in man.values()), managers=sorted(man.values(), key=lambda x: -x['sum']) if can('deals_all') else [], services=cnt(lambda d: d['service']), lsrc=cnt(lambda d: src.get(d['source'])), utm=cnt(lambda d: (d['meta'] or {}).get('utm_campaign') or (d['meta'] or {}).get('utm_source')), lost=[x for x in cnt(lambda d: d['lost_reason'] if st.get(d['stage_id'], {}).get('kind') == 'lost' else '') if x['k'] != 'не указано'])
@app.get('/api/finance')
def fin():
    need('finance'); ms = []; t = datetime.now().replace(day=1)
    for i in range(6): ms.insert(0, t.strftime('%Y-%m')); t = (t - timedelta(days=1)).replace(day=1)
    g_ = lambda k, m: val("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind=? AND status='paid' AND date LIKE ?", k, m + '%')
    return jsonify(months=[dict(m=m, i=g_('in', m), o=g_('out', m)) for m in ms], wait=val("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind='in' AND status='plan'"), owe=val("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind='out' AND status='plan'"))
@app.get('/api/seo')
def seo_audit():
    need('seo'); S = all_conf(); out = []
    def chk(t, url, title, desc, kw, link, body_=None):
        e = []
        if not 20 <= len(title) <= 75: e.append(f'Заголовок {len(title)} знаков — лучше 30–70')
        if not 70 <= len(desc) <= 180: e.append(f'Описание {len(desc)} знаков — лучше 120–160')
        if not kw: e.append('Нет ключевых слов')
        if body_ is not None and len(re.sub('<[^>]+>', '', body_)) < 400: e.append('Мало текста — поисковики любят от 400 знаков')
        out.append(dict(t=t, url=url, title=title, desc=desc, e=e, link=link))
    chk('Главная', '/', S['seo']['title'], S['seo']['desc'], S['seo']['keywords'], '#/settings/seo')
    for n in ('services', 'posts', 'cases', 'pages'):
        for r in rows(n, 'published=1'):
            if r.get('system') or r.get('noindex') or (n == 'posts' and not r['body']): continue
            chk(r['title'], ENT[n]['url'] + r['slug'], r['seo_title'] or r['title'], r['seo_desc'], r['keywords'], f"#/{n}/{r['id']}", None if n == 'pages' else r['body'])
    noalt = []
    return jsonify(pages=out, sitemap=len(site_urls()))

# ---------- экспорт и копии ----------
@app.get('/api/export/<n>.csv')
def export(n):
    if n not in ('deals', 'clients', 'finance'): raise Err('Нет такого экспорта', 404)
    e = ent(n); need({'deals': 'deals_all', 'clients': 'clients', 'finance': 'finance'}[n]); o = io.StringIO(); w = csv.writer(o, delimiter=';'); fs = [x for x in e['fields'] if not x.get('hide')]
    rf = refs(); ref = {k: {x['id']: x['t'] for x in v} for k, v in rf.items()}; us = {u['id']: u['name'] for u in q('SELECT id,name FROM users')}
    def cell(x, v):
        if x['t'] == 'ref': v = ref.get(x['ref'], {}).get(v, '')
        elif x['t'] == 'user': v = us.get(v, '')
        elif x['t'] == 'select': v = dict(x['o']).get(v, v)
        elif isinstance(v, list): v = ', '.join(map(str, v))
        v = str(v if v is not None else ''); return "'" + v if v[:1] in ('=', '+', '-', '@', '\t') else v
    w.writerow([x['l'] for x in fs] + ['Создано'])
    for r in visible(n): w.writerow([cell(x, r[x['k']]) for x in fs] + [r['created'].replace('T', ' ')])
    return Response('﻿' + o.getvalue(), mimetype='text/csv; charset=utf-8', headers={'Content-Disposition': f'attachment; filename={n}.csv'})
@app.get('/api/backup')
def get_backup():
    if g.u['role'] != 'owner': raise Err('Только для владельца', 403)
    f = backup(); t = tempfile.TemporaryFile()
    with zipfile.ZipFile(t, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(f, 'avlab.db')
        for x in os.listdir(UP): z.write(os.path.join(UP, x), 'uploads/' + x)
    t.seek(0); log(g.u['id'], 'Скачал копию'); return send_file(t, 'application/zip', True, f'avlab-{now()[:10]}.zip')
@app.post('/api/restore')
def restore():
    if g.u['role'] != 'owner': raise Err('Только для владельца', 403)
    fl = request.files.get('f')
    with tempfile.TemporaryDirectory() as d:
        try:
            z = zipfile.ZipFile(fl); z.extract('avlab.db', d); src = sqlite3.connect(os.path.join(d, 'avlab.db'))
            assert src.execute('PRAGMA integrity_check').fetchone()[0] == 'ok' and src.execute("SELECT COUNT(*) FROM users WHERE role='owner'").fetchone()[0]
        except Exception: raise Err('Это не копия AV LAB')
        backup(); dst = connect(); src.backup(dst); dst.close(); src.close()
        for x in z.namelist():
            b = os.path.basename(x)
            if x == 'uploads/' + b and b and b.rpartition('.')[2].lower() in EXT: 
                with z.open(x) as a, open(os.path.join(UP, b), 'wb') as o: shutil.copyfileobj(a, o)
    core.q('SELECT 1'); init_db(); AI.core.db().executescript(AI.SQL); communications.migrate(); hub.send('settings'); return jsonify(ok=1)

# ================= публичный сайт =================
def origin():
    o = os.environ.get('AVLAB_ORIGIN')
    if o: return o.rstrip('/')
    return 'https://avlab-digital.ru'
def norm_phone(p):
    d = re.sub(r'\D', '', p or '')
    if len(d) == 11 and d[0] == '8': d = '7' + d[1:]
    return d
def client_for(d):
    ph = norm_phone(d.get('phone'))
    for c in q("SELECT id,phone FROM clients WHERE phone<>''"):
        if ph and norm_phone(c['phone']) == ph: return c['id']
    return insert('clients', dict(name=d.get('name') or d.get('phone') or 'Без имени', phone=d.get('phone', ''), email=d.get('email', ''), source=d.get('source', 'site'), manager_id=d.get('manager_id', 0)))

@app.post('/api/lead')
def lead():
    b = body()
    if not b.get('lead_hp_k7x'): make_lead(b)
    return jsonify(ok=1)
def make_lead(b, src0=None, extra=None, warn=True):
    if not limit('lead' + ip(), 6, 600): raise Err('Вы уже отправили несколько заявок. Мы скоро свяжемся', 429)
    s = lambda k, n=300: str(b.get(k) or '').strip()[:n]
    if not s('name') or len(norm_phone(s('phone'))) < 10: raise Err('Проверьте имя и телефон')
    if b.get('policy') != 'yes': raise Err('Нужно согласие на обработку данных')
    utm = {str(k)[:30]: str(v)[:300] for k, v in (b.get('utm') or {}).items()} if isinstance(b.get('utm'), dict) else {}
    meta = dict(utm, page=s('page'), form=s('form'), quiz=s('quiz'), consent=f"{now()} · IP {ip()}", ads='да' if b.get('ads') else 'нет')
    src = 'ads' if utm.get('yclid') or utm.get('utm_medium') in ('cpc', 'cpm', 'ads') else 'quiz' if 'тест' in s('form').lower() else 'site'
    src = src0 or src; meta.update(extra or {})
    d = dict(name=s('name', 100), phone=s('phone', 40), email=s('email', 100), service=s('service'), message=s('message', 3000), source=src, meta=meta, title=s('service') or s('form') or 'Заявка с сайта', next_at=(datetime.now() + timedelta(minutes=conf('crm')['sla'] or 30)).strftime('%Y-%m-%dT%H:%M'))
    c = conf('crm')
    if c['assign'] == 'rr':
        ms = [u['id'] for u in q("SELECT id,role FROM users WHERE active=1 AND role='manager' ORDER BY id")]
        if ms: k = setting('rr', 0); d['manager_id'] = ms[k % len(ms)]; put_setting('rr', k + 1)
    d['client_id'] = client_for(d); d['stage_id'] = val('SELECT id FROM stages ORDER BY sort,id LIMIT 1')
    i = insert('deals', d); tl('deals', i, 0, 'log', 'Заявка с сайта')
    sv = dict(service=d['service'])
    price = next((x['price'] for x in rows('services') if x['title'] == d['service']), 0)
    if price: update('deals', i, dict(amount=price))
    if c['task']:
        who = d.get('manager_id') or val("SELECT id FROM users WHERE role='owner' AND active=1 ORDER BY id LIMIT 1")
        tid = insert('tasks', dict(title=f"Связаться: {d['name']}, {d['phone']}", assignee_id=who, author_id=who, due=d['next_at'], deal_id=i, priority='high', description=d['message'])); hub.send('change', ent='tasks', id=tid, by=0)
    if d.get('manager_id'): notify([d['manager_id']], 'Новая заявка', f"{d['name']} · {d['phone']}", f'#/deals/{i}')
    notify([u for u in users_with('deals') if u != d.get('manager_id')] if not d.get('manager_id') else [u for u in users_with('deals_all') if u != d['manager_id']], 'Новая заявка', f"{d['name']} · {d['phone']}", f'#/deals/{i}')
    hub.send('change', ent='deals', id=i, by=0); hub.send('refs'); bg(AI_score, i)
    return i

@app.post('/api/t')
def track():
    b = body(); ua = request.headers.get('User-Agent', '')
    if re.search(r'bot|crawl|spider|headless|lighthouse', ua, re.I) and not app.debug: return '', 204
    if not limit('t' + ip(), 120, 60): return '', 204
    day = now()[:10]; vid = hashlib.sha256(f"{ip()}{ua}{day}{setting('secret')}".encode()).hexdigest()[:16]
    if len(_live) > 5000: _live.clear()
    _live[vid] = time.time()
    if not b.get('pv') and not session_user(request.cookies.get('avs')):
        u = b.get('utm') if isinstance(b.get('utm'), dict) else {}; ref = urllib.parse.urlparse(str(u.get('ref') or '')).hostname or ''
        src = str(u.get('utm_source') or ('Яндекс' if 'yandex' in ref or ref == 'ya.ru' else 'Google' if 'google' in ref else 'ВКонтакте' if re.search(r'(^|\.)vk\.(com|ru)$', ref) else 'Telegram' if ref in ('t.me', 'web.telegram.org') else ref or 'Прямой заход'))[:60]
        w = b.get('w') if isinstance(b.get('w'), int) else 1200
        ex('INSERT INTO visits(day,hour,vid,path,src,device) VALUES(?,?,?,?,?,?)', day, int(now()[11:13]), vid, str(b.get('p', '/'))[:200], src, 'Телефон' if w < 768 else 'Планшет' if w < 1200 else 'Компьютер')
        hub.send('visit', users_with('stats'))
    return '', 204

def price(s):
    if getattr(s['title'], 'p', ''): return Markup('<av-e data-p="{}">{}</av-e>').format(s['title'].p, price({**s, 'title': ''}))
    if not s['price']: return 'по запросу'
    return Markup('&nbsp;').join(x for x in [s['prefix'], f"{s['price']:,}".replace(',', '\xa0') + '\xa0₽', s['unit']] if x)
app.jinja_env.filters['price'] = price
app.jinja_env.filters['tel'] = lambda p: ('+' if '+' in p or norm_phone(p)[:1] == '7' else '') + norm_phone(p)
@app.template_filter('u')
def link_(u):
    u = safe_url(u) or '#contact'
    if u.startswith('#') and u[1:] not in getattr(g, 'anchors', set()): return '/' + u
    return u
ANCH = {'founder': {'founder', 'mentors'}}

def crumbs(*items):
    it = [('Главная', '/'), *items]
    h = Markup('<nav class="av-crumbs" aria-label="Хлебные крошки">') + Markup('<span>/</span>').join(Markup('<a href="{}">{}</a>').format(u, n) if k < len(it) - 1 else Markup('<span>{}</span>').format(n) for k, (n, u) in enumerate(it)) + Markup('</nav>')
    return h, {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [{'@type': 'ListItem', 'position': k + 1, 'name': n, 'item': origin() + u} for k, (n, u) in enumerate(it)]}

def page(path, view='', blocks=None, jsonld=None, **kw):
    S = all_conf(); pv = request.args.get('preview') == '1'; u = session_user(request.cookies.get('avs')) if pv or S['code']['closed'] else None
    pv = bool(pv and u and 'content' in u['perms'])
    cu = None if request.args.get('preview') else (u or session_user(request.cookies.get('avs')))
    if cu and 'content' not in cu['perms']: cu = None
    ed = bool(cu and request.cookies.get('aved') == '1'); pid = kw.pop('pid', 0); pent = kw.pop('pent', None)
    if ed: S = {k: wrapd(v, f's:{k}') if SETTINGS[k].get('perm', 'settings') in cu['perms'] else v for k, v in S.items()}
    if S['code']['closed'] and not u: return Response(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>{escape(S['company']['name'])}</title><body style='margin:0;min-height:100vh;display:grid;place-items:center;background:#0c0a1f;color:#fff;font:500 28px system-ui;text-align:center;padding:24px'><p>{escape(S['code']['closed_text'])}", 503, {'Retry-After': '3600'})
    if blocks is None:
        home = val("SELECT id FROM pages WHERE system='home'"); blocks = rows('blocks', "page_id=? AND type='contact' AND enabled=1", home)[:1]
        if view == 'service' and blocks: blocks[0]['data'] = dict(blocks[0]['data'], service=kw['s']['title'], form='Заказ: ' + kw['s']['title'], ask_service=0 if 0 else 1)
        if view == 'card' and kw.get('bars') and blocks: blocks[0]['data'] = dict(blocks[0]['data'], form='Тест на сайте')
        if kw.get('noform'): blocks = []
    dr = _drafts.get(u['sid'], {}) if pv else {}
    top, groups, an = [], [], {'top', 'main'}
    for b in blocks:
        if b['type'] not in BLOCKS or not b['enabled']: continue
        b['data'] = {**defaults(BLOCKS[b['type']]['fields']), **(dr.get(b['id']) or b['data'] or {})}
        if ed: b['data'] = wrapd(b['data'], f'b:{b["id"]}')
        b['A'] = Markup(f' data-block="{b["id"]}"') if pv or ed else Markup('')
        an |= ANCH.get(b['type'], {b['type']}) | ({b['anchor']} if b['anchor'] else set())
        gr = BLOCKS[b['type']]['group']
        if gr == 'top' and not groups and not (b['type'] == 'hero' and top): top.append(b); continue
        if gr == 'top': gr = ''
        if gr and groups and groups[-1][0] == gr: groups[-1][1].append(b)
        else: groups.append((gr, [b]))
    if view == 'services':
        an.add('prices'); pb = rows('blocks', "type='prices'")[:1]
        if pb and pb[0]['data'].get('title'): kw['h1'] = wrap(pb[0]['data']['title'], f"b:{pb[0]['id']}:title") if ed else pb[0]['data']['title']
    g.anchors = an; lst = {n: rows(n, 'published=1') for n in ('services', 'team', 'reviews', 'cases', 'posts')}
    if ed:
        lst = {n: [wrapd(r, f'{n}:{r["id"]}') for r in rs] for n, rs in lst.items()}
        if 's' in kw: n = 'services' if view == 'service' else 'posts' if path.startswith('/blog/') else 'cases'; pent = (n, kw['s']['id']); kw['s'] = wrapd(kw['s'], f"{n}:{kw['s']['id']}")
        elif pent and view == 'text': kw['h1'] = wrap(kw['h1'], f'pages:{pent[1]}:title'); kw['body'] = wrap(kw['body'], f'pages:{pent[1]}:body')
        elif path == '/thanks': kw['h1'] = S['forms']['thanks_title']; kw['text'] = S['forms']['thanks_text']
    quiz = next((b for b in blocks if b['type'] == 'quiz' and b['enabled']), None); hero = next((b['data'] for b in top if b['type'] == 'hero'), None)
    c = S['company']; ld = list(jsonld or [])
    if path == '/':
        org = {'@context': 'https://schema.org', '@type': 'ProfessionalService', 'name': c['name'], 'description': S['seo']['desc'], 'url': origin() + '/', 'logo': origin() + '/assets/img/brand/logo.svg', 'image': origin() + S['seo']['og'], 'email': c['email'], 'areaServed': 'RU', 'founder': {'@type': 'Person', 'name': c['owner']}, 'hasOfferCatalog': {'@type': 'OfferCatalog', 'name': 'Услуги', 'itemListElement': [offer(s) for s in lst['services']]}}
        if '000 000' not in c['phone']: org['telephone'] = c['phone']
        if c['city']: org['address'] = {'@type': 'PostalAddress', 'addressCountry': 'RU', 'addressLocality': c['city']}
        same = [x['link'] for x in S['footer']['socials'] if x['link']]
        if same: org['sameAs'] = same
        ld.append(org)
    for b in blocks:
        if b['type'] == 'faq' and b['enabled'] and b['data'].get('items'): ld.append(faq_ld(b['data']['items']))
    kw.setdefault('title', S['seo']['title']); kw.setdefault('desc', S['seo']['desc'])
    r = render_template('page.html', S=S, V=V, path=path, origin=origin(), view=view, top=top, groups=groups, hero=hero, quiz=[dict(q=x['q'], a=[[a['k'], a['t']] for a in x['a']]) for x in quiz['data']['questions']] if quiz else [], services=lst['services'], team_list=lst['team'], reviews_list=lst['reviews'], cases_list=lst['cases'], posts=lst['posts'], year=now()[:4], chat=None if pv or ed else AI.widget(path), jsonld=ld, preview=pv or ed, editor=dict(on=ed, pid=pid, page=pent) if cu else None, **kw)
    return Response(r, headers={'Cache-Control': 'no-store' if pv or cu else 'no-cache'})
def offer(s):
    o = {'@type': 'Offer', 'url': f"{origin()}/uslugi/{s['slug']}", 'itemOffered': {'@type': 'Service', 'name': s['title'], 'description': s['short']}}
    if s['price']: o['priceSpecification'] = {'@type': 'PriceSpecification', 'priceCurrency': 'RUB', **({'minPrice': s['price']} if s['prefix'] else {'price': s['price']})}
    return o
def faq_ld(items): return {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': i['q'], 'acceptedAnswer': {'@type': 'Answer', 'text': i['a']}} for i in items]}
def one(n, slug):
    r = rows(n, 'slug=? AND published=1', slug)
    if not r: abort(404)
    return r[0]
def ttl(r, tail=''): return r['seo_title'] or f"{r['title']}{tail} — {conf('company')['name']}"

@app.get('/')
def home():
    p = rows('pages', "system='home'")[0]; return page('/', blocks=rows('blocks', 'page_id=?', p['id']), pid=p['id'], keywords=conf('seo')['keywords'])
@app.get('/uslugi')
def v_services():
    c, l = crumbs(('Услуги', '/uslugi')); s = rows('services', 'published=1')
    return page('/uslugi', 'services', h1='Услуги и цены', title=f"Услуги и цены digital-агентства {conf('company')['name']}", desc=('Цены: ' + ', '.join(f"{x['title'].lower()} {str(price(x)).replace('&nbsp;', ' ')}" for x in s))[:170] + '.', jsonld=[l])
@app.get('/uslugi/<slug>')
def v_service(slug):
    s = one('services', slug); c, l = crumbs(('Услуги', '/uslugi'), (s['title'], '/uslugi/' + slug))
    ld = [l, {'@context': 'https://schema.org', '@type': 'Service', 'name': s['title'], 'description': s['seo_desc'] or s['short'], 'provider': {'@type': 'Organization', 'name': conf('company')['name'], 'url': origin()}, 'offers': offer(s)}]
    if s['faq']: ld.append(faq_ld(s['faq']))
    return page('/uslugi/' + slug, 'service', s=s, crumbs_html=c, title=ttl(s), desc=s['seo_desc'] or s['short'], keywords=s['keywords'], og=s['image'], jsonld=ld)
@app.get('/blog')
def v_blog():
    c, l = crumbs(('Блог', '/blog')); return page('/blog', 'posts', h1='Блог', crumbs_html=c, title=f"Блог о сайтах, рекламе и нейросетях — {conf('company')['name']}", desc='Статьи о разработке сайтов, рекламе ВКонтакте и Яндекс Директ, соцсетях и нейросетях для бизнеса.', jsonld=[l])
@app.get('/blog/<slug>')
def v_post(slug):
    s = one('posts', slug)
    if not s['body'] and request.args.get('preview') != '1': return redirect('/blog')
    c, l = crumbs(('Блог', '/blog'), (s['title'], '/blog/' + slug))
    return page('/blog/' + slug, 'post', s=s, crumbs_html=c, title=ttl(s), desc=s['seo_desc'] or s['excerpt'], keywords=s['keywords'], og=s['image'], og_type='article', jsonld=[l, {'@context': 'https://schema.org', '@type': 'Article', 'headline': s['title'], 'image': origin() + s['image'], 'datePublished': s['date'], 'dateModified': s['updated'], 'author': {'@type': 'Organization', 'name': conf('company')['name']}}])
@app.get('/raboty')
def v_cases():
    if not val('SELECT COUNT(*) FROM cases WHERE published=1'): return redirect('/')
    c, l = crumbs(('Портфолио', '/raboty')); return page('/raboty', 'cases', h1='Портфолио', crumbs_html=c, title=f"Портфолио — {conf('company')['name']}", desc='Наши работы: сайты, реклама, соцсети и полиграфия.', jsonld=[l])
@app.get('/raboty/<slug>')
def v_case(slug):
    s = one('cases', slug); c, l = crumbs(('Портфолио', '/raboty'), (s['title'], '/raboty/' + slug)); s['body'] = s['body'] or f"<p>{escape(s['short'])}</p>"
    return page('/raboty/' + slug, 'post', s=s, crumbs_html=c, title=ttl(s), desc=s['seo_desc'] or s['short'], keywords=s['keywords'], og=s['image'], jsonld=[l])
@app.get('/thanks')
def v_thanks(): f = conf('forms'); return page('/thanks', 'card', h1=f['thanks_title'], text=f['thanks_text'], cbtn='Вернуться на главную', clink='/', title='Спасибо за заявку', noindex=1, noform=1)
@app.get('/result')
def v_result():
    d = {**defaults(BLOCKS['quiz']['fields']), **((rows('blocks', "type='quiz' AND enabled=1") or [{'data': {}}])[0]['data'])}; k = request.args.get('s', 'web'); r = next((x for x in d['results'] if x['k'] == k), d['results'][0])
    bars = [(n, max(0, min(100, request.args.get(x, 100 if x == r['k'] else 0, int) or 0)), x == r['k']) for x, n in [('web', 'Сайт'), ('product', 'Реклама'), ('uxui', 'Соцсети'), ('graphic', 'Полиграфия')]]
    return page('/result', 'card', h1=r['t'], text=r['x'], bars=bars, cbtn='Получить расчёт', clink='#contact', title='Результат теста', noindex=1)

def site_urls():
    u = [('/', now()[:10], '1.0'), ('/uslugi', now()[:10], '0.9')]
    for n, pr in (('services', '0.9'), ('posts', '0.6'), ('cases', '0.6'), ('pages', '0.5')):
        rs = [r for r in rows(n, 'published=1') if not (r.get('noindex') or r.get('system') == 'home' or (n == 'posts' and not r['body']))]
        if n == 'cases' and rs: u.append(('/raboty', rs[0]['updated'][:10], '0.6'))
        u += [(ENT[n]['url'] + r['slug'], r['updated'][:10], pr) for r in rs]
    if any(x[0].startswith('/blog/') for x in u): u.append(('/blog', now()[:10], '0.7'))
    return u
@app.get('/sitemap.xml')
def sitemap(): return Response('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + '\n'.join(f'<url><loc>{escape(origin() + u)}</loc><lastmod>{d}</lastmod><priority>{p}</priority></url>' for u, d, p in site_urls()) + '\n</urlset>', mimetype='application/xml')
@app.get('/robots.txt')
def robots():
    s = conf('seo'); return Response('User-agent: *\nDisallow: /\n' if s['closed'] else f"{s['robots'].strip()}\n\nSitemap: {origin()}/sitemap.xml\n", mimetype='text/plain')
@app.get('/favicon.ico')
def fav(): return redirect(conf('brand')['favicon'] or '/assets/img/favicon.svg')
@app.get('/health')
def health(): val('SELECT 1'); return 'ok'

@app.get('/admin')
@app.get('/admin/')
def admin():
    r = Response(open(os.path.join(os.path.dirname(__file__), 'admin', 'index.html'), encoding='utf8').read().replace('{{V}}', V), mimetype='text/html')
    r.headers.update({'X-Robots-Tag': 'noindex', 'Cache-Control': 'no-store'}); return r
@app.get('/admin/<path:p>')
def admin_f(p): return send_from_directory(os.path.join(os.path.dirname(__file__), 'admin'), p)
@app.get('/assets/<path:p>')
def assets(p): return send_from_directory(os.path.join(BASE, 'assets'), p)
@app.get('/uploads/<path:p>')
def uploads(p):
    r = send_from_directory(UP, p); r.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; media-src 'self'; sandbox"; return r

OLD = {'index.html': '/', 'privacy.html': '/privacy', 'result.html': '/result', 'thanks.html': '/thanks'}
@app.get('/<path:slug>')
def v_page(slug):
    if slug in OLD: return redirect(OLD[slug], 301)
    if slug == f"{setting('indexnow')}.txt": return Response(setting('indexnow'), mimetype='text/plain')
    s = slug.rstrip('/')
    rd = q1('SELECT dst FROM redirects WHERE src=? OR src=?', '/' + s, s)
    if rd and rd['dst'] != '/' + s: return redirect(rd['dst'], 301)
    if s != slug: return redirect('/' + s, 301)
    if request.args.get('preview') == '1':
        u = session_user(request.cookies.get('avs')); r = rows('pages', 'slug=?', s) if u and 'content' in u['perms'] else rows('pages', 'slug=? AND published=1', s)
    else: r = rows('pages', 'slug=? AND published=1', s)
    if not r or r[0]['system'] == 'home': abort(404)
    p = r[0]; c, l = crumbs((p['title'], '/' + s)); bl = rows('blocks', 'page_id=?', p['id'])
    txt = bool(p['body']) or not any(b['enabled'] for b in bl)
    return page('/' + s, 'text' if txt else '', blocks=bl, pid=p['id'], pent=('pages', p['id']), h1=p['title'], body=p['body'], crumbs_html=c, title=ttl(p), desc=p['seo_desc'] or p['title'], keywords=p['keywords'], noindex=p['noindex'], og=p['og'], jsonld=[l])
@app.errorhandler(404)
def e404(e):
    if request.path.startswith(('/api/', '/assets/', '/uploads/')): return jsonify(error='Не найдено'), 404
    rd = q1('SELECT dst FROM redirects WHERE src=?', request.path.rstrip('/'))
    if rd and request.method == 'GET' and rd['dst'] != request.path: return redirect(rd['dst'], 301)
    r = page(request.path, 'card', h1='Страница не найдена', text='Возможно, её переместили. Начните с главной — там всё самое важное.', cbtn='На главную', clink='/', title='Страница не найдена', noindex=1, noform=1); r.status_code = 404; return r

# ================= фоновые дела =================
def worker():
    last = ''
    while True:
        time.sleep(45)
        try:
            t = now(); soon = (datetime.now() + timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M')
            for x in q("SELECT * FROM tasks WHERE status<>'done' AND due<>'' AND due<=? AND COALESCE(reminded,'')=''", soon):
                ex('UPDATE tasks SET reminded=? WHERE id=?', t, x['id']); notify([x['assignee_id']], 'Срок задачи подходит', x['title'], f"#/tasks/{x['id']}")
            for x in q("SELECT d.* FROM deals d JOIN stages s ON s.id=d.stage_id WHERE s.kind='open' AND next_at<>'' AND next_at<=? AND COALESCE(reminded,'')=''", t[:16]):
                ex('UPDATE deals SET reminded=? WHERE id=?', t, x['id']); notify([x['manager_id']] if x['manager_id'] else users_with('deals_all'), 'Пора связаться с клиентом', f"{x['name']} · {x['title']}", f"#/deals/{x['id']}")
            if last != t[:10]:
                last = t[:10]
                if not any(f.startswith('avlab-' + last.replace('-', '')) for f in os.listdir(BAK)): backup()
                ex('DELETE FROM sessions WHERE last<?', (datetime.now() - timedelta(days=30)).isoformat()); ex('DELETE FROM visits WHERE day<?', days(400)[0]); ex('DELETE FROM notif WHERE created<?', days(60)[0]); ex('DELETE FROM audit WHERE created<?', days(365)[0])
        except Exception as e: print('worker', e, flush=True)
if os.environ.get('AVLAB_PREFLIGHT') != '1':
    threading.Thread(target=worker, daemon=True).start()

import ai as AI
AI.setup(globals())
import assist
assist.setup(globals(), AI)

import communications
communications.setup(globals())

if __name__ == '__main__': app.run('127.0.0.1', int(os.environ.get('PORT', 8090)), threaded=True)
