Set fso = CreateObject("Scripting.FileSystemObject")
Set WshShell = CreateObject("WScript.Shell")
strDir = fso.GetParentFolderName(WScript.ScriptFullName)
strVenvPy = strDir & "\.venv\Scripts\pythonw.exe"
If fso.FileExists(strVenvPy) Then
    strPy = """" & strVenvPy & """"
Else
    strPy = "pythonw.exe"
End If
WshShell.Run strPy & " """ & strDir & "\app.py""", 0, False
