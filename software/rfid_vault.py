"""
RFID Vault (Windows) – open and lock a folder on the desktop with an RFID card.

How it works:
  - The desktop holds the folder "RFID Vault". When locked it only exists as the
    encrypted file "RFID Vault.vault".
  - Hold the right card  -> the folder is decrypted, opened in Explorer, a Windows
                            notification appears, the LCD shows "Vault: open".
  - Hold it again        -> the folder is encrypted again and disappears.
  - It also locks itself after AUTO_LOCK_MINUTES and when the script stops.
  - On the first start the folder is created automatically and locked right away.

Commands:
    rfid_vault.py                 listen (with a window: Start_Vault.bat,
                                  hidden via autostart: pythonw)
    rfid_vault.py autostart-on    enable autostart and start in the background now
    rfid_vault.py autostart-off   disable autostart and stop the background script
    rfid_vault.py stop            stop the running script (the vault gets locked)
    rfid_vault.py open            emergency: open the vault without a card

Log: vault.log next to this script. Only one instance runs at a time.

Note: hobby/learning project. The encryption (SHAKE-256 key stream + HMAC) is
home-made with the Python standard library only – do not use it for real secrets.
Anyone who has vault.key can open the vault without the card.
"""

import hashlib
import hmac
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import time
import zipfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ---------------- Settings ----------------
PORT = None                    # e.g. "COM3"; None = detect automatically
BAUD = 9600
VAULT_NAME = "RFID Vault"      # name of the folder on the desktop
AUTO_LOCK_MINUTES = 10         # 0 = never lock automatically
OPEN_EXPLORER = True           # show the folder in Explorer after unlocking
# ------------------------------------------

HERE = Path(__file__).resolve().parent
SCRIPT = Path(__file__).resolve()
KEY_FILE = HERE / "vault.key"
LOG_FILE = HERE / "vault.log"
STOP_FILE = HERE / "stop.flag"
SHORTCUT = "RFID-Vault.lnk"

log = logging.getLogger("vault")


def setup_logging():
    log.setLevel(logging.INFO)
    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=200_000, backupCount=1, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(file_handler)
    if sys.stdout is not None:          # pythonw has no console
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%H:%M:%S"))
        log.addHandler(console)


