' LibreVox Agent Office 0.2.65 - the only file you double-click.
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
  Dim cmd, i
  ' 杀掉 8090 上所有监听进程（不只第一个）：旧桥没退干净时会留一个
  ' 僵尸占着端口，只杀第一个新桥还是起不来。连杀 3 遍是幂等的，
  ' 没人监听时就是空操作。
  cmd = "powershell -NoProfile -Command ""Get-NetTCPConnection -LocalPort 8090 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"""
  For i = 1 To 3
    shell.Run cmd, 0, True
    WScript.Sleep 700
  Next
End Sub

Sub OpenWidget()
  shell.Run """" & venvPythonw & """ """ & widgetFile & """", 0, False
End Sub

Sub EnsureAutoStart()
  Dim startup, link
  EnsureAutoStart = False
  On Error Resume Next
  startup = shell.SpecialFolders("Startup")
  If Not fso.FileExists(startup & "\LibreVox Agent Office.lnk") Then
    Set link = shell.CreateShortcut(startup & "\LibreVox Agent Office.lnk")
    link.TargetPath = WScript.ScriptFullName
    link.WorkingDirectory = folder
    link.Description = "LibreVox Agent Office (hidden start after login)"
    link.Save
    If Err.Number = 0 Then EnsureAutoStart = True
  Else
    EnsureAutoStart = True
  End If
  On Error GoTo 0
End Sub

' ver looks like "Python 3.13.1": True only for 3.13 or newer.
' CInt is guarded: a weird version string must never kill the script
' with a cryptic "type mismatch" popup.
Function PyVerOk(ver)
  Dim parts, major, minor
  PyVerOk = False
  If Left(ver, 7) <> "Python " Then Exit Function
  parts = Split(Mid(ver, 8), ".")
  If UBound(parts) < 1 Then Exit Function
  On Error Resume Next
  major = CInt(parts(0))
  minor = CInt(parts(1))
  If Err.Number = 0 Then
    If major > 3 Or (major = 3 And minor >= 13) Then PyVerOk = True
  End If
  On Error GoTo 0
End Function

' Run "cmdLine --version" and return its first output line ("" on failure).
Function ReadPyVersion(cmdLine)
  Dim rc, f
  ReadPyVersion = ""
  If Not fso.FolderExists(dataDir) Then fso.CreateFolder(dataDir)
  rc = shell.Run("cmd /c """ & cmdLine & " > """ & dataDir & "\pyver.txt"" 2>&1""", 0, True)
  If rc = 0 And fso.FileExists(dataDir & "\pyver.txt") Then
    Set f = fso.OpenTextFile(dataDir & "\pyver.txt", 1)
    If Not f.AtEndOfStream Then ReadPyVersion = Trim(f.ReadLine())
    f.Close
    On Error Resume Next
    fso.DeleteFile dataDir & "\pyver.txt", True
    On Error GoTo 0
  End If
End Function

' Returns the Python command to use ("py -3.13", "py -3" or "python"),
' or "" if no Python 3.13 or newer is available. "py -3" / plain
' "python" are only accepted after checking the version, so an old
' Python 3.8 is never silently used to build a broken environment.
Function FindPython()
  Dim rc
  FindPython = ""
  ' Prefer the py launcher with 3.13.
  rc = shell.Run("cmd /c ""py -3.13 --version >nul 2>&1""", 0, True)
  If rc = 0 Then
    FindPython = "py -3.13"
    Exit Function
  End If
  ' Then the py launcher's newest Python 3.x (covers 3.14-only machines),
  ' but only if it really is 3.13 or newer.
  If PyVerOk(ReadPyVersion("py -3 --version")) Then
    FindPython = "py -3"
    Exit Function
  End If
  ' Fall back to plain python, but only if it is 3.13 or newer.
  If PyVerOk(ReadPyVersion("python --version")) Then
    FindPython = "python"
    Exit Function
  End If
End Function

' setupFailPkg: the package whose pip install failed ("" = venv failed
' or requirements.txt missing). Shown in the failure popup so the user
' knows exactly what to look at in data\setup.log.
Dim setupFailPkg
setupFailPkg = ""

Function RunSetup(pyCmd)
  Dim cmd, f, line, pkg, tmpDir, env, origTemp, origTmp, rc, ok
  RunSetup = False
  ok = True
  If Not fso.FolderExists(dataDir) Then fso.CreateFolder(dataDir)
  If Not fso.FileExists(folder & "\requirements.txt") Then
    setupFailPkg = "requirements.txt"
    Exit Function
  End If
  ' Temp on the same drive as the install dir, so pip never moves
  ' files across drives (WinError 44 on some machines).
  tmpDir = folder & "\temp"
  If Not fso.FolderExists(tmpDir) Then fso.CreateFolder(tmpDir)
  Set env = shell.Environment("Process")
  origTemp = env("TEMP")
  origTmp = env("TMP")
  env("TEMP") = tmpDir
  env("TMP") = tmpDir
  ' Absolute venv path: a relative "venv" breaks if the working
  ' directory is not the install folder.
  cmd = "cmd /c """ & pyCmd & " -m venv """ & folder & "\venv"" > """ & dataDir & "\setup.log"" 2>&1"""
  shell.Run cmd, 0, True
  If Not fso.FileExists(venvPython) Then ok = False
  If ok Then
    ' Install packages one at a time: installing several at once fails
    ' with WinError 44 on some machines. Skip blank lines and comments.
    ' Every install's exit code is checked: before this fix a failed
    ' pip install was silently ignored and the bridge then died at
    ' startup with an ImportError nobody could explain.
    Set f = fso.OpenTextFile(folder & "\requirements.txt", 1)
    Do While Not f.AtEndOfStream And ok
      line = Trim(f.ReadLine())
      If line <> "" And Left(line, 1) <> "#" Then
        pkg = Split(line, " ")(0)
        cmd = "cmd /c """"" & venvPython & """ -m pip install " & pkg & " >> """ & dataDir & "\setup.log"" 2>&1"""
        rc = shell.Run(cmd, 0, True)
        If rc <> 0 Then
          setupFailPkg = pkg
          ok = False
        End If
      End If
    Loop
    f.Close
  End If
  env("TEMP") = origTemp
  env("TMP") = origTmp
  On Error Resume Next
  fso.DeleteFolder tmpDir, True
  On Error GoTo 0
  If ok And fso.FileExists(venvPythonw) Then RunSetup = True
