@echo off
chcp 65001 >nul
title Blog App

echo ==============================
echo          Blog App
echo ==============================
echo.

:: Проверяем и устанавливаем зависимости
echo [1/2] Проверка зависимостей...
pip install -r requirements.txt -q
if %errorlevel% neq 0 (
    echo Ошибка при установке зависимостей!
    pause
    exit /b 1
)

:: Запускаем сервер
echo [2/2] Запуск сервера...
echo.
echo Открой в браузере: http://localhost:3000
echo.
python app.py

pause
