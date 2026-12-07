@echo off
chcp 65001 >nul
title Deploy AutoCrop to Modal Cloud GPU
cd /d "%~dp0"

echo ========================================================
echo   TRIỂN KHAI AUTOCROP VERTICAL 9:16 LÊN MODAL CLOUD GPU
echo ========================================================
echo.
echo Bước 1: Kiểm tra tài khoản Modal...
python -m modal profile current >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [THÔNG BÁO] Bạn chưa đăng nhập Modal. Trình duyệt sẽ mở để bạn đăng nhập...
    python -m modal setup
)

echo.
echo Bước 2: Đang tải gói & triển khai lên GPU Cluster của Modal...
python -m modal deploy modal_autocrop.py

echo.
echo ========================================================
echo   HOÀN TẤT TRIỂN KHAI!
echo   Hãy copy đường link URL (dạng https://...modal.run)
echo   và dán vào ô "Modal Cloud Endpoint" trên app Studio.
echo ========================================================
pause

