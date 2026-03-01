import os

class Config:
    SECRET_KEY = '6d093d3402dab595119796a4096e22163c3b6629004811fe7c85ace62d020b44'
    MYSQL_HOST = 'localhost'
    MYSQL_USER = 'root'
    MYSQL_PASSWORD = 'root'  # Change this
    MYSQL_DB = 'doctor_appointment_db'
    MYSQL_CURSORCLASS = 'DictCursor'