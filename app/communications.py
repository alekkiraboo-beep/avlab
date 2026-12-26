"""AV LAB communications: durable inbox/outbox, staff binding, editorial workflow."""
import contextlib, fcntl, hashlib, io, json, os, re, secrets, sqlite3, subprocess, threading, time, socket, errno, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta
from email.message import EmailMessage
from core import *
import ai as AI
from flask import request, jsonify, g

GROUP = 240684021
BASEURL = os.environ.get('AVLAB_ORIGIN', 'https://avlab-digital.ru').rstrip('/')
SQL = '''
CREATE TABLE IF NOT EXISTS comm_event(id INTEGER PRIMARY KEY, title TEXT NOT NULL, detail TEXT DEFAULT '', link TEXT DEFAULT '', uid INTEGER DEFAULT 0, created TEXT NOT NULL, expanded INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS comm_out(id INTEGER PRIMARY KEY, event_id INTEGER DEFAULT 0, channel TEXT NOT NULL, target TEXT NOT NULL, title TEXT, text TEXT, status TEXT DEFAULT 'queued', attempts INTEGER DEFAULT 0, next INTEGER DEFAULT 0, error TEXT DEFAULT '', created TEXT, sent TEXT, uid INTEGER DEFAULT 0, UNIQUE(event_id,channel,target));
CREATE INDEX IF NOT EXISTS comm_out_due ON comm_out(status,next);
CREATE TABLE IF NOT EXISTS comm_bind(uid INTEGER, channel TEXT, target TEXT, PRIMARY KEY(uid,channel), UNIQUE(channel,target));
CREATE TABLE IF NOT EXISTS comm_code(code TEXT PRIMARY KEY, uid INTEGER, channel TEXT, expires INTEGER);
CREATE TABLE IF NOT EXISTS comm_state(k TEXT PRIMARY KEY,v TEXT);
CREATE TABLE IF NOT EXISTS comm_in(id INTEGER PRIMARY KEY, channel TEXT, dedup TEXT UNIQUE, payload TEXT, status TEXT DEFAULT 'queued', error TEXT DEFAULT '', created TEXT, attempts INTEGER DEFAULT 0, next INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS comm_vk(peer INTEGER PRIMARY KEY, status TEXT DEFAULT 'bot', deal_id INTEGER DEFAULT 0, manager_id INTEGER DEFAULT 0, updated TEXT, last_in TEXT, last_out TEXT DEFAULT '', escalated INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS comm_msg(id INTEGER PRIMARY KEY, peer INTEGER, who TEXT, text TEXT, created TEXT, event_id INTEGER UNIQUE, delivery_id INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS comm_msg_peer ON comm_msg(peer,id);
CREATE TABLE IF NOT EXISTS comm_content(id INTEGER PRIMARY KEY, uid INTEGER, task TEXT, text TEXT DEFAULT '', image TEXT DEFAULT '', status TEXT DEFAULT 'queued', error TEXT DEFAULT '', post_id INTEGER DEFAULT 0, created TEXT, updated TEXT);
CREATE TRIGGER IF NOT EXISTS comm_deal_new AFTER INSERT ON deals BEGIN
 INSERT INTO comm_event(title,detail,link,created) VALUES('Новая сделка / заявка','Сделка №'||NEW.id||' · '||COALESCE(NEW.source,''),'#/deals/'||NEW.id,datetime('now','localtime'));
END;
CREATE TRIGGER IF NOT EXISTS comm_deal_update AFTER UPDATE OF stage_id,manager_id ON deals WHEN OLD.stage_id IS NOT NEW.stage_id OR OLD.manager_id IS NOT NEW.manager_id BEGIN
 INSERT INTO comm_event(title,detail,link,created) VALUES('Изменение сделки','Сделка №'||NEW.id||' · этап: '||COALESCE((SELECT name FROM stages WHERE id=NEW.stage_id),'—')||' · ответственный №'||COALESCE(NEW.manager_id,0),'#/deals/'||NEW.id,datetime('now','localtime'));
END;
CREATE TRIGGER IF NOT EXISTS comm_notif_new AFTER INSERT ON notif WHEN NEW.title NOT IN ('Новое сообщение ВКонтакте','ВК: нужен менеджер','Просрочен ответ ВК','Новый подписчик ВК','Выход из сообщества ВК','Новый комментарий ВК','Заявка формы ВКонтакте') BEGIN
 INSERT INTO comm_event(title,detail,link,uid,created) VALUES(NEW.title,'Уведомление CRM',NEW.link,NEW.user_id,datetime('now','localtime'));
END;
CREATE TRIGGER IF NOT EXISTS comm_client_new AFTER INSERT ON clients BEGIN
 INSERT INTO comm_event(title,detail,link,created) VALUES('Новый клиент','Клиент №'||NEW.id,'#/clients/'||NEW.id,datetime('now','localtime'));
END;
'''

def migrate():
    db().executescript(SQL)

def cfg():
    n=conf('notify'); n.update(dict(vk_group=GROUP,vk_mode='longpoll',vk_ai=1,local_mail=0)); n.update(setting('comm_options',{})); return n

def state(k,v=None):
    if v is not None: ex('INSERT INTO comm_state(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v',k,json.dumps(v,ensure_ascii=False))
    else:
        x=val('SELECT v FROM comm_state WHERE k=?',k); return json.loads(x) if x else None

