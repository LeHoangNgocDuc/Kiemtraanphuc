@echo off
title An Phuc Web (Apps Script Local Preview)
echo Dang mo ban xem truoc giao dien Google Apps Script tai http://127.0.0.1:8080/Index.html ...
python -m http.server 8080 --bind 127.0.0.1 --directory "%~dp0gas_an_phuc"
