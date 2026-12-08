查看闪连端口
Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" | Select-Object ProxyEnable, ProxyServer

配置代理环境
[Environment]::SetEnvironmentVariable("HTTPS_PROXY","http://127.0.0.1:19828","User")
[Environment]::SetEnvironmentVariable("HTTP_PROXY","http://127.0.0.1:19828","User")

恢复
[Environment]::SetEnvironmentVariable("HTTPS_PROXY", $null, "User")
[Environment]::SetEnvironmentVariable("HTTP_PROXY", $null, "User")

彻底关闭vscode
Get-Process Code -ErrorAction SilentlyContinue | Stop-Process -Force

控制面板搜索代理 ，然后把代理服务器关了


