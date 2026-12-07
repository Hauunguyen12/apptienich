@echo off
chcp 65001 >nul
echo [Studio] Dang dong tien trinh chay ngam tren cong 8765...
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8765 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo [Studio] Da tat may chu Video Scene ^& Transcript Studio thanh cong!
ping 127.0.0.1 -n 2 >nul

