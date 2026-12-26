AV LAB — сайт, админка и CRM

УСТАНОВКА (и обновление) на Ubuntu 24.04
1. Загрузите avlab.zip в /root
2. Выполните одну команду:

apt-get -o DPkg::Lock::Timeout=600 update && apt-get -o DPkg::Lock::Timeout=600 install -y unzip && mkdir -p /var/www/avlab && unzip -qo /root/avlab.zip -d /var/www/avlab && bash /var/www/avlab/install.sh

Логин и пароль появятся в конце и сохранятся в /root/avlab-access.txt.
Домен: A-записи @ и www должны указывать на IP сервера. HTTPS включится сам.

КОМАНДЫ НА СЕРВЕРЕ
avlab password   новый пароль владельца
avlab restart    перезапуск
avlab logs       журнал
avlab ssl        получить сертификат сейчас

ГДЕ ЧТО ЛЕЖИТ
/var/www/avlab/data           база, картинки, копии (при обновлении не трогаются)
/var/www/avlab/app            программа
/var/www/avlab/assets         дизайн сайта
