@echo off
chcp 65001 >NUL
cd /d "%~dp0"
set PY=python
where py >NUL 2>NUL && set PY=py
echo Bot Clash of Clans - Ctrl+C pour arreter
rem superviseur.py : demande la duree ou le nombre d attaques (Entree = toute la nuit), relance le bot s il s arrete tout seul
%PY% superviseur.py %*
pause
