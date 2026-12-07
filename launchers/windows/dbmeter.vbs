' dbmeter GUI launcher (Windows). Double-click to start without a console window.
' Runs "uv run dbmeter gui" in the repository root. Output goes to
' %LOCALAPPDATA%\dbmeter\launcher.log; on failure the tail of the log is shown.
Option Explicit

Dim shell, fso, root, uv, logDir, logFile, cmd, code
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

' launchers\windows\dbmeter.vbs -> repository root
root = fso.GetParentFolderName(fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName)))

uv = FindUv()
If uv = "" Then
    MsgBox "uv was not found." & vbCrLf & vbCrLf & _
        "Install it from https://docs.astral.sh/uv/ and try again.", vbExclamation, "dbmeter"
    WScript.Quit 1
End If

logDir = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\dbmeter"
If Not fso.FolderExists(logDir) Then fso.CreateFolder logDir
logFile = logDir & "\launcher.log"

shell.CurrentDirectory = root
shell.Environment("PROCESS")("PYTHONUTF8") = "1"
cmd = """" & shell.ExpandEnvironmentStrings("%ComSpec%") & """ /c """"" & uv & """ run dbmeter gui > """ & logFile & """ 2>&1"""
code = shell.Run(cmd, 0, True)

If code <> 0 Then
    MsgBox "dbmeter exited with an error (code " & code & ")." & vbCrLf & vbCrLf & _
        TailOf(logFile, 1500) & vbCrLf & vbCrLf & "Log: " & logFile, vbCritical, "dbmeter"
End If

Function FindUv()
    Dim dirs, d, pkgs, sub_
    FindUv = ""
    ' 1) PATH (Explorer passes the user's PATH to wscript)
    dirs = Split(shell.ExpandEnvironmentStrings("%PATH%"), ";")
    For Each d In dirs
        If Trim(d) <> "" Then
            If fso.FileExists(fso.BuildPath(Trim(d), "uv.exe")) Then
                FindUv = fso.BuildPath(Trim(d), "uv.exe")
                Exit Function
            End If
        End If
    Next
    ' 2) Standard installer locations
    For Each d In Array( _
            shell.ExpandEnvironmentStrings("%USERPROFILE%") & "\.local\bin", _
            shell.ExpandEnvironmentStrings("%USERPROFILE%") & "\.cargo\bin", _
            shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Microsoft\WinGet\Links")
        If fso.FileExists(d & "\uv.exe") Then
            FindUv = d & "\uv.exe"
            Exit Function
        End If
    Next
    ' 3) winget package folder (astral-sh.uv_*)
    pkgs = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Microsoft\WinGet\Packages"
    If fso.FolderExists(pkgs) Then
        For Each sub_ In fso.GetFolder(pkgs).SubFolders
            If LCase(Left(sub_.Name, 12)) = "astral-sh.uv" Then
                If fso.FileExists(sub_.Path & "\uv.exe") Then
                    FindUv = sub_.Path & "\uv.exe"
                    Exit Function
                End If
            End If
        Next
    End If
End Function

Function TailOf(path, maxChars)
    Dim stream, text
    TailOf = ""
    If Not fso.FileExists(path) Then Exit Function
    Set stream = CreateObject("ADODB.Stream")
    stream.Type = 2
    stream.Charset = "utf-8"
    stream.Open
    stream.LoadFromFile path
    text = stream.ReadText()
    stream.Close
    If Len(text) > maxChars Then text = "..." & Right(text, maxChars)
    TailOf = text
End Function
