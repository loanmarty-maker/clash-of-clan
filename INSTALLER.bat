@echo off
setlocal
cd /d "%~dp0"
title Installation du bot Clash of Clans
if not exist "%~dp0coc_bot.py" goto pas_decompresse
if not exist "%~dp0interface.py" goto pas_decompresse
echo ================================================================
echo    Installation du bot Clash of Clans
echo ================================================================
echo.
echo Bot non officiel, non affilie a Supercell. L'utilisation d'un bot est
echo contraire aux conditions d'utilisation de Supercell : risque de
echo bannissement du compte.
echo.
echo Ce programme verifie et installe : Python, OpenCV + NumPy, Tesseract.
echo Il demande toujours avant d'installer un programme.
echo.

rem ---------------------------------------------------------------- 1) Python 3.10 ou plus
echo [1/4] Python 3.10 ou plus recent...
call :trouver_python
if not defined PY goto pas_python
%PY% --version
echo       OK
goto modules

:pas_python
echo       Python 3.10 ou plus recent n'est pas installe.
where winget >NUL 2>NUL
if errorlevel 1 goto python_main
choice /C ON /N /M "      Installer Python 3.12 maintenant ? (O = oui, N = non) "
if errorlevel 2 goto python_main
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
echo.
echo   Si l'installation a reussi : FERME cette fenetre, puis double-clique
echo   encore sur INSTALLER.bat pour continuer (Windows doit la prendre en compte).
pause
exit /b 0
:python_main
echo.
echo   1. Va sur https://www.python.org/downloads/ et telecharge Python 3.12
echo      (ou plus recent).
echo   2. Pendant l'installation, coche "Add python.exe to PATH".
echo   3. Double-clique encore sur INSTALLER.bat.
pause
exit /b 1

rem ---------------------------------------------------------------- 2) OpenCV et NumPy
:modules
echo.
echo [2/4] OpenCV et NumPy (lecture de l'ecran du jeu)...
%PY% -m pip install --user --disable-pip-version-check opencv-python numpy
%PY% -c "import cv2, numpy" >NUL 2>NUL
if errorlevel 1 (
  echo.
  echo   !! OpenCV ou NumPy ne se charge pas.
  echo      - Verifie ta connexion Internet, puis relance INSTALLER.bat.
  echo      - Windows "N" ^(Europe^) : installe le "Media Feature Pack" dans
  echo        Parametres ^> Applications ^> Fonctionnalites facultatives, puis relance.
) else (
  echo       OK
)

rem ---------------------------------------------------------------- 3) Tesseract + francais
echo.
echo [3/4] Tesseract et la langue francaise (lecture des textes du jeu)...
call :trouver_tesseract
if defined TESS goto tess_ok
echo       Tesseract n'est pas installe.
where winget >NUL 2>NUL
if errorlevel 1 goto tess_main
choice /C ON /N /M "      Installer Tesseract maintenant ? (O = oui, N = non) "
if errorlevel 2 goto tess_main
winget install -e --id UB-Mannheim.TesseractOCR --accept-source-agreements --accept-package-agreements
call :trouver_tesseract
if defined TESS goto tess_ok
:tess_main
echo.
echo   1. Va sur https://github.com/UB-Mannheim/tesseract/wiki et telecharge
echo      l'installateur 64 bits.
echo   2. Garde le dossier propose : C:\Program Files\Tesseract-OCR
echo   3. A l'etape "Choose Components", ouvre "Additional language data
echo      (download)" et coche "French".
echo   4. Relance INSTALLER.bat.
goto diagnostic

:tess_ok
echo       Tesseract : %TESS%
"%TESS%" --list-langs 2>&1 | findstr /X /C:"fra" >NUL
if not errorlevel 1 (
  echo       Langue francaise : OK
  goto diagnostic
)
for %%d in ("%TESS%") do set "TESSDATA=%%~dpdtessdata"
echo.
echo   !! Il manque la langue francaise de Tesseract (fichier fra.traineddata).
echo      Le bot en a besoin pour lire les textes du jeu. Au choix :
echo      a) relance l'installateur de Tesseract et, a l'etape "Choose Components",
echo         ouvre "Additional language data (download)" et coche "French" ;
echo      b) ou telecharge fra.traineddata :
echo         https://github.com/tesseract-ocr/tessdata_fast/raw/main/fra.traineddata
echo         et copie-le dans ce dossier (Windows demande l'autorisation) :
echo         %TESSDATA%
echo      Puis relance INSTALLER.bat.

rem ---------------------------------------------------------------- 4) verification
:diagnostic
echo.
echo [4/4] Verification de l'installation (ouvre BlueStacks avant, si possible)...
%PY% interface.py --diagnostic
echo.
echo Ensuite : double-clique sur INTERFACE.bat. Le guide : GUIDE_INSTALLATION.md
pause
exit /b 0

:pas_decompresse
echo Ce dossier n'est pas complet : tu as sans doute ouvert INSTALLER.bat depuis
echo le .zip. Fais d'abord : clic droit sur le .zip ^> Extraire tout, puis ouvre
echo le dossier extrait et double-clique sur INSTALLER.bat.
pause
exit /b 1

rem Python 3.10+ : lanceur "py" d'abord, sinon "python" (le faux python.exe du
rem Microsoft Store echoue au test de version, il est donc ignore)
:trouver_python
set "PY="
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >NUL 2>NUL
if not errorlevel 1 (
  set "PY=py -3"
  exit /b 0
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >NUL 2>NUL
if not errorlevel 1 set "PY=python"
exit /b 0

rem variable TESSERACT, PATH, registre de l'installateur, puis dossiers habituels
:trouver_tesseract
set "TESS="
if defined TESSERACT if exist "%TESSERACT%" set "TESS=%TESSERACT%"
if not defined TESS for /f "delims=" %%i in ('where tesseract 2^>NUL') do if not defined TESS set "TESS=%%i"
if not defined TESS for /f "tokens=2,*" %%a in ('reg query "HKLM\SOFTWARE\Tesseract-OCR" /v InstallDir 2^>NUL ^| findstr /I "InstallDir"') do if exist "%%b\tesseract.exe" set "TESS=%%b\tesseract.exe"
if not defined TESS if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" set "TESS=%ProgramFiles%\Tesseract-OCR\tesseract.exe"
if not defined TESS if exist "%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe" set "TESS=%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe"
if not defined TESS if exist "%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe" set "TESS=%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"
exit /b 0
