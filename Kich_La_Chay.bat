@echo off
title He Thong Quan Ly Dao Tao
echo --------------------------------------------------
echo Dang khoi chay phan mem... Vui long cho trong giay lat.
echo --------------------------------------------------

:: 1. Chuyen sang o dia chua phan mem (Vi du o E:)
E:

:: 2. Di chuyen vao dung thu muc chua file app.py
cd "E:\Phan mem quan ly dao tao"

:: 3. Chay bang lenh Python truc tiep ma ban vua thuc hien thanh cong
python -m streamlit run app.py

:: Neu co loi, cua so se dung lai de ban doc thong bao
pause