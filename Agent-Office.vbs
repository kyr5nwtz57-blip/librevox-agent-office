' LibreVox Agent Office 0.2.61 - the only file you double-click.
' First run: creates the Python environment and installs dependencies
' (a few minutes, a popup tells you when it is done). After that it
' starts the bridge hidden in the background and opens the desktop
' widget (a small window showing whether the bridge is running and
' which Claude sessions are active). Double-click again while it is
' running to stop it (or just open the widget). It also turns on
' auto-start at login by itself on the first successful start.
Option Explicit
Dim fso, shell, folder, venvPythonw, venvPython, pyFile, widgetFile, dataDir, url, ip
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
venvPythonw = folder & "\venv\Scripts\pythonw.exe"
venvPython = folder & "\venv\Scripts\python.exe"
pyFile = folder & "\librevox_agent_office.py"
widgetFile = folder & "\agent_office_widget.py"
dataDir = folder & "\data"
url = "http://127.0.0.1:8090/health"

Function CheckHealth()
  Dim h, good
  good = False
  On Error Resume Next
  Set h = CreateObject("MSXML2.XMLHTTP")
  h.open "GET", url, False
  h.setTimeouts 1000, 1000, 1000, 2000
  h.send
  If Err.Number = 0 And h.Status = 200 Then good = True
  On Error GoTo 0
  CheckHealth = good
End Function

Function HealthIP()
  Dim h, t, needle, p1, p2
  HealthIP = ""
  needle = Chr(34) & "lan_ip" & Chr(34) & ": " & Chr(34)
  On Error Resume Next
  Set h = CreateObject("MSXML2.XMLHTTP")
  h.open "GET", url, False
  h.setTimeouts 1000, 1000, 1000, 2000
  h.send
  If Err.Number = 0 And h.Status = 200 Then
    t = h.responseText
    p1 = InStr(t, needle)
    If p1 > 0 Then
      p1 = p1 + Len(needle)
      p2 = InStr(p1, t, Chr(34))
      If p2 > p1 Then HealthIP = Mid(t, p1, p2 - p1)
    End If
  End If
  On Error GoTo 0
End Function

Sub StopBridge()
  Dim cmd
  cmd = "powershell -NoProfile -Command ""$p = Get-NetTCPConnection -LocalPort 8090 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess; if ($p) { Stop-Process -Id $p -Force }"""
  shell.Run cmd, 0, True
End Sub

Sub OpenWidget()
  shell.Run """" & venvPythonw & """ """ & widgetFile & """", 0, False
End Sub

Sub EnsureAutoStart()
  Dim startup, link
  On Error Resume Next
  startup = shell.SpecialFolders("Startup")
  If Not fso.FileExists(startup & "\LibreVox Agent Office.lnk") Then
    Set link = shell.CreateShortcut(startup & "\LibreVox Agent Office.lnk")
    link.TargetPath = WScript.ScriptFullName
    link.WorkingDirectory = folder
    link.Description = "LibreVox Agent Office (hidden start after login)"
    link.Save
  End If
  On Error GoTo 0
End Sub

' Returns the Python command to use ("py -3.13" or "python"), or ""
' if no Python 3.13 or newer is available. Plain "python" is only
' accepted after checking its version, so an old Python 3.8 is never
' silently used to build a broken environment.
Function FindPython()
  Dim rc, f, ver, parts, major, minor
  FindPython = ""
  ' Prefer the py launcher with 3.13.
  rc = shell.Run("cmd /c ""py -3.13 --version >nul 2>&1""", 0, True)
  If rc = 0 Then
    FindPython = "py -3.13"
    Exit Function
  End If
  ' Fall back to plain python, but only if it is 3.13 or newer.
  If Not fso.FolderExists(dataDir) Then fso.CreateFolder(dataDir)
  rc = shell.Run("cmd /c ""python --version > """ & dataDir & "\pyver.txt"" 2>&1""", 0, True)
  If rc = 0 And fso.FileExists(dataDir & "\pyver.txt") Then
    Set f = fso.OpenTextFile(dataDir & "\pyver.txt", 1)
    ver = ""
    If Not f.AtEndOfStream Then ver = Trim(f.ReadLine())
    f.Close
    On Error Resume Next
    fso.DeleteFile dataDir & "\pyver.txt", True
    On Error GoTo 0
    ' ver looks like "Python 3.13.1".
    If Left(ver, 7) = "Python " Then
      parts = Split(Mid(ver, 8), ".")
      If UBound(parts) >= 1 Then
        major = CInt(parts(0))
        minor = CInt(parts(1))
        If major > 3 Or (major = 3 And minor >= 13) Then
          FindPython = "python"
          Exit Function
        End If
      End If
    End If
  End If
End Function