def status(k,ok,err=''):
    state('status_'+k,dict(ok=bool(ok),error=str(err)[:160],at=now()))

def safe_error(e):
    # Never persist provider URLs, tokens, response bodies, or personal data.
    if isinstance(e, ProviderError): return str(e)[:150]
    r=e.reason if isinstance(e, urllib.error.URLError) else e
    if isinstance(r, socket.gaierror): return 'DNS: не удалось разрешить адрес API'
    if isinstance(r, ssl.SSLCertVerificationError): return 'TLS: сертификат не прошёл проверку'
    if isinstance(r, ssl.SSLError): return 'TLS: ошибка защищённого соединения'
    if isinstance(r, TimeoutError): return 'Таймаут подключения или ответа API'
    if isinstance(r, OSError):
        names={errno.ENETUNREACH:'Сеть недоступна',errno.EHOSTUNREACH:'Хост недоступен',errno.ECONNREFUSED:'Соединение отклонено',errno.ECONNRESET:'Соединение сброшено',errno.ETIMEDOUT:'Таймаут подключения',errno.EPIPE:'Соединение закрыто'}
        if r.errno in names: return names[r.errno]
        if r.errno is not None: return 'Сетевая ошибка errno='+str(r.errno)
    return type(r).__name__

class ProviderError(Exception): pass

def http(url, data=None, timeout=15, raw=None, headers=None):
    req=urllib.request.Request(url, data=raw if raw is not None else (urllib.parse.urlencode(data).encode() if data is not None else None),headers=headers or {})
    with urllib.request.urlopen(req,timeout=timeout) as r: return json.loads(r.read(8*1024*1024))

def vk(method, **params):
    c=cfg(); token=c.get('vk_publish_token') if method in ('wall.post','photos.getWallUploadServer','photos.saveWallPhoto') else c.get('vk_token');
    if not token: raise ProviderError('VK: ключ публикации не задан' if method in ('wall.post','photos.getWallUploadServer','photos.saveWallPhoto') else 'VK: ключ не задан')
    try: r=http('https://api.vk.com/method/'+method,dict(params,access_token=token,v='5.199'))
    except urllib.error.HTTPError as e: raise ProviderError('VK HTTP '+str(e.code)) from None
    if 'error' in r: raise ProviderError('VK API '+str(r['error'].get('error_code','?')))
    if 'response' not in r: raise ProviderError('VK: пустой ответ')
    return r['response']

def tg(method, **params):
    c=cfg(); token=c.get('tg_token');
    if not token: raise ProviderError('Telegram: ключ не задан')
    # fixed official endpoint; do not leak credentials to a configurable third-party proxy
    try: r=http('https://api.telegram.org/bot'+token+'/'+method,params,timeout=20)
    except urllib.error.HTTPError as e:
        msg={401:'проверьте токен бота',403:'бот не имеет доступа к чату',409:'другой getUpdates или webhook',429:'лимит запросов'}.get(e.code,'')
        raise ProviderError(('Telegram HTTP '+str(e.code)+' '+msg).strip()) from None
    if not r.get('ok'): raise ProviderError('Telegram API '+str(r.get('error_code','?')))
    return r.get('result')

def event(title,detail='',link='',uid=0):
    return ex('INSERT INTO comm_event(title,detail,link,uid,created) VALUES(?,?,?,?,?)',title,detail,link,uid,now())

def enqueue(eid,ch,target,title,text,uid=0):
    target=str(target).strip()
    if not target: return 0
    ex('INSERT OR IGNORE INTO comm_out(event_id,channel,target,title,text,created,uid) VALUES(?,?,?,?,?,?,?)',eid,ch,target,title,text[:4000],now(),uid)
    return val('SELECT id FROM comm_out WHERE event_id=? AND channel=? AND target=?',eid,ch,target)

def direct(ch,target,text,title='AV LAB',uid=0):
    eid=event(title,'','',-1); ex('UPDATE comm_event SET expanded=1 WHERE id=?',eid)
    return enqueue(eid,ch,target,title,text,uid)

def staff_alert(title,detail,link):
    event(title,detail,link)
    for uid in set(users_with('deals_all')) | set(users_with('dialogs')):
        # Avoid duplicate external alerts: global event already fans out.
        ex('INSERT INTO notif(user_id,title,text,link,created) VALUES(?,?,?,?,?)',uid,title,detail,link,now())
        hub.send('notif',[uid],title=title,text=detail,link=link)

def split_targets(s): return [x.strip() for x in re.split(r'[,;\s]+',str(s or '')) if x.strip()]

