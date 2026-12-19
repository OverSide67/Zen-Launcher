"""Подготовка (библиотеки, ассеты, natives), сборка команды и запуск игры."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, ely, java as javamod, versions
from .config import Paths, Settings
from .net import Job, download_all
from .offline import offline_uuid
from .rules import allowed, is_64bit, os_name

ASSET_URL = "https://resources.download.minecraft.net"


@dataclass
class Plan:
    cmd: list[str]
    cwd: Path
    java: Path
    version: str


@dataclass
class Libs:
    jobs: list = field(default_factory=list)
    classpath: list = field(default_factory=list)
    natives: list = field(default_factory=list)  # (путь к jar, список исключений)


# ---------- библиотеки ----------

def maven_path(name: str) -> str:
    coords, _, ext = name.partition("@")
    parts = coords.split(":")
    g, a, v = parts[:3]
    cl = f"-{parts[3]}" if len(parts) > 3 else ""
    return f"{g.replace('.', '/')}/{a}/{v}/{a}-{v}{cl}.{ext or 'jar'}"


def lib_key(name: str) -> str:
    p = name.split("@")[0].split(":")
    return ":".join(p[:2] + p[3:4])


def collect_libraries(version: dict, paths: Paths) -> Libs:
    libs, seen = Libs(), set()

    def job(art: dict) -> Job:
        return Job(art.get("url", ""), paths.libraries / art["path"], art.get("sha1"), art.get("size", 0))

    for lib in version.get("libraries", []):
        if not allowed(lib.get("rules")):
            continue
        name, dl = lib["name"], lib.get("downloads")
        if dl is None:  # стиль Fabric/Forge: только maven-координаты
            rel = maven_path(name)
            art = {"path": rel, "url": lib.get("url", "https://libraries.minecraft.net/") + rel,
                   "sha1": lib.get("sha1"), "size": lib.get("size", 0)}
        else:
            art = dl.get("artifact")
        key = lib_key(name)
        if art and art.get("path") and key not in seen:
            seen.add(key)
            libs.jobs.append(job(art))
            libs.classpath.append(paths.libraries / art["path"])
        natives = lib.get("natives")
        if natives and dl:  # старый формат: natives извлекаются в папку
            classifier = natives.get(os_name())
            if classifier:
                classifier = classifier.replace("${arch}", "64" if is_64bit() else "32")
                nart = dl.get("classifiers", {}).get(classifier)
                if nart:
                    libs.jobs.append(job(nart))
                    libs.natives.append((paths.libraries / nart["path"], lib.get("extract", {}).get("exclude", [])))
    return libs


def extract_natives(natives: list, dest: Path) -> None:
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    for jar, exclude in natives:
        with zipfile.ZipFile(jar) as z:
            for n in z.namelist():
                if n.endswith("/") or n.startswith("META-INF") or any(n.startswith(e) for e in exclude):
                    continue
                target = (dest / n).resolve()
                if root not in target.parents:  # защита от zip-slip
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(n) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)


# ---------- ассеты ----------

def load_asset_index(paths: Paths, ai: dict, cancel=None) -> dict:
    p = paths.assets / "indexes" / f"{ai['id']}.json"
    download_all([Job(ai["url"], p, ai.get("sha1"), ai.get("size", 0))], None, cancel)
    return json.loads(p.read_text("utf-8"))


def asset_jobs(paths: Paths, idx: dict) -> list[Job]:
    jobs, seen = [], set()
    for o in idx.get("objects", {}).values():
        h = o["hash"]
        if h not in seen:
            seen.add(h)
            jobs.append(Job(f"{ASSET_URL}/{h[:2]}/{h}", paths.assets / "objects" / h[:2] / h, h, o.get("size", 0), check_hash=False))
    return jobs


def legacy_assets(paths: Paths, idx: dict, asset_id: str, game_dir: Path) -> Path:
    """Для версий до 1.7 ассеты должны лежать под своими именами, а не по хэшам."""
    if idx.get("map_to_resources"):
        dest = game_dir / "resources"
    elif idx.get("virtual"):
        dest = paths.assets / "virtual" / asset_id
    else:
        return paths.assets
    root = dest.resolve()
    for name, o in idx.get("objects", {}).items():
        dst = (dest / name).resolve()
        if root not in dst.parents or dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(paths.assets / "objects" / o["hash"][:2] / o["hash"], dst)
    return dest


# ---------- аргументы ----------

def subst(s: str, ctx: dict) -> str:
    return re.sub(r"\$\{(\w+)\}", lambda m: str(ctx.get(m.group(1), "")), s)


def expand(args: list, ctx: dict, features: dict | None = None) -> list[str]:
    out: list[str] = []
    for a in args:
        if isinstance(a, str):
            out.append(a)
        elif allowed(a.get("rules"), features):
            v = a["value"]
            out += [v] if isinstance(v, str) else list(v)
    return [subst(x, ctx) for x in out]


def build_command(version: dict, *, java: Path, settings: Settings, paths: Paths, classpath: list[str],
                  natives_dir: Path, game_assets: Path, log_arg: str | None, vid: str, nick: str,
                  auth: dict | None = None) -> list[str]:
    ctx = {
        "auth_player_name": nick, "version_name": vid, "game_directory": str(paths.game),
        "assets_root": str(paths.assets), "game_assets": str(game_assets),
        "assets_index_name": version.get("assets", ""), "auth_uuid": offline_uuid(nick).replace("-", ""),
        "auth_access_token": "0", "auth_session": "0", "clientid": "", "auth_xuid": "",
        "user_type": "legacy", "user_properties": "{}", "version_type": version.get("type", "release"),
        "natives_directory": str(natives_dir), "launcher_name": "ZenLauncher", "launcher_version": __version__,
        "classpath": os.pathsep.join(classpath), "classpath_separator": os.pathsep,
        "library_directory": str(paths.libraries),
    }
    if auth:
        profile = auth["profile"]
        profile_uuid = profile["id"].replace("-", "")
        access_token = auth["accessToken"]
        ctx.update({
            "auth_player_name": profile["name"],
            "auth_uuid": profile_uuid,
            "auth_access_token": access_token,
            "auth_session": f"token:{access_token}:{profile_uuid}",
            "user_type": "mojang",
            "user_properties": json.dumps(auth.get("userProperties", []), separators=(",", ":")),
        })
    args = version.get("arguments")
    if args:
        jvm, game = expand(args.get("jvm", []), ctx), expand(args.get("game", []), ctx)
    else:  # до 1.13 аргументы одной строкой
        jvm, game = [], [subst(x, ctx) for x in version.get("minecraftArguments", "").split()]
    if auth:
        jvm.insert(0, f"-javaagent:{auth['injector_path']}=ely.by")
    if not any(a.startswith("-Djava.library.path") for a in jvm):
        jvm.append(f"-Djava.library.path={natives_dir}")
    if "-cp" not in jvm and "-classpath" not in jvm:
        jvm += ["-cp", ctx["classpath"]]
    try:
        extra = shlex.split(settings.jvm_args, posix=(os.name != "nt"))
    except ValueError:
        extra = settings.jvm_args.split()
    ram = max(512, settings.ram_mb)
    mem = [f"-Xmx{ram}M", f"-Xms{min(ram, 1024)}M"]
    return [str(java), *mem, *extra, *([log_arg] if log_arg else []), *jvm, version["mainClass"], *game]


# ---------- пайплайн ----------

def prepare(s: Settings, vid: str, index: dict, stage, progress, cancel, auth: dict | None = None) -> Plan:
    paths = Paths(s.game_path)
    paths.game.mkdir(parents=True, exist_ok=True)
    stage("Загрузка данных версии…")
    version = versions.resolve(paths, vid, index)
    auth_data = None
    if auth:
        matches = re.findall(r"(\d+\.\d+(?:\.\d+)?)", vid)
        if matches and tuple(int(x) for x in matches[-1].split(".")) < (1, 7, 2):
            raise RuntimeError("Авторизация Ely.by поддерживается в Minecraft 1.7.2 и новее.")
        stage("Подготовка авторизации Ely.by…")
        auth_data = dict(auth)
        auth_data["injector_path"] = str(ely.ensure_injector(paths.game))
    java = javamod.select(paths, s.java_path, version, progress, cancel, stage)

    libs = collect_libraries(version, paths)
    jar = paths.versions / version["_jar"] / f"{version['_jar']}.jar"
    jobs = list(libs.jobs)
    client = version.get("downloads", {}).get("client")
    if client:
        jobs.append(Job(client["url"], jar, client.get("sha1"), client.get("size", 0)))
    log_arg = None
    lg = version.get("logging", {}).get("client")
    if lg:
        f = lg["file"]
        log_path = paths.assets / "log_configs" / f["id"]
        jobs.append(Job(f["url"], log_path, f.get("sha1"), f.get("size", 0)))
        log_arg = lg["argument"].replace("${path}", str(log_path))
    stage("Скачивание библиотек…")
    download_all(jobs, progress, cancel)
    if not jar.is_file():
        raise RuntimeError(f"Нет клиентского jar: {jar}")

    game_assets = paths.assets
    ai = version.get("assetIndex")
    if ai:
        stage("Скачивание ресурсов…")
        idx = load_asset_index(paths, ai, cancel)
        download_all(asset_jobs(paths, idx), progress, cancel)
        game_assets = legacy_assets(paths, idx, ai["id"], paths.game)

    stage("Подготовка запуска…")
    natives_dir = paths.versions / vid / "natives"
    extract_natives(libs.natives, natives_dir)
    classpath = [str(p) for p in libs.classpath] + [str(jar)]
    cmd = build_command(version, java=java, settings=s, paths=paths, classpath=classpath, natives_dir=natives_dir,
                        game_assets=game_assets, log_arg=log_arg, vid=vid, nick=s.nickname, auth=auth_data)
    return Plan(cmd, paths.game, java, vid)


def start(plan: Plan, on_line, on_exit) -> subprocess.Popen:
    p = subprocess.Popen(plan.cmd, cwd=plan.cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", creationflags=javamod.NOWIN)

    def pump() -> None:
        for line in p.stdout:  # type: ignore[union-attr]
            on_line(line.rstrip())
        on_exit(p.wait())

    threading.Thread(target=pump, daemon=True).start()
    return p
