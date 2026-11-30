import sys
from pathlib import Path

# Добавляем apps/server в пути поиска модулей
server_dir = Path(__file__).resolve().parent.parent / "apps" / "server"
if str(server_dir) not in sys.path:
    sys.path.insert(0, str(server_dir))

from app.main import app  # noqa: E402, F401
