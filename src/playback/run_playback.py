#!/usr/bin/env python3
"""
Простой интерфейс для воспроизведения записанных сессий
"""
import os
import sys
import time
from replay_session import ActionReplayer, list_sessions

def interactive_menu():
    """Интерактивное меню для выбора сессии и параметров воспроизведения"""
    
    print("=== Воспроизведение записанных действий Red Alert 2 ===\n")
    
    # Получаем список сессий
    sessions = list_sessions()
    
    if not sessions:
        print("Нет доступных сессий для воспроизведения")
        print("Сначала запустите запись с помощью start_capture.py")
        return
    
    # Показываем список сессий
    print("Доступные сессии:\n")
    for i, session in enumerate(sessions):
        print(f"{i+1}. {session['name']}")
        print(f"   Действий: {session['actions']}, Длительность: {session['duration']:.1f}s")
        print()
    
    # Выбор сессии
    while True:
        try:
            choice = input(f"Выберите сессию (1-{len(sessions)}) или 'q' для выхода: ")
            
            if choice.lower() == 'q':
                return
            
            session_idx = int(choice) - 1
            if 0 <= session_idx < len(sessions):
                selected_session = sessions[session_idx]
                break
            else:
                print(f"Пожалуйста, введите число от 1 до {len(sessions)}")
        except ValueError:
            print("Пожалуйста, введите число или 'q'")
    
    # Выбор скорости
    print("\nВыбор скорости воспроизведения:")
    print("1. Медленно (0.5x)")
    print("2. Нормально (1.0x)")
    print("3. Быстро (2.0x)")
    print("4. Очень быстро (5.0x)")
    
    speed_options = {1: 0.5, 2: 1.0, 3: 2.0, 4: 5.0}
    
    while True:
        try:
            speed_choice = input("Выберите скорость (1-4): ")
            if speed_choice in ['1', '2', '3', '4']:
                speed = speed_options[int(speed_choice)]
                break
            else:
                print("Пожалуйста, введите число от 1 до 4")
        except ValueError:
            print("Пожалуйста, введите число от 1 до 4")
    
    # Создаем экземпляр воспроизведения
    replayer = ActionReplayer()
    
    # Загружаем выбранную сессию
    print(f"\nЗагрузка сессии: {selected_session['name']}")
    if not replayer.load_session(selected_session['path']):
        print("Ошибка загрузки сессии")
        return
    
    # Предпросмотр действий
    preview = input("\nПредпросмотр действий? (y/n): ").lower()
    if preview == 'y':
        replayer.preview_actions(20)
    
    # Анализ
    analyze = input("\nПоказать анализ действий? (y/n): ").lower()
    if analyze == 'y':
        replayer.analyze_actions()
    
    # Подтверждение начала воспроизведения
    print("\n" + "="*60)
    print(f"Готово к воспроизведению:")
    print(f"Сессия: {selected_session['name']}")
    print(f"Действий: {selected_session['actions']}")
    print(f"Скорость: {speed}x")
    print("\nУбедитесь, что:")
    print("1. Red Alert 2 запущен")
    print("2. Окно игры активно")
    print("3. Игра не на паузе")
    print("\nВо время воспроизведения:")
    print("  ESC - остановить")
    print("  ПРОБЕЛ - пауза/продолжить")
    print("="*60)
    
    confirm = input("\nНачать воспроизведение? (y/n): ").lower()
    if confirm != 'y':
        print("Воспроизведение отменено")
        return
    
    # Обратный отсчет
    print("\nНачало через...")
    for i in range(5, 0, -1):
        print(f"{i}...")
        time.sleep(1)
    
    # Запуск воспроизведения
    replayer.play(speed=speed)

if __name__ == "__main__":
    interactive_menu()