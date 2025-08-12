# scrview.py
import tkinter as tk
from tkinter import simpledialog, messagebox
from PIL import Image, ImageTk
import requests
import io
import threading
import time
import yaml
import os

# Константы
YAML_FILE = os.path.join(os.environ["PUBLIC"], "server.yaml")
PASSWORD = "Oren951"

class ScreenViewerApp:
    def __init__(self, master):
        self.master = master
        self.master.title("Просмотр компьютера по адресу")
        self.master.minsize(800, 600)

        self.running = False
        self.current_thread = None
        self.current_ip = None
        self.current_monitor = 1
        self.monitors_info = []
        self.monitor_buttons = []

        # Основной контейнер
        self.main_frame = tk.Frame(self.master)
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        # Левый фрейм
        self.left_frame = tk.Frame(self.main_frame, width=100, bg="lightgray")
        self.left_frame.pack(side=tk.LEFT, fill=tk.Y)
        self.left_frame.pack_propagate(False)

        self.listbox = tk.Listbox(self.left_frame)
        self.listbox.pack(fill=tk.BOTH, expand=True)
        self.listbox.bind("<<ListboxSelect>>", self.on_select_ip)

        self.edit_button = tk.Button(self.left_frame, text="Редактировать", command=self.request_password)
        self.edit_button.pack(side=tk.BOTTOM, fill=tk.X)

        # Правый фрейм
        self.right_frame = tk.Frame(self.main_frame, bg="black")
        self.right_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Фрейм для кнопок переключения мониторов
        self.monitor_buttons_frame = tk.Frame(self.right_frame, bg="black")
        self.monitor_buttons_frame.pack(side=tk.TOP, fill=tk.X)

        self.label = tk.Label(self.right_frame, bg="black")
        self.label.pack(fill=tk.BOTH, expand=True)

        self.servers = []
        self.load_servers()

        self.master.protocol("WM_DELETE_WINDOW", self.on_close)

    def load_servers(self):
        self.servers = []
        self.listbox.delete(0, tk.END)

        # Если файла нет — создаём с localhost
        if not os.path.exists(YAML_FILE):
            default_data = [{"name": "Localhost", "ip": "127.0.0.1"}]
            with open(YAML_FILE, "w", encoding="utf-8") as f:
                yaml.dump(default_data, f, allow_unicode=True)

        # Загружаем файл
        with open(YAML_FILE, "r", encoding="utf-8") as f:
            try:
                self.servers = yaml.safe_load(f) or []
                for server in self.servers:
                    self.listbox.insert(tk.END, server["name"])
            except yaml.YAMLError as e:
                messagebox.showerror("Ошибка YAML", f"Не удалось загрузить серверы:\n{e}")

    def on_select_ip(self, event):
        if self.running:
            self.running = False
            if self.current_thread:
                self.current_thread.join(timeout=1)

        selection = self.listbox.curselection()
        if selection:
            server = self.servers[selection[0]]
            self.current_ip = server["ip"]
            self.current_monitor = 1
            self.update_monitor_info()
            self.create_monitor_buttons()
            self.master.title(f"Просмотр компьютера {self.current_ip} - монитор 1")
            self.label.config(image='', text='', bg='black')
            self.running = True
            self.current_thread = threading.Thread(target=self.update_image_loop, daemon=True)
            self.current_thread.start()

    def update_monitor_info(self):
        try:
            url = f"http://{self.current_ip}:18080"
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                self.monitors_info = response.json()
            else:
                self.monitors_info = []
        except Exception:
            self.monitors_info = []

    def create_monitor_buttons(self):
        # Очищаем старые кнопки
        for btn in self.monitor_buttons:
            btn.destroy()
        self.monitor_buttons = []

        if len(self.monitors_info) <= 1:
            return

        for i, monitor in enumerate(self.monitors_info, 1):
            btn = tk.Button(
                self.monitor_buttons_frame,
                text=f"Монитор {i}",
                command=lambda m=i: self.switch_monitor(m)
            )
            btn.pack(side=tk.LEFT, padx=2)
            self.monitor_buttons.append(btn)

    def switch_monitor(self, monitor_id):
        self.current_monitor = monitor_id
        self.master.title(f"Просмотр компьютера {self.current_ip} - монитор {monitor_id}")

    def update_image_loop(self):
        while self.running:
            try:
                url = f"http://{self.current_ip}:18080/monitor/{self.current_monitor}"
                response = requests.get(url, timeout=5)
                if response.status_code == 200:
                    image_data = response.content
                    image = Image.open(io.BytesIO(image_data))

                    width = self.right_frame.winfo_width()
                    height = self.right_frame.winfo_height()
                    if width > 0 and height > 0:
                        image = image.resize((width, height), Image.Resampling.LANCZOS)

                    photo = ImageTk.PhotoImage(image)
                    self.label.config(image=photo, bg='black')
                    self.label.image = photo
                    self.master.title(f"Просмотр компьютера {self.current_ip} - монитор {self.current_monitor}")
                else:
                    raise Exception("Статус не 200")
            except Exception:
                self.label.config(image='', text='Сервер недоступен', fg='white', bg='black', font=("Arial", 16))
                self.label.image = None
                self.master.title("Компьютер недоступен")
            time.sleep(1)

    def request_password(self):
        pw = simpledialog.askstring("Введите пароль", "Для редактирования введите пароль:", show="*")
        if pw == PASSWORD:
            self.open_editor()
        else:
            messagebox.showerror("Ошибка", "Неверный пароль.")

    def open_editor(self):
        editor = tk.Toplevel(self.master)
        editor.title("Редактор серверов")
        editor.grab_set()
        editor.geometry("500x400")

        table = tk.Frame(editor)
        table.pack(fill=tk.BOTH, expand=True)

        entries = []

        def draw_table():
            for widget in table.winfo_children():
                widget.destroy()
            for i, (name_var, ip_var) in enumerate(entries):
                name_entry = tk.Entry(table, textvariable=name_var)
                ip_entry = tk.Entry(table, textvariable=ip_var)

                name_entry.grid(row=i, column=0, sticky="we", padx=2, pady=2)
                ip_entry.grid(row=i, column=1, sticky="we", padx=2, pady=2)

                del_btn = tk.Button(table, text="Удалить", command=lambda idx=i: delete_row(idx))
                del_btn.grid(row=i, column=2, padx=2, pady=2)

        def delete_row(index):
            if 0 <= index < len(entries):
                entries.pop(index)
                draw_table()

        def add_row():
            entries.append((tk.StringVar(value=""), tk.StringVar(value="")))
            draw_table()

        def is_valid_ip(ip):
            parts = ip.strip().split(".")
            if len(parts) != 4:
                return False
            try:
                return all(0 <= int(part) <= 255 for part in parts)
            except ValueError:
                return False

        def save_and_close():
            updated = []
            for name_var, ip_var in entries:
                name = name_var.get().strip()
                ip = ip_var.get().strip()
                if name and ip:
                    if not is_valid_ip(ip):
                        messagebox.showerror("Ошибка", f"Некорректный IP: {ip}")
                        return
                    updated.append({"name": name, "ip": ip})
            with open(YAML_FILE, "w", encoding="utf-8") as f:
                yaml.dump(updated, f, allow_unicode=True)
            self.load_servers()
            editor.destroy()

        # Заполнение текущими значениями
        for server in self.servers:
            name_var = tk.StringVar(value=server["name"])
            ip_var = tk.StringVar(value=server["ip"])
            entries.append((name_var, ip_var))

        draw_table()

        # Кнопки снизу
        btn_frame = tk.Frame(editor)
        btn_frame.pack(fill=tk.X, pady=10)

        add_btn = tk.Button(btn_frame, text="Добавить строку", command=add_row)
        add_btn.pack(side=tk.LEFT, padx=10)

        save_btn = tk.Button(btn_frame, text="Сохранить", command=save_and_close)
        save_btn.pack(side=tk.RIGHT, padx=10)

    def on_close(self):
        self.running = False
        if self.current_thread:
            self.current_thread.join(timeout=1)
        self.master.destroy()

def main():
    root = tk.Tk()
    root.state('zoomed')  # Разворачивает окно на весь экран (Windows)
    app = ScreenViewerApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()