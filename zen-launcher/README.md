# Zen Launcher

Лёгкий лаунчер Minecraft: Java Edition на Python (CustomTkinter) с офлайн-режимом — для одиночной игры и своих серверов.

## Что умеет
- Список версий с серверов Mojang (релизы / снапшоты / старые) плюс установленные локально, включая Fabric/Forge с `inheritsFrom`.
- Скачивание клиента, библиотек, ассетов и logging-конфига: 16 потоков, проверка SHA-1, повторы, отмена, докачка пропускает уже готовые файлы.
- Автоподбор Java: своя из настроек → рантайм Mojang → системная нужной версии → автоскачивание рантайма Mojang.
- Старые версии: извлечение natives, виртуальные ассеты (`legacy`, `map_to_resources`).
- Офлайн-UUID по алгоритму ванильного сервера, поэтому миры и инвентарь совпадают с локальным сервером в offline-mode.
- Авторизация Ely.by: логин/e-mail, пароль и необязательный код 2FA; обновление токена, защищённое хранение сессии через системное хранилище и authlib-injector для входа на серверы Ely.by.
- Интерфейс в стиле «кубиков»: сцена с процедурным персонажем по нику, переключатель акцентного цвета, быстрые папки (игра, моды, скриншоты), консоль с выводом игры, настройки памяти, JVM и папки игры.

Поддерживается вход через Ely.by (Yggdrasil) и офлайн-режим. Для Ely.by используется официальный authlib-injector; пароль вводится только в окне входа и не сохраняется. Токен сессии, если доступно системное хранилище учётных данных, хранится в нём через keyring. Ely.by-авторизация поддерживается для Minecraft 1.7.2 и новее.

## Запуск
```
py -m pip install -r requirements.txt
py main.py
```
Нужен Python 3.10+.

## Сборка .exe
```
py -m pip install -r requirements.txt pyinstaller
py -m PyInstaller --noconfirm --onefile --windowed --name ZenLauncher --collect-data customtkinter main.py
```
Или через GitHub Actions: артефакт `ZenLauncher-windows`.

## Структура
```
main.py            точка входа
zen/config.py      настройки, пути
zen/offline.py     офлайн-UUID, валидация ника
zen/rules.py       rules Mojang (ОС, архитектура, features)
zen/net.py         загрузчик
zen/versions.py    манифест, version.json, наследование
zen/java.py        поиск и загрузка Java
zen/launch.py      библиотеки, ассеты, natives, команда запуска
zen/ui/app.py      интерфейс
zen/ui/theme.py    цвета, акценты, процедурный персонаж
tests/             unittest, запуск: python -m unittest discover -s tests
```

## Лицензия
GPL-3.0
