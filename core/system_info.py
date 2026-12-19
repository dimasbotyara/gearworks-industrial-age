"""Сведения о системе для стартового лога и дебаг-оверлея.

Модуль намеренно обходится без внешних зависимостей и без вызова сторонних
программ: на старом ноутбуке запуск ``lspci``/``glxinfo``/``system_profiler``
занимает сотни миллисекунд. Всё, что можно, читается напрямую из ``/proc`` и
``/sys``, реестра Windows или через ``ctypes``.

Любая часть отчёта может быть неизвестна — тогда возвращается ``None``, и
строки для лога просто опускают такие поля.
"""
import ctypes
import os
import platform
import sys
from typing import Dict, List, Optional

from config import GAME_VERSION, WINDOW_TITLE

# Идентификаторы производителей PCI (вендор графического адаптера).
_PCI_VENDORS = {
    0x10DE: "NVIDIA",
    0x1002: "AMD",
    0x1022: "AMD",
    0x8086: "Intel",
    0x1AF4: "Virtio",
    0x15AD: "VMware",
    0x1B36: "QEMU",
    0x1414: "Microsoft",
    0x5333: "S3 Graphics",
    0x121A: "3dfx",
}

UNKNOWN = "unknown"

# Базы имён PCI: если в системе есть pci.ids, видеокарта покажется
# человеческим именем, а не только парой идентификаторов.
PCI_IDS_PATHS = (
    "/usr/share/hwdata/pci.ids",
    "/usr/share/misc/pci.ids",
    "/usr/share/pci.ids",
)


def _is_linux() -> bool:
    """Платформа: проверки вынесены в функции, чтобы их можно было тестировать."""
    return sys.platform.startswith("linux")


def _is_windows() -> bool:
    return sys.platform.startswith("win")


