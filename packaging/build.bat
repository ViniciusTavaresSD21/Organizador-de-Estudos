@echo off
REM Gera o executável, a versão portátil e (se o Inno Setup estiver instalado) o instalador.
REM Execute no Windows, a partir da raiz do projeto: packaging\build.bat
setlocal
python -m pip install -r requirements-dev.txt || exit /b 1
python -m pytest -q || exit /b 1
pyinstaller packaging\organizador.spec --noconfirm || exit /b 1

REM Versão portátil: mesma pasta + portable.flag (dados passam a ficar em dados_portateis\ ao lado do .exe)
if exist dist-portatil rmdir /s /q dist-portatil
xcopy /e /i /y dist\OrganizadorDeEstudos dist-portatil\OrganizadorDeEstudos >nul
type nul > dist-portatil\OrganizadorDeEstudos\portable.flag
powershell -Command "Compress-Archive -Path dist-portatil\OrganizadorDeEstudos -DestinationPath dist-portatil\OrganizadorDeEstudos-portatil-1.0.0.zip -Force"

where iscc >nul 2>nul && iscc packaging\instalador.iss || echo Inno Setup (iscc) nao encontrado: instalador nao gerado.
endlocal
