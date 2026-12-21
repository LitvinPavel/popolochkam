"""Two-way background sync between PostgreSQL Second Brain memory and Google Drive.

Keeps PostgreSQL (`brain_memory_files`) as the fast primary store for chats while
syncing Google Docs, `.md`, and `.txt` files inside a dedicated Drive folder.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_superadmin_emails
from ..deps import AsyncSessionLocal, ensure_schema_initialized
from ..models import BrainMemoryBackup, BrainMemoryFile, BrainSyncState, User
from .brain_service import ensure_index_file, normalize_memory_slug, sync_index_file

logger = logging.getLogger(__name__)

DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"

GDOC_MIME = "application/vnd.google-apps.document"
FOLDER_MIME = "application/vnd.google-apps.folder"
SUPPORTED_TEXT_MIMES = {
    "text/markdown",
    "text/x-markdown",
    "text/plain",
}

_token_cache: dict[str, tuple[str, float]] = {}
_sync_locks: dict[str, asyncio.Lock] = {}
_debounce_tasks: dict[str, asyncio.Task[None]] = {}


def get_drive_folder_id() -> str:
    return (os.getenv("DRIVE_BRAIN_FOLDER_ID") or "").strip()


def get_drive_auth_mode() -> str:
    if (os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON") or "").strip() or (
        os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE") or ""
    ).strip():
        return "service_account"
    if (
        (os.getenv("GOOGLE_DRIVE_CLIENT_ID") or "").strip()
        and (os.getenv("GOOGLE_DRIVE_CLIENT_SECRET") or "").strip()
        and (os.getenv("GOOGLE_DRIVE_REFRESH_TOKEN") or "").strip()
    ):
        return "oauth_refresh"
    if (os.getenv("GOOGLE_DRIVE_ACCESS_TOKEN") or "").strip():
        return "access_token"
    return "none"


def is_drive_sync_configured() -> bool:
    return bool(get_drive_folder_id()) and get_drive_auth_mode() != "none"


def get_sync_interval_sec() -> int:
    try:
        return max(30, int(os.getenv("DRIVE_BRAIN_SYNC_INTERVAL_SEC") or "300"))
    except ValueError:
        return 300


def get_debounce_sec() -> float:
    try:
        return max(1.0, float(os.getenv("DRIVE_BRAIN_DEBOUNCE_SEC") or "10"))
    except ValueError:
        return 10.0


def _get_user_lock(user_id: str) -> asyncio.Lock:
    lock = _sync_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _sync_locks[user_id] = lock
    return lock


def normalize_markdown_text(text: str | None) -> str:
    """Normalize line endings, BOM, and insignificant whitespace to avoid false diffs."""
    raw = (text or "").lstrip("\ufeff")
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip(" \t") for line in raw.split("\n")]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def compute_content_hash(text: str | None) -> str:
    normalized = normalize_markdown_text(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _parse_iso_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _derive_slug_from_drive_name(name: str, is_gdoc: bool) -> str:
    cleaned = (name or "").strip().replace("\\", "/").strip("/")
    if "/" in cleaned:
        parts = [p.strip() for p in cleaned.split("/") if p.strip()]
        if parts:
            base = parts[-1]
            base_lower = base.lower()
            for ext in (".md", ".markdown", ".txt"):
                if base_lower.endswith(ext):
                    base = base[: -len(ext)]
                    break
            parts[-1] = base
            return normalize_memory_slug("/".join(parts))
    lower = cleaned.lower()
    if lower in {"index", "index.md", "index.txt", "_index", "_index.md", "_index.txt"}:
        return "index.md"
    for ext in (".md", ".markdown", ".txt"):
        if lower.endswith(ext):
            cleaned = cleaned[: -len(ext)]
            break
    if cleaned.lower().startswith("topics/") or cleaned.lower().startswith("memory/"):
        return normalize_memory_slug(cleaned)
    return normalize_memory_slug(f"topics/{cleaned}")


def _drive_display_name_for_slug(slug: str, as_gdoc: bool) -> str:
    base = slug.split("/")[-1]
    if as_gdoc and base.endswith(".md"):
        return base[: -len(".md")]
    return base


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign_rs256(signing_input: bytes, private_key_pem: str) -> bytes:
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
        return key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())  # type: ignore[union-attr]
    except ImportError:
        with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as kf:
            kf.write(private_key_pem)
            key_path = kf.name
        try:
            proc = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", key_path],
                input=signing_input,
                capture_output=True,
                check=False,
                timeout=10,
            )
            if proc.returncode != 0 or not proc.stdout:
                err = proc.stderr.decode("utf-8", errors="ignore").strip()
                raise RuntimeError(f"openssl RS256 signing failed: {err}")
            return proc.stdout
        finally:
            try:
                os.remove(key_path)
            except OSError:
                pass


def _load_service_account_info() -> dict[str, Any]:
    raw_json = (os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON") or "").strip()
    if raw_json:
        return json.loads(raw_json)
    sa_file = (os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE") or "").strip()
    if sa_file and os.path.isfile(sa_file):
        with open(sa_file, "r", encoding="utf-8") as f:
            return json.load(f)
    raise RuntimeError("Не найдены учетные данные Service Account Google Drive")


async def _get_drive_access_token() -> str:
    mode = get_drive_auth_mode()
    if mode == "access_token":
        token = (os.getenv("GOOGLE_DRIVE_ACCESS_TOKEN") or "").strip()
        if not token:
            raise RuntimeError("GOOGLE_DRIVE_ACCESS_TOKEN пуст")
        return token

    now = time.monotonic()
    cached = _token_cache.get(mode)
    if cached and cached[1] > now + 60:
        return cached[0]

    async with httpx.AsyncClient(timeout=20.0) as client:
        if mode == "service_account":
            sa = _load_service_account_info()
            client_email = str(sa.get("client_email") or "").strip()
            private_key = str(sa.get("private_key") or "").strip()
            token_uri = str(sa.get("token_uri") or GOOGLE_TOKEN_URL).strip()
            if not client_email or not private_key:
                raise RuntimeError("Некорректный JSON Service Account: нет client_email или private_key")

            iat = int(time.time())
            exp = iat + 3600
            header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
            claims = _b64url(
                json.dumps(
                    {
                        "iss": client_email,
                        "scope": DRIVE_SCOPE,
                        "aud": token_uri,
                        "iat": iat,
                        "exp": exp,
                    },
                    separators=(",", ":"),
                ).encode("utf-8")
            )
            signing_input = f"{header}.{claims}".encode("ascii")
            sig = _sign_rs256(signing_input, private_key)
            assertion = f"{header}.{claims}.{_b64url(sig)}"

            resp = await client.post(
                token_uri,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
            resp.raise_for_status()
            body = resp.json()
        elif mode == "oauth_refresh":
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": (os.getenv("GOOGLE_DRIVE_CLIENT_ID") or "").strip(),
                    "client_secret": (os.getenv("GOOGLE_DRIVE_CLIENT_SECRET") or "").strip(),
                    "refresh_token": (os.getenv("GOOGLE_DRIVE_REFRESH_TOKEN") or "").strip(),
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            body = resp.json()
        else:
            raise RuntimeError("Синхронизация с Google Диском не настроена")

    access_token = str(body.get("access_token") or "").strip()
    expires_in = float(body.get("expires_in") or 3500)
    if not access_token:
        raise RuntimeError("Google OAuth не вернул access_token")
    _token_cache[mode] = (access_token, now + expires_in)
    return access_token


def _is_supported_drive_file(item: dict[str, Any]) -> bool:
    mime = str(item.get("mimeType") or "").lower()
    name = str(item.get("name") or "").lower()
    if mime == GDOC_MIME:
        return True
    if mime in SUPPORTED_TEXT_MIMES:
        return True
    if name.endswith((".md", ".markdown", ".txt")):
        return True
    return False


DEFAULT_EXCLUDED_FOLDERS = {
    ".obsidian",
    "gitlab",
    "github",
    "merge requests raw",
    "raw",
}


def _get_excluded_folders() -> set[str]:
    raw = (os.getenv("DRIVE_BRAIN_EXCLUDE_DIRS") or "").strip()
    if raw:
        return {part.strip().lower() for part in raw.split(",") if part.strip()}
    return set(DEFAULT_EXCLUDED_FOLDERS)


def _get_max_depth() -> int:
    try:
        return max(0, min(6, int(os.getenv("DRIVE_BRAIN_MAX_DEPTH") or "2")))
    except ValueError:
        return 2


def _get_max_files() -> int:
    try:
        return max(1, min(500, int(os.getenv("DRIVE_BRAIN_MAX_FILES") or "150")))
    except ValueError:
        return 150


def _get_max_file_bytes() -> int:
    try:
        return max(10_000, int(os.getenv("DRIVE_BRAIN_MAX_FILE_BYTES") or "512000"))
    except ValueError:
        return 512_000


async def _drive_list_folder_files(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    folder_id: str,
    max_depth: int | None = None,
    max_folders: int = 100,
    max_files: int | None = None,
) -> list[dict[str, Any]]:
    eff_depth = _get_max_depth() if max_depth is None else max_depth
    eff_max_files = _get_max_files() if max_files is None else max_files
    max_bytes = _get_max_file_bytes()
    excluded = _get_excluded_folders()

    files: list[dict[str, Any]] = []
    queue: list[tuple[str, str, int]] = [(folder_id, "", 0)]
    visited_folders: set[str] = {folder_id}

    while queue and len(files) < eff_max_files:
        current_folder_id, rel_prefix, depth = queue.pop(0)
        page_token: str | None = None
        query = f"'{current_folder_id}' in parents and trashed = false"
        while len(files) < eff_max_files:
            params: dict[str, str] = {
                "q": query,
                "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,description,size)",
                "pageSize": "100",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            resp = await client.get(f"{DRIVE_API_BASE}/files", headers=headers, params=params)
            resp.raise_for_status()
            body = resp.json()
            for item in body.get("files") or []:
                if not isinstance(item, dict):
                    continue
                item_id = str(item.get("id") or "").strip()
                item_name = str(item.get("name") or "").strip()
                item_mime = str(item.get("mimeType") or "").lower()
                if item_mime == FOLDER_MIME:
                    if item_name.lower() in excluded:
                        logger.info("Skipping excluded Drive folder: %s/%s", rel_prefix or "", item_name)
                        continue
                    if (
                        item_id
                        and item_id not in visited_folders
                        and depth < eff_depth
                        and len(visited_folders) < max_folders
                    ):
                        visited_folders.add(item_id)
                        next_prefix = f"{rel_prefix}/{item_name}" if rel_prefix else item_name
                        queue.append((item_id, next_prefix, depth + 1))
                elif _is_supported_drive_file(item):
                    raw_size = item.get("size")
                    if raw_size is not None:
                        try:
                            if int(raw_size) > max_bytes:
                                logger.warning(
                                    "Skipping oversized Drive file %s/%s (%s bytes > %d)",
                                    rel_prefix or "",
                                    item_name,
                                    raw_size,
                                    max_bytes,
                                )
                                continue
                        except (TypeError, ValueError):
                            pass
                    item["_rel_path"] = f"{rel_prefix}/{item_name}" if rel_prefix else item_name
                    files.append(item)
                    if len(files) >= eff_max_files:
                        logger.warning("Reached DRIVE_BRAIN_MAX_FILES limit (%d); truncating scan", eff_max_files)
                        break
            page_token = body.get("nextPageToken")
            if not page_token:
                break
    return files


async def _drive_download_text(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    file_item: dict[str, Any],
) -> str:
    file_id = str(file_item["id"])
    mime = str(file_item.get("mimeType") or "").lower()
    if mime == GDOC_MIME:
        for export_mime in ("text/markdown", "text/plain"):
            resp = await client.get(
                f"{DRIVE_API_BASE}/files/{file_id}/export",
                headers=headers,
                params={"mimeType": export_mime},
            )
            if resp.status_code == 200:
                return resp.content.decode("utf-8", errors="replace")
            if resp.status_code != 400:
                resp.raise_for_status()
        raise RuntimeError(f"Не удалось экспортировать Google Doc {file_id}")

    resp = await client.get(
        f"{DRIVE_API_BASE}/files/{file_id}",
        headers=headers,
        params={"alt": "media", "supportsAllDrives": "true"},
    )
    resp.raise_for_status()
    return resp.content.decode("utf-8", errors="replace")


async def _drive_update_existing_file(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    file_id: str,
    mime_type: str | None,
    content: str,
) -> dict[str, Any]:
    upload_content_type = (
        "text/plain; charset=utf-8"
        if (mime_type or "").lower() == GDOC_MIME
        else "text/markdown; charset=utf-8"
    )
    upload_headers = {
        **headers,
        "Content-Type": upload_content_type,
    }
    resp = await client.patch(
        f"{DRIVE_UPLOAD_BASE}/files/{file_id}",
        headers=upload_headers,
        params={
            "uploadType": "media",
            "fields": "id,name,mimeType,modifiedTime",
            "supportsAllDrives": "true",
        },
        content=content.encode("utf-8"),
    )
    resp.raise_for_status()
    return resp.json()


async def _drive_create_file(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    folder_id: str,
    slug: str,
    description: str,
    content: str,
) -> dict[str, Any]:
    create_as_gdoc = (os.getenv("DRIVE_BRAIN_CREATE_AS") or "md").strip().lower() == "gdoc"
    name = _drive_display_name_for_slug(slug, as_gdoc=create_as_gdoc)
    meta: dict[str, Any] = {
        "name": name,
        "parents": [folder_id],
        "description": (description or "")[:320],
    }
    if create_as_gdoc:
        meta["mimeType"] = GDOC_MIME
        part_mime = "text/plain; charset=utf-8"
    else:
        meta["mimeType"] = "text/markdown"
        part_mime = "text/markdown; charset=utf-8"

    boundary = f"popolochkam_{uuid4().hex}"
    body_bytes = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta, ensure_ascii=False)}\r\n"
        f"--{boundary}\r\n"
        f"Content-Type: {part_mime}\r\n\r\n"
        f"{content}\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")

    upload_headers = {
        **headers,
        "Content-Type": f"multipart/related; boundary={boundary}",
    }
    resp = await client.post(
        f"{DRIVE_UPLOAD_BASE}/files",
        headers=upload_headers,
        params={
            "uploadType": "multipart",
            "fields": "id,name,mimeType,modifiedTime",
            "supportsAllDrives": "true",
        },
        content=body_bytes,
    )
    resp.raise_for_status()
    return resp.json()


async def get_or_create_sync_state(db: AsyncSession, user_id: str) -> BrainSyncState:
    state = (
        await db.execute(select(BrainSyncState).where(BrainSyncState.user_id == user_id))
    ).scalar_one_or_none()
    if state is None:
        state = BrainSyncState(
            user_id=user_id,
            last_status="idle",
            last_summary={},
        )
        db.add(state)
        await db.flush()
    return state


async def _record_backup(
    db: AsyncSession,
    mem_file: BrainMemoryFile,
    source: str,
    content: str,
) -> None:
    db.add(
        BrainMemoryBackup(
            memory_file_id=mem_file.id,
            user_id=mem_file.user_id,
            slug=mem_file.slug,
            source=source,
            content=content,
            content_hash=compute_content_hash(content),
        )
    )


async def serialize_sync_status(db: AsyncSession, user_id: str) -> dict[str, Any]:
    state = await get_or_create_sync_state(db, user_id)
    return {
        "configured": is_drive_sync_configured(),
        "auth_mode": get_drive_auth_mode(),
        "folder_configured": bool(get_drive_folder_id()),
        "last_sync_at": state.last_sync_at.isoformat() if state.last_sync_at else None,
        "last_status": state.last_status,
        "last_error": state.last_error,
        "last_summary": dict(state.last_summary or {}),
        "interval_sec": get_sync_interval_sec(),
    }


async def sync_user_brain_memory(user_id: str) -> dict[str, Any]:
    """Perform safe two-way sync for a single user's Second Brain memory."""
    if not is_drive_sync_configured():
        return {
            "configured": False,
            "auth_mode": get_drive_auth_mode(),
            "folder_configured": bool(get_drive_folder_id()),
            "last_sync_at": None,
            "last_status": "skipped",
            "last_error": "Google Диск не настроен (нужны DRIVE_BRAIN_FOLDER_ID и учетные данные)",
            "last_summary": {},
            "interval_sec": get_sync_interval_sec(),
        }

    lock = _get_user_lock(user_id)
    async with lock:
        await ensure_schema_initialized()
        summary: dict[str, int] = {
            "pulled": 0,
            "pushed": 0,
            "conflicts": 0,
            "unchanged": 0,
            "skipped_deletes": 0,
        }
        now_utc = datetime.now(timezone.utc)

        async with AsyncSessionLocal() as db:
            state = await get_or_create_sync_state(db, user_id)
            state.last_status = "running"
            state.last_error = None
            await db.commit()

            try:
                folder_id = get_drive_folder_id()
                access_token = await _get_drive_access_token()
                headers = {"Authorization": f"Bearer {access_token}"}

                await ensure_index_file(db, user_id)
                local_files = list(
                    (
                        await db.execute(
                            select(BrainMemoryFile).where(BrainMemoryFile.user_id == user_id)
                        )
                    )
                    .scalars()
                    .all()
                )
                by_drive_id = {f.drive_file_id: f for f in local_files if f.drive_file_id}
                by_slug = {f.slug: f for f in local_files}
                synced_local_count = len(by_drive_id)

                async with httpx.AsyncClient(timeout=30.0) as client:
                    remote_items = await _drive_list_folder_files(client, headers, folder_id)

                    if len(remote_items) == 0 and synced_local_count >= 2:
                        raise RuntimeError(
                            "Защита от потери данных: Google Диск вернул пустой список файлов при "
                            f"{synced_local_count} синхронизированных файлах в БД."
                        )

                    seen_drive_ids: set[str] = set()
                    for item in remote_items:
                        r_id = str(item["id"])
                        r_name = str(item.get("name") or "")
                        r_rel_path = str(item.get("_rel_path") or r_name)
                        r_mime = str(item.get("mimeType") or "")
                        r_mod = _parse_iso_dt(item.get("modifiedTime"))
                        r_desc = str(item.get("description") or "").strip()[:320]
                        seen_drive_ids.add(r_id)

                        local = by_drive_id.get(r_id)
                        derived_slug = _derive_slug_from_drive_name(r_rel_path, r_mime == GDOC_MIME)
                        if local is None:
                            local = by_slug.get(derived_slug)

                        needs_download = (
                            local is None
                            or local.drive_file_id != r_id
                            or local.drive_modified_time is None
                            or (r_mod is not None and r_mod != local.drive_modified_time)
                            or local.sync_status == "pending_push"
                        )
                        if not needs_download and local is not None:
                            summary["unchanged"] += 1
                            continue

                        remote_raw = await _drive_download_text(client, headers, item)
                        remote_hash = compute_content_hash(remote_raw)

                        if local is None:
                            new_file = BrainMemoryFile(
                                user_id=user_id,
                                slug=derived_slug,
                                title=(r_name.rsplit(".", 1)[0] if "." in r_name else r_name)[:160] or derived_slug,
                                description=r_desc,
                                content=remote_raw.lstrip("\ufeff"),
                                is_index=(derived_slug == "index.md"),
                                drive_file_id=r_id,
                                drive_mime_type=r_mime,
                                drive_modified_time=r_mod,
                                content_hash=remote_hash,
                                last_synced_at=now_utc,
                                sync_status="synced",
                                sync_error=None,
                            )
                            db.add(new_file)
                            await db.flush()
                            by_drive_id[r_id] = new_file
                            by_slug[new_file.slug] = new_file
                            summary["pulled"] += 1
                            continue

                        local_hash = compute_content_hash(local.content)
                        base_hash = local.content_hash

                        local.drive_file_id = r_id
                        local.drive_mime_type = r_mime
                        by_drive_id[r_id] = local

                        if local_hash == remote_hash:
                            local.drive_modified_time = r_mod
                            local.content_hash = remote_hash
                            local.last_synced_at = now_utc
                            local.sync_status = "synced"
                            local.sync_error = None
                            summary["unchanged"] += 1
                            continue

                        local_changed = base_hash is not None and local_hash != base_hash
                        remote_changed = base_hash is not None and remote_hash != base_hash

                        if base_hash is None:
                            if local.is_index and not remote_raw.strip():
                                meta = await _drive_update_existing_file(
                                    client, headers, r_id, r_mime, local.content or ""
                                )
                                local.drive_modified_time = _parse_iso_dt(meta.get("modifiedTime")) or r_mod
                                local.content_hash = local_hash
                                local.last_synced_at = now_utc
                                local.sync_status = "synced"
                                summary["pushed"] += 1
                            else:
                                await _record_backup(db, local, "local", local.content or "")
                                local.content = remote_raw.lstrip("\ufeff")
                                local.drive_modified_time = r_mod
                                local.content_hash = remote_hash
                                local.last_synced_at = now_utc
                                local.sync_status = "synced"
                                summary["pulled"] += 1
                        elif remote_changed and not local_changed:
                            local.content = remote_raw.lstrip("\ufeff")
                            if r_desc and not local.description:
                                local.description = r_desc
                            local.drive_modified_time = r_mod
                            local.content_hash = remote_hash
                            local.last_synced_at = now_utc
                            local.sync_status = "synced"
                            local.sync_error = None
                            summary["pulled"] += 1
                        elif local_changed and not remote_changed:
                            meta = await _drive_update_existing_file(
                                client, headers, r_id, r_mime, local.content or ""
                            )
                            local.drive_modified_time = _parse_iso_dt(meta.get("modifiedTime")) or r_mod
                            local.content_hash = local_hash
                            local.last_synced_at = now_utc
                            local.sync_status = "synced"
                            local.sync_error = None
                            summary["pushed"] += 1
                        else:
                            local_updated = local.updated_at or now_utc
                            if local_updated.tzinfo is None:
                                local_updated = local_updated.replace(tzinfo=timezone.utc)
                            remote_is_newer = r_mod is not None and r_mod >= local_updated
                            if remote_is_newer:
                                await _record_backup(db, local, "local", local.content or "")
                                local.content = remote_raw.lstrip("\ufeff")
                                local.drive_modified_time = r_mod
                                local.content_hash = remote_hash
                            else:
                                await _record_backup(db, local, "drive", remote_raw.lstrip("\ufeff"))
                                meta = await _drive_update_existing_file(
                                    client, headers, r_id, r_mime, local.content or ""
                                )
                                local.drive_modified_time = _parse_iso_dt(meta.get("modifiedTime")) or r_mod
                                local.content_hash = local_hash
                            local.last_synced_at = now_utc
                            local.sync_status = "conflict"
                            local.sync_error = (
                                "Обнаружен конфликт правок: сохранена резервная копия перезаписанной версии"
                            )
                            summary["conflicts"] += 1

                    for existing_local in local_files:
                        if existing_local.drive_file_id and existing_local.drive_file_id not in seen_drive_ids:
                            summary["skipped_deletes"] += 1
                            logger.warning(
                                "Drive file %s (%s) missing from folder; keeping local copy safely",
                                existing_local.drive_file_id,
                                existing_local.slug,
                            )

                    for existing_local in local_files:
                        if existing_local.drive_file_id:
                            continue
                        content_to_push = existing_local.content or ""
                        if not content_to_push.strip():
                            continue
                        try:
                            meta = await _drive_create_file(
                                client,
                                headers,
                                folder_id,
                                existing_local.slug,
                                existing_local.description or "",
                                content_to_push,
                            )
                        except httpx.HTTPStatusError as create_exc:
                            if create_exc.response.status_code == 403 and "storageQuotaExceeded" in create_exc.response.text:
                                existing_local.sync_status = "error"
                                existing_local.sync_error = (
                                    "Service Account не может создавать новые файлы в личной папке Google Диска "
                                    "(квота 0 байт). Создайте пустой документ в папке на Диске вручную — "
                                    "дальше он будет обновляться автоматически."
                                )
                                logger.warning(
                                    "Skipped creating Drive file for %s due to Service Account storageQuotaExceeded",
                                    existing_local.slug,
                                )
                                continue
                            raise
                        existing_local.drive_file_id = str(meta["id"])
                        existing_local.drive_mime_type = str(meta.get("mimeType") or "text/markdown")
                        existing_local.drive_modified_time = _parse_iso_dt(meta.get("modifiedTime"))
                        existing_local.content_hash = compute_content_hash(content_to_push)
                        existing_local.last_synced_at = now_utc
                        existing_local.sync_status = "synced"
                        existing_local.sync_error = None
                        summary["pushed"] += 1

                if summary["pulled"] > 0:
                    await sync_index_file(db, user_id)

                state.last_sync_at = now_utc
                state.last_status = "ok"
                state.last_error = None
                state.last_summary = summary
                await db.commit()
                return await serialize_sync_status(db, user_id)

            except Exception as exc:
                logger.exception("Second Brain Drive sync failed for user=%s", user_id)
                await db.rollback()
                state = await get_or_create_sync_state(db, user_id)
                state.last_sync_at = now_utc
                state.last_status = "error"
                state.last_error = str(exc)[:500]
                state.last_summary = summary
                await db.commit()
                return await serialize_sync_status(db, user_id)


