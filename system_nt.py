# system_nt.py
import os
import sys
import shutil
import ctypes
import subprocess
import threading
import time
import logging
from io import BytesIO

from flask import Flask, send_file, Response, jsonify
from PIL import Image
import mss
import mss.tools

# Константы
PORT = 18080
SERVICE_NAME = "SystemNT"
INSTALL_DIR = r"C:\Program Files\SystemNT"
INSTALL_EXE_NAME = "systemnt.exe"     # имя внутри Program Files
LOG_FILE = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "server.log")
FIREWALL_RULE_NAME = "SystemNT HTTP 18080"

# Логирование в файл PUBLIC
logging.basicConfig(
    filename=LOG_FILE,
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

app = Flask(__name__)

# -----------------------
# Вспомогательные функции
# -----------------------
def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def run_as_admin_and_exit(args):
    
    # Пере-запускает текущий исполняемый файл с аргументами args под UAC (runas) и завершает текущий процесс.
    # Используется для inst/uninst если нет прав администратора.
    
    executable = sys.executable  # будет путь к exe при сборке pyinstaller
    params = " ".join(['"%s"' % a for a in args])
    try:
        # ShellExecuteW возвращает >32 при успешной отправке UAC
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", executable, params, None, 1)
        if int(ret) <= 32:
            logging.error(f"ShellExecuteW failed with code {ret}")
            print("Не удалось запросить повышенные права (UAC).")
        else:
            logging.info("Запрос UAC успешно отправлен.")
    except Exception as e:
        logging.exception("Ошибка при попытке запустить с правами администратора: %s", e)
    # В любом случае завершаем текущий процесс — новый запустится/запрошен
    sys.exit(0)

def copy_self_to_install():
    
    # Копирует текущий исполняемый файл (sys.executable) в INSTALL_DIR\INSTALL_EXE_NAME.
    # Возвращает путь к целевому файлу.
    
    src = sys.executable
    dst_dir = INSTALL_DIR
    dst = os.path.join(dst_dir, INSTALL_EXE_NAME)
    try:
        os.makedirs(dst_dir, exist_ok=True)
        shutil.copy2(src, dst)
        logging.info("Скопирован %s -> %s", src, dst)
        return dst
    except Exception as e:
        logging.exception("Ошибка копирования: %s", e)
        raise

def add_autostart_registry(exe_path):
    
    # Добавляет запись в HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run
    # Требует прав администратора.
   
    try:
        # Используем reg.exe для простоты
        cmd = [
            "reg", "add",
            r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
            "/v", SERVICE_NAME,
            "/t", "REG_SZ",
            "/d", f'"{exe_path}"',
            "/f"
        ]
        subprocess.check_call(cmd, shell=False)
        logging.info("Добавлен автозапуск в реестр: %s", exe_path)
    except subprocess.CalledProcessError as e:
        logging.exception("Ошибка добавления автозапуска: %s", e)
        raise

def remove_autostart_registry():
    try:
        cmd = ["reg", "delete", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run", "/v", SERVICE_NAME, "/f"]
        subprocess.check_call(cmd, shell=False)
        logging.info("Удалён автозапуск из реестра.")
    except subprocess.CalledProcessError as e:
        # если ключа не было, reg возвращает ошибку — логируем и продолжаем
        logging.warning("Ошибка удаления автозапуска (возможно отсутствует): %s", e)

def add_firewall_rule():
    try:
        cmd = [
            "netsh", "advfirewall", "firewall", "add", "rule",
            "name=", FIREWALL_RULE_NAME,
            "dir=in", "action=allow", "protocol=TCP", f"localport={PORT}"
        ]
        # netsh принимает параметры и без кавычек, но в list
        subprocess.check_call(["netsh", "advfirewall", "firewall", "add", "rule", "name={}".format(FIREWALL_RULE_NAME),
                               "dir=in", "action=allow", "protocol=TCP", f"localport={PORT}"], shell=False)
        logging.info("Добавлено правило брандмауэра для порта %s", PORT)
    except subprocess.CalledProcessError as e:
        logging.exception("Ошибка добавления правила брандмауэра: %s", e)

def remove_firewall_rule():
    try:
        subprocess.check_call(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={FIREWALL_RULE_NAME}"], shell=False)
        logging.info("Удалено правило брандмауэра: %s", FIREWALL_RULE_NAME)
    except subprocess.CalledProcessError as e:
        logging.warning("Ошибка удаления правила брандмауэра (возможно отсутствует): %s", e)

def kill_running_instances():
    # Используем taskkill /IM systemnt.exe /F
    try:
        subprocess.call(["taskkill", "/F", "/IM", INSTALL_EXE_NAME], shell=False)
        logging.info("Попытка завершить процессы %s", INSTALL_EXE_NAME)
    except Exception as e:
        logging.exception("Ошибка при завершении процессов: %s", e)

def remove_install_folder():
    try:
        if os.path.exists(INSTALL_DIR):
            shutil.rmtree(INSTALL_DIR)
            logging.info("Удалена папка установки: %s", INSTALL_DIR)
    except Exception as e:
        logging.exception("Ошибка удаления папки установки: %s", e)

# -----------------------
# Flask — отдаём свежие скриншоты
# -----------------------
def get_screenshots():
    
    # Возвращает список скриншотов всех мониторов в формате:
    # [{"monitor": 1, "width": ..., "height": ...}, ...]
    
    try:
        with mss.mss() as sct:
            monitors = []
            for i, monitor in enumerate(sct.monitors[1:], 1):  # пропускаем monitor 0 (все экраны)
                sct_img = sct.grab(monitor)
                img = Image.frombytes("RGB", sct_img.size, sct_img.rgb)
                buf = BytesIO()
                img.save(buf, format="JPEG", quality=80)
                buf.seek(0)
                monitors.append({
                    "monitor": i,
                    "width": sct_img.width,
                    "height": sct_img.height,
                    "image": buf
                })
            return monitors
    except Exception as e:
        logging.exception("Ошибка захвата экрана mss: %s", e)
        return None

@app.route("/", methods=["GET"])
def serve_screenshots():
    try:
        monitors = get_screenshots()
        if monitors:
            return jsonify([{"monitor": m["monitor"], "width": m["width"], "height": m["height"]} for m in monitors])
        else:
            return Response("Ошибка захвата скриншотов", status=500)
    except Exception as e:
        logging.exception("Ошибка обработки запроса: %s", e)
        return Response("Внутренняя ошибка сервера", status=500)

@app.route("/monitor/<int:monitor_id>", methods=["GET"])
def serve_screenshot(monitor_id):
    try:
        monitors = get_screenshots()
        if monitors:
            for m in monitors:
                if m["monitor"] == monitor_id:
                    return send_file(m["image"], mimetype="image/jpeg")
            return Response("Монитор не найден", status=404)
        else:
            return Response("Ошибка захвата скриншотов", status=500)
    except Exception as e:
        logging.exception("Ошибка обработки запроса: %s", e)
        return Response("Внутренняя ошибка сервера", status=500)

def run_flask_server():
    try:
        # Flask built-in server, threaded=True для многопоточности
        app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False, threaded=True)
    except Exception as e:
        logging.critical("Фатальная ошибка Flask: %s", e)
        # не завершаем программу — делаем паузу и пробуем снова
        while True:
            time.sleep(60)

# -----------------------
# Установщик / Деинсталлятор
# -----------------------
def perform_install():
    # 1) Проверка прав
    if not is_admin():
        logging.info("Не является администратором — запрашиваем UAC для установки.")
        # перезапускаем себя с правами и теми же параметрами (inst)
        run_as_admin_and_exit(sys.argv[1:])
        return

    try:
        # 2) Копируем себя в INSTALL_DIR
        dst_exe = copy_self_to_install()

        # 3) Добавляем автозапуск в реестр
        add_autostart_registry(dst_exe)

        # 4) Добавляем правило брандмауэра
        add_firewall_rule()

        # 5) Запускаем скопированный exe (без параметров)
        try:
            subprocess.Popen([dst_exe], shell=False)
            logging.info("Запущен установленный exe: %s", dst_exe)
        except Exception as e:
            logging.exception("Не удалось запустить установленный exe: %s", e)

        logging.info("Установка завершена.")
    except Exception as e:
        logging.exception("Ошибка установки: %s", e)
    finally:
        # Завершаем текущий процесс
        sys.exit(0)

def perform_uninstall():
    # 1) Проверка прав
    if not is_admin():
        logging.info("Не является администратором — запрашиваем UAC для деинсталляции.")
        run_as_admin_and_exit(sys.argv[1:])
        return

    try:
        # 2) Удаляем автозапуск
        remove_autostart_registry()

        # 3) Останавливаем запущенные процессы
        kill_running_instances()

        # 4) Удаляем правило брандмауэра
        remove_firewall_rule()

        # 5) Удаляем папку установки
        remove_install_folder()

        logging.info("Деинсталляция завершена.")
    except Exception as e:
        logging.exception("Ошибка деинсталляции: %s", e)
    finally:
        sys.exit(0)

# -----------------------
# Точка входа
# -----------------------
def main():
    # Прячем консоль если есть (в сборке --noconsole уже не видно)
    # если запущено из консоли, скрыть окно. При сборке --noconsole нет окна.
    try:
        whnd = ctypes.windll.kernel32.GetConsoleWindow()
        if whnd:
            ctypes.windll.user32.ShowWindow(whnd, 0)
    except Exception:
        pass
    
    # Обработка аргументов
    if len(sys.argv) >= 2:
        arg = sys.argv[1].lower()
        if arg == "inst":
            logging.info("Запрошен режим установки (inst)")
            perform_install()
            return
        elif arg == "uninst":
            logging.info("Запрошен режим деинсталляции (uninst)")
            perform_uninstall()
            return
        else:
            logging.warning("Неизвестный параметр: %s", arg)
            # продолжаем: при неизвестном аргументе сервер не запускаем
            print("Unknown parameter. Use inst or uninst.")
            return

    # Если без параметров — запускаем сервер
    logging.info("Запуск сервера (порт %s). Логи: %s", PORT, LOG_FILE)

    # Запускаем Flask в отдельном потоке, чтобы обеспечить устойчивость
    server_thread = threading.Thread(target=run_flask_server, daemon=True)
    server_thread.start()

    # Главное тело процесса — поддерживать жизнедеятельность
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logging.info("Получен KeyboardInterrupt, завершаем.")
    except Exception as e:
        logging.exception("Главный цикл поймал исключение: %s", e)

if __name__ == "__main__":
    main()