def find_desktop():
    """Desktop path, also when it is redirected to OneDrive."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_DESKTOPDIRECTORY = 0x10
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Desktop"


DESKTOP = find_desktop()
FOLDER = DESKTOP / VAULT_NAME
LOCKED = DESKTOP / (VAULT_NAME + ".vault")
TRASH = DESKTOP / ("." + VAULT_NAME + "_deleting")

MAGIC = b"RFIDV1"
CHUNK = 1 << 20  # 1 MiB


# ====================== Encryption (standard library only) ======================

def load_key():
    if not KEY_FILE.exists():
        KEY_FILE.write_bytes(secrets.token_bytes(32))
        log.info("New key created: %s", KEY_FILE)
    key = KEY_FILE.read_bytes()
    if len(key) != 32:
        raise SystemExit(f"{KEY_FILE.name} is damaged (expected 32 bytes).")
    return key


def _xor_stream(key, nonce, data):
    """XOR with a key stream from SHAKE-256(key | nonce | block number)."""
    enc_key = hashlib.sha256(b"enc" + key).digest()
    out = bytearray()
    for i in range(0, len(data), CHUNK):
        part = data[i:i + CHUNK]
        stream = hashlib.shake_256(enc_key + nonce + (i // CHUNK).to_bytes(8, "big")).digest(len(part))
        x = int.from_bytes(part, "little") ^ int.from_bytes(stream, "little")
        out += x.to_bytes(len(part), "little")
    return bytes(out)


def encrypt(key, plaintext):
    nonce = secrets.token_bytes(16)
    cipher = _xor_stream(key, nonce, plaintext)
    mac_key = hashlib.sha256(b"mac" + key).digest()
    tag = hmac.new(mac_key, MAGIC + nonce + cipher, hashlib.sha256).digest()
    return MAGIC + nonce + tag + cipher


def decrypt(key, data):
    if data[:6] != MAGIC:
        raise ValueError("Not a vault file")
    nonce, tag, cipher = data[6:22], data[22:54], data[54:]
    mac_key = hashlib.sha256(b"mac" + key).digest()
    expected = hmac.new(mac_key, MAGIC + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("Wrong key or damaged file")
    return _xor_stream(key, nonce, cipher)


# ====================== Lock / unlock the folder ======================

def folder_to_zip(folder):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(folder.rglob("*")):
            rel = path.relative_to(folder).as_posix()
            if path.is_dir():
                z.writestr(rel + "/", b"")
            else:
                z.write(path, rel)
    return buf.getvalue()


def lock(key):
    """Folder -> encrypted file. The folder is only deleted after a successful check.
    Raises PermissionError while a file in the folder is still open."""
    if not FOLDER.exists():
        return False

    # 1) Rename first: on Windows this only works when no file inside is open,
    #    so a half-deleted folder is never encrypted.
    if TRASH.exists():
        shutil.rmtree(TRASH)
    os.rename(FOLDER, TRASH)

    try:
        data = encrypt(key, folder_to_zip(TRASH))
        tmp = LOCKED.with_name(LOCKED.name + ".tmp")
        tmp.write_bytes(data)
        # 2) Verify: can the file be read back and is the ZIP intact?
        with zipfile.ZipFile(io.BytesIO(decrypt(key, tmp.read_bytes()))) as z:
            if z.testzip() is not None:
                raise ValueError("ZIP check failed")
        os.replace(tmp, LOCKED)
    except Exception:
        os.rename(TRASH, FOLDER)        # roll back, nothing lost
        raise

    # 3) Only now delete the plain folder
    shutil.rmtree(TRASH, ignore_errors=True)
    return True


def unlock(key):
    if FOLDER.exists():
        return True
    if not LOCKED.exists():
        log.info("No vault file found: %s", LOCKED)
        return False
    zip_data = decrypt(key, LOCKED.read_bytes())
    tmp = DESKTOP / ("." + VAULT_NAME + "_extracting")
    if tmp.exists():
        shutil.rmtree(tmp)
    with zipfile.ZipFile(io.BytesIO(zip_data)) as z:
        z.extractall(tmp)
    os.rename(tmp, FOLDER)
    if OPEN_EXPLORER and os.name == "nt":
        os.startfile(FOLDER)
    return True


def prepare(key):
    """First start / clean-up after a crash or shutdown. Afterwards the vault is locked."""
    if TRASH.exists():                  # leftovers of an interrupted lock
        if LOCKED.exists():
            shutil.rmtree(TRASH, ignore_errors=True)
        else:
            os.rename(TRASH, FOLDER)

    if not FOLDER.exists() and not LOCKED.exists():
        FOLDER.mkdir()
        (FOLDER / "README.txt").write_text(
            "This is your RFID vault.\n\n"
            "Put files here. With your RFID card (or when the script stops)\n"
            "the folder is encrypted and disappears from the desktop.\n"
            "Your card brings it back.\n\n"
            "IMPORTANT: Do not delete vault.key next to rfid_vault.py,\n"
            "otherwise the content is lost.\n",
            encoding="utf-8")
        log.info("Vault folder created: %s", FOLDER)

    if FOLDER.exists():                 # e.g. left open at shutdown
        try:
            lock(key)
            log.info("Vault locked: %s", LOCKED)
        except PermissionError:
            log.info("Vault folder is still in use and stays open for now.")


# ====================== Notifications ======================

# Windows only shows toasts reliably for registered app IDs. The Windows PowerShell ID is
# registered on every system; a made-up ID ("RFID Vault") is often dropped silently by newer
# Windows 11 builds.
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
_notify_error_logged = False


def notify(title, text):
    global _notify_error_logged
    log.info("%s: %s", title, text)
    try:
        from winotify import Notification
        Notification(app_id=APP_ID, title=title, msg=text, duration="short").show()
    except Exception as e:  # log once instead of swallowing silently
        if not _notify_error_logged:
            log.info("Windows notification failed: %r (is winotify installed?)", e)
            _notify_error_logged = True


# ====================== Single instance / stop / autostart ======================

_mutex = None


def single_instance():
    """True if no other rfid_vault.py is running (named Windows mutex)."""
    global _mutex
    if os.name != "nt":
        return True
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _mutex = k32.CreateMutexW(None, False, "Local\\RFID-Vault")
    return ctypes.get_last_error() != 183   # ERROR_ALREADY_EXISTS


def already_running():
    """Checks whether another instance runs, without keeping the mutex."""
    if os.name != "nt":
        return False
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    h = k32.CreateMutexW(None, False, "Local\\RFID-Vault")
    running = ctypes.get_last_error() == 183
    if h:
        k32.CloseHandle(h)
    return running


def stop_requested():
    if STOP_FILE.exists():
        try:
            STOP_FILE.unlink()
        except OSError:
            pass
        return True
    return False


def request_stop(wait=15):
    if not already_running():
        print("No RFID Vault script is running.")
        return True
    STOP_FILE.write_text("stop", encoding="utf-8")
    end = time.time() + wait
    while time.time() < end:
        if not already_running():
            print("Background script stopped, vault locked.")
            return True
        time.sleep(0.5)
    print("The script does not respond (is a file in the vault still open?).")
    return False


def startup_folder():
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def pythonw_path():
    p = Path(sys.executable).with_name("pythonw.exe")
    return p if p.exists() else Path(sys.executable)


def autostart_on():
    lnk = startup_folder() / SHORTCUT
    env = dict(os.environ, LNK=str(lnk), TARGET=str(pythonw_path()),
               ARGS=f'"{SCRIPT}"', WD=str(HERE))
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
          "$s.TargetPath=$env:TARGET;$s.Arguments=$env:ARGS;$s.WorkingDirectory=$env:WD;"
          "$s.Description='RFID Vault';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                   env=env, check=True)
    print("Autostart enabled:", lnk)

    if already_running():
        print("A vault script is already running - not starting a second one.")
    else:
        subprocess.Popen([str(pythonw_path()), str(SCRIPT)], cwd=str(HERE),
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                         close_fds=True)
        print("The vault now runs in the background. Log:", LOG_FILE)


def autostart_off():
    lnk = startup_folder() / SHORTCUT
    if lnk.exists():
        lnk.unlink()
        print("Autostart disabled.")
    else:
        print("Autostart was not enabled.")
    request_stop()


# ====================== Serial connection ======================

KNOWN_VIDS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}  # Arduino, Arduino.org, CH340, FTDI, CP210x


def find_port(quiet=False):
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    for p in ports:
        if p.vid in KNOWN_VIDS:
            return p.device
    for p in ports:
        d = f"{p.description} {p.manufacturer}".lower()
        if any(w in d for w in ("arduino", "ch340", "usb serial", "usb-serial", "serielles usb")):
            return p.device
    if len(ports) == 1:
        return ports[0].device
    if ports and not quiet:
        log.info("Several/unknown ports: %s - set the right one as PORT in the script.",
                 ", ".join(f"{p.device} ({p.description})" for p in ports))
    return None


def send(ser, text):
    try:
        ser.write((text + "\n").encode("ascii", errors="replace"))
    except Exception:
        pass


class StopRequested(Exception):
    pass


def connect():
    """Waits until the Arduino is there. Reports a problem once, not every 3 seconds."""
    import serial
    last_message = None
    while True:
        if stop_requested():
            raise StopRequested
        port = PORT or find_port(quiet=last_message is not None)
        message = None
        if port:
            try:
                ser = serial.Serial(port, BAUD, timeout=0.5)
                log.info("Connected to %s.", port)
                end = time.time() + 4       # the Uno resets when the port opens -> wait for "READY"
                while time.time() < end:
                    if b"READY" in ser.readline():
                        break
                return ser
            except serial.SerialException as e:
                s = str(e)
                if "PermissionError" in s or "Access" in s or "Zugriff" in s:
                    message = f"{port} is busy - close the Arduino IDE Serial Monitor!"
                else:
                    message = f"{port} not reachable: {e}"
        else:
            message = "No Arduino found - waiting for the RFID reader ..."
        if message != last_message:
            log.info(message)
            last_message = message
        time.sleep(3)


# ====================== Main loop ======================

def main_loop(key):
    import serial
    open_since = None
    next_try = 0.0
    lock_pending = False

    try:
        ser = connect()
    except StopRequested:
        log.info("Stopped (before connecting).")
        return
    send(ser, "OPEN" if FOLDER.exists() else "LOCKED")
    log.info("Ready. Hold the card = open/lock the vault.")

    def try_lock(reason):
        nonlocal open_since, lock_pending, next_try
        try:
            if lock(key):
                notify("Vault locked", f"{VAULT_NAME} is encrypted ({reason}).")
            open_since, lock_pending = None, False
            send(ser, "LOCKED")
        except PermissionError:
            if not lock_pending:
                notify("Vault still in use",
                       "Please close files/Explorer in the vault - I will keep trying.")
                send(ser, "PC:File open!")
            lock_pending = True
            next_try = time.time() + 5

    try:
        while True:
            if stop_requested():
                log.info("Stop requested.")
                break

            try:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
            except serial.SerialException:
                log.info("Lost connection to the Arduino - waiting to reconnect ...")
                try:
                    ser.close()
                except Exception:
                    pass
                try:
                    ser = connect()
                except StopRequested:
                    log.info("Stop requested.")
                    ser = None
                    break
                send(ser, "OPEN" if FOLDER.exists() else "LOCKED")
                continue

            if line:
                log.info("Arduino: %s", line)

            if line == "ACCESS_GRANTED":
                if FOLDER.exists():
                    try_lock("card")
                else:
                    try:
                        if unlock(key):
                            open_since = time.time()
                            txt = f"{VAULT_NAME} is open."
                            if AUTO_LOCK_MINUTES:
                                txt += f" Auto-lock in {AUTO_LOCK_MINUTES} min."
                            notify("Vault unlocked", txt)
                            send(ser, "OPEN")
                    except Exception as e:
                        notify("Unlock failed", str(e))
            elif line == "ACCESS_DENIED":
                notify("Wrong card", "An invalid RFID card was presented.")

            now = time.time()
            if lock_pending and now >= next_try:
                try_lock("delayed")
            elif open_since and AUTO_LOCK_MINUTES and now - open_since >= AUTO_LOCK_MINUTES * 60:
                try_lock("automatic")
    except KeyboardInterrupt:
        log.info("Stopped with Ctrl+C.")
    finally:
        if FOLDER.exists():
            try:
                lock(key)
                log.info("Vault locked.")
            except PermissionError:
                notify("Vault stays open",
                       "A file in the vault is still open. It will be locked on the next start.")
        if ser is not None:
            send(ser, "LOCKED")
            ser.close()


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ""

    if command == "autostart-on":
        autostart_on()
        return 0
    if command == "autostart-off":
        autostart_off()
        return 0
    if command == "stop":
        return 0 if request_stop() else 1

    if not single_instance():
        if sys.stdout is not None:
            print("RFID Vault is already running (e.g. in the background via autostart).")
            print("To stop it: Stop_Vault.bat")
        return 0

    setup_logging()

    try:
        import serial  # noqa: F401
    except ImportError:
        notify("RFID Vault", "pyserial is missing. Run Start_Vault.bat once.")
        return 1

    log.info("=== RFID Vault started (desktop: %s) ===", DESKTOP)
    if STOP_FILE.exists():
        STOP_FILE.unlink()              # discard an old stop request

    key = load_key()
    prepare(key)

    if command == "open":               # emergency: open without a card
        unlock(key)
        log.info("Vault opened without a card: %s", FOLDER)
        return 0

    main_loop(key)
    log.info("=== RFID Vault stopped ===")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        log.exception("Unexpected error")   # ends up in vault.log under pythonw
        notify("RFID Vault crashed", f"Details in {LOG_FILE.name}")
        raise