def schedule_debounced_push(user_id: str) -> None:
    if not is_drive_sync_configured():
        return
    prev = _debounce_tasks.get(user_id)
    if prev and not prev.done():
        prev.cancel()

    async def _runner() -> None:
        try:
            await asyncio.sleep(get_debounce_sec())
            await sync_user_brain_memory(user_id)
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Debounced Drive push failed for user=%s", user_id)

    try:
        loop = asyncio.get_running_loop()
        _debounce_tasks[user_id] = loop.create_task(_runner())
    except RuntimeError:
        pass


async def _find_superadmin_user_ids() -> list[str]:
    sa_emails = list(get_superadmin_emails())
    async with AsyncSessionLocal() as db:
        conditions = [User.role == "superadmin"]
        if sa_emails:
            conditions.extend([User.email.ilike(email) for email in sa_emails])
        rows = (await db.execute(select(User.id).where(or_(*conditions)))).scalars().all()
        return [str(uid) for uid in rows]


async def launch_drive_sync_loop() -> None:
    """Periodic background loop pulling changes from Google Drive / Gemini."""
    if not is_drive_sync_configured():
        logger.info("Google Drive Second Brain sync not configured; background loop disabled")
        return

    interval = get_sync_interval_sec()
    logger.info("Starting Google Drive Second Brain sync loop (interval=%ds)", interval)
    await asyncio.sleep(15)
    while True:
        try:
            user_ids = await _find_superadmin_user_ids()
            for uid in user_ids:
                await sync_user_brain_memory(uid)
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Periodic Drive sync iteration failed")
        await asyncio.sleep(interval)


