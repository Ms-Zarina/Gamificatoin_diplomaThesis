import sqlite3

conn = sqlite3.connect('school.db')
c    = conn.cursor()

# Очищаем ВСЕ таблицы
c.execute('DELETE FROM students')
c.execute('DELETE FROM homeworks')
c.execute('DELETE FROM transactions')
conn.commit()

print("=== БАЗА ПОСЛЕ ОЧИСТКИ ===")
c.execute('SELECT COUNT(*) FROM students')
print(f"Студентов: {c.fetchone()[0]}")
c.execute('SELECT COUNT(*) FROM homeworks')
print(f"ДЗ: {c.fetchone()[0]}")
c.execute('SELECT COUNT(*) FROM transactions')
print(f"Транзакций: {c.fetchone()[0]}")

conn.close()
print("\nГотово! База полностью очищена.")
