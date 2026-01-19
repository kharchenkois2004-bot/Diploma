# window_utils.py
import win32gui
import win32con
import subprocess
import psutil

def get_all_windows():
    """Получить список всех видимых окон"""
    windows = []
    
    def enum_windows_callback(hwnd, window_list):
        if win32gui.IsWindowVisible(hwnd):
            window_text = win32gui.GetWindowText(hwnd)
            if window_text:  # Пропускаем окна без заголовка
                class_name = win32gui.GetClassName(hwnd)
                rect = win32gui.GetWindowRect(hwnd)
                window_list.append({
                    'hwnd': hwnd,
                    'title': window_text,
                    'class': class_name,
                    'rect': rect,
                    'width': rect[2] - rect[0],
                    'height': rect[3] - rect[1]
                })
        return True
    
    win32gui.EnumWindows(enum_windows_callback, windows)
    return windows

def find_window_by_title(title, partial_match=False):
    """Найти окно по заголовку"""
    windows = get_all_windows()
    
    for window in windows:
        if partial_match:
            if title.lower() in window['title'].lower():
                return window
        else:
            if window['title'] == title:
                return window
    
    return None

def find_window_by_process(process_name):
    """Найти окна, принадлежащие процессу"""
    windows = []
    
    # Получаем PID процесса
    for proc in psutil.process_iter(['pid', 'name']):
        if proc.info['name'] and process_name.lower() in proc.info['name'].lower():
            pid = proc.info['pid']
            
            # Находим окна с этим PID
            def enum_windows_by_pid(hwnd, results):
                if win32gui.IsWindowVisible(hwnd):
                    _, found_pid = win32gui.GetWindowThreadProcessId(hwnd)
                    if found_pid == pid:
                        window_text = win32gui.GetWindowText(hwnd)
                        if window_text:
                            rect = win32gui.GetWindowRect(hwnd)
                            results.append({
                                'hwnd': hwnd,
                                'title': window_text,
                                'pid': pid,
                                'rect': rect,
                                'width': rect[2] - rect[0],
                                'height': rect[3] - rect[1]
                            })
                return True
            
            win32gui.EnumWindows(enum_windows_by_pid, windows)
    
    return windows


def bring_window_to_front(hwnd):
    """Перевести окно на передний план"""
    try:
        # Развернуть если свернуто
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        
        # Перевести на передний план
        win32gui.SetForegroundWindow(hwnd)
        return True
    except:
        return False


def get_window_region(hwnd):
    """Получить координаты и размеры окна"""
    rect = win32gui.GetWindowRect(hwnd)
    return {
        'left': rect[0],
        'top': rect[1],
        'right': rect[2],
        'bottom': rect[3],
        'width': rect[2] - rect[0],
        'height': rect[3] - rect[1]
    }