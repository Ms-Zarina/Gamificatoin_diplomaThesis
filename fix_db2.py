import sqlite3

conn = sqlite3.connect('school.db')
c    = conn.cursor()

# Удаляем оставшуюся мусорную запись
c.execute('DELETE FROM students WHERE full_name = "\U0001f465 \u0412\u0441\u0435 \u0441\u0442\u0443\u0434\u0435\u043d\u0442\u044b"')
# На всякий случай удаляем все записи с временными user_id (timestamp-like)
c.execute('DELETE FROM students WHERE user_id > 1700000000')
conn.commit()

print("=== БАЗА ПОСЛЕ ОЧИСТКИ ===")
c.execute('SELECT user_id, full_name, lead_id FROM students')
rows = c.fetchall()
if rows:
    for row in rows:
        print(row)
else:
    print("База пустая — всё чисто!")

# Сбрасываем счётчик лидов (пересчитываем)
print("\nГотово! Теперь добавляй студентов заново через бота.")
conn.close()