def expand():
    c=cfg()
    for e in q('SELECT * FROM comm_event WHERE expanded=0 ORDER BY CASE WHEN uid>0 THEN 0 ELSE 1 END,id LIMIT 200'):
        uid=e['uid']; link=BASEURL+'/admin'+e['link'] if e['link'].startswith('#/') else BASEURL+'/admin'
        text=e['title']+'\n'+e['detail']+'\n'+link
        targets={}
        if uid>0: us=q('SELECT * FROM users WHERE id=? AND active=1',uid)
        elif uid==0:
            us=q("SELECT * FROM users WHERE active=1")
            us=[u for u in us if u['role'] in ('owner','admin') or (e['title'] in ('Новое сообщение ВКонтакте','ВК: нужен менеджер','Просрочен ответ ВК') and 'dialogs' in perms_of(u))]
            for ch,k in [('vk','vk_peer'),('tg','tg_chat'),('mail','email_to')]:
                for t in split_targets(c.get(k)): targets[(ch,t)]=0
        else: us=[]
        for u in us:
            for b in q('SELECT * FROM comm_bind WHERE uid=?',u['id']): targets[(b['channel'],b['target'])]=u['id']
            if u.get('tg') and re.fullmatch(r'\d+',u['tg']) and not val("SELECT target FROM comm_bind WHERE uid=? AND channel='tg'",u['id']): targets[('tg',u['tg'])]=u['id']
            # personal email opt-in is via explicit binding/config; do not auto-mail arbitrary profile addresses
        if uid==0 and not targets: continue
        with tx():
            for (ch,t),u in targets.items(): enqueue(e['id'],ch,t,e['title'],text,u)
            ex('UPDATE comm_event SET expanded=1 WHERE id=?',e['id'])

@contextlib.contextmanager
def tx():
    db().execute('BEGIN IMMEDIATE')
    try: yield; db().execute('COMMIT')
    except BaseException: db().execute('ROLLBACK'); raise

def mail(target,title,text):
    c=cfg(); m=EmailMessage(); m['Subject']=title.replace('\n',' ').replace('\r',' '); m['To']=target; m.set_content(text)
    if c.get('smtp_user') and c.get('smtp_host'):
        m['From']=c['smtp_user']; port=int(c.get('smtp_port') or 587)
        s=smtplib.SMTP_SSL(c['smtp_host'],port,timeout=15,context=ssl.create_default_context()) if port==465 else smtplib.SMTP(c['smtp_host'],port,timeout=15)
        with s:
            if port!=465: s.starttls(context=ssl.create_default_context())
            s.login(c['smtp_user'],c['smtp_pass']); s.send_message(m)
    elif c.get('local_mail'):
        m['From']=c.get('mail_from') or 'notifications@'+urllib.parse.urlparse(BASEURL).hostname
        # Connect to the loopback MTA; compatible with Gunicorn's NoNewPrivileges.
        with smtplib.SMTP('127.0.0.1',25,timeout=15) as s: s.send_message(m)
    else: raise ProviderError('Почта: настройте SMTP или локальный MTA')

def deliver(channel=None):
    # Separate workers prevent Telegram/SMTP timeouts from delaying VK replies.
    for o in q("SELECT * FROM comm_out WHERE status='queued' AND next<=? AND (? IS NULL OR channel=?) ORDER BY CASE WHEN title IN ('Ответ ВКонтакте','AV LAB') THEN 0 ELSE 1 END,id LIMIT 20",int(time.time()),channel,channel):
        try:
            if o['uid'] and (not val('SELECT active FROM users WHERE id=?',o['uid']) or (not val('SELECT uid FROM comm_bind WHERE uid=? AND channel=? AND target=?',o['uid'],o['channel'],o['target']) and not (o['channel']=='tg' and val('SELECT tg FROM users WHERE id=?',o['uid'])==o['target']))):
                ex("UPDATE comm_out SET status='cancelled' WHERE id=?",o['id']); continue
            if o['channel']=='vk': vk('messages.send',peer_id=int(o['target']),message=o['text'],random_id=(o['id']%2147483646)+1)
            elif o['channel']=='tg': tg('sendMessage',chat_id=o['target'],text=o['text'],disable_web_page_preview='true')
            elif o['channel']=='mail': mail(o['target'],o['title'],o['text'])
            else: raise ProviderError('Неизвестный канал')
            ex("UPDATE comm_out SET status='sent',sent=?,error='' WHERE id=?",now(),o['id']); status(o['channel'],True)
        except Exception as e:
            n=o['attempts']+1; err=safe_error(e)
            ex('UPDATE comm_out SET status=?,attempts=?,next=?,error=? WHERE id=?','failed' if n>=8 else 'queued',n,int(time.time())+min(3600,15*2**n),err,o['id']); status(o['channel'],False,err)
            if n>=8 and o['channel']=='vk':
                peer=val('SELECT peer FROM comm_msg WHERE delivery_id=?',o['id'])
                if peer:
                    ex("UPDATE comm_vk SET status='wait' WHERE peer=?",peer); staff_alert('ВК: нужен менеджер','Не доставлен ответ клиенту','#/comms/'+str(peer))

def accept(ch, item):
    if ch=='tg': k='tg:'+str(item['update_id'])
    else:
        obj=item.get('object') or {}; m=obj.get('message',{}) if isinstance(obj,dict) else {}
        k='vk:'+str(item.get('event_id') or (str(m.get('peer_id'))+':'+str(m.get('conversation_message_id') or m.get('id')) if m else hashlib.sha256(json.dumps(item,sort_keys=True).encode()).hexdigest()))
    ex('INSERT OR IGNORE INTO comm_in(channel,dedup,payload,created) VALUES(?,?,?,?)',ch,k,json.dumps(item,ensure_ascii=False),now())

