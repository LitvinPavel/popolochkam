# Деплой «По полочкам» на VPS (Debian 12 · 1 vCPU · 768 MB RAM · ~2 GB свободного диска)

Конфигурация рассчитана на работу **без Docker** (нативные `PostgreSQL` + `uvicorn` + `Caddy`), чтобы уложиться в ~180–230 MB RAM и ~300 MB на диске.

## 1. Swap 1 GB (обязательно для 768 MB RAM)
```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=20' | sudo tee -a /etc/sysctl.conf && sudo sysctl -p
```

## 2. Базовые пакеты и PostgreSQL (low-RAM профиль)
```bash
sudo apt update && sudo apt install -y git python3 python3-venv postgresql caddy
```

Создайте пользователя и БД:
```bash
sudo -u postgres psql -c "CREATE USER popolochkam WITH PASSWORD 'CHANGE_ME_STRONG_PASSWORD';"
sudo -u postgres psql -c "CREATE DATABASE popolochkam OWNER popolochkam;"
```

Ограничьте память PostgreSQL в `/etc/postgresql/15/main/conf.d/lowram.conf`:
```ini
shared_buffers = 64MB
work_mem = 2MB
maintenance_work_mem = 32MB
effective_cache_size = 192MB
max_connections = 25
```
```bash
sudo systemctl restart postgresql
```

## 3. Установка приложения
```bash
sudo useradd --system --home /opt/popolochkam --shell /bin/bash popolochkam || true
sudo mkdir -p /opt/popolochkam /var/lib/popolochkam/media
sudo chown -R popolochkam:popolochkam /opt/popolochkam /var/lib/popolochkam

sudo -u popolochkam git clone https://github.com/LitvinPavel/popolochkam.git /opt/popolochkam
python3 -m venv /opt/popolochkam/.venv
/opt/popolochkam/.venv/bin/pip install --no-cache-dir -r /opt/popolochkam/deploy/vps/requirements-vps.txt
```

> Чтобы не тратить RAM и диск VPS на `node_modules` и сборку фронтенда, соберите `apps/client/dist` локально (`pnpm --filter client build`) и скопируйте на сервер через `scp -r apps/client/dist popolochkam@132.243.29.145:/opt/popolochkam/apps/client/dist`. FastAPI автоматически раздаёт `apps/client/dist`.

## 4. Настройка `.env` (Gemini 3.5 Flash-Lite)
Создайте `/opt/popolochkam/apps/server/.env`:
```env
SERVER_PORT=8000
AI_SYNC_PROCESS=true
DATABASE_URL=postgresql+asyncpg://popolochkam:CHANGE_ME_STRONG_PASSWORD@127.0.0.1:5432/popolochkam
MEDIA_DIR=/var/lib/popolochkam/media

# Переключатель ИИ-провайдера (gemini | gigachat)
AI_PROVIDER=gemini
GEMINI_API_KEY=ВАШ_КЛЮЧ_GEMINI
GEMINI_MODEL=gemini-3.5-flash-lite

# На случай мгновенного отката на GigaChat + SpeechKit:
# GIGACHAT_AUTH_KEY=...
# YANDEX_SPEECHKIT_API_KEY=...
```

## 5. Запуск через systemd и Caddy
```bash
sudo cp /opt/popolochkam/deploy/vps/popolochkam.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now popolochkam

sudo cp /opt/popolochkam/deploy/vps/Caddyfile /etc/caddy/Caddyfile
# Укажите ваш домен в /etc/caddy/Caddyfile и перезапустите:
sudo systemctl reload caddy
```

## 6. Автоочистка старых аудиофайлов (экономия 5 GB диска)
После успешного `AI_PROVIDER=gemini` аудио уже расшифровано в текст, поэтому старые временные файлы старше 14 дней можно удалять раз в сутки по cron:
```bash
(sudo crontab -l 2>/dev/null; echo "0 4 * * * find /var/lib/popolochkam/media -type f -mtime +14 -delete") | sudo crontab -
```

## 7. Мгновенный откат на GigaChat + SpeechKit или Layero
- **Откат провайдера прямо на VPS** (без смены кода и БД):
  1. В `/opt/popolochkam/apps/server/.env` поменяйте `AI_PROVIDER=gigachat` (и убедитесь, что заданы `GIGACHAT_AUTH_KEY` и `YANDEX_SPEECHKIT_API_KEY`, а также `imageio-ffmpeg` установлен в venv).
  2. Выполните `sudo systemctl restart popolochkam`.
- **Полный откат на Layero**: переключите DNS/URL API обратно на Layero — структура БД и API полностью идентичны.
