import os,sys,json
sys.path.insert(0,sys.argv[1])
import core, ai, communications
core.init_db(); core.db().executescript(ai.SQL); communications.migrate()
core.apply_tz()
b=json.load(sys.stdin); n=core.conf('notify'); o=core.setting('comm_options',{})
for env,k in [('AVLAB_VK_TOKEN','vk_token'),('AVLAB_TG_TOKEN','tg_token'),('AVLAB_MAIL_TO','email_to'),('AVLAB_SMTP_HOST','smtp_host'),('AVLAB_SMTP_USER','smtp_user'),('AVLAB_SMTP_PASS','smtp_pass'),('AVLAB_VK_PEER','vk_peer'),('AVLAB_TG_CHAT','tg_chat')]:
    if b.get(env): n[k]=b[env].strip()
if b.get('AVLAB_SMTP_PORT'): n['smtp_port']=int(b['AVLAB_SMTP_PORT'])
if not n.get('email_to'): n['email_to']=core.conf('company')['email']
if b.get('AVLAB_LOCAL_MAIL'): o['local_mail']=int(b['AVLAB_LOCAL_MAIL']=='1')
if b.get('AVLAB_MAIL_FROM'): o['mail_from']=b['AVLAB_MAIL_FROM']
if b.get('AVLAB_VK_PUBLISH_TOKEN'): o['vk_publish_token']=b['AVLAB_VK_PUBLISH_TOKEN'].strip()
o.setdefault('vk_group',communications.GROUP); o.setdefault('vk_mode','longpoll'); o.setdefault('vk_ai',1)
with communications.tx():
    core.put_setting('s_notify',n); core.put_setting('comm_options',o)
assert core.val('PRAGMA integrity_check')=='ok'
print('Миграции выполнены; ключи ВК / TG:', bool(n.get('vk_token')), '/', bool(n.get('tg_token')), '; SMTP:', bool(n.get('smtp_user') and n.get('smtp_pass')), '; локальный MTA:', bool(o.get('local_mail')))
