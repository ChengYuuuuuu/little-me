Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = "C:\Users\Ponti\Desktop\IoT\little_me"
shell.Run """C:\Users\Ponti\Desktop\IoT\little_me\.venv\Scripts\pythonw.exe"" -m health.daemon", 0, False