def _read_text(path: str, limit: int = 4096) -> Optional[str]:
    """Прочитать небольшой текстовый файл, не падая на любых ошибках."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return None


# ============================================================
# ОПЕРАЦИОННАЯ СИСТЕМА
# ============================================================
# Пути к файлам с описанием дистрибутива (в тестах подменяются).
OS_RELEASE_PATHS = ("/etc/os-release", "/usr/lib/os-release")
DISTRO_FALLBACK_PATHS = ("/etc/lsb-release", "/etc/issue")


def get_distro() -> Optional[str]:
    """Название дистрибутива Linux из ``/etc/os-release`` (None не на Linux)."""
    if not _is_linux():
        return None
    for path in OS_RELEASE_PATHS:
        text = _read_text(path)
        if not text:
            continue
        values = {}
        for line in text.splitlines():
            if "=" not in line or line.lstrip().startswith("#"):
                continue
            key, _, raw = line.partition("=")
            values[key.strip()] = raw.strip().strip("\"'")
        pretty = values.get("PRETTY_NAME")
        if pretty:
            return pretty
        name = values.get("NAME")
        if name:
            version = values.get("VERSION") or values.get("VERSION_ID")
            return f"{name} {version}".strip() if version else name
    # Фолбэк для дистрибутивов без os-release.
    for path in DISTRO_FALLBACK_PATHS:
        text = _read_text(path)
        if not text:
            continue
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("DISTRIB_DESCRIPTION="):
                return line.split("=", 1)[1].strip("\"'")
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip("\"'")
        first_lines = text.strip().splitlines()
        if first_lines and first_lines[0].strip():
            # /etc/issue обычно содержит "\n \l" — обрезаем служебные коды.
            parts = [part for part in first_lines[0].split()
                     if not part.startswith("\\")]
            if parts:
                return " ".join(parts)
    return UNKNOWN


def get_os_name() -> str:
    """Короткое имя ОС: дистрибутив Linux, версия Windows или macOS."""
    distro = get_distro()
    if distro:
        return distro
    if _is_windows():
        release = platform.release()
        version = platform.version()
        return (f"Windows {release} (build {version})"
                if version else f"Windows {release}")
    if sys.platform == "darwin":
        mac_version = platform.mac_ver()[0]
        return f"macOS {mac_version}" if mac_version else "macOS"
    return platform.platform()


# ============================================================
# ПРОЦЕССОР И ПАМЯТЬ
# ============================================================
def _cpu_name_from_cpuinfo() -> Optional[str]:
    text = _read_text("/proc/cpuinfo", limit=65536)
    if not text:
        return None
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key = key.strip().lower()
        if key in ("model name", "cpu model", "hardware", "processor"):
            value = " ".join(value.split())
            if value and not value.isdigit():
                return value
    return None


def _cpu_name_from_registry() -> Optional[str]:
    if not _is_windows():
        return None
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as key:
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        return " ".join(str(name).split()) or None
    except Exception:
        return None


def get_cpu_name() -> str:
    """Модель процессора: ``/proc/cpuinfo``, реестр Windows, platform."""
    for probe in (_cpu_name_from_cpuinfo, _cpu_name_from_registry):
        value = probe()
        if value:
            return value
    value = platform.processor() or platform.machine()
    return " ".join(value.split()) if value else UNKNOWN


def get_memory_total_mb() -> Optional[int]:
    """Объём оперативной памяти в мегабайтах."""
    text = _read_text("/proc/meminfo")
    if text:
        for line in text.splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                try:
                    return int(int(parts[1]) / 1024)
                except (ValueError, IndexError):
                    return None
    if _is_windows():

        class _MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        try:
            status = _MemoryStatusEx()
            status.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys / (1024 * 1024))
        except Exception:
            return None
    return None


# ============================================================
# ВИДЕОКАРТА
# ============================================================
def _gpu_from_windows() -> Optional[str]:
    """Имя адаптера через EnumDisplayDevices (без вызова внешних программ)."""
    if not _is_windows():
        return None

    class _DisplayDevice(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("DeviceName", ctypes.c_wchar * 32),
            ("DeviceString", ctypes.c_wchar * 128),
            ("StateFlags", ctypes.c_ulong),
            ("DeviceID", ctypes.c_wchar * 128),
            ("DeviceKey", ctypes.c_wchar * 128),
        ]

    try:
        user32 = ctypes.windll.user32
        names = []
        index = 0
        while index < 8:
            device = _DisplayDevice()
            device.cb = ctypes.sizeof(_DisplayDevice)
            if not user32.EnumDisplayDevicesW(None, index,
                                              ctypes.byref(device), 0):
                break
            name = str(device.DeviceString).strip()
            if name and name not in names:
                names.append(name)
            index += 1
        return names[0] if names else None
    except Exception:
        return None


def get_pci_device_name(vendor_id: int, device_id: int) -> Optional[str]:
    """Имя устройства из pci.ids (первое совпадение), если база доступна."""
    for path in PCI_IDS_PATHS:
        try:
            handle = open(path, "r", encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            in_vendor = False
            for line in handle:
                if line.startswith("#") or not line.strip():
                    continue
                if not line.startswith("\t"):
                    if in_vendor:
                        break
                    parts = line.split(None, 1)
                    try:
                        in_vendor = (int(parts[0], 16) == vendor_id
                                     and len(parts) > 1)
                    except (ValueError, IndexError):
                        in_vendor = False
                    continue
                if not in_vendor or line.startswith("\t\t"):
                    continue
                parts = line.strip().split(None, 1)
                try:
                    if int(parts[0], 16) == device_id:
                        return parts[1].strip() if len(parts) > 1 else None
                except (ValueError, IndexError):
                    continue
    return None


def _gpu_from_sysfs() -> Optional[str]:
    """Вендор и PCI-id адаптера из /sys/class/drm (Linux, без subprocess)."""
    if not _is_linux():
        return None
    try:
        entries = sorted(os.listdir("/sys/class/drm"))
    except OSError:
        return None
    for entry in entries:
        if not entry.startswith("card") or "-" in entry:
            continue
        base = f"/sys/class/drm/{entry}/device"
        vendor_text = _read_text(f"{base}/vendor")
        if not vendor_text:
            continue
        try:
            vendor_id = int(vendor_text.strip(), 16)
        except ValueError:
            continue
        device_id = None
        device_text = _read_text(f"{base}/device")
        if device_text:
            try:
                device_id = int(device_text.strip(), 16)
            except ValueError:
                device_id = None
        name = None
        if device_id is not None:
            name = get_pci_device_name(vendor_id, device_id)
        if not name:
            vendor = _PCI_VENDORS.get(vendor_id, f"PCI {vendor_id:#06x}")
            model = f" [{device_id:#06x}]" if device_id is not None else ""
            name = f"{vendor}{model}"
        driver = ""
        for line in (_read_text(f"{base}/uevent") or "").splitlines():
            if line.startswith("DRIVER="):
                driver = line.split("=", 1)[1].strip()
                break
        return f"{name} ({driver})" if driver else name
    return None


def _gpu_from_nvidia_driver() -> Optional[str]:
    """Запасной путь: /proc/driver/nvidia (проприетарный драйвер NVIDIA)."""
    text = _read_text("/proc/driver/nvidia/version")
    if not text:
        return None
    for line in text.splitlines():
        if "Kernel Module" in line:
            version = line.split("Kernel Module", 1)[1].strip().split()[0]
            return f"NVIDIA (nvidia {version})"
    return "NVIDIA"


def get_gpu_name() -> str:
    """Имя графического адаптера: Windows — точное, Linux — вендор и PCI-id."""
    for probe in (_gpu_from_windows, _gpu_from_sysfs,
                  _gpu_from_nvidia_driver):
        value = probe()
        if value:
            return value
    return UNKNOWN


# ============================================================
# ОТЧЁТ
# ============================================================
def collect_system_info() -> Dict[str, object]:
    """Собрать всё, что нужно для баннера в логе и оверлея."""
    return {
        "title": WINDOW_TITLE,
        "version": GAME_VERSION,
        "os": get_os_name(),
        "distro": get_distro(),
        "arch": platform.machine() or UNKNOWN,
        "python": platform.python_version(),
        "cpu": get_cpu_name(),
        "cores": os.cpu_count() or 1,
        "memory_mb": get_memory_total_mb(),
        "gpu": get_gpu_name(),
    }


def _memory_text(memory_mb: Optional[int]) -> str:
    if not memory_mb:
        return ""
    if memory_mb >= 1024:
        return f"{memory_mb / 1024:.1f} GB RAM"
    return f"{memory_mb} MB RAM"


def _cores_text(cores: Optional[int]) -> str:
    """Только ASCII: логи печатаются в консоль Windows с cp1251/cp1252."""
    if not cores:
        return ""
    return f"{cores} core" if cores == 1 else f"{cores} cores"


def format_cpu_line(info: Dict[str, object]) -> str:
    """``Intel(R) Core(TM)2 Duo ... (2 cores, 3.0 GB RAM)``."""
    line = str(info.get("cpu") or UNKNOWN)
    details = [text for text in (_cores_text(info.get("cores")),
                                 _memory_text(info.get("memory_mb")))
               if text]
    if details:
        line = f"{line} ({', '.join(details)})"
    return line


def format_log_lines(info: Dict[str, object]) -> List[str]:
    """Строки стартового лога: версия, ОС, процессор, видеокарта, Python.

    Логи всегда на английском и только ASCII: консоль Windows с кодировкой
    cp1251/cp1252 иначе падает на кириллице (а кириллица в именах железок
    встречается). Русские подписи остаются только в игровом интерфейсе.
    """
    return [
        f"Version: v{info['version']} ({info['title']})",
        f"OS: {info['os']} [{info['arch']}]",
        f"CPU: {format_cpu_line(info)}",
        f"GPU: {info.get('gpu') or UNKNOWN}",
        f"Python: {info['python']}",
    ]


def format_overlay_lines(info: Dict[str, object]) -> List[str]:
    """Компактные строки для F3-оверлея."""
    cpu = str(info.get("cpu") or UNKNOWN)
    cores = info.get("cores")
    if cores:
        cpu = f"{cpu} x{cores}"
    os_name = str(info.get("os") or UNKNOWN)
    memory = _memory_text(info.get("memory_mb"))
    if memory:
        os_name = f"{os_name}, {memory}"
    return [
        f"Ver: v{info['version']}",
        f"OS: {os_name}",
        f"CPU: {cpu}",
        f"GPU: {info.get('gpu') or UNKNOWN}",
    ]
