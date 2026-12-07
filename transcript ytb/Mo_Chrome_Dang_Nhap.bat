@echo off
chcp 65001 >nul
echo ========================================================
echo   KHOI DONG GOOGLE CHROME CHE DO GO LOI (PORT 9222)
echo ========================================================
echo.
echo [Luu y] De Chrome mo port 9222 voi day du tai khoan Facebook/Google da dang nhap,
echo neu ban dang mo Chrome thi hay dong Chrome lai truoc, sau do chay file nay.
echo.
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222
echo Da mo Google Chrome voi port 9222!
echo Bay gio ban co the mo Studio Suite (Tab 5) va bam nut "Chup tab Chrome dang mo".
timeout /t 3 >nul

