-- Повторний запуск видаляє таблиці з даними й створює їх заново; дочірня видаляється першою.
DROP TABLE IF EXISTS rentals;
DROP TABLE IF EXISTS bikes;

CREATE TABLE bikes (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,  -- номер запису; призначає база даних
  code         TEXT    NOT NULL,                   -- інвентарний номер
  kind         TEXT    NOT NULL,                   -- тип: міський, гірський, електро, дитячий
  frame_cm     INTEGER NOT NULL,                   -- рама, см
  hourly_rate  REAL    NOT NULL,                   -- ціна години, грн
  in_service   INTEGER NOT NULL,                   -- на обслуговуванні: 1 або 0
  last_service TEXT    NOT NULL                    -- останнє ТО, дата РРРР-ММ-ДД
);

CREATE TABLE rentals (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  bike_id    INTEGER NOT NULL REFERENCES bikes(id),  -- зв'язок: id велосипеда, який орендували
  started_at TEXT    NOT NULL,                       -- початок, РРРР-ММ-ДДTгг:хх:ссZ
  minutes    INTEGER NOT NULL,                       -- тривалість, хв
  amount     REAL    NOT NULL                        -- сума, грн
);
-- Індекс для запиту 1: база читає лише потрібні велосипеди, а не всю таблицю.
CREATE INDEX bikes_q1 ON bikes (kind, in_service, hourly_rate);