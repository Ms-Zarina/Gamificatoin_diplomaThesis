import sqlite3

conn = sqlite3.connect('school.db')
c    = conn.cursor()

print("=== ВСЕ СТУДЕНТЫ ===")
c.execute('SELECT user_id, full_name, lead_id, level, lecturer_id FROM students')
for row in c.fetchall():
    print(row)

print("\n=== УДАЛЯЕМ ТЕСТОВЫЕ ДАННЫЕ (user_id начинающиеся на 17...) ===")
# Удаляем временные записи без реального user_id (созданные менеджером)
c.execute('DELETE FROM students WHERE full_name = "Все студенты"')
c.execute('DELETE FROM students WHERE full_name LIKE "Test%"')
c.execute('DELETE FROM students WHERE full_name LIKE "test%"')
conn.commit()

print("\n=== ПОСЛЕ ОЧИСТКИ ===")
c.execute('SELECT user_id, full_name, lead_id FROM students')
for row in c.fetchall():
    print(row)

conn.close()
print("\nГотово!")
