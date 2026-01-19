"""
Пакетное воспроизведение нескольких сессий
"""
import os
import time
from replay_session import ActionReplayer, list_sessions

def batch_playback(session_names=None, speed=1.0, delay_between=5):
    """
    Воспроизведение нескольких сессий подряд
    
    Args:
        session_names: Список имен сессий (None = все)
        speed: Скорость воспроизведения
        delay_between: Задержка между сессиями (секунды)
    """
    # Получаем все сессии
    all_sessions = list_sessions()
    
    if not all_sessions:
        print("Нет доступных сессий")
        return
    
    # Фильтруем по именам если указаны
    if session_names:
        sessions = [s for s in all_sessions if s['name'] in session_names]
        if len(sessions) != len(session_names):
            print(f"Предупреждение: найдено только {len(sessions)} из {len(session_names)} сессий")
    else:
        sessions = all_sessions
    
    print(f"Найдено сессий для воспроизведения: {len(sessions)}")
    
    # Воспроизводим каждую сессию
    for i, session in enumerate(sessions):
        print(f"\n{'='*60}")
        print(f"Сессия {i+1}/{len(sessions)}: {session['name']}")
        print(f"{'='*60}")
        
        # Создаем экземпляр воспроизведения
        replayer = ActionReplayer()
        
        # Загружаем сессию
        if not replayer.load_session(session['path']):
            print(f"Ошибка загрузки сессии {session['name']}, пропускаем")
            continue
        
        # Короткая пауза перед началом
        print(f"Начало через 3 секунды...")
        time.sleep(3)
        
        # Воспроизведение
        try:
            replayer.play(speed=speed)
        except Exception as e:
            print(f"Ошибка при воспроизведении: {e}")
        
        # Пауза между сессиями (кроме последней)
        if i < len(sessions) - 1:
            print(f"\nПауза {delay_between} секунд перед следующей сессией...")
            time.sleep(delay_between)
    
    print("\nПакетное воспроизведение завершено!")

if __name__ == "__main__":
    # Пример использования:
    # 1. Воспроизвести все сессии
    # batch_playback()
    
    # 2. Воспроизвести конкретные сессии
    sessions_to_play = [
        "20240101_120000",  # Укажите реальные имена сессий
        "20240101_121500",
    ]
    
    batch_playback(
        session_names=sessions_to_play,
        speed=1.0,
        delay_between=10
    )