End Function

' If the Python environment is missing, this copy is not in a working
' install (for example it was extracted into a subfolder) or it is a
' first install. Say so plainly instead of failing later.
If Not fso.FileExists(venvPythonw) Then
  If CheckHealth() Then
    MsgBox "这个文件不在安装目录里：没找到 Python 环境。" & vbCrLf & "请双击安装目录根目录下的 Agent-Office.vbs，不要点子文件夹里的。", vbExclamation, "LibreVox Agent Office"
    WScript.Quit
  Else
    Dim pyCmd
    pyCmd = FindPython()
    If pyCmd = "" Then
      If MsgBox("需要 Python 3.13 或更新版本才能安装。" & vbCrLf & "请到 python.org 下载安装（安装时勾选 Add Python to PATH），装好后再双击这个文件。" & vbCrLf & vbCrLf & "现在打开下载页吗？", vbYesNo + vbQuestion, "LibreVox Agent Office") = vbYes Then
        shell.Run "https://www.python.org/downloads/"
      End If
      WScript.Quit
    End If
    MsgBox "第一次启动：正在安装 Python 环境，要几分钟。装好会再弹提示。", vbInformation, "LibreVox Agent Office"
    If Not RunSetup(pyCmd) Then
      If setupFailPkg = "requirements.txt" Then
        MsgBox "安装失败：安装目录里找不到 requirements.txt。" & vbCrLf & "请重新解压安装包（不要只拷出这一个文件），再双击 Agent-Office.vbs。", vbExclamation, "LibreVox Agent Office"
      ElseIf setupFailPkg <> "" Then
        MsgBox "安装失败：装不上 " & setupFailPkg & "。" & vbCrLf & "请看 data\setup.log 最后几行（可以发给客服）。" & vbCrLf & "多半是电脑没联网：联网后双击这个文件再试一次。", vbExclamation, "LibreVox Agent Office"
      Else
        MsgBox "安装失败：Python 环境没建起来。" & vbCrLf & "请看 data\setup.log 最后几行（可以发给客服），再双击这个文件试一次。", vbExclamation, "LibreVox Agent Office"
      End If
      WScript.Quit
    End If
  End If
End If

' Already running? Offer to stop it.
If CheckHealth() Then
  ip = HealthIP()
  If ip = "" Then ip = "（局域网 IP，见插件窗口）"
  If MsgBox("Agent Office 已在后台运行。" & vbCrLf & "桥地址：http://" & ip & ":8090（填到音箱 Web88 的脚本设置里）" & vbCrLf & vbCrLf & "要停掉它吗？", vbYesNo + vbQuestion, "LibreVox Agent Office") = vbYes Then
    StopBridge()
    WScript.Sleep 1500
    If CheckHealth() Then
      MsgBox "没能停掉：请先关掉桌面插件窗口，等几秒再双击一次；还不行就重启电脑。", vbExclamation, "LibreVox Agent Office"
    Else
      MsgBox "Agent Office 已停掉。", vbInformation, "LibreVox Agent Office"
    End If
    ' 停完就退出：以前这里没退出，执行会掉进下面的启动段，刚停掉
    ' 的桥又被悄悄重起了——双击停桥等于没停。
    WScript.Quit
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
' 桥启动要几秒；重试 30 秒，别只等一次就放弃。
Dim waited, up
up = False
For waited = 1 To 15
  WScript.Sleep 2000
  If CheckHealth() Then up = True: Exit For
Next

If up Then
  ip = HealthIP()
  If ip = "" Then ip = "（局域网 IP，见插件窗口）"
  Dim autoOk, autoTxt
  autoOk = EnsureAutoStart()
  If autoOk Then
    autoTxt = "已设为开机自动启动。"
  Else
    autoTxt = "开机自动启动没设上（不影响现在用），下次双击时会再试。"
  End If
  OpenWidget()
  MsgBox "Agent Office 已在后台运行。" & vbCrLf & "桥地址：http://" & ip & ":8090，请填到音箱 Web88 的脚本设置里。" & vbCrLf & "桌面插件已打开：能看到桥在不在运行、哪些会话在跑。" & vbCrLf & autoTxt & "再双击这个文件可以停掉它。", vbInformation, "LibreVox Agent Office"
Else
  MsgBox "启动失败：请看 data\agent-office.log 最后几行（可以发给客服）。" & vbCrLf & "如果提示端口被占用，先双击一次把旧的桥停掉，或重启电脑再试。", vbExclamation, "LibreVox Agent Office"
End If
