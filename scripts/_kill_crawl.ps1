Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -like '*tgb_replies.py*' } |
  ForEach-Object { Write-Output ("kill PID " + $_.ProcessId); Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Seconds 2
Write-Output "done"
