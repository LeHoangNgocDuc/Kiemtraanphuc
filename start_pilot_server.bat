@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ======================================================================
echo  AN PHÚC EDUCATION - MÁY CHỦ WEB NỘP BÀI ^& TRẢ BÀI (BẢN THỬ ĐỘC LẬP)
echo  Địa chỉ mở trên trình duyệt: http://127.0.0.1:8000
echo  Khu vực Giáo viên:           http://127.0.0.1:8000/?khu=giao-vien
echo ======================================================================
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --host 0.0.0.0 --port 8000
