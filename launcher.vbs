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

Dim url : url = "http://127.0.0.1:5000"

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