Function RunSetup(pyCmd)
  Dim cmd, f, line, pkg, tmpDir, env, origTemp, origTmp
  RunSetup = False
  If Not fso.FolderExists(dataDir) Then fso.CreateFolder(dataDir)
  ' Temp on the same drive as the install dir, so pip never moves
  ' files across drives (WinError 44 on some machines).
  tmpDir = folder & "\temp"
  If Not fso.FolderExists(tmpDir) Then fso.CreateFolder(tmpDir)
  Set env = shell.Environment("Process")
  origTemp = env("TEMP")
  origTmp = env("TMP")
  env("TEMP") = tmpDir
  env("TMP") = tmpDir
  cmd = "cmd /c """ & pyCmd & " -m venv venv > """ & dataDir & "\setup.log"" 2>&1"""
  shell.Run cmd, 0, True
  If Not fso.FileExists(venvPython) Then
    env("TEMP") = origTemp
    env("TMP") = origTmp
    Exit Function
  End If
  ' Install packages one at a time: installing several at once fails
  ' with WinError 44 on some machines. Skip blank lines and comments.
  Set f = fso.OpenTextFile(folder & "\requirements.txt", 1)
  Do While Not f.AtEndOfStream
    line = Trim(f.ReadLine())
    If line <> "" And Left(line, 1) <> "#" Then
      pkg = Split(line, " ")(0)
      cmd = "cmd /c """"" & venvPython & """ -m pip install " & pkg & " >> """ & dataDir & "\setup.log"" 2>&1"""
      shell.Run cmd, 0, True
    End If
  Loop
  f.Close
  env("TEMP") = origTemp
  env("TMP") = origTmp
  On Error Resume Next
  fso.DeleteFolder tmpDir, True
  On Error GoTo 0
  If fso.FileExists(venvPythonw) Then RunSetup = True
End Function

' If the Python environment is missing, this copy is not in a working
' install (for example it was extracted into a subfolder) or it is a
' first install. Say so plainly instead of failing later.
If Not fso.FileExists(venvPythonw) Then
  If CheckHealth() Then
    MsgBox "This file is not in the install folder: the Python environment was not found." & vbCrLf & "Double-click the Agent-Office.vbs in the install folder itself, not the one in a subfolder.", vbExclamation, "LibreVox Agent Office"
    WScript.Quit
  Else
    Dim pyCmd
    pyCmd = FindPython()
    If pyCmd = "" Then
      If MsgBox("Python 3.13 or newer is needed to install." & vbCrLf & "Download it from python.org (tick Add Python to PATH during install), then double-click this file again." & vbCrLf & vbCrLf & "Open the download page now?", vbYesNo + vbQuestion, "LibreVox Agent Office") = vbYes Then
        shell.Run "https://www.python.org/downloads/"
      End If
      WScript.Quit
    End If
    MsgBox "First start: installing the Python environment (a few minutes)." & vbCrLf & "Another popup will tell you when it is ready.", vbInformation, "LibreVox Agent Office"
    If Not RunSetup(pyCmd) Then
      MsgBox "Install failed. See data\setup.log (send me the last lines).", vbExclamation, "LibreVox Agent Office"
      WScript.Quit
    End If
  End If
End If

' Already running? Offer to stop it.
If CheckHealth() Then
  ip = HealthIP()
  If ip = "" Then ip = "<LAN-IP, see ipconfig>"
  If MsgBox("Agent Office is already running in the background." & vbCrLf & "Bridge address: http://" & ip & ":8090" & vbCrLf & vbCrLf & "Stop it?", vbYesNo + vbQuestion, "LibreVox Agent Office") = vbYes Then
    StopBridge()
    WScript.Sleep 1500
    If CheckHealth() Then
      MsgBox "Could not stop it. Close the bridge window if one is open, then try again.", vbExclamation, "LibreVox Agent Office"
    Else
      MsgBox "Agent Office stopped.", vbInformation, "LibreVox Agent Office"
    End If
  End If
  Else
    OpenWidget()
  WScript.Quit
End If

' Start hidden in the background.
' First kill any stale listener on 8090 (a bridge that no longer answers
' /health but still holds the port would make the new one fail to bind).
StopBridge()
WScript.Sleep 1000
shell.Run """" & venvPythonw & """ -u """ & pyFile & """", 0, False
' The bridge can take a while to load the ASR model; retry for 30s
' instead of giving up after one 6s wait.
Dim waited, up
up = False
For waited = 1 To 15
  WScript.Sleep 2000
  If CheckHealth() Then up = True: Exit For
Next

If up Then
  ip = HealthIP()
  If ip = "" Then ip = "<LAN-IP, see ipconfig>"
  EnsureAutoStart()
  OpenWidget()
  MsgBox "Agent Office is running in the background." & vbCrLf & "Bridge address: http://" & ip & ":8090" & vbCrLf & "Fill this address in the speaker Web88 script settings." & vbCrLf & "The desktop widget just opened: it shows whether the bridge is running and which sessions are active." & vbCrLf & "Auto-start at login is on. Double-click this file again to stop it.", vbInformation, "LibreVox Agent Office"
Else
  MsgBox "Start failed. See data\agent-office.log (send me the last lines).", vbExclamation, "LibreVox Agent Office"
End If
