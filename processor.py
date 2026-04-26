import h5py
import numpy as np
import torch
from torch.utils.data import Dataset, DataLoader
import cv2
import os
import argparse
from collections import defaultdict
from typing import List, Dict, Tuple, Any
import glob
import re

class HDF5Processor:
    """Обработка HDF5-файлов, созданных DataCollector."""
    
    def __init__(self, target_size: Tuple[int, int] = (224, 224)):
        """
        Args:
            target_size: (width, height) для изменения размера кадров
        """
        self.target_size = target_size
        self.monitor_width = 1024   # значения по умолчанию
        self.monitor_height = 768
        
    def _decode_actions(self, actions_ds: h5py.Dataset) -> List[Dict]:
        """Преобразует структурированный массив действий в список словарей."""
        actions = []
        for action in actions_ds:
            actions.append({
                'timestamp': action['timestamp'],
                'type': action['type'].decode('utf-8'),
                'event': action['event'].decode('utf-8'),
                'button': action['button'].decode('utf-8'),
                'x': int(action['x']),
                'y': int(action['y']),
                'key': action['key'].decode('utf-8')
            })
        return actions
    
    def _build_state_sequence(self, timestamps: np.ndarray, actions: List[Dict]) -> Tuple[np.ndarray, List[str]]:
        """
        Для каждого кадра вычисляет вектор состояния.
        
        Returns:
            state_vectors: np.ndarray shape (n_frames, n_actions)
            action_names: список названий компонентов вектора
        """
        # Сбор всех используемых клавиш и кнопок мыши
        all_keys = set()
        mouse_buttons = set()
        has_mouse_move = any(a['type'] == 'mouse_move' for a in actions)
        
        for a in actions:
            if a['type'] == 'keyboard':
                all_keys.add(a['key'])
            elif a['type'] == 'mouse':
                mouse_buttons.add(a['button'])
        
        # Именование компонентов
        key_names = sorted(all_keys)
        mouse_button_names = sorted(mouse_buttons)
        action_names = key_names + mouse_button_names + ['mouse_x', 'mouse_y']
        n_actions = len(action_names)
        
        # Текущее состояние
        key_state = {k: 0 for k in key_names}
        mouse_state = {b: 0 for b in mouse_buttons}
        mouse_x, mouse_y = 0, 0  # последняя известная позиция
        
        state_vectors = []
        action_idx = 0  # индекс текущего действия
        
        for i, t in enumerate(timestamps):
            # Применяем все действия, чьи метки времени <= t
            while action_idx < len(actions) and actions[action_idx]['timestamp'] <= t:
                a = actions[action_idx]
                if a['type'] == 'keyboard':
                    key = a['key']
                    if key in key_state:
                        key_state[key] = 1 if a['event'] == 'press' else 0
                elif a['type'] == 'mouse':
                    button = a['button']
                    if button in mouse_state:
                        mouse_state[button] = 1 if a['event'] == 'press' else 0
                    # Обновляем позицию мыши
                    if a['x'] >= 0 and a['y'] >= 0:
                        mouse_x, mouse_y = a['x'], a['y']
                elif a['type'] == 'mouse_move' and has_mouse_move:
                    mouse_x, mouse_y = a['x'], a['y']
                action_idx += 1
            
            # Формируем вектор состояния для текущего кадра
            vec = []
            for k in key_names:
                vec.append(float(key_state[k]))
            for b in mouse_button_names:
                vec.append(float(mouse_state[b]))
            # Нормализация позиции мыши в [0,1]
            vec.append(mouse_x / self.monitor_width if self.monitor_width > 0 else 0.0)
            vec.append(mouse_y / self.monitor_height if self.monitor_height > 0 else 0.0)
            state_vectors.append(vec)
        
        return np.array(state_vectors, dtype=np.float32), action_names
    
    def process_file(self, input_h5: str, output_h5: str):
        """Основной метод обработки одного HDF5-файла."""
        with h5py.File(input_h5, 'r') as f:
            frames = f['frames'][:]          # (n_frames, H, W, 3)
            timestamps = f['timestamps'][:]  # (n_frames,)
            actions_ds = f['actions']
            
            # Получаем размер монитора из атрибутов
            monitor_config_str = f.attrs.get('monitor_config', '{}')
            try:
                # Парсим строку, которая может быть представлением словаря
                import ast
                monitor = ast.literal_eval(monitor_config_str) if isinstance(monitor_config_str, str) else {}
                self.monitor_width = monitor.get('width', 1024)
                self.monitor_height = monitor.get('height', 768)
            except:
                self.monitor_width, self.monitor_height = 1024, 768
            
            # Декодируем действия
            actions = self._decode_actions(actions_ds)
            
            # Строим векторы состояний для каждого кадра
            state_vectors, action_names = self._build_state_sequence(timestamps, actions)
            
            # Изменяем размер кадров
            resized_frames = []
            for frame in frames:
                if frame.shape[:2] != self.target_size[::-1]:
                    frame = cv2.resize(frame, self.target_size)
                resized_frames.append(frame)
            frames_resized = np.array(resized_frames, dtype=np.uint8)
            
            # Сохраняем результат
            os.makedirs(os.path.dirname(output_h5), exist_ok=True)
            with h5py.File(output_h5, 'w') as out:
                out.create_dataset('frames', data=frames_resized, compression='gzip')
                out.create_dataset('action_vector', data=state_vectors, compression='gzip')
                out.create_dataset('timestamps', data=timestamps, compression='gzip')
                # Сохраняем имена действий как строки
                dt = h5py.string_dtype(encoding='utf-8')
                out.create_dataset('meta/action_names', data=np.array(action_names, dtype=object), dtype=dt)
                # Сохраняем метаданные
                out.attrs['target_size'] = self.target_size
                out.attrs['monitor_width'] = self.monitor_width
                out.attrs['monitor_height'] = self.monitor_height
        
        print(f"  Обработан: {input_h5} -> {output_h5}")
        print(f"    Кадров: {len(frames_resized)}, Размерность действия: {len(action_names)}")

    @staticmethod
    def process_all_sessions(raw_root: str = 'data/raw/sessions',
                             processed_root: str = 'data/processed/sessions',
                             target_size: Tuple[int, int] = (224, 224),
                             session_filter: str = None):
        """
        Обрабатывает все сессии из папки raw_root, результат кладёт в processed_root.
        
        Args:
            raw_root: корневая папка с сырыми сессиями
            processed_root: корневая папка для сохранения обработанных данных
            target_size: целевой размер кадров (ширина, высота)
            session_filter: если указано, обрабатывается только сессия с именем, содержащим эту строку
        """
        processor = HDF5Processor(target_size)
        
        # Ищем все session_data.h5 в подпапках raw_root
        pattern = os.path.join(raw_root, '*', 'session_data.h5')
        files = glob.glob(pattern)
        
        if not files:
            print(f"Файлы session_data.h5 не найдены в {raw_root}")
            return
        
        print(f"Найдено {len(files)} сессий для обработки")
        
        for input_path in files:
            # Извлекаем имя папки сессии (например, '20250312_153000')
            session_dir = os.path.basename(os.path.dirname(input_path))
            if session_filter and session_filter not in session_dir:
                continue
            
            # Формируем выходной путь
            output_dir = os.path.join(processed_root, session_dir)
            output_path = os.path.join(output_dir, 'session_data_processed.h5')
            
            # Проверяем, не обработана ли уже сессия (опционально)
            if os.path.exists(output_path):
                print(f"Пропускаем {session_dir} – уже обработана ({output_path})")
                continue
            
            print(f"\nОбработка сессии: {session_dir}")
            try:
                processor.process_file(input_path, output_path)
            except Exception as e:
                print(f"  Ошибка при обработке {input_path}: {e}")
        
        print("\nПакетная обработка завершена.")

