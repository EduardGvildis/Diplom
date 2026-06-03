Set oShell = CreateObject("WScript.Shell")
Set oFS    = CreateObject("Scripting.FileSystemObject")
scriptDir  = oFS.GetParentFolderName(WScript.ScriptFullName)
pythonExe  = scriptDir & "\venv310\Scripts\python.exe"
appScript  = scriptDir & "\flask_app.py"

' Kill any existing server on port 5000 first
oShell.Run "cmd /c for /f ""tokens=5"" %a in ('netstat -ano ^| findstr "":5000 ""') do taskkill /F /PID %a", 0, True
WScript.Sleep 1000

' Start Flask hidden
oShell.Run Chr(34) & pythonExe & Chr(34) & " " & Chr(34) & appScript & Chr(34), 0, False
WScript.Sleep 3000

' Detect LAN IP automatically (avoid 127.x loopback)
Dim sIP : sIP = ""
Set objWMI = GetObject("winmgmts:\\.\root\cimv2")
Set colNIC = objWMI.ExecQuery("Select IPAddress from Win32_NetworkAdapterConfiguration Where IPEnabled = True")
For Each nic In colNIC
    For Each addr In nic.IPAddress
        If InStr(addr, ".") > 0 And Left(addr, 4) <> "127." Then
            sIP = addr
            Exit For
        End If
    Next
    If sIP <> "" Then Exit For
Next

' Fallback to 127.0.0.1 if no LAN IP found
If sIP = "" Then sIP = "127.0.0.1"

Dim url : url = "http://" & sIP & ":5000"

Dim browsers(3)
browsers(0) = "chrome.exe"
browsers(1) = "msedge.exe"
browsers(2) = "firefox.exe"
browsers(3) = "iexplore.exe"

Dim i, opened : opened = False
For i = 0 To 3
    On Error Resume Next
    oShell.Run browsers(i) & " " & url, 1, False
    If Err.Number = 0 Then opened = True : Exit For
    Err.Clear
Next
On Error GoTo 0
If Not opened Then MsgBox "Open manually: " & url, vbInformation, "Face App" : End If