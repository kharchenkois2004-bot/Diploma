import sys
import os
import time
import threading
import subprocess
from datetime import datetime
import yaml
import mss
import cv2
import numpy as np
from pynput import mouse, keyboard
import h5py
import win32gui  # Для Windows API
import win32ui
import win32con

cwd = os.getcwd()
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
#ys.path.append(os.path.dirname(os.path.abspath(__file__)))

#default_config_path = '/config/capture_config.yaml'
default_config_path = os.path.join(cwd, 'collector', 'config', 'capture_config.yaml')

class DataCollector:
    def __init__(self, config_path=default_config_path):
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)

        self.running = False
        self.frames = []
        self.actions = []
        self.timestamps = []
        self.game_window = None

        # Инициализация MSS для быстрого захвата экрана
        self.sct = mss.mss()
        
        # Настройка области захвата
        self.monitor = {
            "top": self.config['capture']['screen_region']['top'],
            "left": self.config['capture']['screen_region']['left'],
            "width": self.config['capture']['screen_region']['width'],
            "height": self.config['capture']['screen_region']['height']
        }
        

        
        # Создание папки для сессии
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = os.path.join('data', 'raw', 'sessions', self.session_id)
        os.makedirs(self.session_dir, exist_ok=True)

    def find_game_window(self):
        """Найти окно игры одним из методов (с приоритетами)"""
        
        print("\n=== Поиск окна игры ===")
        
        # Метод 1: По названию окна из конфига (самый надежный)
        window_title = self.config['game']['window_title']
        hwnd = win32gui.FindWindow(None, window_title)
        
        if hwnd:
            print(f"Найдено окно по названию: '{window_title}'")
            rect = win32gui.GetWindowRect(hwnd)
            return {
                'hwnd': hwnd,
                'method': 'window_title',
                'rect': rect,
                'left': rect[0],
                'top': rect[1],
                'right': rect[2],
                'bottom': rect[3],
                'width': rect[2] - rect[0],
                'height': rect[3] - rect[1]
            }
        
        # Метод 2: По процессу из конфига
        process_name = self.config['game']['process_name']
        try:
            # Ищем PID процесса
            result = subprocess.run(
                ['tasklist', '/FI', f'IMAGENAME eq {process_name}', '/FO', 'CSV', '/NH'],
                capture_output=True,
                text=True,
                encoding='cp866'
            )
            
            if process_name in result.stdout:
                # Получаем список всех окон и ищем принадлежащие процессу
                def enum_windows_callback(hwnd, windows):
                    if win32gui.IsWindowVisible(hwnd):
                        window_title = win32gui.GetWindowText(hwnd)
                        # Проверяем, что окно не пустое и не системное
                        if window_title and len(window_title) > 3:
                            # Проверяем класс окна (может быть "WINDOWSCLIENT" для RA2)
                            class_name = win32gui.GetClassName(hwnd)
                            if 'WINDOWSCLIENT' in class_name.upper() or 'GAME' in class_name.upper():
                                rect = win32gui.GetWindowRect(hwnd)
                                windows.append({
                                    'hwnd': hwnd,
                                    'title': window_title,
                                    'class': class_name,
                                    'rect': rect,
                                    'width': rect[2] - rect[0],
                                    'height': rect[3] - rect[1]
                                })
                    return True
                
                windows = []
                win32gui.EnumWindows(enum_windows_callback, windows)
                
                # Выбираем окно с подходящими размерами (игровые окна обычно > 800x600)
                game_windows = [w for w in windows if w['width'] > 800 and w['height'] > 600]
                
                if game_windows:
                    # Берем самое большое окно
                    game_windows.sort(key=lambda w: w['width'] * w['height'], reverse=True)
                    game_window = game_windows[0]
                    print(f"Найдено окно по процессу: {process_name}")
                    print(f"  Название: {game_window['title']}")
                    print(f"  Размер: {game_window['width']}x{game_window['height']}")
                    
                    return {
                        'hwnd': game_window['hwnd'],
                        'method': 'process_name',
                        'rect': game_window['rect'],
                        'left': game_window['rect'][0],
                        'top': game_window['rect'][1],
                        'right': game_window['rect'][2],
                        'bottom': game_window['rect'][3],
                        'width': game_window['width'],
                        'height': game_window['height']
                    }
        except Exception as e:
            print(f"Ошибка поиска по процессу: {e}")
        
        # Метод 3: Автоматическое определение по содержимому (контурный анализ)
        print("Поиск окна игры по содержимому экрана...")
        screenshot = np.array(self.sct.grab(self.sct.monitors[1]))
        
        # Конвертация в grayscale
        gray = cv2.cvtColor(screenshot, cv2.COLOR_BGRA2GRAY)
        
        # Бинаризация для выделения контуров
        _, thresh = cv2.threshold(gray, 50, 255, cv2.THRESH_BINARY)
        
        # Поиск контуров
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Фильтрация контуров по размеру и форме
        candidates = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            area = w * h
            aspect_ratio = w / h if h > 0 else 0
            
            # Критерии для игрового окна
            min_area = 800 * 600
            max_area = 1920 * 1080
            min_aspect = 1.2  # Минимальное соотношение 4:3 = 1.33
            max_aspect = 2.0  # Максимальное соотношение 16:9 = 1.78
            
            if (min_area < area < max_area and 
                min_aspect < aspect_ratio < max_aspect and
                w > 600 and h > 400):
                
                # Дополнительная проверка: ищем характерные для игры цвета
                roi = screenshot[y:y+h, x:x+w]
                hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
                
                # Проверяем наличие характерных цветов RA2 (зеленый травы, синий неба)
                green_mask = cv2.inRange(hsv, (40, 40, 40), (80, 255, 255))
                blue_mask = cv2.inRange(hsv, (100, 40, 40), (140, 255, 255))
                
                green_pixels = np.sum(green_mask > 0)
                blue_pixels = np.sum(blue_mask > 0)
                total_pixels = w * h
                
                green_ratio = green_pixels / total_pixels
                blue_ratio = blue_pixels / total_pixels
                
                # RA2 обычно имеет много зеленого (трава) и синего (вода/небо)
                if green_ratio > 0.1 or blue_ratio > 0.05:
                    candidates.append({
                        'x': x, 'y': y, 'width': w, 'height': h,
                        'area': area, 'aspect_ratio': aspect_ratio,
                        'green_ratio': green_ratio,
                        'blue_ratio': blue_ratio,
                        'score': area * (green_ratio + blue_ratio)
                    })
        
        if candidates:
            # Выбираем лучшего кандидата
            candidates.sort(key=lambda c: c['score'], reverse=True)
            best = candidates[0]
            
            print(f"Найдено окно по анализу содержимого:")
            print(f"  Координаты: ({best['x']}, {best['y']})")
            print(f"  Размер: {best['width']}x{best['height']}")
            print(f"  Соотношение зеленого: {best['green_ratio']:.2%}")
            print(f"  Соотношение синего: {best['blue_ratio']:.2%}")
            
            return {
                'hwnd': None,
                'method': 'content_analysis',
                'rect': (best['x'], best['y'], best['x'] + best['width'], best['y'] + best['height']),
                'left': best['x'],
                'top': best['y'],
                'right': best['x'] + best['width'],
                'bottom': best['y'] + best['height'],
                'width': best['width'],
                'height': best['height']
            }
        
        # Метод 4: Ручной выбор
        print("\nНе удалось автоматически определить окно игры.")
        print("Пожалуйста, выберите окно вручную.")
        
        # Показываем скриншот с инструкциями
        cv2.namedWindow('Выбор окна игры', cv2.WINDOW_NORMAL)
        cv2.resizeWindow('Выбор окна игры', 800, 600)
        
        instructions = screenshot.copy()
        cv2.putText(instructions, "Нажмите 's' чтобы сделать скриншот и выбрать область", 
                   (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.putText(instructions, "Или нажмите 'm' чтобы ввести координаты вручную", 
                   (50, 100), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.putText(instructions, "F12 - отмена", 
                   (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        
        cv2.imshow('Выбор окна игры', instructions)
        
        while True:
            key = cv2.waitKey(0) & 0xFF
            
            if key == ord('f12'):  # F12
                cv2.destroyAllWindows()
                print("Отмена. Выход из программы.")
                exit(1)
            elif key == ord('s'):
                cv2.destroyAllWindows()
                return self.select_region_manually(screenshot)
            elif key == ord('m'):
                cv2.destroyAllWindows()
                return self.enter_coordinates_manually()
    
    def select_region_manually(self, screenshot):
        """Позволить пользователю выбрать область вручную"""
        
        print("\nВыберите область игры мышью:")
        print("1. Нажмите и удерживайте левую кнопку мыши")
        print("2. Перетащите для выделения области")
        print("3. Отпустите для выбора")
        print("4. Нажмите Enter для подтверждения или F12 для отмены")
        
        roi = cv2.selectROI("Выбор области игры", screenshot, showCrosshair=True)
        cv2.destroyAllWindows()
        
        if roi[2] == 0 or roi[3] == 0:  # Если область не выбрана
            print("Область не выбрана. Выход.")
            exit(1)
        
        x, y, w, h = roi
        
        print(f"Выбрана область: x={x}, y={y}, width={w}, height={h}")
        
        return {
            'hwnd': None,
            'method': 'manual_selection',
            'rect': (x, y, x + w, y + h),
            'left': x,
            'top': y,
            'right': x + w,
            'bottom': y + h,
            'width': w,
            'height': h
        }
    
    def enter_coordinates_manually(self):
        """Ручной ввод координат"""
        
        print("\nВведите координаты окна игры вручную:")
        
        try:
            left = int(input("Левый край (X): "))
            top = int(input("Верхний край (Y): "))
            width = int(input("Ширина: "))
            height = int(input("Высота: "))
            
            return {
                'hwnd': None,
                'method': 'manual_input',
                'rect': (left, top, left + width, top + height),
                'left': left,
                'top': top,
                'right': left + width,
                'bottom': top + height,
                'width': width,
                'height': height
            }
        except ValueError:
            print("Ошибка: введите целые числа")
            return self.enter_coordinates_manually()
    
    def verify_window(self, window_info):
        """Проверить, что окно правильно определено"""
        
        print(f"\n=== Проверка окна ===")
        print(f"Метод определения: {window_info['method']}")
        print(f"Координаты: ({window_info['left']}, {window_info['top']})")
        print(f"Размер: {window_info['width']}x{window_info['height']}")
        
        # Делаем тестовый скриншот
        try:
            temp_sct = mss.mss()
            screenshot = np.array(temp_sct.grab({
                'left': window_info['left'],
                'top': window_info['top'],
                'width': window_info['width'],
                'height': window_info['height']
            }))
            
            # Конвертируем в BGR для отображения
            screenshot_bgr = cv2.cvtColor(screenshot, cv2.COLOR_BGRA2BGR)
            
            # Показываем скриншот для подтверждения
            cv2.namedWindow('Проверка области захвата', cv2.WINDOW_NORMAL)
            cv2.resizeWindow('Проверка области захвата', 
                           min(800, window_info['width']), 
                           min(600, window_info['height']))
            
            # Добавляем текст с информацией
            info_text = f"Размер: {window_info['width']}x{window_info['height']}"
            cv2.putText(screenshot_bgr, info_text, (10, 30), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            cv2.putText(screenshot_bgr, "Это окно игры? (y/n)", (10, 70), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            
            cv2.imshow('Проверка области захвата', screenshot_bgr)
            
            print("\nНажмите 'y' если область правильная, 'n' если нет")
            
            while True:
                key = cv2.waitKey(0) & 0xFF
                cv2.destroyAllWindows()
                
                if key == ord('y'):
                    print("Область подтверждена.")
                    return True
                elif key == ord('n'):
                    print("Область отклонена.")
                    return False
                else:
                    print("Нажмите 'y' или 'n'")
        
        except Exception as e:
            print(f"Ошибка при проверке окна: {e}")
            return False
    
    
    def start_game(self):
        """Запуск игры в нужном режиме"""
        # Для начала можно запускать вручную
        # В будущем можно автоматизировать через subprocess
        print("Пожалуйста, запустите Red Alert 2 вручную")
        print(f"Установите разрешение: {self.monitor['width']}x{self.monitor['height']}")
        print("Запустите карту: training_map.mpr")
        input("Нажмите Enter когда игра будет готова...")
    
    def calibrate(self):
        '''
        """Калибровка - определение игрового окна"""
        print("Калибровка...")
        
        # Сохраняем скриншот для ручной проверки
        screenshot = np.array(self.sct.grab(self.sct.monitors[0]))
        
        # Автоматическое определение игрового окна (простой метод)
        gray = cv2.cvtColor(screenshot, cv2.COLOR_BGRA2GRAY)
        edges = cv2.Canny(gray, 100, 200)
        
        # Находим контуры
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Ищем большой прямоугольник (игровое окно)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w > 800 and h > 600:  # Минимальный размер окна игры
                self.monitor = {"top": y, "left": x, "width": w, "height": h}
                print(f"Найдено игровое окно: {x}, {y}, {w}, {h}")
                break
        
        # Сохраняем калибровочный снимок
        cv2.imwrite(os.path.join(self.session_dir, 'calibration.png'), screenshot)
        
        # Сохраняем конфигурацию монитора
        with open(os.path.join(self.session_dir, 'monitor_config.yaml'), 'w') as f:
            yaml.dump(self.monitor, f)
        '''

        """Калибровка и определение окна игры"""
        
        print("\n=== Калибровка ===")
        
        # Проверяем, есть ли сохраненная конфигурация
        config_file = os.path.join('data', 'raw', 'sessions', 'window_config.yaml')
        
        if os.path.exists(config_file):
            with open(config_file, 'r') as f:
                saved_config = yaml.full_load(f)
            
            print("Найдена сохраненная конфигурация окна.")
            print(f"Метод: {saved_config.get('method', 'unknown')}")
            print(f"Размер: {saved_config.get('width', '?')}x{saved_config.get('height', '?')}")
            
            use_saved = input("Использовать сохраненную конфигурацию? (y/n): ").lower().strip()
            
            if use_saved == 'y':
                print("Используем сохраненную конфигурацию...")
                return saved_config
        
        # Если нет сохраненной или пользователь отказался, ищем окно
        max_attempts = 3
        for attempt in range(max_attempts):
            print(f"\nПопытка {attempt + 1} из {max_attempts}")
            
            window_info = self.find_game_window()
            
            if window_info and self.verify_window(window_info):
                # Сохраняем конфигурацию для будущего использования
                with open(config_file, 'w') as f:
                    yaml.dump(window_info, f, default_flow_style=False)
                
                print(f"Конфигурация сохранена в {config_file}")
                return window_info
            
            print(f"\nПопытка {attempt + 1} не удалась.")
            
            if attempt < max_attempts - 1:
                retry = input("Повторить поиск окна? (y/n): ").lower().strip()
                if retry != 'y':
                    break
        
        print("\nНе удалось определить окно игры.")
        print("Пожалуйста, проверьте что:")
        print("1. Игра запущена и видна на экране")
        print("2. Игра не в полноэкранном режиме (используйте оконный режим)")
        print("3. Разрешение игры установлено (рекомендуется 1024x768)")
        
        exit(1)
    
    
    def capture_screen(self, sct_instance=None):
        '''
        """Захват одного кадра с экрана"""
        try:
            # Захват области окна игры
            sct_img = self.sct.grab({
                'left': self.monitor['left'],
                'top': self.monitor['top'],
                'width': self.monitor['width'],
                'height': self.monitor['height']
            })
            
            # Конвертация в numpy array
            frame = np.array(sct_img)
            
            # Конвертация BGRA в BGR
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            
            # Уменьшение размера для экономии места (опционально)
            if self.config['capture'].get('preprocessing', {}).get('resize', False):
                target_width = self.config['capture']['preprocessing'].get('target_width', 512)
                target_height = self.config['capture']['preprocessing'].get('target_height', 384)
                frame = cv2.resize(frame, (target_width, target_height))
            
            return frame
        except Exception as e:
            print(f"Ошибка захвата экрана: {e}")
            return None
        '''
        """Захват одного кадра с экрана"""
        try:
            if sct_instance is None:
                sct_instance = mss.mss()
            
            # Захват области окна игры
            sct_img = sct_instance.grab(self.monitor)
            
            # Конвертация в numpy array
            frame = np.array(sct_img)
            
            # Конвертация BGRA в BGR
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            
            # Уменьшение размера для экономии места (опционально)
            if self.config['capture'].get('preprocessing', {}).get('resize', False):
                target_width = self.config['capture']['preprocessing'].get('target_width', 512)
                target_height = self.config['capture']['preprocessing'].get('target_height', 384)
                frame = cv2.resize(frame, (target_width, target_height))
            
            return frame
        except Exception as e:
            print(f"Ошибка захвата экрана: {e}")
            return None

    
    def on_mouse_event(self, x, y, button, pressed):
        """Обработчик событий мыши"""
        if not self.running:
            return
        
        # Преобразуем абсолютные координаты в относительные
        rel_x = x - self.monitor['left']
        rel_y = y - self.monitor['top']
        
        action = {
            'timestamp': time.time(),
            'type': 'mouse',
            'event': 'press' if pressed else 'release',
            'button': str(button),
            'x': max(0, min(rel_x, self.monitor['width'] - 1)),
            'y': max(0, min(rel_y, self.monitor['height'] - 1))
        }
        
        self.actions.append(action)
    
    def on_keyboard_event(self, key, pressed):
        """Обработчик событий клавиатуры"""
        if not self.running:
            return
        
        try:
            key_char = key.char
        except AttributeError:
            key_char = str(key)
        
        action = {
            'timestamp': time.time(),
            'type': 'keyboard',
            'event': 'press' if pressed else 'release',
            'key': key_char
        }
        
        self.actions.append(action)
    
    def capture_thread(self):
        '''
        """Поток захвата видео"""
        print("Запуск захвата видео...")
        
        frame_count = 0
        target_fps = self.config['capture']['fps']
        frame_interval = 1.0 / target_fps
        
        last_capture_time = time.time()
        
        while self.running:
            current_time = time.time()
            
            if current_time - last_capture_time >= frame_interval:
                frame = self.capture_screen()
                if frame is not None:
                    self.frames.append(frame)
                    self.timestamps.append(current_time)
                    frame_count += 1
                    
                    if frame_count % 100 == 0:
                        print(f"Захвачено кадров: {frame_count}")
                    
                    last_capture_time = current_time
            
            # Небольшая пауза для снижения нагрузки на CPU
            time.sleep(0.001)
        '''
        """Поток захвата видео"""
        print("Запуск захвата видео...")
        
        # Создаем собственный экземпляр mss для этого потока
        thread_sct = mss.mss()
        
        frame_count = 0
        target_fps = self.config['capture']['fps']
        frame_interval = 1.0 / target_fps
        
        last_capture_time = time.time()
        
        while self.running:
            current_time = time.time()
            
            if current_time - last_capture_time >= frame_interval:
                # Используем thread_sct для захвата
                frame = self.capture_screen(thread_sct)
                if frame is not None:
                    self.frames.append(frame)
                    self.timestamps.append(current_time)
                    frame_count += 1
                    
                    if frame_count % 100 == 0:
                        print(f"Захвачено кадров: {frame_count}")
                    
                    last_capture_time = current_time
            
            # Небольшая пауза для снижения нагрузки на CPU
            time.sleep(0.001)

    
    def save_session(self):
        """Сохранение сессии в файл"""
        print("Сохранение сессии...")
        
        # Конвертация в numpy arrays
        frames_array = np.array(self.frames)
        timestamps_array = np.array(self.timestamps)
        
        # Подготовка данных действий
        action_data = []
        for action in self.actions:
            action_data.append((
                action['timestamp'],
                action['type'].encode('utf-8'),
                action['event'].encode('utf-8'),
                str(action.get('button', '')).encode('utf-8'),
                action.get('x', -1),
                action.get('y', -1),
                str(action.get('key', '')).encode('utf-8')
            ))
        
        # Структурированный dtype для HDF5
        action_dtype = np.dtype([
            ('timestamp', 'f8'),
            ('type', 'S10'),
            ('event', 'S10'),
            ('button', 'S10'),
            ('x', 'i4'),
            ('y', 'i4'),
            ('key', 'S20')
        ])
        
        actions_array = np.array(action_data, dtype=action_dtype)
        
        # Сохранение в HDF5
        h5_path = os.path.join(self.session_dir, 'session_data.h5')
        with h5py.File(h5_path, 'w') as h5f:
            # Сохраняем кадры
            h5f.create_dataset('frames', data=frames_array, compression='gzip')
            h5f.create_dataset('timestamps', data=timestamps_array, compression='gzip')
            
            # Сохраняем действия
            h5f.create_dataset('actions', data=actions_array, compression='gzip')
            
            # Сохраняем метаданные
            h5f.attrs['session_id'] = self.session_id
            h5f.attrs['num_frames'] = len(frames_array)
            h5f.attrs['num_actions'] = len(actions_array)
            h5f.attrs['duration_seconds'] = timestamps_array[-1] - timestamps_array[0] if len(timestamps_array) > 0 else 0
            h5f.attrs['monitor_config'] = str(self.monitor)
        
        print(f"Сессия сохранена: {h5_path}")
        print(f"Кадров: {len(frames_array)}, Действий: {len(actions_array)}")
    
    def run(self):
        """Основной цикл сбора данных"""
        print("=== Data Collector for Red Alert 2 ===")
        
        # Шаг 1: Запуск игры (ручной)
        print("\nПожалуйста, запустите Red Alert 2 вручную")
        print("Рекомендуемые настройки:")
        print("  - Оконный режим")
        print("  - Разрешение: 1024x768")
        print("  - Карта: training_map.mpr")
        input("Нажмите Enter когда игра будет готова...")
        
        # Шаг 2: Калибровка окна
        window_info = self.calibrate()
        
        # Сохраняем информацию об окне
        self.game_window = window_info
        
        # Настраиваем монитор для захвата
        self.monitor = {
            'left': window_info['left'],
            'top': window_info['top'],
            'width': window_info['width'],
            'height': window_info['height']
        }
        
        print(f"\nОбласть захвата установлена:")
        print(f"  Координаты: ({self.monitor['left']}, {self.monitor['top']})")
        print(f"  Размер: {self.monitor['width']}x{self.monitor['height']}")
        
        # Шаг 3: Сделаем тестовый скриншот для подтверждения
        test_frame = self.capture_screen()
        if test_frame is not None:
            cv2.imwrite(os.path.join(self.session_dir, 'test_capture.png'), test_frame)
            print(f"Тестовый скриншот сохранен: {self.session_dir}/test_capture.png")


        """Основной цикл сбора данных"""
        print("=== Data Collector for Red Alert 2 ===")
        
        # Шаг 3: Инициализация слушателей ввода
        mouse_listener = mouse.Listener(
            on_move=None,  # Можно включить, но будет много данных
            on_click=self.on_mouse_event,
            on_scroll=None
        )
        
        keyboard_listener = keyboard.Listener(
            on_press=lambda key: self.on_keyboard_event(key, True),
            on_release=lambda key: self.on_keyboard_event(key, False)
        )
        
        # Шаг 4: Начало записи
        print("\nЗапись начнется через 5 секунд...")
        print("Играйте как обычно. Для остановки нажмите F12")
        time.sleep(5)
        
        # Запуск слушателей
        mouse_listener.start()
        keyboard_listener.start()
        
        # Запуск захвата видео
        self.running = True
        capture_thread = threading.Thread(target=self.capture_thread)
        capture_thread.start()
        
        # Ожидание остановки
        print("\nЗапись началась. Играйте...")
        
        # Простой способ остановки - через клавиатуру
        with keyboard.Listener(on_press=self.on_stop_key) as stop_listener:
            stop_listener.join()
        
        # Остановка
        self.running = False
        capture_thread.join(timeout=2)
        
        mouse_listener.stop()
        keyboard_listener.stop()
        
        # Сохранение данных
        self.save_session()
        
        print("Сбор данных завершен!")

    
    def on_stop_key(self, key):
        """Обработчик клавиши остановки"""
        try:
            if key == keyboard.Key.f12:
                print("\nОстановка записи...")
                self.running = False
                return False  # Остановить слушатель
        except:
            pass
if __name__ == "__main__":
    collector = DataCollector()
    collector.run()