import numpy as np
import h5py


def validate_session(session_path):
    """Проверка качества записи"""
    issues = []
    
    with h5py.File(session_path, 'r') as h5f:
        # Проверка временных меток
        timestamps = h5f['timestamps'][:]
        if len(timestamps) < 10:
            issues.append("Слишком мало кадров")
        
        # Проверка промежутков между кадрами
        time_diffs = np.diff(timestamps)
        avg_fps = 1 / np.mean(time_diffs)
        
        if avg_fps < 8:
            issues.append(f"Низкий FPS: {avg_fps:.1f}")
        
        # Проверка действий
        actions = h5f['actions'][:]
        if len(actions) == 0:
            issues.append("Нет записанных действий")
        
        # Проверка целостности данных
        if len(timestamps) != len(h5f['frames']):
            issues.append("Несоответствие количества кадров и временных меток")
    
    return issues
