import sys, secrets
import core
from core import *
def gen(): return '-'.join(''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(4)) for _ in range(4))
if __name__ == '__main__':
    init_db(); cmd = sys.argv[1] if len(sys.argv) > 1 else 'init'
    if cmd == 'init':
        if not val('SELECT COUNT(*) FROM users'):
            p = gen(); ex('INSERT INTO users(login,pass,name,role,post,created) VALUES(?,?,?,?,?,?)', 'admin', generate_password_hash(p), 'Владислав Алексеев', 'owner', 'Руководитель', now())
            print('NEW', 'admin', p)
    elif cmd == 'aikey':
        k = sys.stdin.readline().strip()
        if k: d = setting('s_aikey', {}); d['key'] = k; put_setting('s_aikey', d); print('Ключ нейросети сохранён')
    elif cmd == 'aitest':
        import ai; core.db().executescript(ai.SQL)
        if not ai.ready(): print('Ключ нейросети не задан. Добавьте его: админка, «Настройки», «Подключение нейросети».')
        else:
            good = 0
            for p in ai.providers():
                t = time.time()
                try:
                    for x in ai._stream([dict(role='user', content='Ответь одним словом: работает')], 'test', 400, .5, 25, p[2], {}): pass
                    good += 1; print(f'  {p[2]}: отвечает за {time.time() - t:.1f} с')
                except ai.AIErr as e: print(f'  {p[2]}: не отвечает — {e}', [x['r'] for x in ai.trace if x['m'] == p[2]][-1:])
            print(f'Работает моделей: {good} из {len(ai.providers())}')
            try: good or ai.ask([dict(role='user', content='Ответь одним словом: работает')], 'test', 400); pass
            except ai.AIErr as e: print('Нейросеть пока не отвечает:', e, '\nЧат на сайте всё равно работает: бот отвечает по базе знаний, менеджер — вручную.')
    elif cmd == 'password':
        u = q1('SELECT * FROM users WHERE role="owner" ORDER BY id LIMIT 1'); p = gen()
        ex('UPDATE users SET pass=?,active=1 WHERE id=?', generate_password_hash(p), u['id']); ex('DELETE FROM sessions WHERE user_id=?', u['id']); print('NEW', u['login'], p)