def main():
    parser = argparse.ArgumentParser(
        description='Пакетная обработка HDF5-записей игровых сессий Red Alert 2\n'
                    'Ищет session_data.h5 в data/raw/sessions/*/ и сохраняет обработанные данные в data/processed/sessions/*/'
    )
    parser.add_argument('--raw_dir', type=str, default='data/raw/sessions',
                        help='Корневая папка с сырыми сессиями (по умолчанию: data/raw/sessions)')
    parser.add_argument('--processed_dir', type=str, default='data/processed/sessions',
                        help='Корневая папка для сохранения обработанных данных (по умолчанию: data/processed/sessions)')
    parser.add_argument('--target_width', type=int, default=224, help='Целевая ширина кадра (по умолчанию: 224)')
    parser.add_argument('--target_height', type=int, default=224, help='Целевая высота кадра (по умолчанию: 224)')
    parser.add_argument('--session', type=str, default=None,
                        help='Обработать только конкретную сессию (по имени папки, например 20250312_153000)')
    args = parser.parse_args()
    
    target_size = (args.target_width, args.target_height)
    
    HDF5Processor.process_all_sessions(
        raw_root=args.raw_dir,
        processed_root=args.processed_dir,
        target_size=target_size,
        session_filter=args.session
    )

if __name__ == '__main__':
    main()