@echo off
cd /d "%~dp0"
rem fenetre du bot (sans console)
where pyw >NUL 2>NUL && (start "" pyw interface.py & exit /b 0)
where pythonw >NUL 2>NUL && (start "" pythonw interface.py & exit /b 0)
echo Python est introuvable : double-clique d'abord sur INSTALLER.bat (voir GUIDE_INSTALLATION.md).
pause
