' Inicia o Orbit desta pasta no modo beta, sem janela de console. Usado no logon do Windows.
' Modo beta: os dados ficam em %APPDATA%\Orbit Beta e o proprio Orbit liga o assistente (sem Agendador para o bot).
Set sh = CreateObject("WScript.Shell")
dir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
sh.Environment("Process")("ORBIT_BETA") = "1"
sh.Run """" & dir & "\node_modules\electron\dist\electron.exe"" """ & dir & """", 0, False
