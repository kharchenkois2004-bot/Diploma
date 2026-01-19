"""
Модуль для воспроизведения записанных действий в Red Alert 2
"""
import os
import sys
import time
import yaml
import h5py
import numpy as np
from datetime import datetime
from pynput import mouse, keyboard
from pynput.mouse import Button, Controller as MouseController
from pynput.keyboard import Controller as KeyboardController, Key, KeyCode
import win32api
import win32gui
import win32con

# Добавляем путь для импорта windows_utils
cwd = os.getcwd()
print(__file__)
sys.path.append(cwd)

try:
    from collector.scripts.windows_utils import find_window_by_title, bring_window_to_front
except ImportError:
    print("Предупреждение: windows_utils не найден, используется упрощенная версия")

class ActionReplayer:
    def __init__(self, config_path=None, session_path=None):
        """
        Инициализация воспроизведения записанной сессии
        
        Args:
            config_path: Путь к файлу конфигурации
            session_path: Путь к файлу сессии (.h5)
        """
        if config_path is None:
            #config_path = os.path.join(cwd, 'collector', 'config', 'capture_config.yaml')
            #config/capture_config.yaml
            config_path = os.path.join(cwd, 'collector', 'config', 'capture_config.yaml')
        
        self.config_path = config_path
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.session_path = session_path
        self.session_data = None
        self.actions = []
        self.frames = []
        self.timestamps = []
        
        # Контроллеры для эмуляции ввода
        self.mouse_controller = MouseController()
        self.keyboard_controller = KeyboardController()
        
        # Состояния нажатых клавиш и кнопок
        self.pressed_keys = set()
        self.pressed_buttons = set()
        
        # Информация об окне
        self.window_info = None
        self.current_monitor = None
        
        # Флаги управления
        self.is_playing = False
        self.is_paused = False
        self.current_action_index = 0
        self.start_time = 0
        self.pause_time = 0
        
        # Скорость воспроизведения
        self.playback_speed = 1.0
        
        # Карта преобразования строк в объекты клавиш
        self.key_map = self._create_key_map()
    
    def _create_key_map(self):
        """Создание карты преобразования строковых ключей в объекты клавиш"""
        key_map = {}
        
        # Специальные клавиши
        special_keys = {
            'alt': Key.alt,
            'alt_l': Key.alt_l,
            'alt_r': Key.alt_r,
            'alt_gr': Key.alt_gr,
            'backspace': Key.backspace,
            'caps_lock': Key.caps_lock,
            'cmd': Key.cmd,
            'cmd_l': Key.cmd_l,
            'cmd_r': Key.cmd_r,
            'ctrl': Key.ctrl,
            'ctrl_l': Key.ctrl_l,
            'ctrl_r': Key.ctrl_r,
            'delete': Key.delete,
            'down': Key.down,
            'end': Key.end,
            'enter': Key.enter,
            'esc': Key.esc,
            'f1': Key.f1,
            'f2': Key.f2,
            'f3': Key.f3,
            'f4': Key.f4,
            'f5': Key.f5,
            'f6': Key.f6,
            'f7': Key.f7,
            'f8': Key.f8,
            'f9': Key.f9,
            'f10': Key.f10,
            'f11': Key.f11,
            'f12': Key.f12,
            'home': Key.home,
            'insert': Key.insert,
            'left': Key.left,
            'menu': Key.menu,
            'num_lock': Key.num_lock,
            'page_down': Key.page_down,
            'page_up': Key.page_up,
            'pause': Key.pause,
            'print_screen': Key.print_screen,
            'right': Key.right,
            'scroll_lock': Key.scroll_lock,
            'shift': Key.shift,
            'shift_l': Key.shift_l,
            'shift_r': Key.shift_r,
            'space': Key.space,
            'tab': Key.tab,
            'up': Key.up,
            'media_play_pause': Key.media_play_pause,
            'media_volume_mute': Key.media_volume_mute,
            'media_volume_down': Key.media_volume_down,
            'media_volume_up': Key.media_volume_up,
            'media_next': Key.media_next,
            'media_previous': Key.media_previous,
        }
        
        # Добавляем специальные клавиши
        key_map.update(special_keys)
        
        # Добавляем буквы и цифры
        for char in 'abcdefghijklmnopqrstuvwxyz':
            key_map[char] = char
            key_map[char.upper()] = char
        
        for digit in '0123456789':
            key_map[digit] = digit
        
        # Символы
        symbols = '`~!@#$%^&*()-_=+[{]}\\|;:\'",<.>/?'
        for symbol in symbols:
            key_map[symbol] = symbol
        
        return key_map
    
    def _str_to_key(self, key_str):
        """Преобразование строки в объект клавиши"""
        if not key_str:
            return None
        
        # Удаляем префикс Key. если есть
        if key_str.startswith('Key.'):
            key_str = key_str[4:]
        
        # Проверяем, есть ли ключ в карте
        if key_str.lower() in self.key_map:
            return self.key_map[key_str.lower()]
        
        # Пробуем создать KeyCode для одиночных символов
        if len(key_str) == 1:
            return KeyCode.from_char(key_str)
        
        # Для комбинаций типа 'ctrl+a'
        if '+' in key_str:
            parts = key_str.split('+')
            keys = []
            for part in parts:
                key = self._str_to_key(part.strip())
                if key:
                    keys.append(key)
            return keys
        
        return None
    
    def _str_to_button(self, button_str):
        """Преобразование строки в объект кнопки мыши"""
        if not button_str:
            return None
        
        button_str = button_str.lower()
        
        if 'lef' in button_str:
            return Button.left
        elif 'rig' in button_str:
            return Button.right
        elif 'middle' in button_str:
            return Button.middle
        elif 'x1' in button_str or 'x2' in button_str:
            # Для дополнительных кнопок мыши
            return None
        
        return None
    
    def load_session(self, session_path=None):
        """Загрузка записанной сессии"""
        if session_path:
            self.session_path = session_path
        
        if not self.session_path or not os.path.exists(self.session_path):
            # Поиск последней сессии
            sessions_dir = os.path.join('data', 'raw', 'sessions')
            if not os.path.exists(sessions_dir):
                print(f"Директория сессий не найдена: {sessions_dir}")
                return False
            
            sessions = [d for d in os.listdir(sessions_dir) 
                       if os.path.isdir(os.path.join(sessions_dir, d))]
            
            if not sessions:
                print("Нет записанных сессий")
                return False
            
            # Сортируем по дате (последние сначала)
            sessions.sort(reverse=True)
            
            for session in sessions:
                h5_path = os.path.join(sessions_dir, session, 'session_data.h5')
                if os.path.exists(h5_path):
                    self.session_path = h5_path
                    print(f"Найдена сессия: {session}")
                    break
        
        if not os.path.exists(self.session_path):
            print(f"Файл сессии не найден: {self.session_path}")
            return False
        
        print(f"Загрузка сессии: {self.session_path}")
        
        try:
            with h5py.File(self.session_path, 'r') as h5f:
                # Загружаем действия
                if 'actions' in h5f:
                    actions_data = h5f['actions'][:]
                    
                    # Конвертируем structured array в список словарей
                    self.actions = []
                    for action in actions_data:
                        action_dict = {
                            'timestamp': float(action['timestamp']),
                            'type': action['type'].decode('utf-8'),
                            'event': action['event'].decode('utf-8'),
                            'button': action['button'].decode('utf-8') if action['button'] else '',
                            'x': int(action['x']) if action['x'] >= 0 else None,
                            'y': int(action['y']) if action['y'] >= 0 else None,
                            'key': action['key'].decode('utf-8') if action['key'] else ''
                        }
                        self.actions.append(action_dict)
                    
                    print(f"Загружено действий: {len(self.actions)}")
                
                # Загружаем кадры (опционально, для визуализации)
                if 'frames' in h5f:
                    self.frames = h5f['frames'][:]
                    self.timestamps = h5f['timestamps'][:]
                    print(f"Загружено кадров: {len(self.frames)}")
                
                # Загружаем метаданные
                if 'monitor_config' in h5f.attrs:
                    monitor_config_str = h5f.attrs['monitor_config']
                    # Парсим строку вида "{'left': 0, 'top': 40, ...}"
                    try:
                        # Удаляем фигурные скобки и разбиваем
                        config_str = monitor_config_str.strip('{}')
                        config_pairs = config_str.split(',')
                        self.recorded_monitor = {}
                        for pair in config_pairs:
                            if ':' in pair:
                                key, value = pair.split(':', 1)
                                key = key.strip().strip("'\"")
                                value = value.strip()
                                if value.isdigit():
                                    self.recorded_monitor[key] = int(value)
                                else:
                                    self.recorded_monitor[key] = value
                        print(f"Записанная область: {self.recorded_monitor}")
                    except Exception as e:
                        print(f"Ошибка парсинга monitor_config: {e}")
                        self.recorded_monitor = None
                
                # Сортируем действия по времени
                self.actions.sort(key=lambda x: x['timestamp'])
                
                # Нормализуем временные метки (делаем первую метку = 0)
                if self.actions:
                    first_timestamp = self.actions[0]['timestamp']
                    for action in self.actions:
                        action['relative_time'] = action['timestamp'] - first_timestamp
                
                return True
                
        except Exception as e:
            print(f"Ошибка загрузки сессии: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def find_game_window(self):
        """Поиск окна игры"""
        window_title = self.config['game']['window_title']
        
        print(f"Поиск окна игры: '{window_title}'")
        
        # Используем windows_utils если доступен
        try:
            from windows_utils import find_window_by_title
            window = find_window_by_title(window_title, partial_match=True)
            if window:
                self.window_info = window
                print(f"Найдено окно: {window['title']}")
                print(f"Координаты: {window['rect']}")
                return True
        except:
            pass
        
        # Альтернативный метод через win32gui
        def enum_windows_callback(hwnd, results):
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd)
                if window_title.lower() in title.lower():
                    rect = win32gui.GetWindowRect(hwnd)
                    results.append({
                        'hwnd': hwnd,
                        'title': title,
                        'rect': rect,
                        'left': rect[0],
                        'top': rect[1],
                        'width': rect[2] - rect[0],
                        'height': rect[3] - rect[1]
                    })
            return True
        
        windows = []
        win32gui.EnumWindows(enum_windows_callback, windows)
        
        if windows:
            # Выбираем первое подходящее окно
            self.window_info = windows[0]
            print(f"Найдено окно: {self.window_info['title']}")
            print(f"Размер: {self.window_info['width']}x{self.window_info['height']}")
            return True
        
        print(f"Окно '{window_title}' не найдено")
        return False
    
    def bring_window_to_front(self):
        """Перевести окно игры на передний план"""
        if not self.window_info:
            return False
        
        try:
            hwnd = self.window_info['hwnd']
            
            # Развернуть если свернуто
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            
            # Активировать окно
            win32gui.SetForegroundWindow(hwnd)
            
            # Дать окну время для активации
            time.sleep(0.5)
            
            print("Окно игры активировано")
            return True
            
        except Exception as e:
            print(f"Ошибка активации окна: {e}")
            return False
    
    def convert_coordinates(self, rel_x, rel_y):
        """
        Преобразование относительных координат в абсолютные
        
        Args:
            rel_x: X координата относительно игрового окна
            rel_y: Y координата относительно игрового окна
        
        Returns:
            tuple: (abs_x, abs_y) абсолютные координаты экрана
        """
        if not self.window_info:
            return rel_x, rel_y
        
        # Если есть записанная область, масштабируем координаты
        if hasattr(self, 'recorded_monitor') and self.recorded_monitor:
            recorded_width = self.recorded_monitor.get('width', self.window_info['width'])
            recorded_height = self.recorded_monitor.get('height', self.window_info['height'])
            
            # Масштабирование координат
            scale_x = self.window_info['width'] / recorded_width
            scale_y = self.window_info['height'] / recorded_height
            
            abs_x = self.window_info['left'] + int(rel_x * scale_x)
            abs_y = self.window_info['top'] + int(rel_y * scale_y)
        else:
            # Простое смещение
            abs_x = self.window_info['left'] + rel_x
            abs_y = self.window_info['top'] + rel_y
        
        # Ограничиваем координаты границами экрана
        abs_x = max(0, min(abs_x, win32api.GetSystemMetrics(0) - 1))
        abs_y = max(0, min(abs_y, win32api.GetSystemMetrics(1) - 1))
        
        return abs_x, abs_y
    
    def execute_mouse_action(self, action):
        """Выполнение действия мыши"""
        try:
            # Преобразуем координаты
            if action['x'] is not None and action['y'] is not None:
                abs_x, abs_y = self.convert_coordinates(action['x'], action['y'])
                
                # Перемещаем мышь
                self.mouse_controller.position = (abs_x, abs_y)
                # Даем время на перемещение
                time.sleep(0.01)
            
            # Обрабатываем нажатие/отпускание кнопки
            button = self._str_to_button(action['button'])
            if button:
                if action['event'] == 'press':
                    self.mouse_controller.press(button)
                    self.pressed_buttons.add(button)
                elif action['event'] == 'release':
                    self.mouse_controller.release(button)
                    if button in self.pressed_buttons:
                        self.pressed_buttons.remove(button)
            
            return True
            
        except Exception as e:
            print(f"Ошибка выполнения действия мыши: {e}")
            return False
    
    def execute_keyboard_action(self, action):
        """Выполнение действия клавиатуры"""
        try:
            key = self._str_to_key(action['key'])
            if not key:
                print(f"Неизвестная клавиша: {action['key']}")
                return False
            
            # Если это список клавиш (комбинация)
            if isinstance(key, list):
                if action['event'] == 'press':
                    for k in key:
                        self.keyboard_controller.press(k)
                        self.pressed_keys.add(k)
                elif action['event'] == 'release':
                    for k in key:
                        self.keyboard_controller.release(k)
                        if k in self.pressed_keys:
                            self.pressed_keys.remove(k)
            else:
                if action['event'] == 'press':
                    self.keyboard_controller.press(key)
                    self.pressed_keys.add(key)
                elif action['event'] == 'release':
                    self.keyboard_controller.release(key)
                    if key in self.pressed_keys:
                        self.pressed_keys.remove(key)
            
            return True
            
        except Exception as e:
            print(f"Ошибка выполнения действия клавиатуры: {e}")
            return False
    
    def release_all_keys(self):
        """Отпустить все нажатые клавиши"""
        for key in list(self.pressed_keys):
            try:
                self.keyboard_controller.release(key)
            except:
                pass
        self.pressed_keys.clear()
    
    def release_all_buttons(self):
        """Отпустить все нажатые кнопки мыши"""
        for button in list(self.pressed_buttons):
            try:
                self.mouse_controller.release(button)
            except:
                pass
        self.pressed_buttons.clear()
    
    def play(self, start_index=0, speed=1.0):
        """
        Воспроизведение записанных действий
        
        Args:
            start_index: Индекс действия, с которого начать
            speed: Скорость воспроизведения (1.0 = нормальная)
        """
        if not self.actions:
            print("Нет действий для воспроизведения")
            return
        
        # Находим окно игры
        if not self.find_game_window():
            print("Не удалось найти окно игры")
            return
        
        # Активируем окно
        self.bring_window_to_front()
        
        # Сбрасываем состояние
        self.release_all_keys()
        self.release_all_buttons()
        
        # Настройки воспроизведения
        self.playback_speed = speed
        self.current_action_index = start_index
        self.is_playing = True
        self.is_paused = False
        
        # Вычисляем относительное время
        if start_index > 0 and start_index < len(self.actions):
            start_time = self.actions[start_index]['timestamp']
            for action in self.actions[start_index:]:
                action['playback_time'] = (action['timestamp'] - start_time) / speed
        else:
            start_time = self.actions[0]['timestamp']
            for action in self.actions:
                action['playback_time'] = (action['timestamp'] - start_time) / speed
        
        print(f"Начало воспроизведения с действия {start_index}")
        print(f"Всего действий: {len(self.actions)}")
        print(f"Скорость: {speed}x")
        print("Нажмите ESC для остановки, ПРОБЕЛ для паузы")
        
        # Воспроизведение
        last_time = time.time()
        next_action_time = 0 if start_index == 0 else self.actions[start_index]['playback_time']
        
        # Слушатель для управления воспроизведением
        def on_press(key):
            try:
                if key == keyboard.Key.esc:
                    self.is_playing = False
                    return False
                elif key == keyboard.Key.space:
                    self.is_paused = not self.is_paused
                    if self.is_paused:
                        print("Пауза")
                    else:
                        print("Продолжение")
            except:
                pass
        
        # Запускаем слушатель в отдельном потоке
        listener = keyboard.Listener(on_press=on_press)
        listener.start()
        
        try:
            while self.is_playing and self.current_action_index < len(self.actions):
                if self.is_paused:
                    time.sleep(0.1)
                    continue
                
                current_time = time.time() - last_time
                
                # Проверяем, пора ли выполнить следующее действие
                if current_time >= next_action_time:
                    action = self.actions[self.current_action_index]
                    
                    # Выполняем действие
                    if action['type'] == 'mouse':
                        self.execute_mouse_action(action)
                    elif action['type'] == 'keyboard':
                        self.execute_keyboard_action(action)
                    
                    # Переходим к следующему действию
                    self.current_action_index += 1
                    
                    # Обновляем время следующего действия
                    if self.current_action_index < len(self.actions):
                        next_action_time = self.actions[self.current_action_index]['playback_time']
                    
                    # Выводим прогресс
                    if self.current_action_index % 50 == 0:
                        progress = (self.current_action_index / len(self.actions)) * 100
                        print(f"Прогресс: {progress:.1f}% ({self.current_action_index}/{len(self.actions)})")
                
                # Небольшая задержка для снижения нагрузки на CPU
                time.sleep(0.001)
                
        except KeyboardInterrupt:
            print("\nВоспроизведение прервано пользователем")
        except Exception as e:
            print(f"Ошибка во время воспроизведения: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            # Очистка
            self.is_playing = False
            listener.stop()
            
            # Отпускаем все клавиши и кнопки
            self.release_all_keys()
            self.release_all_buttons()
            
            print(f"\nВоспроизведение завершено")
            print(f"Выполнено действий: {self.current_action_index - start_index}")
    
    def preview_actions(self, num_actions=20):
        """Предпросмотр действий"""
        if not self.actions:
            print("Нет действий для предпросмотра")
            return
        
        print(f"Предпросмотр первых {min(num_actions, len(self.actions))} действий:")
        print("-" * 80)
        
        for i, action in enumerate(self.actions[:num_actions]):
            if action['type'] == 'mouse':
                print(f"{i:4d}. [{action['timestamp']:.3f}] Мышь: {action['event']} {action['button']} "
                      f"в ({action['x']}, {action['y']})")
            else:
                print(f"{i:4d}. [{action['timestamp']:.3f}] Клавиатура: {action['event']} '{action['key']}'")
        
        print("-" * 80)
        print(f"Всего действий: {len(self.actions)}")
    
    def analyze_actions(self):
        """Анализ действий"""
        if not self.actions:
            print("Нет действий для анализа")
            return
        
        print("=== Анализ действий ===")
        
        # Группировка по типу
        mouse_actions = [a for a in self.actions if a['type'] == 'mouse']
        keyboard_actions = [a for a in self.actions if a['type'] == 'keyboard']
        
        print(f"Всего действий: {len(self.actions)}")
        print(f"Действий мыши: {len(mouse_actions)} ({len(mouse_actions)/len(self.actions)*100:.1f}%)")
        print(f"Действий клавиатуры: {len(keyboard_actions)} ({len(keyboard_actions)/len(self.actions)*100:.1f}%)")
        
        # Анализ мыши
        if mouse_actions:
            clicks = sum(1 for a in mouse_actions if a['event'] == 'press')
            releases = sum(1 for a in mouse_actions if a['event'] == 'release')
            print(f"\nМышь:")
            print(f"  Нажатий: {clicks}")
            print(f"  Отпусканий: {releases}")
            
            # Типы кнопок
            buttons = {}
            for action in mouse_actions:
                if action['button']:
                    buttons[action['button']] = buttons.get(action['button'], 0) + 1
            
            if buttons:
                print(f"  Кнопки:")
                for button, count in buttons.items():
                    print(f"    {button}: {count}")
        
        # Анализ клавиатуры
        if keyboard_actions:
            presses = sum(1 for a in keyboard_actions if a['event'] == 'press')
            releases = sum(1 for a in keyboard_actions if a['event'] == 'release')
            print(f"\nКлавиатура:")
            print(f"  Нажатий: {presses}")
            print(f"  Отпусканий: {releases}")
            
            # Самые частые клавиши
            from collections import Counter
            keys = [a['key'] for a in keyboard_actions if a['key']]
            key_counter = Counter(keys)
            
            print(f"  Топ-10 клавиш:")
            for key, count in key_counter.most_common(10):
                print(f"    '{key}': {count}")
        
        # Временной анализ
        if len(self.actions) > 1:
            duration = self.actions[-1]['timestamp'] - self.actions[0]['timestamp']
            print(f"\nВременные характеристики:")
            print(f"  Длительность сессии: {duration:.2f} секунд")
            print(f"  Средняя частота действий: {len(self.actions)/duration:.1f} д/сек")
            
            # Плотность действий
            intervals = []
            for i in range(1, len(self.actions)):
                interval = self.actions[i]['timestamp'] - self.actions[i-1]['timestamp']
                intervals.append(interval)
            
            if intervals:
                print(f"  Средний интервал: {sum(intervals)/len(intervals):.3f} сек")
                print(f"  Минимальный интервал: {min(intervals):.3f} сек")
                print(f"  Максимальный интервал: {max(intervals):.3f} сек")

def list_sessions():
    """Список доступных сессий"""
    sessions_dir = os.path.join('data', 'raw', 'sessions')
    
    if not os.path.exists(sessions_dir):
        print(f"Директория сессий не найдена: {sessions_dir}")
        return []
    
    sessions = []
    for session_name in os.listdir(sessions_dir):
        session_path = os.path.join(sessions_dir, session_name)
        h5_path = os.path.join(session_path, 'session_data.h5')
        
        if os.path.isdir(session_path) and os.path.exists(h5_path):
            # Получаем информацию о сессии
            try:
                with h5py.File(h5_path, 'r') as h5f:
                    num_actions = h5f.attrs.get('num_actions', 0)
                    num_frames = h5f.attrs.get('num_frames', 0)
                    duration = h5f.attrs.get('duration_seconds', 0)
                    
                sessions.append({
                    'name': session_name,
                    'path': h5_path,
                    'actions': num_actions,
                    'frames': num_frames,
                    'duration': duration
                })
            except:
                sessions.append({
                    'name': session_name,
                    'path': h5_path,
                    'actions': 'N/A',
                    'frames': 'N/A',
                    'duration': 'N/A'
                })
    
    return sorted(sessions, key=lambda x: x['name'], reverse=True)

def main():
    """Основная функция"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Воспроизведение записанных действий Red Alert 2')
    parser.add_argument('--session', '-s', help='Путь к файлу сессии (.h5)')
    parser.add_argument('--list', '-l', action='store_true', help='Список доступных сессий')
    parser.add_argument('--preview', '-p', action='store_true', help='Предпросмотр действий')
    parser.add_argument('--analyze', '-a', action='store_true', help='Анализ действий')
    parser.add_argument('--speed', type=float, default=1.0, help='Скорость воспроизведения')
    parser.add_argument('--start', type=int, default=0, help='Начать с указанного действия')
    
    args = parser.parse_args()
    
    # Показать список сессий
    if args.list:
        sessions = list_sessions()
        
        if not sessions:
            print("Нет доступных сессий")
            return
        
        print("Доступные сессии:")
        print("-" * 100)
        print(f"{'Дата/Время':<20} {'Действий':<10} {'Кадров':<10} {'Длительность':<12} {'Путь':<50}")
        print("-" * 100)
        
        for session in sessions:
            duration_str = f"{session['duration']:.1f}s" if isinstance(session['duration'], (int, float)) else session['duration']
            print(f"{session['name']:<20} {session['actions']:<10} {session['frames']:<10} "
                  f"{duration_str:<12} {session['path'][:50]:<50}")
        
        return
    
    # Создаем экземпляр воспроизведения
    replayer = ActionReplayer()
    
    # Загружаем сессию
    if not replayer.load_session(args.session):
        return
    
    # Анализ действий
    if args.analyze:
        replayer.analyze_actions()
        return
    
    # Предпросмотр действий
    if args.preview:
        replayer.preview_actions()
        return
    
    # Воспроизведение
    print("\nПодготовка к воспроизведению...")
    print("Убедитесь, что Red Alert 2 запущен и находится в активном окне.")
    print("Воспроизведение начнется через 5 секунд.")
    print("Нажмите ESC для остановки, ПРОБЕЛ для паузы.")
    
    for i in range(5, 0, -1):
        print(f"{i}...")
        time.sleep(1)
    
    replayer.play(start_index=args.start, speed=args.speed)

if __name__ == "__main__":
    main()