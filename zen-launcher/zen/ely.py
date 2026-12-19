"""Ely.by Yggdrasil authentication and authlib-injector support."""
from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote

from .net import UA

AUTH_URL = "https://authserver.ely.by"
INJECTOR_META = "https://authlib-injector.yushi.moe/artifact/latest.json"
INJECTOR_API = "https://authserver.ely.by/api/authlib-injector"
KEYRING_SERVICE = "ZenLauncher.ElyBy"


class ElyAuthError(RuntimeError):
    pass


def _post(path: str, payload: dict) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        AUTH_URL + path, data=body,
        headers={"User-Agent": UA, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            error = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            error = {}
        message = error.get("errorMessage") or error.get("error") or f"HTTP {exc.code}"
        if "two factor" in str(message).lower() or "2fa" in str(message).lower():
            raise ElyAuthError("Для аккаунта включена двухфакторная защита. Введи код из приложения-аутентификатора.") from exc
        raise ElyAuthError(str(message)) from exc
    except Exception as exc:
        raise ElyAuthError(f"Не удалось связаться с Ely.by: {exc}") from exc
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ElyAuthError("Ely.by вернул некорректный ответ.") from exc


def authenticate(username: str, password: str, totp: str = "", client_token: str | None = None) -> dict:
    username, password = username.strip(), password
    if not username or not password:
        raise ElyAuthError("Укажи логин и пароль Ely.by.")
    client_token = client_token or str(uuid.uuid4())
    secret = password + (":" + totp.strip() if totp.strip() else "")
    result = _post("/auth/authenticate", {
        "username": username, "password": secret,
        "clientToken": client_token, "requestUser": True,
    })
    profile = result.get("selectedProfile")
    if not profile:
        profiles = result.get("availableProfiles") or []
        profile = profiles[0] if profiles else None
    if not result.get("accessToken") or not profile or not profile.get("id") or not profile.get("name"):
        raise ElyAuthError("Ely.by не вернул игровой профиль для этого аккаунта.")
    user = result.get("user") or {}
    return {
        "accessToken": result["accessToken"],
        "clientToken": result.get("clientToken", client_token),
        "profile": {"id": profile["id"], "name": profile["name"]},
        "userProperties": user.get("properties", []),
    }


def refresh_session(session: dict) -> dict:
    result = _post("/auth/refresh", {
        "accessToken": session["accessToken"],
        "clientToken": session["clientToken"],
        "requestUser": True,
    })
    profile = result.get("selectedProfile") or session.get("profile") or {}
    if not result.get("accessToken") or not profile.get("id") or not profile.get("name"):
        raise ElyAuthError("Сессия Ely.by истекла. Войди в аккаунт заново.")
    user = result.get("user") or {}
    return {
        "accessToken": result["accessToken"],
        "clientToken": result.get("clientToken", session["clientToken"]),
        "profile": {"id": profile["id"], "name": profile["name"]},
        "userProperties": user.get("properties", session.get("userProperties", [])),
    }


def load_session() -> dict | None:
    try:
        import keyring
        raw = keyring.get_password(KEYRING_SERVICE, "session")
        if raw:
            value = json.loads(raw)
            if value.get("accessToken") and value.get("clientToken") and value.get("profile"):
                return value
    except Exception:
        pass
    return None


def save_session(session: dict) -> bool:
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, "session", json.dumps(session))
        return True
    except Exception:
        return False


def clear_session(session: dict | None = None) -> None:
    if session:
        try:
            _post("/auth/invalidate", {
                "accessToken": session["accessToken"],
                "clientToken": session["clientToken"],
            })
        except ElyAuthError:
            pass
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, "session")
    except Exception:
        pass


def ensure_injector(game_dir: Path) -> Path:
    req = urllib.request.Request(INJECTOR_META, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            meta = json.loads(response.read().decode("utf-8"))
        url = meta["download_url"]
        expected = meta["checksums"]["sha256"].lower()
        version = str(meta["version"])
    except Exception as exc:
        raise ElyAuthError(f"Не удалось получить информацию об authlib-injector: {exc}") from exc
    if not url.startswith("https://"):
        raise ElyAuthError("Источник authlib-injector не прошёл проверку HTTPS.")
    target = game_dir / "libraries" / "zen" / f"authlib-injector-{version}.jar"
    if target.is_file() and _sha256(target) == expected:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".jar.part")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as response, open(tmp, "wb") as out:
            digest = hashlib.sha256()
            while chunk := response.read(1 << 16):
                out.write(chunk)
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ElyAuthError("Контрольная сумма authlib-injector не совпала.")
        tmp.replace(target)
        return target
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()



def fetch_skin(nickname: str) -> bytes:
    """Download a player's current skin from the official Ely.by skins system."""
    nickname = nickname.strip()
    if not nickname or len(nickname) > 16 or not nickname.replace("_", "").isalnum():
        raise ElyAuthError("Введи корректный игровой ник для поиска скина.")
    url = f"https://skinsystem.ely.by/skins/{quote(nickname, safe='')}.png"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/png"})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            if response.status != 200:
                raise ElyAuthError("Ely.by не нашёл скин для этого ника.")
            data = response.read(2 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ElyAuthError("Для этого ника скин не найден в Ely.by.") from exc
        raise ElyAuthError(f"Сервис скинов Ely.by ответил с ошибкой HTTP {exc.code}.") from exc
    except ElyAuthError:
        raise
    except Exception as exc:
        raise ElyAuthError(f"Не удалось загрузить скин из Ely.by: {exc}") from exc
    if len(data) > 2 * 1024 * 1024 or not data.startswith(b"\\x89PNG\\r\\n\\x1a\\n"):
        raise ElyAuthError("Ely.by вернул некорректную текстуру скина.")
    return data