def vk_poll():
    server=None; signature=None
    while True:
        try:
            c=cfg(); token=c.get('vk_token'); group=int(c.get('vk_group') or GROUP)
            if not token or c.get('vk_mode','longpoll')!='longpoll': time.sleep(5); server=None; continue
            sig=hashlib.sha256((token+str(group)).encode()).hexdigest()
            if sig!=signature:
                signature=None
                try:
                    vk('groups.setLongPollSettings',group_id=group,enabled=1,api_version='5.199',message_new=1,group_join=1,group_leave=1,wall_reply_new=1,lead_forms_new=1)
                except ProviderError as e:
                    status('vk_settings',False,safe_error(e))
                else: status('vk_settings',True)
                signature=sig; server=None
            if not server:
                server=vk('groups.getLongPollServer',group_id=group); ts=state('vk_ts_'+sig) or server['ts']
            url=server['server']; host=urllib.parse.urlparse(url).hostname or ''
            if not url.startswith('https://') or not (host.endswith('.vk.com') or host.endswith('.vk.ru') or host.endswith('.userapi.com') or host in ('vk.com','vk.ru')): raise ProviderError('VK: неожиданный адрес Long Poll')
            r=http(url+'?'+urllib.parse.urlencode(dict(act='a_check',key=server['key'],ts=ts,wait=25)),timeout=35)
            if r.get('failed'):
                if r['failed']==1 and r.get('ts'): ts=r['ts']; state('vk_ts_'+sig,ts); status('vk_poll',False,'VK: часть старых событий недоступна')
                else: server=None; state('vk_ts_'+sig,''); time.sleep(2)
                continue
            with tx():
                for item in r.get('updates',[]): accept('vk',item)
                ts=r['ts']; state('vk_ts_'+sig,ts)
            status('vk_poll',True)
        except Exception as e: status('vk_poll',False,safe_error(e)); server=None; time.sleep(20)

def tg_poll():
    checked=None
    while True:
        try:
            token=cfg().get('tg_token')
            if not token: time.sleep(5); continue
            sig=hashlib.sha256(token.encode()).hexdigest()
            if sig!=checked:
                if tg('getWebhookInfo').get('url'): raise ProviderError('Telegram: у бота уже настроен webhook')
                checked=sig
            rs=tg('getUpdates',offset=state('tg_offset_'+sig) or 0,timeout=10,allowed_updates=json.dumps(['message']))
            with tx():
                for item in rs: accept('tg',item); state('tg_offset_'+sig,item['update_id']+1)
            status('tg_poll',True); time.sleep(.5)
        except Exception as e: status('tg_poll',False,safe_error(e)); checked=None; time.sleep(20)

def bind(ch,peer,text):
    m=re.fullmatch(r'(?:/start\s+|/link\s+|код\s+)([a-f0-9]{24})',text.strip(),re.I)
    if not m: return False
    code=m[1].lower(); r=q1('SELECT * FROM comm_code WHERE code=? AND channel=? AND expires>?',hashlib.sha256(code.encode()).hexdigest(),ch,int(time.time()))
    if not r or not val('SELECT active FROM users WHERE id=?',r['uid']): direct(ch,peer,'Код недействителен. Получите новый в CRM.'); return True
    if val('SELECT uid FROM comm_bind WHERE channel=? AND target=? AND uid<>?',ch,str(peer),r['uid']): direct(ch,peer,'Этот аккаунт уже привязан. Обратитесь к администратору.'); return True
    ex('INSERT INTO comm_bind(uid,channel,target) VALUES(?,?,?) ON CONFLICT(uid,channel) DO UPDATE SET target=excluded.target',r['uid'],ch,str(peer)); ex('DELETE FROM comm_code WHERE code=?',r['code']); direct(ch,peer,'AV LAB: уведомления подключены.'); return True

def create_vk_deal(peer,text):
    old=q1('SELECT d.id FROM deals d JOIN stages s ON s.id=d.stage_id WHERE d.id=(SELECT deal_id FROM comm_vk WHERE peer=?) AND s.kind=\'open\'',peer)
    if old: return old['id']
    u=val("SELECT id FROM users WHERE role='manager' AND active=1 ORDER BY id LIMIT 1") or val("SELECT id FROM users WHERE role='owner' AND active=1 ORDER BY id LIMIT 1") or 0
    url='https://vk.com/id'+str(peer); cid=val('SELECT id FROM clients WHERE vk=?',url)
    if not cid: cid=insert('clients',dict(name='ВКонтакте · '+str(peer),vk=url,source='vk',manager_id=u))
    stage=val("SELECT id FROM stages WHERE kind='open' ORDER BY sort,id LIMIT 1")
    if not stage: raise ProviderError('В CRM отсутствует открытый этап')
    i=insert('deals',dict(title='Обращение из ВКонтакте',name='ВКонтакте · '+str(peer),client_id=cid,source='vk',manager_id=u,stage_id=stage,message=text[:3000],meta={'vk_peer':peer},next_at=(datetime.now()+timedelta(minutes=conf('crm')['sla'] or 30)).strftime('%Y-%m-%dT%H:%M')))
    ex('UPDATE comm_vk SET deal_id=?,manager_id=? WHERE peer=?',i,u,peer); tl('deals',i,0,'log','Обращение из ВКонтакте')
    if conf('crm')['task'] and u: insert('tasks',dict(title='Ответить на обращение ВК №'+str(i),assignee_id=u,author_id=u,deal_id=i,priority='high',due=(datetime.now()+timedelta(minutes=conf('crm')['sla'] or 30)).strftime('%Y-%m-%dT%H:%M')))
    return i

