Unicode true
RequestExecutionLevel user
Name "Kiln Crew Agent Preview"
OutFile "target\Kiln-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Kiln Crew Agent Preview"
SetCompress off
Page directory
Page instfiles
Section
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "/oname=Kiln.zip" "target\Kiln-Preview.zip"
  IfFileExists "$INSTDIR\Kiln-Preview\*.*" occupied
  CreateDirectory "$INSTDIR"
  ExecWait '"$WINDIR\Sysnative\tar.exe" -xf "$PLUGINSDIR\Kiln.zip" -C "$INSTDIR"' $0
  IfErrors failed
  IntCmp $0 0 check failed failed
  check:
    IfFileExists "$INSTDIR\Kiln-Preview\kiln-runtime\python.exe" 0 failed
    IfFileExists "$INSTDIR\Kiln-Preview\kiln-crew-desktop.exe" 0 failed
    SetOutPath "$INSTDIR\Kiln-Preview"
    IfSilent done
    CreateShortcut "$SMPROGRAMS\Kiln Crew Agent Preview.lnk" "$OUTDIR\kiln-crew-desktop.exe"
    Goto done
  occupied:
    Abort "Pilih folder kosong untuk melindungi instalasi lama."
  failed:
    Abort "Ekstraksi gagal. Periksa ruang disk dan tar.exe Windows."
  done:
SectionEnd