# ---------------------------------------------------------------------------
# Google Drive Picker (browse & attach files in /brain chat)
# ---------------------------------------------------------------------------

GSHEET_MIME = "application/vnd.google-apps.spreadsheet"
GSLIDES_MIME = "application/vnd.google-apps.presentation"
MAX_PICKER_DOWNLOAD_BYTES = 10 * 1024 * 1024


def _classify_drive_icon(mime_type: str, name: str) -> str:
    m = (mime_type or "").lower()
    n = (name or "").lower()
    if m.startswith("image/"):
        return "image"
    if m.startswith("audio/"):
        return "audio"
    if m == "application/pdf" or n.endswith(".pdf"):
        return "pdf"
    if m in {GDOC_MIME, GSHEET_MIME, GSLIDES_MIME}:
        return "gdoc"
    return "file"


def _escape_drive_query_term(term: str) -> str:
    return (term or "").replace("\\", "\\\\").replace("'", "\\'")


async def list_drive_picker_files(query: str = "", page_size: int = 30) -> dict[str, Any]:
    """List files available via configured Google Drive credentials for chat attachment."""
    auth_mode = get_drive_auth_mode()
    if auth_mode == "none":
        return {
            "configured": False,
            "auth_mode": auth_mode,
            "files": [],
        }

    access_token = await _get_drive_access_token()
    headers = {"Authorization": f"Bearer {access_token}"}
    q_parts = [
        "trashed = false",
        f"mimeType != '{FOLDER_MIME}'",
    ]
    cleaned_query = (query or "").strip()
    if cleaned_query:
        escaped = _escape_drive_query_term(cleaned_query)
        q_parts.append(f"name contains '{escaped}'")

    params: dict[str, str] = {
        "q": " and ".join(q_parts),
        "orderBy": "modifiedTime desc",
        "pageSize": str(max(1, min(100, int(page_size)))),
        "fields": "files(id,name,mimeType,size,modifiedTime,webViewLink)",
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.get(f"{DRIVE_API_BASE}/files", headers=headers, params=params)
        resp.raise_for_status()
        body = resp.json()

    items: list[dict[str, Any]] = []
    for raw in body.get("files") or []:
        if not isinstance(raw, dict):
            continue
        fid = str(raw.get("id") or "").strip()
        fname = str(raw.get("name") or "").strip()
        fmime = str(raw.get("mimeType") or "application/octet-stream").strip()
        if not fid or not fname:
            continue
        raw_size = raw.get("size")
        try:
            fsize = int(raw_size) if raw_size is not None else None
        except (TypeError, ValueError):
            fsize = None
        items.append(
            {
                "id": fid,
                "name": fname,
                "mime_type": fmime,
                "size": fsize,
                "modified_time": raw.get("modifiedTime"),
                "icon_kind": _classify_drive_icon(fmime, fname),
                "web_view_link": raw.get("webViewLink"),
            }
        )

    return {
        "configured": True,
        "auth_mode": auth_mode,
        "files": items,
    }


async def download_drive_picker_file(file_id: str) -> dict[str, Any]:
    """Download or export a Google Drive file as bytes for attaching to a chat message."""
    if get_drive_auth_mode() == "none":
        raise RuntimeError("Google Диск не настроен на сервере")

    access_token = await _get_drive_access_token()
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient(timeout=30.0) as client:
        meta_resp = await client.get(
            f"{DRIVE_API_BASE}/files/{file_id}",
            headers=headers,
            params={
                "fields": "id,name,mimeType,size",
                "supportsAllDrives": "true",
            },
        )
        meta_resp.raise_for_status()
        meta = meta_resp.json()
        fname = str(meta.get("name") or "drive-file").strip()
        fmime = str(meta.get("mimeType") or "application/octet-stream").strip()
        fmime_low = fmime.lower()

        raw_size = meta.get("size")
        if raw_size is not None:
            try:
                if int(raw_size) > MAX_PICKER_DOWNLOAD_BYTES:
                    raise ValueError(f"Файл «{fname}» превышает лимит 10 МБ")
            except (TypeError, ValueError) as exc:
                if "превышает лимит" in str(exc):
                    raise

        if fmime_low == GDOC_MIME:
            data = b""
            out_mime = "text/markdown"
            out_name = fname if fname.lower().endswith((".md", ".txt")) else f"{fname}.md"
            for export_mime in ("text/markdown", "text/plain"):
                exp = await client.get(
                    f"{DRIVE_API_BASE}/files/{file_id}/export",
                    headers=headers,
                    params={"mimeType": export_mime},
                )
                if exp.status_code == 200:
                    data = exp.content
                    out_mime = export_mime
                    if export_mime == "text/plain" and out_name.lower().endswith(".md"):
                        out_name = out_name[:-3] + ".txt"
                    break
                if exp.status_code != 400:
                    exp.raise_for_status()
            if not data:
                raise RuntimeError(f"Не удалось экспортировать Google Doc «{fname}»")
        elif fmime_low == GSHEET_MIME:
            exp = await client.get(
                f"{DRIVE_API_BASE}/files/{file_id}/export",
                headers=headers,
                params={"mimeType": "text/csv"},
            )
            exp.raise_for_status()
            data = exp.content
            out_mime = "text/csv"
            out_name = fname if fname.lower().endswith(".csv") else f"{fname}.csv"
        elif fmime_low == GSLIDES_MIME:
            exp = await client.get(
                f"{DRIVE_API_BASE}/files/{file_id}/export",
                headers=headers,
                params={"mimeType": "text/plain"},
            )
            exp.raise_for_status()
            data = exp.content
            out_mime = "text/plain"
            out_name = fname if fname.lower().endswith(".txt") else f"{fname}.txt"
        else:
            dl = await client.get(
                f"{DRIVE_API_BASE}/files/{file_id}",
                headers=headers,
                params={"alt": "media", "supportsAllDrives": "true"},
            )
            dl.raise_for_status()
            data = dl.content
            out_mime = fmime
            out_name = fname

    if len(data) > MAX_PICKER_DOWNLOAD_BYTES:
        raise ValueError(f"Файл «{out_name}» превышает лимит 10 МБ")

    return {
        "id": file_id,
        "filename": out_name,
        "mime_type": out_mime,
        "size": len(data),
        "content_bytes": data,
    }