def reply(peer,text,who='b'):
    out=direct('vk',peer,text,'Ответ ВКонтакте'); ex('INSERT INTO comm_msg(peer,who,text,created,delivery_id) VALUES(?,?,?,?,?)',peer,who,text,now(),out); ex('UPDATE comm_vk SET last_out=?,updated=? WHERE peer=?',now(),now(),peer)

def process_in(r):
    item=json.loads(r['payload']); ch=r['channel']
    if ch=='tg':
        m=item.get('message',{}); chat=m.get('chat',{}); text=m.get('text','')
        if chat.get('type')=='private' and chat.get('id'):
            with tx():
                if not bind('tg',chat['id'],text) and text.startswith('/start'): direct('tg',chat['id'],'Для подключения откройте CRM → Коммуникации и получите личный код.')
                ex("UPDATE comm_in SET status='done' WHERE id=?",r['id'])
        else: ex("UPDATE comm_in SET status='done' WHERE id=?",r['id'])
        return
    kind=item.get('type'); obj=item.get('object',{})
    if kind!='message_new':
        with tx():
            labels={'group_join':'Новый подписчик ВК','group_leave':'Выход из сообщества ВК','wall_reply_new':'Новый комментарий ВК','lead_forms_new':'Заявка формы ВКонтакте'}
            if kind in labels:
                # Record event; native lead form payload is visible in operator journal; create deal even if no contact.
                if kind=='lead_forms_new':
                    i=insert('deals',dict(title='Заявка формы ВКонтакте',source='vk',stage_id=val("SELECT id FROM stages WHERE kind='open' ORDER BY sort,id LIMIT 1") or 0,message=json.dumps(obj,ensure_ascii=False)[:3000],next_at=now()[:16])); staff_alert(labels[kind],'Заявка №'+str(i),'#/deals/'+str(i))
                else: staff_alert(labels[kind],'Событие сообщества · VK ID '+str(obj.get('user_id') or obj.get('from_id') or '—'), '#/comms')
            ex("UPDATE comm_in SET status='done' WHERE id=?",r['id'])
        return
    m=obj.get('message',obj); peer=int(m.get('peer_id') or 0); sender=int(m.get('from_id') or 0); text=str(m.get('text') or '')[:4000]; attachments=bool(m.get('attachments'))
    if peer<=0 or peer>=2000000000 or sender!=peer or m.get('out'):
        ex("UPDATE comm_in SET status='done' WHERE id=?",r['id']); return
    with tx():
        if not val('SELECT id FROM comm_msg WHERE event_id=?',r['id']):
            if bind('vk',peer,text): ex("UPDATE comm_in SET status='done' WHERE id=?",r['id']); return
            # Bound staff can also test the customer journey; only binding commands are consumed.
            ex("INSERT INTO comm_vk(peer,status,updated,last_in) VALUES(?,'bot',?,?) ON CONFLICT(peer) DO UPDATE SET updated=excluded.updated,last_in=excluded.last_in,status=CASE WHEN status='closed' THEN 'bot' ELSE status END,escalated=0",peer,now(),now())
            ex('INSERT INTO comm_msg(peer,who,text,created,event_id) VALUES(?,?,?,?,?)',peer,'v',text or '[Вложение]',now(),r['id'])
            deal=create_vk_deal(peer,text or '[Вложение]')
            # Keep source message visible in the deal timeline without disclosing it externally.
            tl('deals',deal,0,'log','ВК: '+(text or '[Вложение]')[:500])
            staff_alert('Новое сообщение ВКонтакте','Обращение №'+str(deal),'#/comms/'+str(peer))
    d=q1('SELECT * FROM comm_vk WHERE peer=?',peer)
    if d['status']!='bot': ex("UPDATE comm_in SET status='done' WHERE id=?",r['id']); return
    hand=attachments or not text or bool(AI._tel.search(text)) or bool(re.search(r'оператор|менеджер|живой человек|позовите|жалоб|возврат',text,re.I)) or not cfg().get('vk_ai',1) or not conf('ai')['on'] or not AI.ready()
    result=''; extra={}
    if not cfg().get('vk_ai',1) or not conf('ai')['on']: status('vk_ai',False,'ИИ-ответы отключены в настройках')
    elif not AI.ready(): status('vk_ai',False,'Нет доступного провайдера ИИ')
    if not hand:
        try:
            hist=[(m['who'],m['text']) for m in reversed(q('SELECT who,text FROM comm_msg WHERE peer=? ORDER BY id DESC LIMIT 12',peer))]
            result,extra=AI.answer(hist, page='/',lead=True); hand=bool(extra.get('human') or extra.get('gap') or extra.get('form') or not result)
            status('vk_ai',bool(result),'' if result else 'Пустой ответ ИИ')
        except Exception as e:
            status('vk_ai',False,safe_error(e)); hand=True
    with tx():
        if val('SELECT status FROM comm_vk WHERE peer=?',peer)=='bot':
            if hand:
                ex("UPDATE comm_vk SET status='wait' WHERE peer=?",peer); reply(peer,'Передаю ваш вопрос специалисту AV LAB. Он ответит здесь, как только освободится.'); staff_alert('ВК: нужен менеджер','Обращение №'+str(d['deal_id']),'#/comms/'+str(peer))
            else: reply(peer,result)
        ex("UPDATE comm_in SET status='done' WHERE id=?",r['id'])
    hub.send('change',ent='comms',id=peer,by=0); hub.send('change',ent='deals',id=d['deal_id'],by=0); hub.send('refs')

