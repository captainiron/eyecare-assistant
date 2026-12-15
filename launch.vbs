Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = fso.BuildPath(baseDir, ".venv\Scripts\pythonw.exe")
mainPy = fso.BuildPath(baseDir, "main.py")

If Not fso.FileExists(pythonw) Then
    pythonw = "pythonw.exe"
End If

shell.Run """" & pythonw & """ """ & mainPy & """", 0, False
