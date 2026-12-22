Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = scriptDir & "\.venv\Scripts\pythonw.exe"
mainPy = scriptDir & "\main.py"
If Not fso.FileExists(pythonw) Then
    pythonw = "pythonw.exe"
End If
WshShell.CurrentDirectory = scriptDir
WshShell.Run """" & pythonw & """ """ & mainPy & """", 0, False