def inbox(channel=None):
    for r in q("SELECT * FROM comm_in WHERE status='queued' AND next<=? AND (? IS NULL OR channel=?) ORDER BY id LIMIT 10",int(time.time()),channel,channel):
        try: process_in(r)
        except Exception as e:
            n=r['attempts']+1; ex('UPDATE comm_in SET status=?,error=?,attempts=?,next=? WHERE id=?','failed' if n>=6 else 'queued',safe_error(e),n,int(time.time())+min(600,10*2**n),r['id'])

def sla():
    ex('DELETE FROM comm_code WHERE expires<?',int(time.time()))
    t=(datetime.now()-timedelta(minutes=max(5,int(conf('crm')['sla'] or 30)))).isoformat()[:19]
    for x in q("SELECT * FROM comm_vk WHERE status IN ('wait','human') AND escalated=0 AND last_in>COALESCE((SELECT MAX(created) FROM comm_msg WHERE peer=comm_vk.peer AND who='m'),'') AND last_in<?",t):
        with tx():
            ex('UPDATE comm_vk SET escalated=1 WHERE peer=?',x['peer']); staff_alert('Просрочен ответ ВК','Обращение №'+str(x['deal_id']),'#/comms/'+str(x['peer']))

def upload_photo(url):
    from PIL import Image,ImageOps
    if not re.fullmatch(r'/uploads/[\w.-]+',url) or not val('SELECT id FROM media WHERE url=?',url): raise ProviderError('Выберите изображение из медиатеки')
    path=os.path.join(UP,os.path.basename(url)); im=ImageOps.exif_transpose(Image.open(path)); im.thumbnail((2440,2440)); b=io.BytesIO(); im.convert('RGB').save(b,'JPEG',quality=90)
    group=int(cfg().get('vk_group') or GROUP); srv=vk('photos.getWallUploadServer',group_id=group)['upload_url']; host=urllib.parse.urlparse(srv).hostname or ''
    if not srv.startswith('https://') or not (host.endswith('.vk.com') or host.endswith('.vk.ru') or host.endswith('.userapi.com') or host.endswith('.vkuserphoto.ru') or host.endswith('.vkuservideo.net')): raise ProviderError('VK: неожиданный адрес загрузки')
    boundary=secrets.token_hex(16); raw=(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="photo.jpg"\r\nContent-Type: image/jpeg\r\n\r\n').encode()+b.getvalue()+f'\r\n--{boundary}--\r\n'.encode()
    r=http(srv,raw=raw,headers={'Content-Type':'multipart/form-data; boundary='+boundary},timeout=35)
    p=vk('photos.saveWallPhoto',group_id=group,photo=r['photo'],server=r['server'],hash=r['hash'])[0]
    return 'photo'+str(p['owner_id'])+'_'+str(p['id'])

def editorial():
    for r in q("SELECT * FROM comm_content WHERE status IN ('queued','publish_queued') ORDER BY id LIMIT 1"):
        i=r['id']; publishing=r['status']=='publish_queued'
        if not db().execute("UPDATE comm_content SET status=?,updated=? WHERE id=? AND status=?",('publishing' if publishing else 'writing',now(),i,r['status'])).rowcount: continue
        try:
            if publishing:
                u=q1('SELECT * FROM users WHERE id=? AND active=1',r['uid'])
                if not u or 'content' not in perms_of(u): raise ProviderError('Нет права публикации')
                params=dict(owner_id=-int(cfg().get('vk_group') or GROUP),from_group=1,message=r['text'],guid='avlab-'+str(i))
                if r['image']: params['attachments']=upload_photo(r['image'])
                post_id=vk('wall.post',**params)['post_id']; ex("UPDATE comm_content SET status='published',post_id=?,error='',updated=? WHERE id=?",post_id,now(),i)
            else:
                text=AI.ask([dict(role='system',content='Ты редактор AV LAB. Подготовь готовый текст по заданию на русском. Не выдумывай факты, цены, отзывы и гарантии. Не раскрывай внутренние данные. Верни только текст.'),dict(role='user',content=AI.mask(r['task']))],'content',1800,total=100)
                if not text.strip(): raise ProviderError('Нейросеть вернула пустой текст')
                ex("UPDATE comm_content SET status='draft',text=?,error='',updated=? WHERE id=?",text[:12000],now(),i)
        except Exception as e: ex('UPDATE comm_content SET status=?,error=?,updated=? WHERE id=?','publish_check' if publishing else 'error',safe_error(e),now(),i)
        hub.send('change',ent='comms',id=0,by=0)

def loop(fn,wait):
    while True:
        try: fn()
        except Exception as e: print('communications',fn.__name__,safe_error(e),flush=True)
        time.sleep(wait)

def setup(ns):
    migrate(); app=ns['app']; need=ns['need']; Err=ns['Err']; body=ns['body']; can=ns['can']
    ns['OPEN'].add('/api/comm/vk/callback')
    @app.post('/api/comm/vk/callback', endpoint='comm_callback')
    def callback():
        c=cfg(); b=request.get_json(silent=True) or {}; sec=c.get('vk_secret','')
        if not isinstance(b,dict) or request.content_length and request.content_length>1024*1024: return 'bad request',400
        if c.get('vk_mode','longpoll')!='callback' or not sec or str(b.get('group_id'))!=str(c.get('vk_group') or GROUP) or not secrets.compare_digest(str(b.get('secret','')),sec): return 'forbidden',403
        if b.get('type')=='confirmation': return c.get('vk_confirmation',''),200,{'Content-Type':'text/plain'}
        accept('vk',b); return 'ok',200,{'Content-Type':'text/plain'}
    @app.get('/api/comm', endpoint='comm_overview')
    def overview():
        uid=g.u['id']; admin=can('settings'); d=dict(bindings=q('SELECT channel,target FROM comm_bind WHERE uid=?',uid),group=int(cfg().get('vk_group') or GROUP),status={k:state('status_'+k) for k in ('vk_settings','vk_poll','vk_ai','tg_poll','vk','tg','mail')})
        if can('dialogs'): d['dialogs']=q('SELECT * FROM comm_vk ORDER BY updated DESC LIMIT 200')
        if can('content') or can('ai'): d['content']=q('SELECT * FROM comm_content WHERE uid=? OR ? ORDER BY id DESC LIMIT 100',uid,int(admin))
        if admin:
            d['out']=q('SELECT id,channel,target,title,status,attempts,error,created,sent FROM comm_out ORDER BY id DESC LIMIT 150'); d['incoming']=q('SELECT id,channel,status,error,created FROM comm_in ORDER BY id DESC LIMIT 80'); d['events']=q('SELECT * FROM comm_event ORDER BY id DESC LIMIT 80'); d['settings']={k:cfg().get(k) for k in ('vk_group','vk_mode','vk_ai','email_to','smtp_host','smtp_port','smtp_user','local_mail','mail_from','vk_peer','tg_chat')}; d['configured']={k:bool(cfg().get(k)) for k in ('vk_token','tg_token','smtp_pass','vk_secret','vk_confirmation','vk_publish_token')}; d['staff']=q('SELECT b.uid,u.name,b.channel,b.target FROM comm_bind b JOIN users u ON u.id=b.uid ORDER BY u.name'); d['counts']=q('SELECT channel,status,COUNT(*) n FROM comm_out GROUP BY channel,status')
        return jsonify(d)
    @app.post('/api/comm/bind', endpoint='comm_binding')
    def binding():
        ch=body().get('channel'); uid=g.u['id']
        if ch not in ('vk','tg'): raise Err('Неизвестный канал')
        code=secrets.token_hex(12); ex('DELETE FROM comm_code WHERE uid=? AND channel=?',uid,ch); ex('INSERT INTO comm_code VALUES(?,?,?,?)',hashlib.sha256(code.encode()).hexdigest(),uid,ch,int(time.time())+600); return jsonify(code=code)
    @app.post('/api/comm/unbind', endpoint='comm_unbind')
    def unbind():
        ch=body().get('channel'); uid=g.u['id'];
        if ch not in ('vk','tg'): raise Err('Неизвестный канал')
        ex('DELETE FROM comm_bind WHERE uid=? AND channel=?',uid,ch)
        if ch=='tg': ex("UPDATE users SET tg='' WHERE id=?",uid)
        ex("UPDATE comm_out SET status='cancelled' WHERE uid=? AND channel=? AND status='queued'",uid,ch); return jsonify(ok=1)
    @app.post('/api/comm/config', endpoint='comm_config')
    def config():
        need('settings'); b=body(); n=conf('notify'); o=setting('comm_options',{})
        for k in ('vk_token','tg_token','smtp_pass','email_to','smtp_host','smtp_user','vk_peer','tg_chat'):
            if k in b and (k not in ('vk_token','tg_token','smtp_pass') or b[k]): n[k]=str(b[k]).strip()[:1000]
        if 'smtp_port' in b: n['smtp_port']=int(b['smtp_port'])
        for k in ('vk_secret','vk_confirmation','mail_from','vk_publish_token'):
            if k in b and (b[k] or k=='mail_from'): o[k]=str(b[k])[:500]
        if 'vk_group' in b: o['vk_group']=int(b['vk_group'])
        if 'vk_mode' in b and b['vk_mode'] in ('longpoll','callback'): o['vk_mode']=b['vk_mode']
        for k in ('vk_ai','local_mail'):
            if k in b: o[k]=int(bool(b[k]))
        put_setting('s_notify',n); put_setting('comm_options',o);
        if b.get('tg_token'): ex("UPDATE comm_out SET next=0 WHERE channel='tg' AND status='queued'")
        log(g.u['id'],'Настроил коммуникации'); return jsonify(ok=1)
    @app.post('/api/comm/retry', endpoint='comm_retry')
    def retry():
        need('settings'); b=body(); i=int(b.get('id') or 0); table='comm_in' if b.get('kind')=='in' else 'comm_out'; ex(f"UPDATE {table} SET status='queued',next=0,attempts=0,error='' WHERE id=? AND status='failed'",i); return jsonify(ok=1)
    @app.post('/api/comm/test', endpoint='comm_test')
    def test():
        need('settings'); event('Тест коммуникаций','Проверка доставки из CRM','#/comms'); return jsonify(ok=1)
    @app.get('/api/comm/dialog/<int:peer>', endpoint='comm_dialog')
    def dialog(peer):
        need('dialogs'); d=q1('SELECT * FROM comm_vk WHERE peer=?',peer)
        if not d: raise Err('Диалог не найден',404)
        return jsonify(d=d,msgs=q('SELECT m.*,o.status delivery,o.error FROM comm_msg m LEFT JOIN comm_out o ON o.id=m.delivery_id WHERE peer=? ORDER BY m.id DESC LIMIT 150',peer)[::-1])
    @app.post('/api/comm/dialog/<int:peer>', endpoint='comm_dialog_act')
    def dialog_act(peer):
        need('dialogs'); b=body(); act=b.get('act'); d=q1('SELECT * FROM comm_vk WHERE peer=?',peer)
        if not d: raise Err('Диалог не найден',404)
        with tx():
            if act=='send':
                t=str(b.get('text') or '').strip()[:4000]
                if not t: raise Err('Введите ответ')
                ex("UPDATE comm_vk SET status='human',manager_id=? WHERE peer=?",g.u['id'],peer); reply(peer,t,'m')
            elif act in ('bot','human','closed'): ex('UPDATE comm_vk SET status=?,manager_id=?,updated=? WHERE peer=?',act,g.u['id'] if act=='human' else d['manager_id'],now(),peer)
            else: raise Err('Неизвестное действие')
        log(g.u['id'],'ВК: '+act,'',peer); return jsonify(ok=1)
    @app.post('/api/comm/content', endpoint='comm_content_create')
    def content_create():
        if not (can('content') or can('ai')): raise Err('Недостаточно прав',403)
        task=str(body().get('task') or '').strip()[:4000]
        if not task: raise Err('Введите задание')
        if val("SELECT COUNT(*) FROM comm_content WHERE uid=? AND status IN ('queued','writing')",g.u['id'])>=5: raise Err('Слишком много заданий',429)
        i=ex('INSERT INTO comm_content(uid,task,created,updated) VALUES(?,?,?,?)',g.u['id'],task,now(),now()); return jsonify(id=i)
    @app.post('/api/comm/content/<int:i>', endpoint='comm_content_action')
    def content_action(i):
        if not (can('content') or can('ai')): raise Err('Недостаточно прав',403)
        r=q1('SELECT * FROM comm_content WHERE id=?',i); b=body()
        if not r or (r['uid']!=g.u['id'] and not can('settings')): raise Err('Не найдено',404)
        act=b.get('act'); st=r['status']
        if act=='retry' and st=='error': ex("UPDATE comm_content SET status='queued',error='' WHERE id=?",i)
        elif act=='save' and st=='draft':
            image=str(b.get('image') or ''); text=str(b.get('text') or '').strip()[:12000]
            if image and (not re.fullmatch(r'/uploads/[\w.-]+',image) or not val('SELECT id FROM media WHERE url=?',image)): raise Err('Выберите изображение из медиатеки')
            ex('UPDATE comm_content SET text=?,image=?,updated=? WHERE id=?',text,image,now(),i)
        elif act=='publish' and st=='draft':
            need('content')
            if not cfg().get('vk_publish_token'): raise Err('В настройках коммуникаций укажите пользовательский ключ ВК для публикации на стене')
            if not r['text'].strip() or b.get('confirm') is not True: raise Err('Подтвердите публикацию')
            ex("UPDATE comm_content SET status='publish_queued',uid=?,updated=? WHERE id=? AND status='draft'",g.u['id'],now(),i)
        elif act=='reset' and st=='publish_check':
            need('content')
            if b.get('confirm') is not True: raise Err('Проверьте стену сообщества')
            ex("UPDATE comm_content SET status='draft',error='' WHERE id=?",i)
        else: raise Err('Действие недоступно для этого статуса')
        log(g.u['id'],'Контент ВК: '+act,'',i); return jsonify(ok=1)
    if os.environ.get('AVLAB_COMM_NO_WORKER')=='1': return
    # Gunicorn currently uses one worker. Lock also guards accidental multi-worker starts.
    def start_worker():
        lock=open(os.path.join(DATA,'comm-worker.lock'),'a');
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        ex("UPDATE comm_content SET status='queued' WHERE status='writing'"); ex("UPDATE comm_content SET status='publish_check',error='Прервано: проверьте стену' WHERE status='publishing'")
        for fn,w in ((expand,2),(editorial,2),(sla,30),(lambda:deliver('vk'),1),(lambda:deliver('tg'),1),(lambda:deliver('mail'),2),(lambda:inbox('vk'),1),(lambda:inbox('tg'),1)):
            threading.Thread(target=loop,args=(fn,w),daemon=True).start()
        threading.Thread(target=vk_poll,daemon=True).start(); threading.Thread(target=tg_poll,daemon=True).start()
        while True: time.sleep(60)
    threading.Thread(target=start_worker,daemon=True).start()
