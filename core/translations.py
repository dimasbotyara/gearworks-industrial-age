# core/translations.py

TRANSLATIONS = {
    "en": {
        "menu_singleplayer": "Singleplayer",
        "menu_multiplayer": "Multiplayer (Lobby)",
        "menu_settings": "Settings",
        "menu_load": "Load Game",
        "menu_quit": "Quit",
        "settings_title": "Settings",
        "settings_master_vol": "Master Volume",
        "settings_music_vol": "Music",
        "settings_sfx_vol": "Effects",
        "settings_particles": "Particles",
        "settings_low_quality": "Low Quality",
        "settings_nickname": "Change Nickname",
        "settings_back": "Back",
        "settings_language": "Language",
        "settings_on": "ON",
        "settings_off": "OFF",
        "lang_select_title": "Select Language / Выберите язык",
        "lang_en": "English",
        "lang_ru": "Русский",
        "lobby_title": "Multiplayer Lobby",
        "lobby_host": "Host Game",
        "lobby_join": "Join Game",
        "lobby_back": "Back",
        "lobby_port": "Port",
        "lobby_address": "Address",
        "lobby_start_host": "Start Host",
        "lobby_connect": "Connect",
        "lobby_connecting": "Connecting...",
        "lobby_hosting": "Hosting on port {port}",
        "lobby_error": "Connection failed",
        "lobby_invalid_port": "Invalid port",
        "lobby_invalid_address": "Invalid address",
        "lobby_scan": "Scan LAN",
        "lobby_scanning": "Scanning LAN...",
        "lobby_no_hosts": "No hosts found",
    },
    "ru": {
        "menu_singleplayer": "Одиночная игра",
        "menu_multiplayer": "Мультиплеер (Лобби)",
        "menu_settings": "Настройки",
        "menu_load": "Загрузить игру",
        "menu_quit": "Выход",
        "settings_title": "Настройки",
        "settings_master_vol": "Общая громкость",
        "settings_music_vol": "Музыка",
        "settings_sfx_vol": "Эффекты",
        "settings_particles": "Частицы",
        "settings_low_quality": "Низкое качество",
        "settings_nickname": "Выбрать ник",
        "settings_back": "Назад",
        "settings_language": "Язык",
        "settings_on": "ВКЛ",
        "settings_off": "ВЫКЛ",
        "lang_select_title": "Select Language / Выберите язык",
        "lang_en": "English",
        "lang_ru": "Русский",
        "lobby_title": "Мультиплеер: лобби",
        "lobby_host": "Создать игру",
        "lobby_join": "Подключиться",
        "lobby_back": "Назад",
        "lobby_port": "Порт",
        "lobby_address": "Адрес",
        "lobby_start_host": "Запустить хост",
        "lobby_connect": "Подключиться",
        "lobby_connecting": "Подключение...",
        "lobby_hosting": "Хост запущен (порт {port})",
        "lobby_error": "Ошибка подключения",
        "lobby_invalid_port": "Неверный порт",
        "lobby_invalid_address": "Неверный адрес",
        "lobby_scan": "Сканировать LAN",
        "lobby_scanning": "Сканирование LAN...",
        "lobby_no_hosts": "Хосты не найдены",
    }
}

CURRENT_LANG = "en"

def set_language(lang):
    global CURRENT_LANG
    if lang in TRANSLATIONS:
        CURRENT_LANG = lang

def t(key):
    return TRANSLATIONS.get(CURRENT_LANG, {}).get(key, key)
