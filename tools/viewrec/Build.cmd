@echo off
rem Builds the view recorder (ouvr_view.exe) into rpcs3-src\bin next to rpcs3.exe, with OpenVR's DLL beside it.
setlocal
set ROOT=%~dp0..\..
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\Common7\Tools\VsDevCmd.bat" -arch=amd64 -host_arch=amd64 >nul || exit /b 1
cd /d "%~dp0"
cl /nologo /O2 /MT /EHsc /std:c++17 /W3 /I "%ROOT%\third_party\openvr" ouvr_view.cpp /Fe:"%ROOT%\rpcs3-src\bin\ouvr_view.exe" /Fo:"%TEMP%\ouvr_view.obj" /link /LIBPATH:"%ROOT%\third_party\openvr" /SUBSYSTEM:WINDOWS /ENTRY:mainCRTStartup || exit /b 1
copy /y "%ROOT%\third_party\openvr\openvr_api.dll" "%ROOT%\rpcs3-src\bin\" >nul
echo VIEWREC_BUILD_OK
